"""
Unified Health Monitor for ARKLAND Servers

Passive observer: classifies a server's health from the existing A2S, log and
RCON signals into a single state machine and recommends an action. It does NOT
replace the watchdogs and never stops, restarts or recovers a server by itself.

`RestartCircuitBreaker` and `RecoveryAuditLogger` below are building blocks that
are not wired to any caller yet (no automatic recovery exists).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Tuple

from ..server_config import (
    SERVER_STATUS_CRASHED,
    SERVER_STATUS_RUNNING,
    SERVER_STATUS_STARTING,
)


log = logging.getLogger("arkland.health_monitor")


class HealthState(Enum):
    """Health states for a server."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class HealthAction(Enum):
    """Actions the health monitor can recommend."""
    MONITOR = "monitor"
    ALERT = "alert"
    RESTART = "restart"
    INVESTIGATE = "investigate"


@dataclass
class HealthIndicators:
    """Health indicators collected from various sources."""
    process_alive: bool = False
    process_uptime_seconds: float = 0.0
    cpu_percent: float = 0.0
    memory_mb: float = 0.0
    a2s_ok: bool = False
    a2s_failures_consecutive: int = 0
    a2s_last_success: Optional[float] = None
    rcon_ok: bool = False
    rcon_players: int = 0
    rcon_last_success: Optional[float] = None
    log_ready_markers: bool = False
    log_crash_markers: bool = False
    log_last_update: Optional[float] = None
    steam_query_ok: bool = False
    dns_resolution_ok: bool = False
    last_check: float = 0.0
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class HealthDecision:
    """Decision made by the health monitor."""
    action: HealthAction
    reason: str
    evidence: Dict[str, Any]
    requires_confirmation: bool = False
    urgency: int = 0  # 0=low, 1=medium, 2=high, 3=critical


class _ProcessProbe(Protocol):
    def poll(self) -> int | None:
        """Return None while the process is running."""


class _ServerView(Protocol):
    status: str
    process: _ProcessProbe | None
    pid: int | None
    start_time: datetime | None
    online_mode: str


@dataclass(frozen=True)
class HealthSnapshot:
    """A point-in-time view of the existing Server Manager signals."""

    state: HealthState
    indicators: HealthIndicators
    decision: HealthDecision


class UnifiedHealthMonitor:
    """Observe canonical manager state without starting another watchdog.

    This adapter does not probe A2S/RCON or restart servers. Those operations
    remain owned by ServerManager until their replacement can be validated in
    an isolated ASE environment. Its health verdict is based on the manager's
    reported status, readiness mode and process handle at the time of a read.
    """

    def __init__(self, get_server: Callable[[str], _ServerView | None]) -> None:
        self._get_server = get_server
        self._lock = threading.Lock()
        self._closed = False

    def snapshot(self, server_id: str) -> HealthSnapshot:
        """Return current health evidence, without changing server state."""
        with self._lock:
            if self._closed:
                raise RuntimeError("Health monitor is shut down")

        server = self._get_server(server_id)
        indicators = HealthIndicators(last_check=time.time())
        if server is None:
            return HealthSnapshot(
                HealthState.UNKNOWN,
                indicators,
                HealthDecision(HealthAction.INVESTIGATE, "server_not_registered", {}),
            )

        status = server.status
        process = server.process
        if process is not None:
            try:
                indicators.process_alive = process.poll() is None
            except (OSError, RuntimeError) as exc:  # Process adapters can fail during exit races.
                log.debug("Process probe failed for %s: %s", server_id, type(exc).__name__)
        if server.start_time is not None and indicators.process_alive:
            started = server.start_time
            now = datetime.now(started.tzinfo) if started.tzinfo else datetime.now()
            indicators.process_uptime_seconds = max(0.0, (now - started).total_seconds())

        ready_reported = server.online_mode in ("LAN", "WAN")
        indicators.extra = {
            "manager_status": status,
            "pid": server.pid,
            "ready_reported": ready_reported,
        }
        evidence = dict(indicators.extra)
        evidence["process_alive"] = indicators.process_alive
        if status == SERVER_STATUS_CRASHED or (status == SERVER_STATUS_RUNNING and not indicators.process_alive):
            return HealthSnapshot(
                HealthState.CRITICAL,
                indicators,
                HealthDecision(HealthAction.ALERT, "process_not_running", evidence, urgency=3),
            )
        if status == SERVER_STATUS_RUNNING and ready_reported:
            return HealthSnapshot(
                HealthState.HEALTHY,
                indicators,
                HealthDecision(HealthAction.MONITOR, "manager_reports_ready", evidence),
            )
        if status in (SERVER_STATUS_RUNNING, SERVER_STATUS_STARTING):
            return HealthSnapshot(
                HealthState.DEGRADED,
                indicators,
                HealthDecision(HealthAction.INVESTIGATE, "readiness_unconfirmed", evidence, urgency=1),
            )
        return HealthSnapshot(
            HealthState.UNKNOWN,
            indicators,
            HealthDecision(HealthAction.MONITOR, "server_not_active", evidence),
        )

    def shutdown(self) -> None:
        """Close the observer; this never stops or restarts a game server."""
        with self._lock:
            self._closed = True


class RestartCircuitBreaker:
    """Persistent circuit breaker for restart protection."""
    
    def __init__(self, max_restarts: int = 3, window_seconds: int = 3600, cooldown_seconds: int = 900):
        self.max_restarts = max_restarts
        self.window_seconds = window_seconds
        self.cooldown_seconds = cooldown_seconds
        self._restarts: List[Tuple[float, str, str]] = []
        self._lock = threading.Lock()
    
    def can_restart(self, server_id: str) -> Tuple[bool, str]:
        now = time.time()
        with self._lock:
            self._restarts = [r for r in self._restarts if now - r[0] < self.window_seconds]
            server_restarts = [r for r in self._restarts if r[1] == server_id]
            if len(server_restarts) >= self.max_restarts:
                last = max(r[0] for r in server_restarts)
                if now - last < self.cooldown_seconds:
                    remaining = int(self.cooldown_seconds - (now - last))
                    return False, f"Circuit breaker: {len(server_restarts)} restarts in {self.window_seconds//60}min. Cooldown {remaining}s remaining."
        return True, "OK"
    
    def record(self, server_id: str, reason: str):
        with self._lock:
            self._restarts.append((time.time(), server_id, reason))
    
    def get_state(self, server_id: str) -> dict:
        with self._lock:
            now = time.time()
            recent = [r for r in self._restarts if r[1] == server_id and now - r[0] < self.window_seconds]
            return {
                "recent_restarts": len(recent),
                "max_allowed": self.max_restarts,
                "window_seconds": self.window_seconds,
                "cooldown_seconds": self.cooldown_seconds,
                "blocked": len([r for r in self._restarts if r[1] == server_id and time.time() - r[0] < self.window_seconds]) >= self.max_restarts,
            }


class RecoveryAuditLogger:
    """Persistent audit logger for recovery actions."""
    
    def __init__(self, audit_dir: Path):
        self.audit_dir = audit_dir  # created on first use, not at construction
    
    def log_pre_action(self, server_id: str, action: str, server_name: str, 
                       pid: Optional[int], process_start: Optional[float],
                       state: str, health: str, routine: str, reason: str,
                       indicators: dict, config_snapshot: dict,
                       evidence: dict) -> Path:
        """Log audit entry BEFORE action."""
        self.audit_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = self.audit_dir / f"{stamp}-{server_id}-{action}.json"
        
        record = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "server_id": server_id,
            "server_name": server_name,
            "pid": pid,
            "process_start": process_start.isoformat() if process_start else None,
            "process_uptime_seconds": time.time() - process_start if process_start else None,
            "state": state,
            "health": health,
            "routine": routine,
            "reason": reason,
            "indicators": indicators,
            "config": config_snapshot,
            "evidence": evidence,
        }
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
    
    def log_post_action(self, audit_path: Path, result: dict):
        if not audit_path.exists():
            return
        try:
            record = json.loads(audit_path.read_text(encoding="utf-8"))
            record["post_action"] = result
            audit_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
