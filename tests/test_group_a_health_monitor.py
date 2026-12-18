"""Regression tests for the Server Manager's passive health observer."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.monitoring.unified_health_monitor import HealthAction, HealthState
from src.server_config import ServerConfig
from src.server_manager import ServerManager


class _Process:
    """A process handle that cannot start or stop a real server."""

    def __init__(self, returncode: int | None = None) -> None:
        self.returncode = returncode

    def poll(self) -> int | None:
        """Return a controllable process result."""
        return self.returncode


def test_manager_constructs_monitor_without_config_manager(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    manager = ServerManager(start_background_workers=False)
    try:
        unknown = manager.get_health_snapshot("missing")
        assert unknown.state is HealthState.UNKNOWN
        assert unknown.decision.action is HealthAction.INVESTIGATE

        manager.update_server_config(ServerConfig(id="audit", name="Audit"))
        stopped = manager.get_health_snapshot("audit")
        assert stopped.state is HealthState.UNKNOWN
        assert stopped.decision.reason == "server_not_active"
    finally:
        manager.shutdown()


def test_monitor_reports_status_without_restarting_a_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    manager = ServerManager(start_background_workers=False)
    process = _Process()
    try:
        manager.update_server_config(ServerConfig(id="audit", name="Audit"))
        instance = manager.get_instance("audit")
        assert instance is not None
        instance.process = process
        instance.pid = 123
        instance.online_mode = "WAN"
        manager._set_status("audit", "running")
        healthy = manager.get_health_snapshot("audit")
        assert healthy.state is HealthState.HEALTHY
        assert healthy.indicators.process_alive is True
        assert healthy.decision.action is HealthAction.MONITOR

        process.returncode = 1
        critical = manager.get_health_snapshot("audit")
        assert critical.state is HealthState.CRITICAL
        assert critical.decision.action is HealthAction.ALERT
        assert instance.status == "running"  # Observation does not change server state.
    finally:
        manager.shutdown()


def test_shutdown_is_idempotent_and_closes_only_observers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    manager = ServerManager(start_background_workers=True)
    manager.shutdown()
    manager.shutdown()
    assert manager._sched_stop.is_set()
    assert not manager._sched_thread.is_alive()
    with pytest.raises(RuntimeError, match="shut down"):
        manager.get_health_snapshot("missing")
