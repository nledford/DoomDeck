from __future__ import annotations

import dataclasses
import unittest
from pathlib import Path

from doomdeck.domain.paths import all_managed_dirs, build_dirs


class ProjectLayoutBehaviorTests(unittest.TestCase):
    def test_build_dirs_maps_the_managed_doom_tree(self) -> None:
        root = Path("/tmp/DoomDeckTest")

        dirs = build_dirs(root)

        self.assertEqual(
            dataclasses.asdict(dirs),
            {
                "root": root,
                "tools": root / "tools",
                "doomrunner": root / "tools" / "doomrunner",
                "ports": root / "source-ports",
                "uzdoom": root / "source-ports" / "uzdoom",
                "iwads": root / "iwads",
                "pwads": root / "pwads",
                "mods": root / "mods",
                "brutal": root / "mods" / "brutal-doom",
                "project_brutality": root / "mods" / "project-brutality",
                "configs": root / "configs",
                "xdg_config": root / "configs" / "xdg-config",
                "xdg_data": root / "configs" / "xdg-data",
                "doomrunner_config": root / "configs" / "doomrunner",
                "uzdoom_config": root / "configs" / "uzdoom",
                "steam_input_config": root / "configs" / "steam-input",
                "launchers": root / "launchers",
                "saves": root / "saves",
                "screenshots": root / "screenshots",
                "logs": root / "logs",
                "backups": root / "backups",
                "downloads": root / "downloads",
                "docs": root / "docs",
            },
        )

    def test_all_managed_dirs_lists_unique_directories_with_root_first(self) -> None:
        dirs = build_dirs(Path("/tmp/DoomDeckTest"))

        managed_dirs = all_managed_dirs(dirs)

        self.assertEqual(managed_dirs[0], dirs.root)
        self.assertEqual(len(managed_dirs), len(set(managed_dirs)))
        self.assertIn(dirs.downloads, managed_dirs)
        self.assertIn(dirs.backups, managed_dirs)
        self.assertIn(dirs.steam_input_config, managed_dirs)


if __name__ == "__main__":
    unittest.main()
