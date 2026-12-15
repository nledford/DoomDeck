"""Download helpers with explicit trust and integrity checks."""
from __future__ import annotations

import hashlib
import http.client
import logging
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import IO, BinaryIO, Protocol, cast

from typing_extensions import Self

from doomdeck.domain.downloads import DownloadPolicy, DownloadVerification
from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure.files import sha256_file

DEFAULT_USER_AGENT = "doomdeck"
DOWNLOAD_CHUNK_SIZE = 1024 * 1024


class ReadableStream(Protocol):
    def read(self, size: int = -1) -> bytes: ...


class DownloadProgress(Protocol):
    """Observe one download at a time: its file name, expected total, and the size of each chunk written.

    It sees byte counts only, never the bytes, so it cannot change what is downloaded or checked.
    `finish` is called once after `start`, whether the download completes or fails.
    """

    def start(self, name: str, total: int | None) -> None: ...

    def advance(self, size: int) -> None: ...

    def finish(self) -> None: ...


class DownloadResponse(ReadableStream, Protocol):
    headers: object

    def geturl(self) -> str: ...

    def __enter__(self) -> Self: ...

    def __exit__(self, *exc: object) -> None: ...


class ValidatingRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, policy: DownloadPolicy) -> None:
        super().__init__()
        self.policy = policy

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        self.policy.validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_url(request: urllib.request.Request, policy: DownloadPolicy, timeout: int) -> DownloadResponse:
    opener = urllib.request.build_opener(ValidatingRedirectHandler(policy))
    return cast(DownloadResponse, opener.open(request, timeout=timeout))


def md5_file(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_download(path: Path, url: str, verification: DownloadVerification) -> None:
    sha256 = sha256_file(path) if verification.expected_sha256 is not None else ""
    md5 = md5_file(path) if verification.expected_md5 is not None else ""
    verification.verify(path, url, sha256=sha256, md5=md5)


def _content_length(response: object) -> int | None:
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    raw_value = headers.get("Content-Length")
    if raw_value is None:
        return None
    try:
        return int(raw_value)
    except (TypeError, ValueError):
        return None


def _copy_response_bounded(
    response: ReadableStream,
    dest_handle: BinaryIO,
    url: str,
    max_bytes: int | None,
    progress: DownloadProgress | None,
    name: str,
) -> None:
    content_length = _content_length(response)
    if max_bytes is not None and content_length is not None and content_length > max_bytes:
        raise DoomDeckError(
            f"Download for {url} exceeds maximum allowed size: expected at most {max_bytes} bytes, got {content_length} bytes"
        )

    if progress is None:
        _copy_chunks(response, dest_handle, url, max_bytes, lambda _size: None)
        return
    try:
        progress.start(name, content_length)
        _copy_chunks(response, dest_handle, url, max_bytes, progress.advance)
    finally:
        progress.finish()


def _copy_chunks(
    response: ReadableStream,
    dest_handle: BinaryIO,
    url: str,
    max_bytes: int | None,
    written: Callable[[int], None],
) -> None:
    total = 0
    while True:
        chunk = response.read(DOWNLOAD_CHUNK_SIZE)
        if not chunk:
            return
        total += len(chunk)
        if max_bytes is not None and total > max_bytes:
            raise DoomDeckError(f"Download for {url} exceeds maximum allowed size: expected at most {max_bytes} bytes")
        dest_handle.write(chunk)
        written(len(chunk))


def download_url(
    url: str,
    dest: Path,
    dry_run: bool,
    logger: logging.Logger,
    force: bool = False,
    headers: dict[str, str] | None = None,
    allowed_hosts: Iterable[str] | None = None,
    expected_size: int | None = None,
    expected_sha256: str | None = None,
    expected_md5: str | None = None,
    max_bytes: int | None = None,
    user_agent: str = DEFAULT_USER_AGENT,
    progress: DownloadProgress | None = None,
) -> Path:
    policy = DownloadPolicy.for_hosts(allowed_hosts)
    policy.validate_url(url)
    verification = DownloadVerification(
        expected_size=expected_size,
        expected_sha256=expected_sha256,
        expected_md5=expected_md5,
    )

    if dest.exists() and not force:
        logger.info("Download already exists: %s", dest)
        verify_download(dest, url, verification)
        return dest
    logger.info("Download: %s -> %s", url, dest)
    if dry_run:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    request_headers = {"User-Agent": user_agent}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    max_allowed_bytes = max_bytes if max_bytes is not None else expected_size
    try:
        with _open_url(request, policy, timeout=60) as response:
            policy.validate_url(response.geturl())
            with tmp.open("wb") as handle:
                _copy_response_bounded(response, handle, url, max_allowed_bytes, progress, dest.name)
        verify_download(tmp, url, verification)
        tmp.replace(dest)
    except DoomDeckError:
        if tmp.exists():
            tmp.unlink()
        raise
    except urllib.error.URLError as exc:
        if tmp.exists():
            tmp.unlink()
        raise DoomDeckError(f"Failed to download {url}: {exc}") from exc
    return dest


class HttpDownloader:
    """Download files over HTTPS with host and integrity checks; a dry run only logs new downloads.

    `progress`, when given, observes the bytes of each download, for example to draw a progress bar.
    """

    def __init__(
        self,
        logger: logging.Logger,
        user_agent: str,
        *,
        dry_run: bool = False,
        progress: DownloadProgress | None = None,
    ) -> None:
        self.logger = logger
        self.user_agent = user_agent
        self.dry_run = dry_run
        self.progress = progress

    def download(
        self,
        url: str,
        dest: Path,
        *,
        force: bool = False,
        headers: dict[str, str] | None = None,
        allowed_hosts: Iterable[str] | None = None,
        expected_size: int | None = None,
        expected_sha256: str | None = None,
        expected_md5: str | None = None,
    ) -> Path:
        return download_url(
            url,
            dest,
            self.dry_run,
            self.logger,
            force=force,
            headers=headers,
            allowed_hosts=allowed_hosts,
            expected_size=expected_size,
            expected_sha256=expected_sha256,
            expected_md5=expected_md5,
            user_agent=self.user_agent,
            progress=self.progress,
        )
