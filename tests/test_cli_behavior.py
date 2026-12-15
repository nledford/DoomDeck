from __future__ import annotations

import argparse
import io
import json
import logging
import tarfile
import tempfile
import unittest
import urllib.error
import zipfile
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from fakes import (
    FakeClock,
    FakeDownloader,
    FakeModDBSource,
    FakeReleaseSource,
    file_workspace,
)

from doomdeck.application.mod_resolution import (
    PROJECT_BRUTALITY_REPO,
    ModRequest,
    UpstreamSources,
    resolve_managed_mod,
)
from doomdeck.cli import build_arg_parser, install_request_from_args, main, restore
from doomdeck.domain.downloads import ModDBDownload
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.mods import BRUTAL_DOOM_MOD
from doomdeck.domain.paths import build_dirs, expand_path
from doomdeck.infrastructure.github_releases import GitHubReleaseSource


class CLIBehaviorTests(unittest.TestCase):
    def test_install_request_keeps_explicit_mod_sources_when_downloads_are_skipped(self) -> None:
        args = build_arg_parser().parse_args(
            [
                "install",
                "--skip-downloads",
                "--force-download",
                "--brutal-doom-url",
                "https://example.test/brutal.pk3",
                "--brutal-doom-channel",
                "stable",
                "--project-brutality-file",
                "~/project-brutality.pk3",
            ]
        )

        request = install_request_from_args(args)

        self.assertEqual(
            request.brutal_doom,
            ModRequest(url="https://example.test/brutal.pk3", skip_downloads=True, force_download=True, channel="stable"),
        )
        self.assertEqual(
            request.project_brutality,
            ModRequest(file=expand_path("~/project-brutality.pk3"), skip_downloads=True, force_download=True),
        )

    def test_explicit_mod_url_is_downloaded_even_when_downloads_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            dirs = build_dirs(Path(temp_dir) / "Doom")
            downloaded = Path(temp_dir) / "brutal.pk3"
            downloaded.write_bytes(b"brutal payload")
            request = ModRequest(url="https://example.test/brutal.pk3", skip_downloads=True)

            downloader = FakeDownloader({"https://example.test/brutal.pk3": downloaded.read_bytes()})
            sources = UpstreamSources(downloader=downloader, releases=FakeReleaseSource(), moddb=FakeModDBSource())
            result = resolve_managed_mod(
                BRUTAL_DOOM_MOD, request, dirs, file_workspace(dirs.backups), logging.getLogger("test"),
                clock=FakeClock(), sources=sources,
            )

            self.assertEqual(downloader.calls, [("https://example.test/brutal.pk3", dirs.downloads / "brutal.pk3")])
            self.assertEqual(result, dirs.brutal / "brutal-doom.pk3")
            self.assertEqual((dirs.brutal / "brutal-doom.pk3").read_bytes(), b"brutal payload")

    def test_install_parser_accepts_stable_brutal_doom_channel(self) -> None:
        args = build_arg_parser().parse_args(["install", "--brutal-doom-channel", "stable"])

        self.assertEqual(args.command, "install")
        self.assertEqual(args.brutal_doom_channel, "stable")
        self.assertFalse(args.skip_downloads)
        self.assertEqual(args.proton_compat_tool, "proton_10")
        self.assertTrue(callable(args.func))

    def test_install_parser_accepts_proton_compat_tool_override(self) -> None:
        args = build_arg_parser().parse_args(["install", "--proton-compat-tool", "proton_experimental"])

        self.assertEqual(args.proton_compat_tool, "proton_experimental")

    def test_install_parser_rejects_moddb_wad_url_option(self) -> None:
        with self.assertRaises(SystemExit):
            build_arg_parser().parse_args(
                [
                    "install",
                    "--moddb-wad-url",
                    "https://www.moddb.com/games/doom/addons/doom-the-way-id-did-v11",
                ]
            )

    def test_install_wads_parser_accepts_positional_moddb_wad_urls(self) -> None:
        args = build_arg_parser().parse_args(
            [
                "install-wads",
                "https://www.moddb.com/games/doom/addons/doom-the-way-id-did-v11",
                "https://www.moddb.com/games/doom-ii/addons/doom-2-the-way-id-did",
            ]
        )

        self.assertEqual(args.command, "install-wads")
        self.assertEqual(
            args.moddb_wad_urls,
            [
                "https://www.moddb.com/games/doom/addons/doom-the-way-id-did-v11",
                "https://www.moddb.com/games/doom-ii/addons/doom-2-the-way-id-did",
            ],
        )
        self.assertTrue(callable(args.func))

    def test_install_wads_command_runs_wad_installer_without_full_install_discovery(self) -> None:
        urls = ["https://www.moddb.com/games/doom/addons/doom-the-way-id-did-v11"]
        mirror_url = "https://www.moddb.com/downloads/mirror/1/dtwid.zip"
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as payload:
            payload.writestr("dtwid/dtwid.wad", b"wad bytes")
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "Doom"
            expected = root / "pwads" / "DTWID.WAD"
            downloader = FakeDownloader({mirror_url: archive.getvalue()})
            sources = UpstreamSources(
                downloader=downloader,
                releases=FakeReleaseSource(),
                moddb=FakeModDBSource(wads={urls[0]: ModDBDownload("DTWID", urls[0], "dtwid.zip", mirror_url, "", "")}),
            )

            with (
                patch("doomdeck.cli.build_upstream_sources", return_value=sources) as build_sources,
                patch("doomdeck.cli.discover_steam") as discover_steam,
            ):
                result = main(["install-wads", "--root", str(root), "--steam-root", str(root.parent / "Steam"), urls[0]])

            self.assertFalse(build_sources.call_args.args[1])
            self.assertEqual(downloader.calls, [(mirror_url, root / "downloads" / "dtwid.zip")])
            self.assertEqual(expected.read_bytes(), b"wad bytes")
            self.assertEqual(result, 0)
            discover_steam.assert_not_called()
            self.assertTrue((root / "downloads").is_dir())
            self.assertTrue((root / "pwads").is_dir())
            self.assertTrue((root / "backups").is_dir())
            content_groups = json.loads((root / "configs" / "doomrunner" / "content-groups.json").read_text(encoding="utf-8"))
            self.assertEqual(content_groups["schema"], "doom-deck-setup/content-groups/v1")

    def test_parser_exposes_maintenance_commands(self) -> None:
        parser = build_arg_parser()

        for command in ["validate", "backup", "clean", "restore", "self-update"]:
            with self.subTest(command=command):
                argv = [command, "archive.tar.gz"] if command == "restore" else [command]
                args = parser.parse_args(argv)
                self.assertEqual(args.command, command)
                self.assertTrue(callable(args.func))

    def test_top_level_help_mentions_install_wads_command(self) -> None:
        self.assertIn("install-wads", build_arg_parser().format_help())

    def test_restore_rejects_wrong_backup_root_before_moving_existing_install(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "Doom"
            root.mkdir()
            marker = root / "existing.txt"
            marker.write_text("keep", encoding="utf-8")
            archive_path = Path(temp_dir) / "wrong-root.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                payload = b"wrong"
                member = tarfile.TarInfo("OtherRoot/file.txt")
                member.size = len(payload)
                archive.addfile(member, io.BytesIO(payload))

            args = argparse.Namespace(root=str(root), backup_archive=str(archive_path), verbose=False, dry_run=False)

            with (
                patch("doomdeck.cli.configure_logging", return_value=logging.getLogger("test")),
                patch("doomdeck.cli.print_plan"),
                self.assertRaisesRegex(DoomDeckError, "Unexpected backup archive root"),
            ):
                restore(args)

            self.assertTrue(root.is_dir())
            self.assertEqual(marker.read_text(encoding="utf-8"), "keep")
            self.assertEqual(list(root.parent.glob("Doom.pre-restore-*")), [])

    def test_self_update_parser_accepts_check_and_ref_options(self) -> None:
        args = build_arg_parser().parse_args(
            [
                "self-update",
                "--check",
                "--ref",
                "main",
                "--install-dir",
                "/tmp/doomdeck/source",
            ]
        )

        self.assertEqual(args.command, "self-update")
        self.assertTrue(args.check)
        self.assertEqual(args.ref, "main")
        self.assertEqual(args.install_dir, "/tmp/doomdeck/source")

    def test_self_update_check_does_not_download_archive(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = Path(temp_dir) / "source"
            (install_dir / "src" / "doomdeck").mkdir(parents=True)
            (install_dir / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")

            with patch("doomdeck.infrastructure.downloads._open_url") as open_url:
                result = main(
                    [
                        "self-update",
                        "--check",
                        "--install-dir",
                        str(install_dir),
                        "--archive-url",
                        "https://example.test/doomdeck.tar.gz",
                    ]
                )

            self.assertEqual(result, 0)
            open_url.assert_not_called()

    def test_release_asset_selection_rejects_assets_missing_download_urls(self) -> None:
        release = {
            "tag_name": "v1.2.3",
            "assets": [
                {
                    "name": "uzdoom-linux-x86_64.AppImage",
                    "size": 1234,
                }
            ],
        }

        with (
            patch("doomdeck.infrastructure.github_releases.request_github_json", return_value=release),
            self.assertRaisesRegex(DoomDeckError, "assets\\.0\\.browser_download_url"),
        ):
            GitHubReleaseSource(logging.getLogger("test"), "test-agent").linux_appimage_asset("ZDoom/UZDoom", prefer_legacy_appimage=False)

    def test_release_asset_selection_rejects_non_list_assets(self) -> None:
        release = {
            "tag_name": "v1.2.3",
            "assets": {
                "name": "uzdoom-linux-x86_64.AppImage",
                "browser_download_url": "https://example.test/uzdoom.AppImage",
            },
        }

        with (
            patch("doomdeck.infrastructure.github_releases.request_github_json", return_value=release),
            self.assertRaisesRegex(DoomDeckError, "assets"),
        ):
            GitHubReleaseSource(logging.getLogger("test"), "test-agent").linux_appimage_asset("ZDoom/UZDoom", prefer_legacy_appimage=False)

    def test_windows_release_asset_selection_prefers_x86_64_zip_over_appimage_and_legacy(self) -> None:
        release = {
            "tag_name": "v1.2.3",
            "assets": [
                {
                    "name": "DoomRunner-1.9.2-Windows-legacy_i386-static_exe.zip",
                    "browser_download_url": "https://example.test/doomrunner-i386.zip",
                    "size": 1234,
                },
                {
                    "name": "DoomRunner-1.9.2-Linux-x86_64.AppImage",
                    "browser_download_url": "https://example.test/doomrunner.AppImage",
                    "size": 1234,
                },
                {
                    "name": "DoomRunner-1.9.2-Windows-recent_x86_64-static_exe.zip",
                    "browser_download_url": "https://example.test/doomrunner-x86_64.zip",
                    "size": 1234,
                },
            ],
        }

        with patch("doomdeck.infrastructure.github_releases.request_github_json", return_value=release):
            asset = GitHubReleaseSource(logging.getLogger("test"), "test-agent").windows_zip_asset("Youda008/DoomRunner")

        self.assertEqual(asset.name, "DoomRunner-1.9.2-Windows-recent_x86_64-static_exe.zip")

    def test_windows_release_asset_selection_finds_uzdoom_windows_zip(self) -> None:
        release = {
            "tag_name": "4.14.3",
            "assets": [
                {
                    "name": "Linux-UZDoom-4.14.3.AppImage",
                    "browser_download_url": "https://example.test/uzdoom.AppImage",
                    "size": 1234,
                },
                {
                    "name": "Windows-UZDoom-4.14.3.zip",
                    "browser_download_url": "https://example.test/uzdoom.zip",
                    "size": 1234,
                },
            ],
        }

        with patch("doomdeck.infrastructure.github_releases.request_github_json", return_value=release):
            asset = GitHubReleaseSource(logging.getLogger("test"), "test-agent").windows_zip_asset("UZDoom/UZDoom")

        self.assertEqual(asset.name, "Windows-UZDoom-4.14.3.zip")

    def test_project_brutality_release_404_resolves_commit_specific_fallback(self) -> None:
        not_found = urllib.error.HTTPError(
            "https://api.github.com/repos/pa1nki113r/Project_Brutality/releases/latest",
            404,
            "Not Found",
            Message(),
            io.BytesIO(),
        )
        commit = "a" * 40

        with patch(
            "doomdeck.infrastructure.github_releases.request_github_json",
            side_effect=[not_found, {"default_branch": "main"}, {"sha": commit}],
        ):
            asset = GitHubReleaseSource(logging.getLogger("test"), "test-agent").project_brutality_asset(PROJECT_BRUTALITY_REPO)

        self.assertEqual(
            asset.url,
            f"https://api.github.com/repos/pa1nki113r/Project_Brutality/zipball/{commit}",
        )
        self.assertIn(commit, asset.name)

    def test_project_brutality_cache_names_distinguish_full_commit_shas(self) -> None:
        prefix = "a" * 12
        commits = [prefix + "1" * 28, prefix + "2" * 28]
        names = []
        for commit in commits:
            not_found = urllib.error.HTTPError(
                "https://api.github.com/repos/pa1nki113r/Project_Brutality/releases/latest",
                404,
                "Not Found",
                Message(),
                io.BytesIO(),
            )
            with patch(
                "doomdeck.infrastructure.github_releases.request_github_json",
                side_effect=[not_found, {"default_branch": "main"}, {"sha": commit}],
            ):
                names.append(GitHubReleaseSource(logging.getLogger("test"), "test-agent").project_brutality_asset(PROJECT_BRUTALITY_REPO).name)

        self.assertNotEqual(names[0], names[1])
        self.assertIn(commits[0], names[0])
        self.assertIn(commits[1], names[1])


if __name__ == "__main__":
    unittest.main()
