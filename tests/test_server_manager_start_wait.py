"""PLG-05/06: legacy start wait must not spin, must use MultiHome and must keep promoting."""

from __future__ import annotations

from pathlib import Path

import pytest

import src.server_manager as sm
from src.server_config import ServerConfig
from src.server_manager import ServerManager


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps = 0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps += 1
        self.now += seconds


class _Proc:
    def __init__(self, clock: _Clock, dies_at: float) -> None:
        self.clock, self.dies_at, self.returncode = clock, dies_at, 1

    def poll(self) -> int | None:
        return self.returncode if self.clock.now >= self.dies_at else None


def _run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cfg: ServerConfig, answer_after: float,
         dies_at: float, hosts: list[str]) -> tuple[ServerManager, _Clock]:
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    clock = _Clock()
    monkeypatch.setattr(sm.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(sm.time, "sleep", clock.sleep)

    def fake_probe(host: str, port: int, timeout: float = 1.0):
        hosts.append(host)
        return {"name": "x"} if clock.now >= answer_after else None

    monkeypatch.setattr("src.server_visibility.probe_a2s_info", fake_probe)

    class _Rcon:  # RCON connects but A2S stays silent: the former `continue` skipped the sleep
        def __init__(self, *_a: object, **_k: object) -> None: ...
        def connect(self) -> None: ...
        def disconnect(self) -> None: ...

    monkeypatch.setattr("src.rcon_client.RconClient", _Rcon)
    manager = ServerManager(start_background_workers=False)
    manager.add_server(cfg)
    manager._set_status(cfg.id, sm.SERVER_STATUS_STARTING)
    exe = tmp_path / "ShooterGame" / "Binaries" / "Win64" / "ShooterGameServer.exe"
    manager._watch_ark_log(cfg.id, _Proc(clock, dies_at), exe)  # type: ignore[arg-type]
    return manager, clock


def test_a2s_without_log_promotes_using_multihome_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = ServerConfig(id="s1", name="S1", server_ip="192.0.2.10", install_dir=str(tmp_path))
    hosts: list[str] = []
    manager, _clock = _run(tmp_path, monkeypatch, cfg, answer_after=100, dies_at=10_000, hosts=hosts)
    try:
        assert manager._instances["s1"].status == sm.SERVER_STATUS_RUNNING
        assert set(hosts) == {"192.0.2.10"}
    finally:
        manager.shutdown()


def test_a2s_keeps_promoting_after_start_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = ServerConfig(id="s2", name="S2", install_dir=str(tmp_path))
    hosts: list[str] = []
    late = 46 * 60 + 5
    manager, clock = _run(tmp_path, monkeypatch, cfg, answer_after=late, dies_at=10_000, hosts=hosts)
    try:
        assert manager._instances["s2"].status == sm.SERVER_STATUS_RUNNING
        assert clock.now >= late
        assert set(hosts) == {"127.0.0.1"}
    finally:
        manager.shutdown()


def test_unresponsive_server_waits_with_sleeps_and_ends_when_process_dies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = ServerConfig(id="s3", name="S3", install_dir=str(tmp_path), rcon_enabled=True, rcon_password="x")
    hosts: list[str] = []
    manager, clock = _run(tmp_path, monkeypatch, cfg, answer_after=10**9, dies_at=2_000, hosts=hosts)
    try:
        assert manager._instances["s3"].status == sm.SERVER_STATUS_CRASHED
        # every loop iteration sleeps (no busy wait): iterations ~= elapsed / poll interval
        assert clock.sleeps >= int(clock.now / 3) - 1
    finally:
        manager.shutdown()
