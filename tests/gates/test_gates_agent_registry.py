"""Cenário §17 13 (sessão interrompida com alterações pendentes) + regras de coordenação."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from .gates_helpers import SCRIPTS, commit, init_repo, run_script, write

SCRIPT = SCRIPTS / "agent_task_registry.py"


def _run(root: Path, *args: str, now: datetime | None = None):
    env = {"ARKLAND_AGENT_NOW": now.isoformat()} if now else None
    return run_script(SCRIPT, "--root", str(root), *args, env=env)


def _claim(root: Path, sid: str, scope: list[str], *extra: str, worktree: Path | None = None, now: datetime | None = None):
    return _run(root, "claim", "--id", sid, "--agent", sid, "--worktree", str(worktree or root), "--branch", "b",
                "--scope", *scope, *extra, now=now)


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return tmp_path / "reg"


def test_overlapping_scope_is_blocked_and_disjoint_allowed(root: Path) -> None:
    assert _claim(root, "a1", ["scripts/check_*.py", "docs/audits/**"]).returncode == 0
    proc = _claim(root, "a2", ["scripts/check_secrets.py"])
    assert proc.returncode == 1 and "escopo sobreposto com a sessão a1" in proc.stderr
    assert _claim(root, "a2", ["docs/audits/x.md"]).returncode == 1
    assert _claim(root, "a2", ["pytest.ini", "tests/isolation/**"]).returncode == 0
    assert _run(root, "release", "--id", "a1").returncode == 0
    assert _claim(root, "a3", ["scripts/check_secrets.py"]).returncode == 0  # liberado após release


def test_empty_or_broad_scope_blocked(root: Path) -> None:
    assert _claim(root, "x", [" "]).returncode == 1
    assert _claim(root, "x", ["**"]).returncode == 1
    assert _claim(root, "x", ["../fora/*"]).returncode == 1


def test_fourth_simultaneous_subagent_blocked(root: Path) -> None:
    for i in range(3):
        assert _claim(root, f"s{i}", [f"area{i}/**"], "--subagent").returncode == 0
    proc = _claim(root, "s3", ["area3/**"], "--subagent")
    assert proc.returncode == 1 and "limite de 3 subagentes" in proc.stderr
    assert _claim(root, "main1", ["area4/**"]).returncode == 0  # sessão principal não conta
    assert _run(root, "release", "--id", "s0").returncode == 0
    assert _claim(root, "s3", ["area3/**"], "--subagent").returncode == 0


def test_scenario13_interrupted_session_is_marked_abandoned_and_changes_preserved(tmp_path: Path, root: Path) -> None:
    wt = init_repo(tmp_path / "wt")
    write(wt, "scripts/a.py", "x = 1\n")
    commit(wt, "base")
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    assert _claim(root, "ghost", ["scripts/**"], worktree=wt, now=t0).returncode == 0
    write(wt, "scripts/a.py", "x = 2  # trabalho pendente de terceiros\n")
    write(wt, "scripts/new.py", "y = 1\n")
    later = t0 + timedelta(hours=3)
    proc = _run(root, "detect-stale", now=later)
    assert proc.returncode == 1
    assert "ghost: abandonada; 2 alteração(ões) pendente(s) PRESERVADA(S)" in proc.stdout
    assert "REVISÃO HUMANA NECESSÁRIA" in proc.stdout
    data = json.loads((root / ".local/agent-sessions/ghost.json").read_text(encoding="utf-8"))
    assert data["status"] == "abandonada" and data["review_required"] is True
    # nada foi apagado/revertido
    assert (wt / "scripts/a.py").read_text(encoding="utf-8").startswith("x = 2")
    assert (wt / "scripts/new.py").is_file()
    # outro agente NÃO pode assumir o escopo antes da revisão humana
    blocked = _claim(root, "heir", ["scripts/a.py"], now=later)
    assert blocked.returncode == 1 and "abandonada e SEM revisão humana" in blocked.stderr
    assert _run(root, "release", "--id", "ghost", now=later).returncode == 1  # nem encerrar sem revisão
    assert _run(root, "heartbeat", "--id", "ghost", now=later).returncode == 1
    assert _run(root, "review", "--id", "ghost", "--reviewer", "humano", "--decision", "preservar", now=later).returncode == 0
    assert _claim(root, "heir", ["scripts/a.py"], now=later).returncode == 0
    assert (wt / "scripts/new.py").is_file()


def test_heartbeat_keeps_session_alive(root: Path) -> None:
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    assert _claim(root, "live", ["a/**"], now=t0).returncode == 0
    assert _run(root, "heartbeat", "--id", "live", now=t0 + timedelta(minutes=25)).returncode == 0
    assert _run(root, "detect-stale", now=t0 + timedelta(minutes=50)).returncode == 0


def test_check_conflicts_flags_other_sessions_and_out_of_scope(tmp_path: Path, root: Path) -> None:
    wt = init_repo(tmp_path / "wt")
    write(wt, "a.txt", "1\n")
    commit(wt, "base")
    assert _claim(root, "other", ["shared/**"]).returncode == 0
    assert _claim(root, "me", ["mine/**"], worktree=wt).returncode == 0
    write(wt, "mine/ok.py", "1\n")
    assert _run(root, "check-conflicts", "--id", "me", "--worktree", str(wt)).returncode == 0
    write(wt, "shared/x.py", "1\n")
    write(wt, "stray.py", "1\n")
    proc = _run(root, "check-conflicts", "--id", "me", "--worktree", str(wt))
    assert proc.returncode == 1
    assert "shared/x.py: pertence ao escopo da sessão other" in proc.stderr
    assert "stray.py: fora do escopo declarado da sessão me" in proc.stderr


def test_scenario15_unreadable_registry_fails_closed(root: Path) -> None:
    d = root / ".local/agent-sessions"
    d.mkdir(parents=True)
    (d / "broken.json").write_text("{nao json", encoding="utf-8")
    proc = _claim(root, "x", ["a/**"])
    assert proc.returncode == 1 and "registro ilegível" in proc.stderr


def test_backslash_parent_scope_is_rejected(root: Path) -> None:
    proc = _claim(root, "a1", ["..\\fora\\arquivo.py"])
    assert proc.returncode == 1 and "amplo demais ou fora da worktree" in proc.stderr


def test_orphan_claim_lock_blocks_claim_without_deleting_it(root: Path) -> None:
    (root / ".local/agent-sessions").mkdir(parents=True)
    lock = root / ".local/agent-sessions/.claim.lock"
    lock.write_text("", encoding="utf-8")
    proc = _claim(root, "a1", ["x/*.py"])
    assert proc.returncode == 1 and "trava de claim ocupada" in proc.stderr
    assert lock.exists()  # nunca apaga o que não é seu
