#!/usr/bin/env python3
"""Reproduz, OFFLINE e em clone descartavel, os vereditos de continuidade contra referencias historicas reais.

Entrada: um clone ESPELHO local (``git clone --mirror --no-hardlinks <repo>/.git <pasta>``), feito pelo operador/agente
ANTES (so leitura do repositorio real). Este script NAO acessa o repositorio real, NAO usa rede e NAO executa fetch:
  1. reescreve refs do espelho (descartavel): refs/heads/main := refs/remotes/origin/main (idem release/*) -> vira o
     "remoto SIMULADO" (pasta local);
  2. ``git clone --no-checkout --no-hardlinks`` dele -> clone de trabalho com origin = pasta local;
  3. para cada HEAD historico: ``git checkout --detach`` (sparse: so arquivos de versao) e roda
     ``check_release_continuity.py --mode release`` (ls-remote ocorre contra a PASTA LOCAL, nao contra a rede);
  4. compara o conjunto de codigos CONT-* com o registrado em docs/audits/phase01_evidence/continuity/real_history_verdicts.txt.

Uso: python replay_history_verdicts.py --mirror <espelho.git> --out <pasta>
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / "scripts/check_release_continuity.py"
EXC = ROOT / "docs/audits/continuity_known_exceptions.json"
RECORDED = ROOT / "docs/audits/phase01_evidence/continuity/real_history_verdicts.txt"
ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
HEADS = ["28c0db95", "c084be42", "c00e1092", "efbc090c", "d58397e6", "c4c720ad"]
SPARSE = ["src/version.py", "version.json", "setup.iss", "CHANGELOG.md"]


def git(cwd: Path, *a: str, check: bool = True, stdin: str | None = None) -> str:
    p = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=ENV, input=stdin, check=False)
    if check and p.returncode != 0:
        raise SystemExit(f"git {a} falhou: {p.stderr[:300]}")
    return p.stdout.strip()


def run(work: Path, *args: str, stdin: str | None = None) -> tuple[int, str]:
    p = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(work), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV, input=stdin, check=False)
    return p.returncode, p.stdout + p.stderr


def blocked_codes(text: str) -> set[str]:
    return set(re.findall(r"BLOQ\s+(CONT-[A-Z]\d+)", text))


def recorded_codes() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    cur = None
    for ln in RECORDED.read_text(encoding="utf-8").splitlines():
        m = re.match(r"=== HEAD=([0-9a-f]{8}) ", ln)
        if m:
            cur = m.group(1)
            out[cur] = set()
        elif ln.startswith("=== "):
            cur = None
        elif cur and (c := re.search(r"BLOQ\s+(CONT-[A-Z]\d+)", ln)):
            out[cur].add(c.group(1))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mirror", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    mirror = Path(args.mirror)
    for ref, sha in (ln.split()[::-1] for ln in git(mirror, "for-each-ref", "--format=%(objectname) %(refname)", "refs/remotes/origin/").splitlines()):
        name = ref.removeprefix("refs/remotes/origin/")
        if name != "HEAD":
            git(mirror, "update-ref", f"refs/heads/{name}", sha)  # remoto SIMULADO: branches = origin/*
    base = Path(tempfile.mkdtemp(prefix="replay_"))
    work = base / "work"
    git(base, "clone", "-q", "--no-checkout", "--no-hardlinks", str(mirror), str(work))
    git(work, "sparse-checkout", "init", "--no-cone")
    git(work, "sparse-checkout", "set", *SPARSE)
    rec = recorded_codes()
    lines: list[str] = ["# Replay offline dos vereditos de continuidade (clone descartavel; remoto simulado = espelho local)",
                        f"# origin/main simulado = {git(work, 'rev-parse', 'origin/main')[:8]}",
                        "# comando: python -I scripts/check_release_continuity.py --mode release --repo <clone> (ls-remote contra pasta local)"]
    mismatches = 0
    for h in HEADS:
        full = git(work, "rev-parse", "--verify", h + "^{commit}", check=False)
        if not full:
            lines.append(f"\n=== HEAD={h}: commit AUSENTE no espelho (NAO VERIFICADO)")
            mismatches += 1
            continue
        git(work, "checkout", "-q", "--detach", full)
        rc, text = run(work, "--mode", "release", "--exceptions", str(EXC))
        codes = set(re.findall(r"BLOQ\s+(CONT-[A-Z]\d+)", text))
        same = codes == rec.get(h)
        mismatches += 0 if same else 1
        lines += [f"\n=== HEAD={h} ({git(work, 'log', '-1', '--format=%s', full)[:70]}) exit={rc}",
                  f"codigos obtidos : {sorted(codes)}", f"codigos registrados (Fase 1): {sorted(rec.get(h, set()))}",
                  f"comparacao: {'IGUAL' if same else 'DIVERGE'}", *("  " + x for x in text.splitlines()[:40])]
    # pre-push (stdin do hook)
    main_sha = git(work, "rev-parse", "origin/main")
    cases = [("non-FF (efbc090c sobre origin/main)", "efbc090c", "refs/heads/main", main_sha, 1),
             ("FF legitimo (c084be42 sobre origin/main)", "c084be42", "refs/heads/main", main_sha, 0)]
    for title, h, rref, rsha, want in cases:
        full = git(work, "rev-parse", "--verify", h + "^{commit}", check=False)
        rc, text = run(work, "--mode", "pre-push", "origin", "local-path", stdin=f"refs/heads/main {full} {rref} {rsha}\n")
        ok = (rc == 0) == (want == 0)
        mismatches += 0 if ok else 1
        lines += [f"\n=== PRE-PUSH {title}: exit={rc} esperado {'liberado' if want == 0 else 'bloqueado'}: {'OK' if ok else 'DIVERGE'}",
                  *("  " + x for x in text.splitlines()[:8])]
    # refs preservadas (sem veredito registrado na Fase 1: dado novo, so informativo)
    named = [ln for ln in git(mirror, "for-each-ref", "--format=%(refname)", "refs/preserve/phase01/named/").splitlines()]
    lines.append(f"\n# refs/preserve/phase01/named/* presentes no espelho: {len(named)} (lidas do espelho; o clone de trabalho recebe os objetos via checkout --detach <sha> do espelho)")
    for ref in named[:60]:
        sha = git(mirror, "rev-parse", "--verify", ref + "^{commit}", check=False)
        if not sha:
            continue
        if not git(work, "cat-file", "-t", sha, check=False):  # objeto so existe no espelho: traz so o objeto (pasta local)
            git(work, "fetch", "-q", "--no-tags", str(mirror), ref, check=False)
        git(work, "checkout", "-q", "--detach", sha, check=False)
        rc, text = run(work, "--mode", "ci", "--offline", "--exceptions", str(EXC))
        lines.append(f"{ref.removeprefix('refs/preserve/phase01/named/'):40} {sha[:8]} ci/offline exit={rc} {sorted(blocked_codes(text))}")
    lines.append(f"\nRESUMO: divergencias em relacao ao registrado = {mismatches}")
    (out / "history_replay.txt").write_text("\n".join(lines).replace(str(base), "<DESCARTAVEL>") + "\n", encoding="utf-8")
    print(f"divergencias: {mismatches}")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
