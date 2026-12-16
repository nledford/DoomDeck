"""Find SteamOS, the Steam root, its libraries, an installed Steam app, and the active Steam user."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from doomdeck.application import steam_discovery
from doomdeck.application.steam_discovery import (
    SteamDiscoverySettings,
    detect_steamos,
    discover_steam,
    discover_steam_user,
    find_steam_app_install_dir,
    find_steam_root,
    find_steam_user_id,
    parse_installdir_from_manifest,
    parse_library_folders,
)
from doomdeck.domain.models import SteamInfo

LOGGER = logging.getLogger("test.steam_discovery")
OS_RELEASE_MATCH = (True, "/etc/os-release looks like SteamOS or Valve Linux")
SELECTOR_MATCH = (True, "SteamOS session selector found")
NO_MARKERS = (False, "Linux detected, but SteamOS markers were not found")
# Bytes that are not UTF-8: decoding them strictly fails.
NOT_UTF8 = b"\xff\xfe\x80"


@pytest.fixture
def host_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run SteamOS detection on Linux against a fake root folder instead of the host's /etc and /usr."""
    root = tmp_path / "host"
    root.mkdir()
    monkeypatch.setattr(steam_discovery.platform, "system", lambda: "Linux")
    monkeypatch.setattr(steam_discovery, "Path", lambda raw: root / str(raw).lstrip("/"))
    return root


def write_host_file(root: Path, absolute: str, content: bytes = b"") -> None:
    path = root / absolute.lstrip("/")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_detect_steamos_reports_another_operating_system(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(steam_discovery.platform, "system", lambda: "Darwin")

    assert detect_steamos() == (False, "Not Linux: Darwin")


@pytest.mark.parametrize("os_release", [b"NAME=SteamFork\n", b"ID=STEAMOS\n", b"VENDOR=Valve\n"])
def test_detect_steamos_recognizes_each_marker_in_os_release(host_root: Path, os_release: bytes) -> None:
    write_host_file(host_root, "/etc/os-release", os_release)

    assert detect_steamos() == OS_RELEASE_MATCH


def test_detect_steamos_reads_os_release_with_bytes_that_are_not_utf8(host_root: Path) -> None:
    write_host_file(host_root, "/etc/os-release", NOT_UTF8 + b"ID=steamos\n")

    assert detect_steamos() == OS_RELEASE_MATCH


@pytest.mark.usefixtures("gbk_default_encoding")
def test_detect_steamos_finds_a_marker_after_non_ascii_text_under_a_multibyte_locale(host_root: Path) -> None:
    write_host_file(host_root, "/etc/os-release", "PRETTY_NAME=\u2014valve\n".encode())

    assert detect_steamos() == OS_RELEASE_MATCH


@pytest.mark.parametrize("selector", ["/run/host/usr/bin/steamos-session-select", "/usr/bin/steamos-session-select"])
def test_detect_steamos_recognizes_a_session_selector_without_os_release(host_root: Path, selector: str) -> None:
    write_host_file(host_root, selector)

    assert detect_steamos() == SELECTOR_MATCH


def test_detect_steamos_reports_linux_without_steamos_markers(host_root: Path) -> None:
    write_host_file(host_root, "/etc/os-release", b"ID=fedora\n")

    assert detect_steamos() == NO_MARKERS


def test_detect_steamos_reports_linux_without_os_release(host_root: Path) -> None:
    assert detect_steamos() == NO_MARKERS


def test_find_steam_root_returns_an_explicit_folder_that_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    explicit = tmp_path / "explicit"
    explicit.mkdir()
    other = tmp_path / "candidate"
    (other / "steamapps").mkdir(parents=True)
    monkeypatch.setattr(steam_discovery, "STEAM_ROOT_CANDIDATES", (other,))

    assert find_steam_root(str(explicit)) == explicit.resolve()


def test_find_steam_root_expands_home_in_an_explicit_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "Steam").mkdir()

    assert find_steam_root("~/Steam") == (tmp_path / "Steam").resolve()


def test_find_steam_root_returns_nothing_for_a_missing_explicit_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    candidate = tmp_path / "candidate"
    (candidate / "steamapps").mkdir(parents=True)
    monkeypatch.setattr(steam_discovery, "STEAM_ROOT_CANDIDATES", (candidate,))

    assert find_steam_root(str(tmp_path / "missing")) is None


def test_find_steam_root_picks_the_first_candidate_with_steam_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    userdata_only = tmp_path / "userdata-only"
    (userdata_only / "userdata").mkdir(parents=True)
    steamapps = tmp_path / "steamapps-only"
    (steamapps / "steamapps").mkdir(parents=True)
    monkeypatch.setattr(steam_discovery, "STEAM_ROOT_CANDIDATES", (tmp_path / "missing", empty, userdata_only, steamapps))

    assert find_steam_root(None) == userdata_only.resolve()
    assert find_steam_root("") == userdata_only.resolve()


def test_find_steam_root_accepts_a_candidate_with_only_steamapps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    steamapps = tmp_path / "steamapps-only"
    (steamapps / "steamapps").mkdir(parents=True)
    monkeypatch.setattr(steam_discovery, "STEAM_ROOT_CANDIDATES", (steamapps,))

    assert find_steam_root(None) == steamapps.resolve()


def test_find_steam_root_resolves_a_symlinked_candidate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = tmp_path / "real-steam"
    (real / "steamapps").mkdir(parents=True)
    link = tmp_path / "link-steam"
    link.symlink_to(real, target_is_directory=True)
    monkeypatch.setattr(steam_discovery, "STEAM_ROOT_CANDIDATES", (link,))

    assert find_steam_root(None) == real.resolve()


def test_find_steam_root_returns_nothing_without_a_steam_candidate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "empty").mkdir()
    monkeypatch.setattr(steam_discovery, "STEAM_ROOT_CANDIDATES", (tmp_path / "empty", tmp_path / "missing"))

    assert find_steam_root(None) is None


def library_vdf(*paths: str) -> str:
    entries = "".join(f'\t"{index}"\n\t{{\n\t\t"path"\t\t"{path}"\n\t}}\n' for index, path in enumerate(paths))
    return f'"libraryfolders"\n{{\n{entries}}}\n'


def test_parse_library_folders_reads_both_library_files_in_order(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / "Steam"
    first = tmp_path / "first"
    second = tmp_path / "second"
    third = tmp_path / "third"
    for folder in (first, second, third):
        folder.mkdir()
    (root / "steamapps").mkdir(parents=True)
    (root / "config").mkdir()
    (root / "steamapps" / "libraryfolders.vdf").write_text(
        library_vdf(str(first), str(tmp_path / "missing"), str(second)), encoding="utf-8"
    )
    (root / "config" / "libraryfolders.vdf").write_text(library_vdf(str(second), str(third), str(root)), encoding="utf-8")

    with caplog.at_level(logging.DEBUG, logger=LOGGER.name):
        folders = parse_library_folders(root, LOGGER)

    assert folders == (root, first.resolve(), second.resolve(), third.resolve())
    assert caplog.messages == [f"Steam library folders: {list(folders)}"]


def test_parse_library_folders_reads_the_config_file_when_steamapps_has_none(tmp_path: Path) -> None:
    root = tmp_path / "Steam"
    library = tmp_path / "library"
    library.mkdir()
    (root / "config").mkdir(parents=True)
    (root / "config" / "libraryfolders.vdf").write_text(library_vdf(str(library)), encoding="utf-8")

    assert parse_library_folders(root, LOGGER) == (root, library.resolve())


def test_parse_library_folders_returns_the_root_without_library_files(tmp_path: Path) -> None:
    assert parse_library_folders(tmp_path, LOGGER) == (tmp_path,)


def test_parse_library_folders_accepts_spaces_between_key_and_value(tmp_path: Path) -> None:
    root = tmp_path / "Steam"
    library = tmp_path / "library"
    library.mkdir()
    (root / "steamapps").mkdir(parents=True)
    (root / "steamapps" / "libraryfolders.vdf").write_text(f'"path"  "{library}"\n', encoding="utf-8")

    assert parse_library_folders(root, LOGGER) == (root, library.resolve())


def test_parse_library_folders_unescapes_doubled_backslashes(tmp_path: Path) -> None:
    root = tmp_path / "Steam"
    library = tmp_path / "games\\library"
    library.mkdir()
    (root / "steamapps").mkdir(parents=True)
    escaped = str(library).replace("\\", "\\\\")
    (root / "steamapps" / "libraryfolders.vdf").write_text(f'"path"\t"{escaped}"\n', encoding="utf-8")

    assert parse_library_folders(root, LOGGER) == (root, library.resolve())


def test_parse_library_folders_expands_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "Steam"
    (tmp_path / "library").mkdir()
    (root / "steamapps").mkdir(parents=True)
    (root / "steamapps" / "libraryfolders.vdf").write_text(library_vdf("~/library"), encoding="utf-8")

    assert parse_library_folders(root, LOGGER) == (root, (tmp_path / "library").resolve())


def test_parse_library_folders_resolves_a_symlinked_library(tmp_path: Path) -> None:
    root = tmp_path / "Steam"
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    (root / "steamapps").mkdir(parents=True)
    (root / "steamapps" / "libraryfolders.vdf").write_text(library_vdf(str(link)), encoding="utf-8")

    assert parse_library_folders(root, LOGGER) == (root, real.resolve())


def test_parse_library_folders_reads_files_with_bytes_that_are_not_utf8(tmp_path: Path) -> None:
    root = tmp_path / "Steam"
    library = tmp_path / "library"
    library.mkdir()
    (root / "steamapps").mkdir(parents=True)
    (root / "config").mkdir()
    payload = NOT_UTF8 + library_vdf(str(library)).encode()
    (root / "steamapps" / "libraryfolders.vdf").write_bytes(payload)
    (root / "config" / "libraryfolders.vdf").write_bytes(payload)

    assert parse_library_folders(root, LOGGER) == (root, library.resolve())


@pytest.mark.usefixtures("gbk_default_encoding")
def test_parse_library_folders_reads_a_non_ascii_library_path_under_a_multibyte_locale(tmp_path: Path) -> None:
    root = tmp_path / "Steam"
    library = tmp_path / "Bibliothèque \u2014 Jeux"
    library.mkdir()
    (root / "steamapps").mkdir(parents=True)
    (root / "config").mkdir()
    payload = f'"path" "{library}"\n'.encode()
    (root / "steamapps" / "libraryfolders.vdf").write_bytes(payload)
    (root / "config" / "libraryfolders.vdf").write_bytes(payload)

    assert parse_library_folders(root, LOGGER) == (root, library.resolve())


def write_manifest(library: Path, appid: str, body: str) -> Path:
    manifest = library / "steamapps" / f"appmanifest_{appid}.acf"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(body, encoding="utf-8")
    return manifest


def test_parse_installdir_from_manifest_reads_the_install_folder(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, "2280", '"AppState"\n{\n\t"appid"\t\t"2280"\n\t"installdir"\t\t"Ultimate Doom"\n}\n')

    assert parse_installdir_from_manifest(manifest) == "Ultimate Doom"


def test_parse_installdir_from_manifest_accepts_a_single_space(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, "2280", '"installdir" "Doom"\n')

    assert parse_installdir_from_manifest(manifest) == "Doom"


def test_parse_installdir_from_manifest_returns_nothing_without_an_install_folder(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, "2280", '"AppState"\n{\n\t"appid"\t\t"2280"\n}\n')

    assert parse_installdir_from_manifest(manifest) is None


def test_parse_installdir_from_manifest_reads_bytes_that_are_not_utf8(tmp_path: Path) -> None:
    manifest = tmp_path / "appmanifest_2280.acf"
    manifest.write_bytes(NOT_UTF8 + b'"installdir"\t"Doom"\n')

    assert parse_installdir_from_manifest(manifest) == "Doom"


@pytest.mark.usefixtures("gbk_default_encoding")
def test_parse_installdir_from_manifest_reads_a_non_ascii_folder_under_a_multibyte_locale(tmp_path: Path) -> None:
    manifest = tmp_path / "appmanifest_2280.acf"
    manifest.write_bytes('"installdir" "Doom \u2014 Édition"\n'.encode())

    assert parse_installdir_from_manifest(manifest) == "Doom \u2014 Édition"


def test_find_steam_app_install_dir_searches_each_library_until_one_has_the_app(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    no_manifest = tmp_path / "no-manifest"
    (no_manifest / "steamapps").mkdir(parents=True)
    no_installdir = tmp_path / "no-installdir"
    write_manifest(no_installdir, "2280", '"appid" "2280"\n')
    (no_installdir / "steamapps" / "common" / "Doom").mkdir(parents=True)
    missing_folder = tmp_path / "missing-folder"
    write_manifest(missing_folder, "2280", '"installdir" "Doom"\n')
    installed = tmp_path / "installed"
    write_manifest(installed, "2280", '"installdir" "Doom"\n')
    (installed / "steamapps" / "common" / "Doom").mkdir(parents=True)
    other_app = tmp_path / "other-app"
    write_manifest(other_app, "9999", '"installdir" "Other"\n')
    (other_app / "steamapps" / "common" / "Other").mkdir(parents=True)

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        found = find_steam_app_install_dir([other_app, no_manifest, no_installdir, missing_folder, installed], "2280", LOGGER)

    expected = (installed / "steamapps" / "common" / "Doom").resolve()
    assert found == expected
    assert caplog.messages == [f"Found Steam app 2280 at {installed / 'steamapps' / 'common' / 'Doom'}"]


def test_find_steam_app_install_dir_resolves_a_symlinked_install_folder(tmp_path: Path) -> None:
    library = tmp_path / "library"
    write_manifest(library, "2280", '"installdir" "Doom"\n')
    real = tmp_path / "real-doom"
    real.mkdir()
    (library / "steamapps" / "common").mkdir()
    (library / "steamapps" / "common" / "Doom").symlink_to(real, target_is_directory=True)

    assert find_steam_app_install_dir([library], "2280", LOGGER) == real.resolve()


def test_find_steam_app_install_dir_returns_nothing_when_no_library_has_the_app(tmp_path: Path) -> None:
    library = tmp_path / "library"
    write_manifest(library, "2280", '"installdir" "Doom"\n')

    assert find_steam_app_install_dir([library], "2280", LOGGER) is None


def make_user(root: Path, name: str, *, shortcuts: float | None = None, localconfig: float | None = None) -> Path:
    """Create a Steam userdata folder; each given number is the file's modification time."""
    user = root / "userdata" / name
    config = user / "config"
    config.mkdir(parents=True)
    for filename, mtime in (("shortcuts.vdf", shortcuts), ("localconfig.vdf", localconfig)):
        if mtime is not None:
            path = config / filename
            path.write_text("", encoding="utf-8")
            os.utime(path, (mtime, mtime))
    os.utime(config, (1.0, 1.0))
    return user


def chosen_user(root: Path) -> str | None:
    return find_steam_user_id(root, None, LOGGER)[0]


def test_find_steam_user_id_uses_an_explicit_user_even_without_its_folder(tmp_path: Path) -> None:
    make_user(tmp_path, "111", shortcuts=5.0)

    assert find_steam_user_id(tmp_path, "222", LOGGER) == ("222", tmp_path / "userdata" / "222" / "config" / "shortcuts.vdf")


def test_find_steam_user_id_finds_nothing_without_userdata(tmp_path: Path) -> None:
    assert find_steam_user_id(tmp_path, None, LOGGER) == (None, None)


def test_find_steam_user_id_ignores_files_and_folders_that_are_not_user_ids(tmp_path: Path) -> None:
    make_user(tmp_path, "anonymous", shortcuts=5.0, localconfig=5.0)
    (tmp_path / "userdata" / "123").write_text("", encoding="utf-8")

    assert find_steam_user_id(tmp_path, None, LOGGER) == (None, None)


def test_find_steam_user_id_picks_the_only_numeric_user_folder(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    make_user(tmp_path, "anonymous", shortcuts=9.0, localconfig=9.0)
    (tmp_path / "userdata" / "999").write_text("", encoding="utf-8")
    make_user(tmp_path, "123")

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        result = find_steam_user_id(tmp_path, None, LOGGER)

    assert result == ("123", tmp_path / "userdata" / "123" / "config" / "shortcuts.vdf")
    assert caplog.messages == ["Selected Steam user ID 123"]


# A user folder: its name, then the modification times of shortcuts.vdf and localconfig.vdf (None: no file).
UserFolder = tuple[str, "float | None", "float | None"]


@pytest.mark.parametrize(
    ("winner", "loser"),
    [
        # The score adds 2 for shortcuts.vdf, 1 for localconfig.vdf, and 1 for a user ID other than 0;
        # in every pair here the winner scores higher, and the loser mostly has the newer file.
        (("0", 2.0, 2.0), ("7", None, 9.0)),
        (("7", 2.0, None), ("8", None, 9.0)),
        (("7", 2.0, 2.0), ("8", 9.0, None)),
        (("7", 2.0, 2.0), ("0", 9.0, 9.0)),
        (("7", None, 2.0), ("0", None, 9.0)),
        (("0", 2.0, None), ("7", None, None)),
        # Equal scores pick the folder with the most recently modified file.
        (("7", None, 9.0), ("0", 2.0, None)),
        (("7", 9.0, 2.0), ("8", 5.0, 5.0)),
        (("7", 2.0, 9.0), ("8", 5.0, 5.0)),
    ],
)
def test_find_steam_user_id_ranks_user_folders(tmp_path: Path, winner: UserFolder, loser: UserFolder) -> None:
    for name, shortcuts, localconfig in (winner, loser):
        make_user(tmp_path, name, shortcuts=shortcuts, localconfig=localconfig)

    assert chosen_user(tmp_path) == winner[0]


def test_find_steam_user_id_ranks_a_config_folder_by_its_modification_time(tmp_path: Path) -> None:
    newer = make_user(tmp_path, "7")
    os.utime(newer / "config", (0.5, 0.5))
    older = tmp_path / "userdata" / "8"
    older.mkdir()

    assert chosen_user(tmp_path) == "7"


def test_discover_steam_user_finds_the_root_and_user_without_libraries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "Steam"
    make_user(root, "123", shortcuts=1.0)
    write_manifest(root, "2280", '"installdir" "Doom"\n')
    (root / "steamapps" / "common" / "Doom").mkdir(parents=True)
    monkeypatch.setattr(steam_discovery, "STEAM_ROOT_CANDIDATES", (root,))

    config = root.resolve() / "userdata" / "123" / "config"
    assert discover_steam_user(SteamDiscoverySettings(None, None), LOGGER) == SteamInfo(
        root.resolve(), "123", config / "shortcuts.vdf", (), None, config / "localconfig.vdf"
    )


def test_discover_steam_user_uses_an_explicit_user(tmp_path: Path) -> None:
    make_user(tmp_path, "111", shortcuts=5.0)

    info = discover_steam_user(SteamDiscoverySettings(str(tmp_path), "222"), LOGGER)

    assert (info.user_id, info.shortcuts_vdf) == ("222", tmp_path.resolve() / "userdata" / "222" / "config" / "shortcuts.vdf")


def test_discover_steam_user_without_a_user_has_no_local_config(tmp_path: Path) -> None:
    (tmp_path / "steamapps").mkdir()

    assert discover_steam_user(SteamDiscoverySettings(str(tmp_path), None), LOGGER) == SteamInfo(
        tmp_path.resolve(), None, None, (), None, None
    )


def test_discover_steam_user_without_a_steam_root(tmp_path: Path) -> None:
    assert discover_steam_user(SteamDiscoverySettings(str(tmp_path / "missing"), "123"), LOGGER) == SteamInfo(
        None, None, None, (), None, None
    )


def test_discover_steam_finds_libraries_the_doom_app_and_the_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "Steam"
    library = tmp_path / "library"
    (root / "steamapps").mkdir(parents=True)
    (root / "steamapps" / "libraryfolders.vdf").write_text(library_vdf(str(library)), encoding="utf-8")
    write_manifest(library, "2280", '"installdir" "Doom"\n')
    (library / "steamapps" / "common" / "Doom").mkdir(parents=True)
    monkeypatch.setattr(steam_discovery, "STEAM_ROOT_CANDIDATES", (root,))

    config = root.resolve() / "userdata" / "456" / "config"
    assert discover_steam(SteamDiscoverySettings(None, "456"), LOGGER) == SteamInfo(
        root.resolve(),
        "456",
        config / "shortcuts.vdf",
        (root.resolve(), library.resolve()),
        (library / "steamapps" / "common" / "Doom").resolve(),
        config / "localconfig.vdf",
    )


def test_discover_steam_selects_a_user_without_an_explicit_one(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    make_user(tmp_path, "111", shortcuts=5.0)

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        info = discover_steam(SteamDiscoverySettings(str(tmp_path), None), LOGGER)

    assert (info.user_id, info.shortcuts_vdf) == ("111", tmp_path.resolve() / "userdata" / "111" / "config" / "shortcuts.vdf")
    assert caplog.messages == ["Selected Steam user ID 111"]


def test_discover_steam_looks_for_the_requested_app(tmp_path: Path) -> None:
    write_manifest(tmp_path, "2280", '"installdir" "Doom"\n')
    (tmp_path / "steamapps" / "common" / "Doom").mkdir(parents=True)
    write_manifest(tmp_path, "9999", '"installdir" "Other"\n')
    (tmp_path / "steamapps" / "common" / "Other").mkdir(parents=True)

    info = discover_steam(SteamDiscoverySettings(str(tmp_path), None), LOGGER, appid="9999")

    assert info == SteamInfo(tmp_path.resolve(), None, None, (tmp_path.resolve(),), (tmp_path / "steamapps" / "common" / "Other").resolve(), None)


def test_discover_steam_without_a_steam_root(tmp_path: Path) -> None:
    assert discover_steam(SteamDiscoverySettings(str(tmp_path / "missing"), "123"), LOGGER) == SteamInfo(
        None, None, None, (), None, None
    )
