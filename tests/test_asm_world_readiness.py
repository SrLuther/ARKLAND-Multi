"""Regression coverage for LoadWorld failures and false ONLINE status."""

import time
from pathlib import Path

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
