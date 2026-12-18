"""Regression tests for ASE world save launch planning."""

import json
from pathlib import Path

import pytest

from src.world_save_guard import plan_world_launch, without_save_format_flags


@pytest.mark.parametrize("version,desired_old,mode,pending", [
    (8, True, "old", False),
    (8, False, "old", True),
    (11, True, "new", True),
    (11, False, "new", False),
    (9, False, "default", False),
])
def test_existing_world_uses_its_readable_format(
    tmp_path: Path, version: int, desired_old: bool, mode: str, pending: bool,
) -> None:
    world = tmp_path / "ShooterGame" / "Saved" / "savegame" / "Ragnarok.ark"
    world.parent.mkdir(parents=True)
    original = version.to_bytes(2, "little") + b"world-data"
    world.write_bytes(original)

    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", desired_old, "server-2")

    assert plan.allowed
    assert plan.launch_mode == mode
    assert plan.migration_pending is pending
    assert plan.detected_version == version
    assert world.read_bytes() == original
    records = list((tmp_path / "ShooterGame" / "Saved" / "Config" / "ARKLAND"
                    / "world_save_guard").glob("*.json"))
    assert len(records) == 1
    assert json.loads(records[0].read_text())["save_version"] == version


def test_unknown_version_blocks_without_touching_world(tmp_path: Path) -> None:
    world = tmp_path / "ShooterGame" / "Saved" / "savegame" / "Ragnarok.ark"
    world.parent.mkdir(parents=True)
    world.write_bytes(b"\xff\xffexisting")
    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", False, "server-2")
    assert not plan.allowed
    assert world.read_bytes() == b"\xff\xffexisting"


def test_wrong_active_save_directory_blocks_empty_world(tmp_path: Path) -> None:
    world = tmp_path / "ShooterGame" / "Saved" / "SavedArks" / "Ragnarok.ark"
    world.parent.mkdir(parents=True)
    world.write_bytes(b"original")
    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", False, "server-2")
    assert not plan.allowed
    assert "mundo vazio" in plan.reason


def test_new_world_uses_selected_mode(tmp_path: Path) -> None:
    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", True, "server-2")
    assert plan.allowed and plan.launch_mode == "old"


def test_manual_save_flags_cannot_conflict_with_effective_mode() -> None:
    assert without_save_format_flags("-log -oldsaveformat -newsaveformat") == "-log"
