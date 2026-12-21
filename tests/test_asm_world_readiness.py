"""Regression coverage for LoadWorld failures and false ONLINE status."""

import subprocess
import time
from pathlib import Path
from typing import cast

from src.asm_engine.asm_server_config import AsmServerConfig
from src.asm_engine.asm_server_manager import _has_fatal_world_load, _world_ready


def test_world_ready_requires_fresh_log_and_a2s(tmp_path: Path, monkeypatch) -> None:
    cfg = AsmServerConfig(install_dir=str(tmp_path), query_port=27016)
    log = tmp_path / "ShooterGame" / "Saved" / "Logs" / "ShooterGame.log"
    log.parent.mkdir(parents=True)
    start = time.time() - 1
    log.write_text('Server: "Ragnarok" has successfully started!\n')
    monkeypatch.setattr(
        "src.server_visibility.probe_a2s_info", lambda *_a, **_kw: None,
    )
    assert not _world_ready(cfg, since=start)
    monkeypatch.setattr(
        "src.server_visibility.probe_a2s_info",
        lambda *_a, **_kw: {"name": "Ragnarok", "map": "Ragnarok", "players": 0},
    )
    assert _world_ready(cfg, since=start)
    assert not _world_ready(cfg, since=time.time() + 60)


def test_world_ready_uses_a2s_when_log_is_never_written(tmp_path: Path, monkeypatch) -> None:
    cfg = AsmServerConfig(install_dir=str(tmp_path), query_port=27018)
    log = tmp_path / "ShooterGame" / "Saved" / "Logs" / "ShooterGame.log"
    log.parent.mkdir(parents=True)
    log.write_bytes(b"")
    start = time.time() - 1
    monkeypatch.setattr("src.server_visibility.probe_a2s_info", lambda *_a, **_kw: None)
    assert not _world_ready(cfg, since=start)
    monkeypatch.setattr(
        "src.server_visibility.probe_a2s_info",
        lambda *_a, **_kw: {"name": "Valguero", "map": "Valguero_P", "players": 0},
    )
    assert _world_ready(cfg, since=start)
    log.unlink()
    assert _world_ready(cfg, since=start)


def test_world_ready_still_requires_marker_when_log_has_content(tmp_path: Path, monkeypatch) -> None:
    cfg = AsmServerConfig(install_dir=str(tmp_path), query_port=27018)
    log = tmp_path / "ShooterGame" / "Saved" / "Logs" / "ShooterGame.log"
    log.parent.mkdir(parents=True)
    log.write_text("LogWorld: still loading\n")
    monkeypatch.setattr(
        "src.server_visibility.probe_a2s_info",
        lambda *_a, **_kw: {"name": "Valguero", "map": "Valguero_P", "players": 0},
    )
    assert not _world_ready(cfg, since=time.time() - 1)


def test_fatal_loadworld_detects_utf16_crashstack(tmp_path: Path) -> None:
    log_dir = tmp_path / "ShooterGame" / "Saved" / "Logs"
    log_dir.mkdir(parents=True)
    start = time.time() - 1
    crash = log_dir / "fatal.crashstack"
    crash.write_text("Can't load world save file, please replace it with the latest backup.",
                     encoding="utf-16")
    assert _has_fatal_world_load(str(tmp_path), since=start)
    assert not _has_fatal_world_load(str(tmp_path), since=time.time() + 60)


def test_world_ready_probes_multihome_address(tmp_path: Path, monkeypatch) -> None:
    """PLG-06: a sonda A2S usa o IP MultiHome configurado, não 127.0.0.1 fixo."""
    seen: list[str] = []

    def probe(host, *_a, **_kw):
        seen.append(host)
        return {"name": "x"}

    monkeypatch.setattr("src.server_visibility.probe_a2s_info", probe)
    cfg = AsmServerConfig(install_dir=str(tmp_path), query_port=27020, server_ip="192.0.2.7")
    assert _world_ready(cfg, since=time.time() - 1)
    cfg_any = AsmServerConfig(install_dir=str(tmp_path), query_port=27020, server_ip="0.0.0.0")
    assert _world_ready(cfg_any, since=time.time() - 1)
    assert seen == ["192.0.2.7", "127.0.0.1"]


def test_monitor_promotes_starting_server_after_wait_expired(tmp_path: Path, monkeypatch) -> None:
    """PLG-06: depois do timeout o monitor promove STARTING -> RUNNING quando o A2S responde."""
    from src.asm_engine.asm_server_manager import (
        ASM_STATUS_RUNNING, ASM_STATUS_STARTING, AsmServerInstance, AsmServerManager,
    )

    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr("src.server_visibility.probe_a2s_info", lambda *_a, **_kw: {"name": "x"})
    cfg = AsmServerConfig(install_dir=str(tmp_path), query_port=27022)
    manager = AsmServerManager()
    monkeypatch.setattr(manager, "_apply_process_settings", lambda *_a, **_kw: None)
    monkeypatch.setattr(manager, "_start_steam_watcher", lambda *_a, **_kw: None)

    class _Proc:
        pid = 1

        def poll(self):
            return None

    inst = AsmServerInstance(cfg)
    proc = cast("subprocess.Popen[bytes]", _Proc())  # processo falso: só poll()/pid são usados
    inst._proc = proc
    inst.status = ASM_STATUS_STARTING
    inst.process_started_at = time.time() - 10
    manager._promote_late_start(inst, proc)
    assert inst.status == ASM_STATUS_RUNNING and inst.uptime_start
