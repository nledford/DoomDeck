from __future__ import annotations

import argparse
import io
import json
import logging
import tarfile
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from fakes import FakeClock, file_workspace

from doomdeck.application.mod_resolution import (
    ModRequest,
    resolve_managed_mod,
    select_project_brutality_download,
)
from doomdeck.application.release_assets import (
    fetch_linux_release_asset,
    fetch_windows_release_asset,
)
from doomdeck.cli import build_arg_parser, install_request_from_args, main, restore
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.mods import BRUTAL_DOOM_MOD
from doomdeck.domain.paths import build_dirs, expand_path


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

            with patch("doomdeck.application.mod_resolution.download_url", return_value=downloaded) as download:
                result = resolve_managed_mod(BRUTAL_DOOM_MOD, request, dirs, file_workspace(dirs.backups), logging.getLogger("test"), clock=FakeClock(), user_agent="test-agent")

            self.assertEqual(download.call_args.args[:2], ("https://example.test/brutal.pk3", dirs.downloads / "brutal.pk3"))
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
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "Doom"
            expected = root / "pwads" / "DTWID.WAD"

            def fake_install_moddb_wad_urls(
                page_urls,
                downloads_dir,
                pwads_dir,
                workspace,
                logger,
                dry_run,
                force_download=False,
                user_agent="",
            ):
                self.assertEqual(page_urls, urls)
                self.assertEqual(downloads_dir, root / "downloads")
                self.assertEqual(pwads_dir, root / "pwads")
                self.assertEqual(workspace.backups_dir, root / "backups")
                self.assertFalse(dry_run)
                self.assertFalse(force_download)
                self.assertTrue(user_agent)
                return [expected]

            with (
                patch("doomdeck.application.install.install_moddb_wad_urls", side_effect=fake_install_moddb_wad_urls),
                patch("doomdeck.cli.discover_steam") as discover_steam,
            ):
                result = main(["install-wads", "--root", str(root), urls[0]])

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

            with patch("doomdeck.application.self_update.download_url") as download:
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
            download.assert_not_called()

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
            patch("doomdeck.application.release_assets.request_github_json", return_value=release),
            self.assertRaisesRegex(DoomDeckError, "assets\\.0\\.browser_download_url"),
        ):
            fetch_linux_release_asset("ZDoom/UZDoom", False, logging.getLogger("test"), "test-agent")

    def test_release_asset_selection_rejects_non_list_assets(self) -> None:
        release = {
            "tag_name": "v1.2.3",
            "assets": {
                "name": "uzdoom-linux-x86_64.AppImage",
                "browser_download_url": "https://example.test/uzdoom.AppImage",
            },
        }

        with (
            patch("doomdeck.application.release_assets.request_github_json", return_value=release),
            self.assertRaisesRegex(DoomDeckError, "assets"),
        ):
            fetch_linux_release_asset("ZDoom/UZDoom", False, logging.getLogger("test"), "test-agent")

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

        with patch("doomdeck.application.release_assets.request_github_json", return_value=release):
            asset = fetch_windows_release_asset("Youda008/DoomRunner", logging.getLogger("test"), "test-agent")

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

        with patch("doomdeck.application.release_assets.request_github_json", return_value=release):
            asset = fetch_windows_release_asset("UZDoom/UZDoom", logging.getLogger("test"), "test-agent")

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
            "doomdeck.application.mod_resolution.request_github_json",
            side_effect=[not_found, {"default_branch": "main"}, {"sha": commit}],
        ):
            asset = select_project_brutality_download(logging.getLogger("test"), "test-agent")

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
                "doomdeck.application.mod_resolution.request_github_json",
                side_effect=[not_found, {"default_branch": "main"}, {"sha": commit}],
            ):
                names.append(select_project_brutality_download(logging.getLogger("test"), "test-agent").name)

        self.assertNotEqual(names[0], names[1])
        self.assertIn(commits[0], names[0])
        self.assertIn(commits[1], names[1])


if __name__ == "__main__":
    unittest.main()
