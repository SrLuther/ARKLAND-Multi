"""Regression tests for ASE world save launch planning."""

import hashlib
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


def _world(tmp_path: Path, version: int) -> None:
    world = tmp_path / "ShooterGame" / "Saved" / "savegame" / "Ragnarok.ark"
    world.parent.mkdir(parents=True)
    world.write_bytes(version.to_bytes(2, "little") + b"world-data")


def test_use_new_save_format_does_not_override_v8_world(tmp_path: Path) -> None:
    """PLG-04: a preferência 'novo formato' não pode sobrepor o mundo v8 existente."""
    _world(tmp_path, 8)
    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", False, "s", use_new_save_format=True)
    assert plan.allowed and plan.launch_mode == "old" and plan.migration_pending


def test_new_preference_wins_over_old_for_new_world(tmp_path: Path) -> None:
    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", True, "s", use_new_save_format=True)
    assert plan.allowed and plan.launch_mode == "new"


@pytest.mark.parametrize("version,mode,flag", [(8, "old", "-oldsaveformat"),
                                               (11, "new", "-newsaveformat"), (9, "default", "")])
@pytest.mark.parametrize("use_new,use_old", [(False, False), (True, False), (False, True), (True, True)])
def test_exactly_one_save_flag_is_emitted(tmp_path: Path, version: int, mode: str, flag: str,
                                          use_new: bool, use_old: bool) -> None:
    from dataclasses import replace

    from src.asm_engine.asm_ini_manager import _launch_dash_flags
    from src.asm_engine.asm_server_config import AsmServerConfig
    from src.world_save_guard import launch_flag_for_mode

    _world(tmp_path, version)
    cfg = AsmServerConfig(use_new_save_format=use_new, use_old_save_format=use_old,
                          additional_args="-newsaveformat")
    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", cfg.use_old_save_format, "s",
                             cfg.use_new_save_format)
    assert plan.launch_mode == mode
    launch_cfg = replace(cfg, use_old_save_format=False, use_new_save_format=False)
    flags = list(_launch_dash_flags(launch_cfg))
    if launch_flag_for_mode(plan.launch_mode):
        flags.append(launch_flag_for_mode(plan.launch_mode))
    found = [f for f in flags if f.lower() in {"-oldsaveformat", "-newsaveformat"}]
    assert found == ([flag] if flag else [])


def test_audit_write_failure_does_not_block_a_readable_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """PLG-07: falha ao gravar a auditoria é aviso; a decisão vem do cabeçalho."""
    import src.world_save_guard as guard

    _world(tmp_path, 11)

    def boom(*_a: object, **_k: object) -> None:
        raise PermissionError("negado")

    monkeypatch.setattr(guard, "_audit_decision", boom)
    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", False, "s")
    assert plan.allowed and plan.launch_mode == "new" and "Auditoria não gravada" in plan.reason


def test_deferred_audit_does_not_hash_in_planning_but_still_records_before_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decisão só lê o cabeçalho; o hash do mundo roda sob demanda e continua sendo gravado."""
    import src.world_save_guard as guard

    _world(tmp_path, 11)
    world = tmp_path / "ShooterGame" / "Saved" / "savegame" / "Ragnarok.ark"
    calls: list[str] = []
    real = guard._audit_decision
    def _spy(*a: object, **k: object) -> object:
        calls.append("audit")
        return real(*a, **k)  # type: ignore[arg-type]  # repassa os argumentos do espiao sem alterar o contrato

    monkeypatch.setattr(guard, "_audit_decision", _spy)

    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", False, "s", defer_audit=True)
    assert plan.allowed and plan.launch_mode == "new" and plan.audit is not None
    assert calls == []  # nenhuma leitura integral durante o planejamento
    audit_dir = tmp_path / "ShooterGame" / "Saved" / "Config" / "ARKLAND" / "world_save_guard"
    assert not audit_dir.exists()

    assert guard.run_deferred_audit(plan) == ""
    assert calls == ["audit"]
    record = json.loads(next(audit_dir.glob("*.json")).read_text(encoding="utf-8"))
    assert record["world_sha256"] == hashlib.sha256(world.read_bytes()).hexdigest()


def test_deferred_audit_failure_is_a_warning_not_an_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.world_save_guard as guard

    _world(tmp_path, 9)

    def boom(*_a: object, **_k: object) -> None:
        raise PermissionError("negado")

    monkeypatch.setattr(guard, "_audit_decision", boom)
    plan = plan_world_launch(str(tmp_path), "savegame", "Ragnarok", False, "s", defer_audit=True)
    assert plan.allowed
    assert "Auditoria não gravada" in guard.run_deferred_audit(plan)
    assert guard.run_deferred_audit(plan_world_launch(str(tmp_path), "savegame", "Ragnarok", False, "s")) == ""
