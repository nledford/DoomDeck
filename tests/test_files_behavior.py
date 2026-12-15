from __future__ import annotations

from pathlib import Path

from fakes import file_workspace


def test_backup_uses_unique_destination_for_repeated_labels(tmp_path: Path) -> None:
    source = tmp_path / "options.json"
    workspace = file_workspace(tmp_path / "backups")
    source.write_text("first\n", encoding="utf-8")

    first = workspace.backup(source)
    source.write_text("second\n", encoding="utf-8")
    second = workspace.backup(source)

    assert first is not None
    assert second is not None
    assert first != second
    assert first.read_text(encoding="utf-8") == "first\n"
    assert second.read_text(encoding="utf-8") == "second\n"
    assert second.name == "options.json.20260612-120000.001"
