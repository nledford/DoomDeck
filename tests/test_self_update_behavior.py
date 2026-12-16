from __future__ import annotations

import io
import logging
import subprocess
import sys
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fakes import FakeDownloader, FakeReleaseSource

from doomdeck.application.self_update import (
    DEFAULT_SELF_UPDATE_REF,
    DEFAULT_SELF_UPDATE_REPO_URL,
    RUNTIME_REQUIREMENTS_FILENAME,
    SelfUpdateRequest,
    apply_self_update,
    build_self_update_archive_url,
    infer_source_install_dir,
    prepare_self_update_runtime,
    replace_self_update_install_dir,
    resolve_self_update_plan,
    runtime_venv_python,
    validate_self_update_source_dir,
)
from doomdeck.cli import main
from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure.github_releases import GitHubReleaseSource


def test_default_self_update_archive_url_points_at_github_branch_archive() -> None:
    assert (
        build_self_update_archive_url(DEFAULT_SELF_UPDATE_REPO_URL, DEFAULT_SELF_UPDATE_REF)
        == "https://github.com/nledford/DoomDeck/archive/refs/heads/master.tar.gz"
    )


def test_self_update_builds_immutable_commit_archive_url() -> None:
    commit = "a" * 40

    with patch("doomdeck.infrastructure.github_releases.request_github_json", return_value={"sha": commit}) as request:
        GitHubReleaseSource(logging.getLogger("test"), "test-agent").commit_sha("nledford/DoomDeck", "master")
    assert request.call_args.args[0] == "https://api.github.com/repos/nledford/DoomDeck/commits/master"
    assert build_self_update_archive_url(DEFAULT_SELF_UPDATE_REPO_URL, commit) == (
        f"https://github.com/nledford/DoomDeck/archive/{commit}.tar.gz"
    )


def test_explicit_self_update_archive_url_wins() -> None:
    assert (
        build_self_update_archive_url(
            "https://github.com/example/project",
            "main",
            "https://downloads.example.test/doomdeck.tar.gz",
        )
        == "https://downloads.example.test/doomdeck.tar.gz"
    )


def test_infer_source_install_dir_from_loaded_cli_module_path() -> None:
    module_file = Path("/home/deck/.local/share/doomdeck/source/src/doomdeck/cli.py")

    assert infer_source_install_dir(module_file) == Path("/home/deck/.local/share/doomdeck/source")


def test_validate_self_update_source_dir_accepts_installer_layout(tmp_path: Path) -> None:
    install_dir = tmp_path / "source"
    (install_dir / "src" / "doomdeck").mkdir(parents=True)
    (install_dir / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")

    validate_self_update_source_dir(install_dir)


def test_validate_self_update_source_dir_rejects_git_checkout(tmp_path: Path) -> None:
    install_dir = tmp_path / "checkout"
    (install_dir / ".git").mkdir(parents=True)
    (install_dir / "src" / "doomdeck").mkdir(parents=True)
    (install_dir / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")

    with pytest.raises(DoomDeckError, match="git pull"):
        validate_self_update_source_dir(install_dir)


def test_prepare_self_update_runtime_installs_hash_locked_dependencies(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    requirements_path = source_dir / RUNTIME_REQUIREMENTS_FILENAME
    requirements_path.write_text(
        "example==1.0 --hash=sha256:" + "a" * 64 + "\n",
        encoding="utf-8",
    )
    venv_python = runtime_venv_python(source_dir)
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("#!/usr/bin/env python\n", encoding="utf-8")
    logger = logging.getLogger("test")

    with patch("doomdeck.application.self_update.subprocess.run") as run:
        run.return_value = subprocess.CompletedProcess([], 0, "", "")

        prepared_python = prepare_self_update_runtime(source_dir, Path(sys.executable), logger)

    assert prepared_python == venv_python
    assert [recorded.args[0] for recorded in run.call_args_list] == [
        [sys.executable, "-m", "venv", str(source_dir / ".venv")],
        [
            str(venv_python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--require-hashes",
            "--requirement",
            str(requirements_path),
        ],
    ]
    assert all(recorded.kwargs["timeout"] == 300 for recorded in run.call_args_list)


def test_prepare_self_update_runtime_requires_locked_dependencies(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    venv_python = runtime_venv_python(source_dir)
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("#!/usr/bin/env python\n", encoding="utf-8")

    with (
        patch("doomdeck.application.self_update.subprocess.run") as run,
        pytest.raises(DoomDeckError, match=RUNTIME_REQUIREMENTS_FILENAME),
    ):
        run.return_value = subprocess.CompletedProcess([], 0, "", "")
        prepare_self_update_runtime(source_dir, Path(sys.executable), logging.getLogger("test"))


def _managed_source_install(tmp_path: Path) -> Path:
    install_dir = tmp_path / "source"
    (install_dir / "src" / "doomdeck").mkdir(parents=True)
    (install_dir / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")
    (install_dir / "old.txt").write_text("old\n", encoding="utf-8")
    return install_dir


def _source_archive_bytes(tmp_path: Path) -> bytes:
    archive_source = tmp_path / "archive-source" / "DoomDeck-main"
    (archive_source / "src" / "doomdeck").mkdir(parents=True)
    (archive_source / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")
    (archive_source / RUNTIME_REQUIREMENTS_FILENAME).write_text("# No dependencies in test fixture.\n", encoding="utf-8")
    (archive_source / "src" / "doomdeck" / "__init__.py").write_text("", encoding="utf-8")
    (archive_source / "src" / "doomdeck" / "__main__.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    (archive_source / "new.txt").write_text("new\n", encoding="utf-8")
    archive_path = tmp_path / "doomdeck.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        archive.add(archive_source, arcname="DoomDeck-main")
    return archive_path.read_bytes()


class _ArchiveResponse(io.BytesIO):
    """The parts of an HTTP response that the downloader reads."""

    def __init__(self, payload: bytes, url: str) -> None:
        super().__init__(payload)
        self.url = url
        self.headers: dict[str, str] = {}

    def geturl(self) -> str:
        return self.url


def test_self_update_replaces_managed_source_from_downloaded_archive(tmp_path: Path) -> None:
    install_dir = _managed_source_install(tmp_path)
    archive_url = "https://example.test/doomdeck.tar.gz"
    request = SelfUpdateRequest(DEFAULT_SELF_UPDATE_REPO_URL, DEFAULT_SELF_UPDATE_REF, archive_url, str(install_dir))
    plan = resolve_self_update_plan(request, module_file=Path(__file__), releases=FakeReleaseSource())

    apply_self_update(
        plan,
        logging.getLogger("test"),
        explicit_archive_url=archive_url,
        downloader=FakeDownloader({archive_url: _source_archive_bytes(tmp_path)}),
    )

    assert (install_dir / "new.txt").read_text(encoding="utf-8") == "new\n"
    assert not (install_dir / "old.txt").exists()
    assert not Path(f"{install_dir}.previous").exists()


def test_self_update_command_downloads_and_installs_the_archive(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    install_dir = _managed_source_install(tmp_path)
    archive_url = "https://example.test/doomdeck.tar.gz"
    payload = _source_archive_bytes(tmp_path)

    with patch(
        "doomdeck.infrastructure.downloads._open_url",
        side_effect=lambda request, _policy, timeout: _ArchiveResponse(payload, request.full_url),
    ) as open_url:
        result = main(["self-update", "--install-dir", str(install_dir), "--archive-url", archive_url])

    assert result == 0
    assert [call.args[0].full_url for call in open_url.call_args_list] == [archive_url]
    assert archive_url in capsys.readouterr().out
    assert (install_dir / "new.txt").read_text(encoding="utf-8") == "new\n"
    assert not (install_dir / "old.txt").exists()


def test_self_update_check_command_prints_the_commit_archive(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    install_dir = _managed_source_install(tmp_path)
    commit = "b" * 40

    with patch("doomdeck.infrastructure.github_releases.request_github_json", return_value={"sha": commit}) as request:
        result = main(["self-update", "--install-dir", str(install_dir), "--check"])

    assert result == 0
    assert request.call_args.args[0] == f"https://api.github.com/repos/nledford/DoomDeck/commits/{DEFAULT_SELF_UPDATE_REF}"
    assert f"Update archive: https://github.com/nledford/DoomDeck/archive/{commit}.tar.gz" in capsys.readouterr().out


def test_self_update_check_resolves_branch_to_commit(tmp_path: Path) -> None:
    install_dir = tmp_path / "source"
    (install_dir / "src" / "doomdeck").mkdir(parents=True)
    (install_dir / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")
    commit = "b" * 40
    releases = FakeReleaseSource(commits={("nledford/DoomDeck", DEFAULT_SELF_UPDATE_REF): commit})

    plan = resolve_self_update_plan(
        SelfUpdateRequest(DEFAULT_SELF_UPDATE_REPO_URL, DEFAULT_SELF_UPDATE_REF, None, str(install_dir)),
        module_file=Path(__file__),
        releases=releases,
    )

    assert f"archive/{commit}.tar.gz" in plan.archive_url


def test_failed_swap_restores_a_dangling_symlink_install(tmp_path: Path) -> None:
    install_dir = tmp_path / "source"
    install_dir.symlink_to(tmp_path / "gone", target_is_directory=True)

    with pytest.raises(DoomDeckError, match="Failed to replace"):
        replace_self_update_install_dir(tmp_path / "missing-staged", install_dir)

    assert install_dir.is_symlink()
    assert install_dir.readlink() == tmp_path / "gone"
    assert not Path(f"{install_dir}.previous").is_symlink()
