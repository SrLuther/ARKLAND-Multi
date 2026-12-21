#!/usr/bin/env python3
"""Registro local de coordenação entre agentes/sessões (fail-closed, nunca destrutivo).

Cada sessão grava ``.local/agent-sessions/<id>.json`` (gitignored) com agente,
worktree, branch, ESCOPO de arquivos (globs), status, timestamps e limitações.

Comandos:
  claim            reivindica um escopo; BLOQUEIA se sobrepõe sessão ativa ou
                   abandonada ainda não revisada, se faltar escopo, ou se já
                   houver 3 subagentes ativos (``--subagent``)
  heartbeat        renova a sessão
  release          encerra a sessão
  list             lista sessões (status atualizado)
  detect-stale     marca como 'abandonada' sessões sem heartbeat dentro do
                   timeout; lista alterações pendentes de terceiros; NUNCA
                   apaga, reverte ou toca em arquivos; exige revisão humana
  review           registra a revisão humana de uma sessão abandonada
  check-conflicts  compara arquivos modificados na worktree com escopos de
                   outras sessões (ativas/abandonadas) e com o escopo próprio

Regras de governança: docs/AGENT_COORDINATION.md.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SESSIONS_REL = ".local/agent-sessions"
MAX_SUBAGENTS = 3
DEFAULT_TIMEOUT_MIN = 30
ACTIVE, RELEASED, ABANDONED = "ativa", "encerrada", "abandonada"
_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_GLOB_CHARS = re.compile(r"[*?\[]")


class RegistryError(Exception):
    """Operação recusada (fail-closed)."""


def now_utc() -> datetime:
    override = os.environ.get("ARKLAND_AGENT_NOW")
    if override:
        return datetime.fromisoformat(override)
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def sessions_dir(root: Path) -> Path:
    return root / SESSIONS_REL


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load_all(root: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    d = sessions_dir(root)
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "scope" not in data or "status" not in data:
                raise ValueError("campos obrigatórios ausentes")
        except (OSError, ValueError) as exc:
            # Registro ilegível: não se pode provar que não há conflito.
            raise RegistryError(f"registro ilegível {p.name}: {exc} (fail-closed; revisão humana)") from exc
        out[p.stem] = data
    return out


def static_prefix(pattern: str) -> str:
    parts: list[str] = []
    for seg in pattern.replace("\\", "/").strip("/").split("/"):
        if _GLOB_CHARS.search(seg):
            break
        parts.append(seg)
    return "/".join(parts)


def patterns_overlap(a: str, b: str) -> bool:
    """Conservador: na dúvida, sobrepõe."""
    a, b = a.replace("\\", "/").strip("/"), b.replace("\\", "/").strip("/")
    if a == b or fnmatch.fnmatchcase(a, b) or fnmatch.fnmatchcase(b, a):
        return True
    pa, pb = static_prefix(a), static_prefix(b)
    a_glob, b_glob = pa != a, pb != b
    if not a_glob and not b_glob:
        return False  # dois caminhos literais distintos
    # Um glob e um caminho literal: só se o glob casar o literal (verificado acima) ou o literal
    # estiver sob o prefixo do glob e o glob for recursivo.
    def nested(x: str, y: str) -> bool:
        return x == "" or y == x or y.startswith(x + "/")
    if a_glob and b_glob:
        return nested(pa, pb) or nested(pb, pa)
    glob, lit = (a, b) if a_glob else (b, a)
    gp = pa if a_glob else pb
    if not nested(gp, lit):
        return False
    return "**" in glob or fnmatch.fnmatchcase(lit, glob)


def scopes_overlap(first: list[str], second: list[str]) -> list[tuple[str, str]]:
    return [(x, y) for x in first for y in second if patterns_overlap(x, y)]


def refresh_stale(root: Path, timeout_min: int, persist: bool = True) -> list[str]:
    """Marca 'abandonada' as ativas sem heartbeat; só altera o registro, nunca arquivos."""
    marked: list[str] = []
    deadline = now_utc() - timedelta(minutes=timeout_min)
    for sid, data in load_all(root).items():
        if data["status"] != ACTIVE:
            continue
        try:
            beat = datetime.fromisoformat(data.get("heartbeat_at") or data["started_at"])
        except (KeyError, ValueError):
            beat = datetime.min.replace(tzinfo=timezone.utc)
        if beat < deadline:
            data["status"] = ABANDONED
            data["abandoned_at"] = _iso(now_utc())
            data["review_required"] = True
            data.setdefault("limitations", []).append(
                "sessão interrompida (heartbeat expirado); alterações pendentes PRESERVADAS; revisão humana obrigatória")
            if persist:
                _write(sessions_dir(root) / f"{sid}.json", data)
            marked.append(sid)
    return marked


@contextmanager
def _claim_lock(root: Path) -> Iterator[None]:
    """Trava exclusiva (O_EXCL) para claims simultâneos; trava velha NÃO é removida automaticamente."""
    d = sessions_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    lock = d / ".claim.lock"
    fd = -1
    for _ in range(50):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            time.sleep(0.1)
    if fd < 0:
        raise RegistryError("trava de claim ocupada (outra sessão reivindicando ou trava órfã .claim.lock; "
                            "revisão humana, nada foi apagado)")
    try:
        yield
    finally:
        os.close(fd)
        try:
            lock.unlink()
        except OSError:
            pass


def claim(root: Path, sid: str, agent: str, worktree: str, branch: str, scope: list[str],
          subagent: bool, timeout_min: int = DEFAULT_TIMEOUT_MIN) -> dict[str, Any]:
    with _claim_lock(root):
        return _claim_locked(root, sid, agent, worktree, branch, scope, subagent, timeout_min)


def _claim_locked(root: Path, sid: str, agent: str, worktree: str, branch: str, scope: list[str],
                  subagent: bool, timeout_min: int) -> dict[str, Any]:
    if not _ID.match(sid):
        raise RegistryError(f"id inválido: {sid!r}")
    cleaned = [s.strip().replace("\\", "/") for s in scope if s.strip()]
    if not cleaned:
        raise RegistryError("escopo vazio: informe ao menos um arquivo/glob (fail-closed)")
    if any(s in ("*", "**", "**/*") or s.startswith("/") or ".." in s.split("/") for s in cleaned):
        raise RegistryError("escopo amplo demais ou fora da worktree recusado")
    refresh_stale(root, timeout_min)
    sessions = load_all(root)
    if sid in sessions and sessions[sid]["status"] in (ACTIVE, ABANDONED):
        raise RegistryError(f"sessão {sid} já existe com status {sessions[sid]['status']}")
    for other_id, other in sessions.items():
        blocking = other["status"] == ACTIVE or (other["status"] == ABANDONED and other.get("review_required", True))
        if not blocking:
            continue
        overlaps = scopes_overlap(cleaned, other["scope"])
        if overlaps:
            why = "ativa" if other["status"] == ACTIVE else "abandonada e SEM revisão humana"
            raise RegistryError(f"escopo sobreposto com a sessão {other_id} ({why}): {overlaps[0][0]} x {overlaps[0][1]}")
    if subagent:
        active = [s for s in sessions.values() if s["status"] == ACTIVE and s.get("kind") == "subagent"]
        if len(active) >= MAX_SUBAGENTS:
            raise RegistryError(f"limite de {MAX_SUBAGENTS} subagentes simultâneos atingido")
    data = {
        "id": sid, "agent": agent, "kind": "subagent" if subagent else "main",
        "worktree": worktree, "branch": branch, "scope": cleaned, "status": ACTIVE,
        "started_at": _iso(now_utc()), "heartbeat_at": _iso(now_utc()), "ended_at": None,
        "timeout_minutes": timeout_min, "limitations": [],
    }
    _write(sessions_dir(root) / f"{sid}.json", data)
    return data


def _get(root: Path, sid: str) -> dict[str, Any]:
    sessions = load_all(root)
    if sid not in sessions:
        raise RegistryError(f"sessão inexistente: {sid}")
    return sessions[sid]


def heartbeat(root: Path, sid: str) -> None:
    data = _get(root, sid)
    if data["status"] != ACTIVE:
        raise RegistryError(f"sessão {sid} não está ativa ({data['status']}); revisão humana necessária")
    data["heartbeat_at"] = _iso(now_utc())
    _write(sessions_dir(root) / f"{sid}.json", data)


def release(root: Path, sid: str, note: str | None = None) -> None:
    data = _get(root, sid)
    if data["status"] == ABANDONED and data.get("review_required", True):
        raise RegistryError("sessão abandonada: use 'review' (revisão humana) antes de encerrar")
    data["status"] = RELEASED
    data["ended_at"] = _iso(now_utc())
    if note:
        data.setdefault("limitations", []).append(note)
    _write(sessions_dir(root) / f"{sid}.json", data)


def review(root: Path, sid: str, reviewer: str, decision: str) -> None:
    data = _get(root, sid)
    if data["status"] != ABANDONED:
        raise RegistryError("só sessões abandonadas são revisadas")
    if not reviewer.strip() or not decision.strip():
        raise RegistryError("revisor e decisão são obrigatórios")
    data["review_required"] = False
    data["review"] = {"by": reviewer, "decision": decision, "at": _iso(now_utc())}
    _write(sessions_dir(root) / f"{sid}.json", data)


def pending_changes(worktree: Path) -> list[str]:
    """Arquivos modificados/novos na worktree (somente leitura)."""
    proc = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=worktree,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        raise RegistryError(f"git status falhou em {worktree.name}: {proc.stderr.strip()[:120]}")
    paths = []
    for ln in proc.stdout.splitlines():
        p = ln[3:].split(" -> ")[-1].strip().strip('"')
        if p:
            paths.append(p)
    return paths


def path_in_scope(path: str, pattern: str) -> bool:
    pat = pattern.replace("\\", "/").strip("/")
    return fnmatch.fnmatchcase(path, pat) or path.startswith(pat + "/")


def check_conflicts(root: Path, sid: str | None, worktree: Path, timeout_min: int) -> list[str]:
    refresh_stale(root, timeout_min)
    sessions = load_all(root)
    problems: list[str] = []
    changed = pending_changes(worktree)
    for path in changed:
        for other_id, other in sessions.items():
            if other_id == sid or other["status"] not in (ACTIVE, ABANDONED):
                continue
            if any(path_in_scope(path, pat) for pat in other["scope"]):
                problems.append(f"{path}: pertence ao escopo da sessão {other_id} ({other['status']})")
    if sid:
        own = _get(root, sid)
        for path in changed:
            if not any(path_in_scope(path, pat) for pat in own["scope"]):
                problems.append(f"{path}: fora do escopo declarado da sessão {sid}")
    return sorted(set(problems))


def detect_stale(root: Path, timeout_min: int) -> list[str]:
    refresh_stale(root, timeout_min)
    report: list[str] = []
    for sid, data in load_all(root).items():
        if data["status"] == ABANDONED and data.get("review_required", True):
            wt = Path(data.get("worktree", ""))
            try:
                pend = pending_changes(wt) if wt.is_dir() else []
                state = f"{len(pend)} alteração(ões) pendente(s) PRESERVADA(S)"
            except RegistryError as exc:
                state = f"estado da worktree indeterminado ({exc})"
            report.append(f"{sid}: abandonada; {state}; escopo {data['scope']}; REVISÃO HUMANA NECESSÁRIA "
                          "(nada foi apagado/revertido)")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--timeout-minutes", type=int, default=DEFAULT_TIMEOUT_MIN)
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("claim")
    c.add_argument("--id", required=True)
    c.add_argument("--agent", required=True)
    c.add_argument("--worktree", required=True)
    c.add_argument("--branch", required=True)
    c.add_argument("--scope", nargs="+", required=True)
    c.add_argument("--subagent", action="store_true")
    for name in ("heartbeat", "release"):
        s = sub.add_parser(name)
        s.add_argument("--id", required=True)
        if name == "release":
            s.add_argument("--note")
    r = sub.add_parser("review")
    r.add_argument("--id", required=True)
    r.add_argument("--reviewer", required=True)
    r.add_argument("--decision", required=True)
    sub.add_parser("list")
    sub.add_parser("detect-stale")
    cc = sub.add_parser("check-conflicts")
    cc.add_argument("--id")
    cc.add_argument("--worktree", default=".")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.cmd == "claim":
            claim(root, args.id, args.agent, args.worktree, args.branch, args.scope, args.subagent,
                  args.timeout_minutes)
            print(f"OK: escopo reivindicado por {args.id}")
        elif args.cmd == "heartbeat":
            heartbeat(root, args.id)
        elif args.cmd == "release":
            release(root, args.id, args.note)
            print(f"OK: sessão {args.id} encerrada")
        elif args.cmd == "review":
            review(root, args.id, args.reviewer, args.decision)
            print(f"OK: revisão de {args.id} registrada")
        elif args.cmd == "list":
            refresh_stale(root, args.timeout_minutes)
            for sid, d in load_all(root).items():
                print(f"{sid}\t{d['status']}\t{d.get('kind')}\t{d.get('branch')}\t{','.join(d['scope'])}")
        elif args.cmd == "detect-stale":
            report = detect_stale(root, args.timeout_minutes)
            for line in report:
                print(line)
            if report:
                print("BLOQUEIO: sessões abandonadas sem revisão humana", file=sys.stderr)
                return 1
            print("OK: nenhuma sessão abandonada pendente de revisão")
        elif args.cmd == "check-conflicts":
            problems = check_conflicts(root, args.id, Path(args.worktree).resolve(), args.timeout_minutes)
            if problems:
                print("BLOQUEIO: conflito de escopo:", file=sys.stderr)
                for p in problems:
                    print(f"  - {p}", file=sys.stderr)
                return 1
            print("OK: sem conflito de escopo")
    except RegistryError as exc:
        print(f"BLOQUEIO: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _reconf = getattr(_stream, "reconfigure", None)
        if callable(_reconf):
            _reconf(encoding="utf-8", errors="replace")
    sys.exit(main())
