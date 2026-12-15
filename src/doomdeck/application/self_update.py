"""Self-update helpers for source-archive DoomDeck installs."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.paths import expand_path
from doomdeck.infrastructure.archives import safe_extract_tar
from doomdeck.infrastructure.downloads import download_url
from doomdeck.infrastructure.github_api import (
    request_github_json,
    validate_github_commit_payload,
)

DEFAULT_SELF_UPDATE_REPO_URL = "https://github.com/nledford/DoomDeck"
DEFAULT_SELF_UPDATE_REF = "master"
RUNTIME_REQUIREMENTS_FILENAME = "requirements-runtime.lock"


@dataclass(frozen=True)
class SelfUpdatePlan:
    install_dir: Path
    archive_url: str
    previous_install_dir: Path

    def render_actions(self) -> list[str]:
        return [
            f"Validate managed DoomDeck source at {self.install_dir}",
            f"Download DoomDeck source archive from {self.archive_url}",
            "Extract and smoke-test the downloaded DoomDeck source",
            f"Replace {self.install_dir} using rollback path {self.previous_install_dir}",
        ]


def build_self_update_archive_url(
    repo_url: str = DEFAULT_SELF_UPDATE_REPO_URL,
    ref: str = DEFAULT_SELF_UPDATE_REF,
    explicit_archive_url: str | None = None,
) -> str:
    if explicit_archive_url:
        return explicit_archive_url
    normalized_repo_url, _repo_slug = _normalized_github_repo(repo_url)
    if not ref.strip():
        raise DoomDeckError("Self-update ref must not be empty")
    if len(ref) == 40 and all(character in "0123456789abcdefABCDEF" for character in ref):
        return f"{normalized_repo_url}/archive/{ref}.tar.gz"
    encoded_ref = urllib.parse.quote(ref, safe="/")
    return f"{normalized_repo_url}/archive/refs/heads/{encoded_ref}.tar.gz"


def build_github_commit_api_url(repo_url: str, ref: str) -> str:
    _normalized_repo_url, repo_slug = _normalized_github_repo(repo_url)
    if not ref.strip():
        raise DoomDeckError("Self-update ref must not be empty")
    return f"https://api.github.com/repos/{repo_slug}/commits/{urllib.parse.quote(ref, safe='')}"


def _normalized_github_repo(repo_url: str) -> tuple[str, str]:
    normalized_repo_url = repo_url.rstrip("/")
    normalized_repo_url = normalized_repo_url.removesuffix(".git")
    parsed = urllib.parse.urlparse(normalized_repo_url)
    parts = [part for part in parsed.path.split("/") if part]
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != "github.com" or len(parts) != 2:
        raise DoomDeckError(f"Self-update repository must be an https://github.com/OWNER/REPO URL: {repo_url}")
    repo_slug = f"{parts[0]}/{parts[1]}"
    return f"https://github.com/{repo_slug}", repo_slug


def infer_source_install_dir(module_file: Path) -> Path:
    resolved = module_file.expanduser()
    if not resolved.is_absolute():
        resolved = Path.cwd() / resolved
    try:
        return resolved.parents[2]
    except IndexError as exc:
        raise DoomDeckError(f"Could not infer DoomDeck source install directory from {module_file}") from exc


def previous_self_update_install_dir(install_dir: Path) -> Path:
    return Path(f"{install_dir}.previous")


def build_self_update_plan(install_dir: Path, archive_url: str) -> SelfUpdatePlan:
    return SelfUpdatePlan(
        install_dir=install_dir,
        archive_url=archive_url,
        previous_install_dir=previous_self_update_install_dir(install_dir),
    )


def validate_self_update_source_dir(install_dir: Path) -> None:
    if not install_dir.exists():
        raise DoomDeckError(f"DoomDeck source install directory does not exist: {install_dir}")
    if (install_dir / ".git").exists():
        raise DoomDeckError(
            f"{install_dir} looks like a Git checkout. Use git pull for checkout updates instead of doomdeck self-update."
        )
    if not (install_dir / "pyproject.toml").is_file():
        raise DoomDeckError(f"DoomDeck source install is missing pyproject.toml: {install_dir}")
    if not (install_dir / "src" / "doomdeck").is_dir():
        raise DoomDeckError(f"DoomDeck source install is missing src/doomdeck: {install_dir}")


def runtime_venv_python(source_dir: Path) -> Path:
    if os.name == "nt":
        return source_dir / ".venv" / "Scripts" / "python.exe"
    return source_dir / ".venv" / "bin" / "python"


def _run_runtime_command(cmd: list[str], error_message: str) -> None:
    result = subprocess.run(
        cmd,
        check=False,
        text=True,
        capture_output=True,
        timeout=300,
    )
    if result.returncode != 0:
        raise DoomDeckError(f"{error_message} ({result.returncode}).\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}")


def prepare_self_update_runtime(source_dir: Path, python_executable: Path, logger: logging.Logger) -> Path:
    requirements_path = source_dir / RUNTIME_REQUIREMENTS_FILENAME
    if not requirements_path.is_file():
        raise DoomDeckError(f"DoomDeck source is missing {RUNTIME_REQUIREMENTS_FILENAME}: {source_dir}")

    venv_dir = source_dir / ".venv"
    logger.debug("Create DoomDeck runtime venv: %s", venv_dir)
    _run_runtime_command(
        [str(python_executable), "-m", "venv", str(venv_dir)],
        "Failed to create DoomDeck Python environment",
    )
    venv_python = runtime_venv_python(source_dir)
    if not venv_python.is_file():
        raise DoomDeckError(f"DoomDeck Python environment is missing its interpreter: {venv_python}")

    logger.debug("Install hash-locked DoomDeck runtime dependencies into %s", venv_dir)
    _run_runtime_command(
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
        "Failed to install DoomDeck Python dependencies",
    )
    return venv_python


def find_extracted_self_update_source_dir(extract_dir: Path) -> Path:
    candidates = [child for child in extract_dir.iterdir() if child.is_dir()]
    if len(candidates) != 1:
        raise DoomDeckError(f"DoomDeck source archive should contain exactly one top-level directory: {extract_dir}")
    source_dir = candidates[0]
    validate_self_update_source_dir(source_dir)
    return source_dir


def remove_existing_path(path: Path) -> None:
    if not path.exists() and not path.is_symlink():
        return
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def replace_self_update_install_dir(staged_install_dir: Path, install_dir: Path) -> None:
    previous_install_dir = previous_self_update_install_dir(install_dir)
    remove_existing_path(previous_install_dir)
    install_dir.parent.mkdir(parents=True, exist_ok=True)

    moved_existing = False
    if install_dir.exists() or install_dir.is_symlink():
        shutil.move(str(install_dir), str(previous_install_dir))
        moved_existing = True

    try:
        shutil.move(str(staged_install_dir), str(install_dir))
    except Exception as exc:
        if install_dir.exists() or install_dir.is_symlink():
            remove_existing_path(install_dir)
        if moved_existing and previous_install_dir.exists():
            shutil.move(str(previous_install_dir), str(install_dir))
        raise DoomDeckError(f"Failed to replace DoomDeck source install at {install_dir}") from exc

    remove_existing_path(previous_install_dir)


@dataclass(frozen=True)
class SelfUpdateRequest:
    repo_url: str
    ref: str
    archive_url: str | None
    install_dir: str | None


def resolve_self_update_install_dir(explicit_install_dir: str | None, module_file: Path) -> Path:
    if explicit_install_dir:
        return expand_path(explicit_install_dir)
    env_install_dir = os.environ.get("DOOMDECK_INSTALL_DIR")
    if env_install_dir:
        return expand_path(env_install_dir)
    return infer_source_install_dir(module_file)


def resolve_self_update_plan(request: SelfUpdateRequest, *, module_file: Path, user_agent: str) -> SelfUpdatePlan:
    install_dir = resolve_self_update_install_dir(request.install_dir, module_file)
    archive_url = build_self_update_archive_url(request.repo_url, request.ref, request.archive_url)
    if not request.archive_url:
        commit = validate_github_commit_payload(
            request_github_json(
                build_github_commit_api_url(request.repo_url, request.ref),
                user_agent,
            ),
            request.repo_url,
        )
        archive_url = build_self_update_archive_url(request.repo_url, commit.sha)
    plan = build_self_update_plan(install_dir, archive_url)
    validate_self_update_source_dir(install_dir)
    return plan


def self_update_archive_allowed_hosts(archive_url: str, explicit_archive_url: str | None) -> set[str] | None:
    if explicit_archive_url:
        return None
    hostname = (urllib.parse.urlparse(archive_url).hostname or "").lower()
    return {hostname} if hostname else None


def smoke_test_self_update_source(
    source_dir: Path,
    logger: logging.Logger,
    python_executable: Path | None = None,
) -> None:
    env = os.environ.copy()
    src_path = str(source_dir / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    cmd = [str(python_executable or sys.executable), "-m", "doomdeck", "--help"]
    logger.debug("Run self-update smoke test: %s", " ".join(cmd))
    result = subprocess.run(
        cmd,
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )
    if result.returncode != 0:
        raise DoomDeckError(
            "Downloaded DoomDeck source failed its import smoke test "
            f"({result.returncode}).\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )


def apply_self_update(
    plan: SelfUpdatePlan,
    logger: logging.Logger,
    *,
    explicit_archive_url: str | None,
    user_agent: str,
) -> None:
    with tempfile.TemporaryDirectory(prefix="doomdeck-self-update.") as temp_dir:
        temp_root = Path(temp_dir)
        archive_path = temp_root / "doomdeck.tar.gz"
        extract_dir = temp_root / "extract"
        staged_install_dir = temp_root / "source"
        extract_dir.mkdir(parents=True, exist_ok=True)

        download_url(
            plan.archive_url,
            archive_path,
            False,
            logger,
            force=True,
            allowed_hosts=self_update_archive_allowed_hosts(plan.archive_url, explicit_archive_url),
            user_agent=user_agent,
        )
        with tarfile.open(archive_path, "r:gz") as archive:
            safe_extract_tar(archive, extract_dir)
        source_dir = find_extracted_self_update_source_dir(extract_dir)
        shutil.copytree(source_dir, staged_install_dir)
        venv_python = prepare_self_update_runtime(staged_install_dir, Path(sys.executable), logger)
        smoke_test_self_update_source(staged_install_dir, logger, venv_python)
        replace_self_update_install_dir(staged_install_dir, plan.install_dir)
