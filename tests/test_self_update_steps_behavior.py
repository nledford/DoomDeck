"""Each step of a self-update: the archive URL, the source checks, the runtime, the smoke test, and the swap.

Python processes are replaced by a small shell script that records its arguments, so these tests
never create a real environment or touch the installed DoomDeck.
"""
from __future__ import annotations

import logging
import os
import subprocess
import tarfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeDownloader, FakeReleaseSource

from doomdeck.application import self_update
from doomdeck.application.self_update import (
    RUNTIME_REQUIREMENTS_FILENAME,
    SelfUpdatePlan,
    SelfUpdateRequest,
    apply_self_update,
    build_self_update_archive_url,
    build_self_update_plan,
    find_extracted_self_update_source_dir,
    infer_source_install_dir,
    prepare_self_update_runtime,
    replace_self_update_install_dir,
    resolve_self_update_install_dir,
    resolve_self_update_plan,
    runtime_venv_python,
    self_update_archive_allowed_hosts,
    smoke_test_self_update_source,
    validate_self_update_source_dir,
)
from doomdeck.domain.models import DoomDeckError

LOGGER = logging.getLogger("test.self_update")
COMMIT = "c" * 40
CREATE_VENV = 'mkdir -p "$3/bin" && cp "$0" "$3/bin/python"'


class FakePython:
    """A shell script that stands in for a Python interpreter and records each command line.

    The default venv step copies the script into the venv; the copy prefixes its records with "venv ".
    """

    def __init__(self, folder: Path, *, venv: str = CREATE_VENV, pip: str = "exit 0", smoke: str = "exit 0") -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "python"
        self.log = folder / "calls.log"
        self.path.write_text(
            "#!/bin/sh\n"
            'case "$0" in */.venv/bin/python) prefix="venv " ;; *) prefix="" ;; esac\n'
            f"printf '%s%s\\n' \"$prefix\" \"$*\" >> '{self.log}'\n"
            'case "$2" in\n'
            f"  venv) {venv} ;;\n"
            f"  pip) {pip} ;;\n"
            f"  doomdeck) {smoke} ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        self.path.chmod(0o755)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


class RecordingRun:
    """Run each command for real and keep the keyword arguments it was given."""

    def __init__(self) -> None:
        self.kwargs: list[dict[str, object]] = []
        self.real_run = subprocess.run

    def __call__(self, cmd: list[str], **kwargs: Any) -> Any:
        self.kwargs.append(kwargs)
        return self.real_run(cmd, **kwargs)


class RecordingDownloader(FakeDownloader):
    """Keep the host list each download was limited to."""

    def __init__(self, payloads: dict[str, bytes]) -> None:
        super().__init__(payloads)
        self.allowed_hosts: list[set[str] | None] = []
        self.forced: list[bool] = []

    def download(self, url: str, dest: Path, *, force: bool = False, allowed_hosts: Iterable[str] | None = None, **kwargs: Any) -> Path:
        self.allowed_hosts.append(None if allowed_hosts is None else set(allowed_hosts))
        self.forced.append(force)
        return super().download(url, dest, force=force, allowed_hosts=allowed_hosts, **kwargs)


def source_tree(folder: Path) -> Path:
    (folder / "src" / "doomdeck").mkdir(parents=True)
    (folder / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")
    return folder


def installed_source(tmp_path: Path) -> Path:
    install_dir = source_tree(tmp_path / "install" / "source")
    (install_dir / "old.txt").write_text("old\n", encoding="utf-8")
    return install_dir


def archive_bytes(tmp_path: Path, *, extra_top_level: bool = False) -> bytes:
    top = source_tree(tmp_path / "archive-source" / "DoomDeck-abc")
    (top / RUNTIME_REQUIREMENTS_FILENAME).write_text("# none\n", encoding="utf-8")
    (top / "new.txt").write_text("new\n", encoding="utf-8")
    archive_path = tmp_path / "archive.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        archive.add(top, arcname="DoomDeck-abc")
        if extra_top_level:
            archive.add(top, arcname="Other")
    return archive_path.read_bytes()


def test_self_update_plan_lists_its_actions(tmp_path: Path) -> None:
    plan = build_self_update_plan(tmp_path / "source", "https://github.com/o/r/archive/x.tar.gz")

    assert plan == SelfUpdatePlan(tmp_path / "source", "https://github.com/o/r/archive/x.tar.gz", tmp_path / "source.previous")
    assert plan.render_actions() == [
        f"Validate managed DoomDeck source at {tmp_path / 'source'}",
        "Download DoomDeck source archive from https://github.com/o/r/archive/x.tar.gz",
        "Extract and smoke-test the downloaded DoomDeck source",
        f"Replace {tmp_path / 'source'} using rollback path {tmp_path / 'source.previous'}",
    ]


def test_archive_url_defaults_to_the_doomdeck_master_branch() -> None:
    assert build_self_update_archive_url() == "https://github.com/nledford/DoomDeck/archive/refs/heads/master.tar.gz"


@pytest.mark.parametrize(
    ("ref", "expected_path"),
    [
        ("A1b2" * 10, "archive/" + "A1b2" * 10),
        ("X" * 40, "archive/refs/heads/" + "X" * 40),
        ("a" * 39, "archive/refs/heads/" + "a" * 39),
        ("a" * 41, "archive/refs/heads/" + "a" * 41),
        ("g" * 40, "archive/refs/heads/" + "g" * 40),
        ("feature/new menu", "archive/refs/heads/feature/new%20menu"),
    ],
)
def test_archive_url_uses_commits_directly_and_branches_by_name(ref: str, expected_path: str) -> None:
    assert build_self_update_archive_url("https://github.com/owner/repo", ref) == f"https://github.com/owner/repo/{expected_path}.tar.gz"


@pytest.mark.parametrize(
    "repo_url",
    ["https://github.com/owner/RepoX/", "https://github.com/owner/RepoX.git", "https://github.com/owner/RepoX.git/", "https://GitHub.com//owner//RepoX"],
)
def test_archive_url_normalizes_the_repository_url(repo_url: str) -> None:
    assert build_self_update_archive_url(repo_url, "main", "") == "https://github.com/owner/RepoX/archive/refs/heads/main.tar.gz"


@pytest.mark.parametrize(
    "repo_url",
    [
        "http://github.com/owner/repo",
        "https://gitlab.com/owner/repo",
        "https://github.com/owner",
        "https://github.com/owner/repo/extra",
        "https:///owner/repo",
    ],
)
def test_archive_url_rejects_a_repository_that_is_not_on_github(repo_url: str) -> None:
    with pytest.raises(DoomDeckError) as raised:
        build_self_update_archive_url(repo_url, "main")

    assert str(raised.value) == f"Self-update repository must be an https://github.com/OWNER/REPO URL: {repo_url}"


@pytest.mark.parametrize("ref", ["", "  "])
def test_archive_url_rejects_an_empty_ref(ref: str) -> None:
    with pytest.raises(DoomDeckError) as raised:
        build_self_update_archive_url("https://github.com/owner/repo", ref)

    assert str(raised.value) == "Self-update ref must not be empty"


def test_infer_source_install_dir_resolves_a_relative_module_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    assert infer_source_install_dir(Path("source/src/doomdeck/cli.py")) == tmp_path / "source"


def test_infer_source_install_dir_expands_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    assert infer_source_install_dir(Path("~/source/src/doomdeck/cli.py")) == tmp_path / "source"


def test_infer_source_install_dir_rejects_a_path_too_short_to_hold_the_source() -> None:
    with pytest.raises(DoomDeckError) as raised:
        infer_source_install_dir(Path("/doomdeck/cli.py"))

    assert str(raised.value) == "Could not infer DoomDeck source install directory from /doomdeck/cli.py"


def test_install_dir_prefers_the_explicit_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("DOOMDECK_INSTALL_DIR", str(tmp_path / "from-env"))

    assert resolve_self_update_install_dir("~/explicit", tmp_path / "a/b/src/doomdeck/cli.py") == (tmp_path / "explicit").resolve()


def test_install_dir_uses_the_environment_without_an_explicit_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("DOOMDECK_INSTALL_DIR", "~/from-env")

    assert resolve_self_update_install_dir("", tmp_path / "a/b/src/doomdeck/cli.py") == (tmp_path / "from-env").resolve()


def test_install_dir_falls_back_to_the_running_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOOMDECK_INSTALL_DIR", "")

    assert resolve_self_update_install_dir(None, tmp_path / "a/b/src/doomdeck/cli.py") == tmp_path / "a/b"


def test_self_update_plan_resolves_the_branch_of_the_requested_repository(tmp_path: Path) -> None:
    install_dir = source_tree(tmp_path / "source")
    releases = FakeReleaseSource(commits={("Owner/Repo", "main"): COMMIT})

    plan = resolve_self_update_plan(
        SelfUpdateRequest("https://github.com/Owner/Repo.git", "main", None, str(install_dir)),
        module_file=Path(__file__),
        releases=releases,
    )

    assert plan == SelfUpdatePlan(install_dir.resolve(), f"https://github.com/Owner/Repo/archive/{COMMIT}.tar.gz", Path(f"{install_dir.resolve()}.previous"))


def test_self_update_plan_keeps_an_explicit_archive_without_a_commit_lookup(tmp_path: Path) -> None:
    install_dir = source_tree(tmp_path / "source")

    plan = resolve_self_update_plan(
        SelfUpdateRequest("https://github.com/Owner/Repo", "main", "https://example.test/a.tar.gz", str(install_dir)),
        module_file=Path(__file__),
        releases=FakeReleaseSource(),
    )

    assert plan.archive_url == "https://example.test/a.tar.gz"


def test_self_update_plan_reports_the_commit_lookup_with_the_repository_url(tmp_path: Path) -> None:
    install_dir = source_tree(tmp_path / "source")

    with pytest.raises(DoomDeckError) as raised:
        resolve_self_update_plan(
            SelfUpdateRequest("https://github.com/Owner/Repo/", "main", None, str(install_dir)),
            module_file=Path(__file__),
            releases=FakeReleaseSource(),
        )

    assert str(raised.value) == "Could not understand GitHub commit metadata for https://github.com/Owner/Repo/"


def test_self_update_plan_defaults_to_the_running_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOOMDECK_INSTALL_DIR", raising=False)
    install_dir = source_tree(tmp_path / "source")

    plan = resolve_self_update_plan(
        SelfUpdateRequest("https://github.com/Owner/Repo", "main", "https://example.test/a.tar.gz", None),
        module_file=install_dir / "src" / "doomdeck" / "cli.py",
        releases=FakeReleaseSource(),
    )

    assert plan.install_dir == install_dir


def test_self_update_plan_checks_the_install_folder(tmp_path: Path) -> None:
    with pytest.raises(DoomDeckError, match="does not exist"):
        resolve_self_update_plan(
            SelfUpdateRequest("https://github.com/Owner/Repo", "main", "https://example.test/a.tar.gz", str(tmp_path / "missing")),
            module_file=Path(__file__),
            releases=FakeReleaseSource(),
        )


def test_validate_source_reports_a_missing_folder(tmp_path: Path) -> None:
    with pytest.raises(DoomDeckError) as raised:
        validate_self_update_source_dir(tmp_path / "missing")

    assert str(raised.value) == f"DoomDeck source install directory does not exist: {tmp_path / 'missing'}"


def test_validate_source_reports_a_git_checkout(tmp_path: Path) -> None:
    source = source_tree(tmp_path / "source")
    (source / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")

    with pytest.raises(DoomDeckError) as raised:
        validate_self_update_source_dir(source)

    assert str(raised.value) == f"{source} looks like a Git checkout. Use git pull for checkout updates instead of doomdeck self-update."


def test_validate_source_requires_a_pyproject_file(tmp_path: Path) -> None:
    source = tmp_path / "source"
    (source / "src" / "doomdeck").mkdir(parents=True)
    (source / "pyproject.toml").mkdir()

    with pytest.raises(DoomDeckError) as raised:
        validate_self_update_source_dir(source)

    assert str(raised.value) == f"DoomDeck source install is missing pyproject.toml: {source}"


def test_validate_source_requires_the_package_folder(tmp_path: Path) -> None:
    source = tmp_path / "source"
    (source / "src").mkdir(parents=True)
    (source / "src" / "doomdeck").write_text("", encoding="utf-8")
    (source / "pyproject.toml").write_text("", encoding="utf-8")

    with pytest.raises(DoomDeckError) as raised:
        validate_self_update_source_dir(source)

    assert str(raised.value) == f"DoomDeck source install is missing src/doomdeck: {source}"


def test_runtime_python_on_posix(tmp_path: Path) -> None:
    assert runtime_venv_python(tmp_path) == tmp_path / ".venv" / "bin" / "python"


def test_runtime_python_on_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(self_update.os, "name", "nt")

    assert runtime_venv_python(tmp_path) == tmp_path / ".venv" / "Scripts" / "python.exe"


def runtime_source(tmp_path: Path) -> Path:
    source = tmp_path / "staged"
    source.mkdir()
    (source / RUNTIME_REQUIREMENTS_FILENAME).write_text("example==1.0\n", encoding="utf-8")
    return source


def test_prepare_runtime_creates_the_venv_and_installs_locked_requirements(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    source = runtime_source(tmp_path)
    python = FakePython(tmp_path / "python")
    run = RecordingRun()
    monkeypatch.setattr(self_update.subprocess, "run", run)

    with caplog.at_level(logging.DEBUG, logger=LOGGER.name):
        venv_python = prepare_self_update_runtime(source, python.path, LOGGER)

    assert venv_python == source / ".venv" / "bin" / "python"
    assert python.calls() == [
        f"-m venv {source / '.venv'}",
        f"venv -m pip install --disable-pip-version-check --require-hashes --requirement {source / RUNTIME_REQUIREMENTS_FILENAME}",
    ]
    assert [kwargs["timeout"] for kwargs in run.kwargs] == [300, 300]
    assert caplog.messages == [
        f"Create DoomDeck runtime venv: {source / '.venv'}",
        f"Install hash-locked DoomDeck runtime dependencies into {source / '.venv'}",
    ]


def test_prepare_runtime_requires_the_requirements_file(tmp_path: Path) -> None:
    source = tmp_path / "staged"
    (source / RUNTIME_REQUIREMENTS_FILENAME).mkdir(parents=True)
    python = FakePython(tmp_path / "python")

    with pytest.raises(DoomDeckError) as raised:
        prepare_self_update_runtime(source, python.path, LOGGER)

    assert str(raised.value) == f"DoomDeck source is missing {RUNTIME_REQUIREMENTS_FILENAME}: {source}"
    assert python.calls() == []


def test_prepare_runtime_reports_a_failed_venv(tmp_path: Path) -> None:
    source = runtime_source(tmp_path)
    python = FakePython(tmp_path / "python", venv="echo venv-out; echo venv-err >&2; exit 2")

    with pytest.raises(DoomDeckError) as raised:
        prepare_self_update_runtime(source, python.path, LOGGER)

    assert str(raised.value) == "Failed to create DoomDeck Python environment (2).\nSTDOUT:\nvenv-out\n\nSTDERR:\nvenv-err\n"


def test_prepare_runtime_reports_a_venv_without_its_interpreter(tmp_path: Path) -> None:
    source = runtime_source(tmp_path)
    python = FakePython(tmp_path / "python", venv='mkdir -p "$3/bin"')

    with pytest.raises(DoomDeckError) as raised:
        prepare_self_update_runtime(source, python.path, LOGGER)

    assert str(raised.value) == f"DoomDeck Python environment is missing its interpreter: {source / '.venv' / 'bin' / 'python'}"
    assert len(python.calls()) == 1


def test_prepare_runtime_reports_failed_dependency_installs(tmp_path: Path) -> None:
    source = runtime_source(tmp_path)
    python = FakePython(tmp_path / "python", pip="echo pip-out; echo pip-err >&2; exit 3")

    with pytest.raises(DoomDeckError) as raised:
        prepare_self_update_runtime(source, python.path, LOGGER)

    assert str(raised.value) == "Failed to install DoomDeck Python dependencies (3).\nSTDOUT:\npip-out\n\nSTDERR:\npip-err\n"


FAILING_SMOKE = 'echo "PYTHONPATH=$PYTHONPATH"; echo smoke-err >&2; exit 4'


def test_smoke_test_runs_the_help_of_the_downloaded_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    python = FakePython(tmp_path / "python")
    run = RecordingRun()
    monkeypatch.setattr(self_update.subprocess, "run", run)

    with caplog.at_level(logging.DEBUG, logger=LOGGER.name):
        smoke_test_self_update_source(tmp_path / "staged", LOGGER, python.path)

    assert python.calls() == ["-m doomdeck --help"]
    assert [kwargs["timeout"] for kwargs in run.kwargs] == [30]
    assert caplog.messages == [f"Run self-update smoke test: {python.path} -m doomdeck --help"]


def test_smoke_test_puts_the_downloaded_source_first_on_the_python_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONPATH", "/existing")
    python = FakePython(tmp_path / "python", smoke=FAILING_SMOKE)

    with pytest.raises(DoomDeckError) as raised:
        smoke_test_self_update_source(tmp_path / "staged", LOGGER, python.path)

    assert str(raised.value) == (
        "Downloaded DoomDeck source failed its import smoke test (4).\n"
        f"STDOUT:\nPYTHONPATH={tmp_path / 'staged' / 'src'}{os.pathsep}/existing\n\nSTDERR:\nsmoke-err\n"
    )


def test_smoke_test_sets_the_python_path_when_none_is_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYTHONPATH", raising=False)
    python = FakePython(tmp_path / "python", smoke=FAILING_SMOKE)
    monkeypatch.setattr(self_update.sys, "executable", str(python.path))

    with pytest.raises(DoomDeckError, match=f"STDOUT:\nPYTHONPATH={tmp_path / 'staged' / 'src'}\n\n"):
        smoke_test_self_update_source(tmp_path / "staged", LOGGER)

    assert os.environ.get("PYTHONPATH") is None


def test_find_extracted_source_needs_exactly_one_top_level_folder(tmp_path: Path) -> None:
    extract = tmp_path / "extract"
    source_tree(extract / "a")
    source_tree(extract / "b")

    with pytest.raises(DoomDeckError) as raised:
        find_extracted_self_update_source_dir(extract)

    assert str(raised.value) == f"DoomDeck source archive should contain exactly one top-level directory: {extract}"


def test_find_extracted_source_ignores_top_level_files(tmp_path: Path) -> None:
    extract = tmp_path / "extract"
    source = source_tree(extract / "DoomDeck-abc")
    (extract / "pax_global_header").write_text("", encoding="utf-8")

    assert find_extracted_self_update_source_dir(extract) == source


def test_find_extracted_source_checks_the_folder(tmp_path: Path) -> None:
    extract = tmp_path / "extract"
    (extract / "DoomDeck-abc").mkdir(parents=True)

    with pytest.raises(DoomDeckError, match="missing pyproject.toml"):
        find_extracted_self_update_source_dir(extract)


def staged_source(tmp_path: Path) -> Path:
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "new.txt").write_text("new\n", encoding="utf-8")
    return staged


@pytest.mark.parametrize("leftover", ["folder", "file", "dangling symlink"])
def test_replace_install_removes_a_leftover_rollback_path(tmp_path: Path, leftover: str) -> None:
    install_dir = installed_source(tmp_path)
    previous = Path(f"{install_dir}.previous")
    if leftover == "folder":
        (previous / "nested").mkdir(parents=True)
    elif leftover == "file":
        previous.write_text("stale\n", encoding="utf-8")
    else:
        previous.symlink_to(tmp_path / "gone")

    replace_self_update_install_dir(staged_source(tmp_path), install_dir)

    assert sorted(path.name for path in install_dir.iterdir()) == ["new.txt"]
    assert not previous.exists()
    assert not previous.is_symlink()


def test_replace_install_creates_a_missing_parent_folder(tmp_path: Path) -> None:
    install_dir = tmp_path / "missing" / "parent" / "source"

    replace_self_update_install_dir(staged_source(tmp_path), install_dir)

    assert (install_dir / "new.txt").read_text(encoding="utf-8") == "new\n"


def test_replace_install_replaces_a_symlinked_install(tmp_path: Path) -> None:
    real = installed_source(tmp_path)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)

    replace_self_update_install_dir(staged_source(tmp_path), link)

    assert not link.is_symlink()
    assert (link / "new.txt").exists()
    assert (real / "old.txt").exists()


def test_replace_install_restores_the_old_install_when_the_move_fails(tmp_path: Path) -> None:
    install_dir = installed_source(tmp_path)

    with pytest.raises(DoomDeckError) as raised:
        replace_self_update_install_dir(tmp_path / "missing-staged", install_dir)

    assert str(raised.value) == f"Failed to replace DoomDeck source install at {install_dir}"
    assert isinstance(raised.value.__cause__, OSError)
    assert sorted(path.name for path in install_dir.iterdir()) == ["old.txt", "pyproject.toml", "src"]
    assert not Path(f"{install_dir}.previous").exists()


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root can rename and delete in a read-only folder")
def test_replace_install_removes_a_partial_copy_before_restoring_the_old_install(tmp_path: Path) -> None:
    install_dir = installed_source(tmp_path)
    locked = tmp_path / "locked"
    locked.mkdir()
    staged = staged_source(locked)
    # A read-only parent stops the staged folder from being renamed or deleted, so the move
    # copies it into place and then fails, leaving a partial copy at the install path.
    locked.chmod(0o555)
    try:
        with pytest.raises(DoomDeckError, match="Failed to replace"):
            replace_self_update_install_dir(staged, install_dir)
    finally:
        locked.chmod(0o755)

    assert sorted(path.name for path in install_dir.iterdir()) == ["old.txt", "pyproject.toml", "src"]
    assert not Path(f"{install_dir}.previous").exists()


def test_replace_install_reports_a_failed_first_install(tmp_path: Path) -> None:
    install_dir = tmp_path / "source"

    with pytest.raises(DoomDeckError, match="Failed to replace"):
        replace_self_update_install_dir(tmp_path / "missing-staged", install_dir)

    assert not install_dir.exists()
    assert not Path(f"{install_dir}.previous").exists()


@pytest.mark.parametrize(
    ("archive_url", "explicit", "expected"),
    [
        ("https://GitHub.com/o/r/archive/x.tar.gz", None, {"github.com"}),
        ("https://example.test/a.tar.gz", "https://example.test/a.tar.gz", None),
        ("file:///tmp/a.tar.gz", None, None),
    ],
)
def test_archive_download_hosts(archive_url: str, explicit: str | None, expected: set[str] | None) -> None:
    assert self_update_archive_allowed_hosts(archive_url, explicit) == expected


def plan_for(install_dir: Path, archive_url: str) -> SelfUpdatePlan:
    return build_self_update_plan(install_dir, archive_url)


def test_apply_self_update_installs_the_downloaded_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_dir = installed_source(tmp_path)
    archive_url = f"https://github.com/o/r/archive/{COMMIT}.tar.gz"
    downloader = RecordingDownloader({archive_url: archive_bytes(tmp_path)})
    python = FakePython(tmp_path / "python")
    monkeypatch.setattr(self_update.sys, "executable", str(python.path))

    apply_self_update(plan_for(install_dir, archive_url), LOGGER, explicit_archive_url=None, downloader=downloader)

    assert sorted(path.name for path in install_dir.iterdir()) == [".venv", "new.txt", "pyproject.toml", RUNTIME_REQUIREMENTS_FILENAME, "src"]
    assert downloader.allowed_hosts == [{"github.com"}]
    assert downloader.forced == [True]
    [(url, dest)] = downloader.calls
    assert url == archive_url
    assert dest.name == "doomdeck.tar.gz"
    assert dest.parent.name.startswith("doomdeck-self-update.")
    assert not dest.exists()
    staged = dest.parent / "source"
    assert python.calls() == [
        f"-m venv {staged / '.venv'}",
        f"venv -m pip install --disable-pip-version-check --require-hashes --requirement {staged / RUNTIME_REQUIREMENTS_FILENAME}",
        "venv -m doomdeck --help",
    ]
    assert not Path(f"{install_dir}.previous").exists()


def test_apply_self_update_rejects_an_archive_that_is_not_gzip_compressed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_dir = installed_source(tmp_path)
    top = source_tree(tmp_path / "plain" / "DoomDeck-abc")
    plain = tmp_path / "plain.tar"
    with tarfile.open(plain, "w") as archive:
        archive.add(top, arcname="DoomDeck-abc")
    archive_url = "https://example.test/doomdeck.tar.gz"
    python = FakePython(tmp_path / "python")
    monkeypatch.setattr(self_update.sys, "executable", str(python.path))

    with pytest.raises(tarfile.ReadError):
        apply_self_update(plan_for(install_dir, archive_url), LOGGER, explicit_archive_url=archive_url,
                          downloader=FakeDownloader({archive_url: plain.read_bytes()}))

    assert python.calls() == []
    assert (install_dir / "old.txt").exists()


def test_apply_self_update_allows_any_host_for_an_explicit_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_dir = installed_source(tmp_path)
    archive_url = "https://example.test/doomdeck.tar.gz"
    downloader = RecordingDownloader({archive_url: archive_bytes(tmp_path)})
    monkeypatch.setattr(self_update.sys, "executable", str(FakePython(tmp_path / "python").path))

    apply_self_update(plan_for(install_dir, archive_url), LOGGER, explicit_archive_url=archive_url, downloader=downloader)

    assert downloader.allowed_hosts == [None]
    assert (install_dir / "new.txt").exists()


def test_apply_self_update_keeps_the_install_when_the_smoke_test_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_dir = installed_source(tmp_path)
    archive_url = "https://example.test/doomdeck.tar.gz"
    downloader = FakeDownloader({archive_url: archive_bytes(tmp_path)})
    python = FakePython(tmp_path / "python", smoke=FAILING_SMOKE)
    monkeypatch.setattr(self_update.sys, "executable", str(python.path))

    with pytest.raises(DoomDeckError, match="failed its import smoke test"):
        apply_self_update(plan_for(install_dir, archive_url), LOGGER, explicit_archive_url=archive_url, downloader=downloader)

    assert sorted(path.name for path in install_dir.iterdir()) == ["old.txt", "pyproject.toml", "src"]


def test_apply_self_update_rejects_an_archive_with_two_top_level_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_dir = installed_source(tmp_path)
    archive_url = "https://example.test/doomdeck.tar.gz"
    downloader = FakeDownloader({archive_url: archive_bytes(tmp_path, extra_top_level=True)})
    python = FakePython(tmp_path / "python")
    monkeypatch.setattr(self_update.sys, "executable", str(python.path))

    with pytest.raises(DoomDeckError) as raised:
        apply_self_update(plan_for(install_dir, archive_url), LOGGER, explicit_archive_url=archive_url, downloader=downloader)

    prefix, extract_dir = str(raised.value).split(": ", 1)
    assert prefix == "DoomDeck source archive should contain exactly one top-level directory"
    assert Path(extract_dir).name == "extract"
    assert Path(extract_dir).parent.name.startswith("doomdeck-self-update.")
    assert python.calls() == []
    assert (install_dir / "old.txt").exists()
