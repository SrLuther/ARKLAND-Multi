#!/usr/bin/env python3
"""Orquestrador fail-closed dos gates de release.

"Na ausência de evidência suficiente, bloquear": qualquer gate ausente, não
executado, com saída inesperada ou com falha => exit != 0.

Ordem (cada gate é reportado):
  0. validators    scripts/validator_integrity.py verify (inventário SHA-256 dos validadores x manifesto x ÂNCORA
                   independente x registro de alterações revisadas; canário; lista de gates; vínculo das evidências).
                   Em release exige âncora (--anchor-ref/--anchor-file) e --strict.
  1. continuity    scripts/check_release_continuity.py --mode release (em --mode prepare: --mode ci, pois o
                   _release.ps1 ainda tem a árvore suja pela própria versão; árvore limpa é exigida no release)
  2. secrets       scripts/check_secrets.py (--all em release: árvore rastreada inteira, pois no pós-commit o stage é vazio)
  3. test_integrity scripts/check_test_integrity.py --base <ref> --worktree (inclui alterações não commitadas)
  4. changelog     scripts/check_changelog_evidence.py --release
  5. static_baseline scripts/static_analysis_baseline.py compare (baseline v3 vigente; sem diagnostico novo)
  6. strict_zero   scripts/static_analysis_baseline.py strict-zero
                   (FALHANDO enquanto houver diagnósticos: release oficial bloqueada)
  7. full_suite    evidência da suíte integral ISOLADA (.json: exit_code, contagens,
                   isolamento, commit == HEAD, hash do log)
  8. plugin_builds result.json (run_plugin_build.ps1) com exit_code == 0, DLL
                   produzida depois do início do build e hash == manifesto,
                   para cada plugin cuja DLL mudou desde --base
  9. manifest      scripts/release_manifest.py verify

Offline: o orquestrador NUNCA contata o remoto por padrão (--remote-proof offline => continuidade com
--offline: a prova de frescor da ref remota é impossível e o release BLOQUEIA). ``--remote-proof local``
só contata remoto em caminho local (testes/simulações); ``--remote-proof network`` exige autorização expressa
do operador e é a única forma de uma aprovação de release.

Modos: ``release`` (padrão; todos bloqueiam) e ``prepare`` (usado antes do build:
strict_zero, plugin_builds e manifest são reportados como PENDENTE e não
bloqueiam; NUNCA autoriza commit/push/tag).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

PASS, FAIL, PENDING = "PASS", "FAIL", "PENDENTE"
PREPARE_NONBLOCKING = {"strict_zero", "plugin_builds", "manifest"}
GATE_NAMES = ("validators", "continuity", "secrets", "test_integrity", "changelog", "static_baseline", "strict_zero",
              "full_suite", "plugin_builds", "manifest")
TIMEOUT = 3600


@dataclass
class Gate:
    name: str
    status: str
    detail: str
    blocking: bool = True


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_script(name: str, scripts_dir: Path, script: str, args: list[str], root: Path) -> Gate:
    path = scripts_dir / script
    if not path.is_file():
        return Gate(name, FAIL, f"script ausente (fail-closed): {script}")
    try:
        proc = subprocess.run([sys.executable, str(path), *args], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=TIMEOUT, check=False,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Gate(name, FAIL, f"não executou: {exc}")
    tail = " | ".join((proc.stdout + proc.stderr).strip().splitlines()[-3:])[:300]
    if proc.returncode == 0:
        return Gate(name, PASS, tail or "exit 0")
    return Gate(name, FAIL, f"exit {proc.returncode}: {tail}")


# Arquivos que o próprio commit de release altera (metadados de versão); a suíte é executada ANTES dele.
RELEASE_METADATA = ("src/version.py", "version.json", "setup.iss", "CHANGELOG.md",
                    "plugin/*/configs/PluginInfo.json", "plugin/*/bin/PluginInfo.json")


def _evidence_tree_problems(root: Path, commit: object, tree: object) -> list[str]:
    """A evidência deve ter sido gerada na ÁRVORE do commit declarado (rejeita árvore diferente/ausente)."""
    if not isinstance(commit, str) or not commit:
        return []  # já reportado por _evidence_commit_problems
    if not isinstance(tree, str) or not tree:
        return ["árvore (tree) da evidência ausente: não prova qual conteúdo foi testado"]
    proc = subprocess.run(["git", "rev-parse", f"{commit}^{{tree}}"], cwd=root, capture_output=True, text=True,
                          check=False)
    if proc.returncode != 0 or proc.stdout.strip() != tree:
        return ["árvore da evidência != árvore do commit declarado (evidência de outro conteúdo)"]
    return []


def _evidence_commit_problems(root: Path, commit: object) -> list[str]:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False)
    if head.returncode != 0 or not isinstance(commit, str) or not commit:
        return ["commit da evidência ausente/HEAD indeterminado"]
    if commit == head.stdout.strip():
        return []
    anc = subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], cwd=root, check=False,
                         capture_output=True)
    if anc.returncode != 0:
        return ["commit da evidência != HEAD e não é ancestral"]
    diff = subprocess.run(["git", "diff", "--name-only", commit, "HEAD"], cwd=root, capture_output=True,
                          text=True, check=False)
    extra = [f for f in diff.stdout.split() if not any(fnmatch.fnmatchcase(f, pat) for pat in RELEASE_METADATA)]
    if diff.returncode != 0 or extra:
        return [f"commit da evidência != HEAD e HEAD alterou arquivos além dos metadados de release: {extra[:3]}"]
    return []


EXECUTOR_GUARD_FILES = ("ark_test_isolation/__init__.py", "ark_test_isolation/guard.py", "ark_test_isolation/plugin.py",
                        "ark_test_isolation/_sitecustomize.py", "ark_test_isolation/selftest.py", "pytest.ini",
                        "scripts/run_tests_isolated.py")


def _canon_sha(data: dict[str, object]) -> str:
    """Digest canônico idêntico ao do executor (campo evidence_sha256); 'binding' é acrescentado depois."""
    blob = json.dumps({k: v for k, v in data.items() if k not in ("evidence_sha256", "binding")}, sort_keys=True,
                      ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _junit_counts(raw: bytes) -> dict[str, int] | None:
    import xml.etree.ElementTree as ET  # noqa: S405 - arquivo local gerado pelo executor, hash já conferido

    try:
        root = ET.fromstring(raw)  # noqa: S314
    except ET.ParseError:
        return None
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    if not suites:
        return None
    tests = sum(int(s.get("tests", 0)) for s in suites)
    failed = sum(int(s.get("failures", 0)) for s in suites)
    errors = sum(int(s.get("errors", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    return {"passed": tests - failed - errors - skipped, "failed": failed, "errors": errors, "skipped": skipped,
            "tests_total": tests}


def _executor_evidence_problems(root: Path, data: dict[str, object], log_path: Path | None) -> list[str]:
    """Campos fortes da evidência do executor oficial, RECALCULADOS (digest, contagens do junit, hashes da guarda)."""
    out: list[str] = []
    if data.get("schema_version") != 1:
        out.append("executor: schema_version desconhecido")
    if data.get("evidence_sha256") != _canon_sha(data):
        out.append("executor: digest canônico diverge (conteúdo adulterado ou manuscrito)")
    if data.get("isolation_valid") is not True:
        out.append("executor: isolation_valid != true")
    if data.get("pytest_exit_code") != 0 or data.get("invalid_reasons"):
        out.append("executor: pytest_exit_code != 0 ou invalid_reasons não vazio")
    if data.get("nested") is not False:
        out.append("executor: execução aninhada ou sem declaração de aninhamento")
    if data.get("dirty") is not False or data.get("provenance_complete") is not True:
        out.append("executor: árvore suja/proveniência incompleta (evidência não representa o commit)")
    if data.get("selection_narrowed") is not False:
        out.append("executor: seleção parcial (não é a suíte integral)")
    if data.get("suite") != "all":
        out.append(f"executor: suíte {data.get('suite')!r} != 'all' (exigida para release)")
    st, end = data.get("selftest"), data.get("handshake_end")
    if not isinstance(st, dict) or st.get("passed") is not True:
        out.append("executor: autoteste da proteção não comprovado")
    if (not isinstance(end, dict) or end.get("violations") != 0 or end.get("guard_blocks_at_end") is not True
            or end.get("guard_tampered")):
        out.append("executor: registro final da guarda ausente, com violações ou adulterada")
    guard = data.get("guard_files_sha256")
    if not isinstance(guard, dict) or set(EXECUTOR_GUARD_FILES) - set(guard):
        out.append("executor: guard_files_sha256 ausente/incompleto")
    else:
        for rel, want in sorted(guard.items()):
            f = root / rel
            try:
                have = hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            except OSError:
                have = None
            if want is None or have != want:
                out.append(f"executor: arquivo de guarda mudou/ausente desde a execução: {rel}")
    if log_path is not None and log_path.is_file():
        counts = _junit_counts(log_path.read_bytes())
        if counts is None:
            out.append("executor: junit ilegível")
        else:
            bad = [k for k, v in counts.items() if data.get(k) != v]
            if bad:
                out.append(f"executor: contagens divergem do junit recalculado: {bad}")
        if data.get("junit_sha256") != data.get("log_sha256"):
            out.append("executor: junit_sha256 != log_sha256")
    return out


def gate_full_suite(root: Path, evidence: Path) -> Gate:
    name = "full_suite"
    if not evidence.is_file():
        return Gate(name, FAIL, "evidência da suíte integral isolada ausente (fail-closed)")
    try:
        data = json.loads(evidence.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return Gate(name, FAIL, f"evidência ilegível: {exc}")
    if not isinstance(data, dict):
        return Gate(name, FAIL, "evidência não é objeto JSON")
    if data.get("tool") != "run_tests_isolated":
        return Gate(name, FAIL, "evidência legada/manuscrita recusada: exige tool == 'run_tests_isolated' "
                                "(gerada por scripts/run_tests_isolated.py --suite all)")
    problems: list[str] = []
    if data.get("exit_code") != 0:
        problems.append(f"exit_code={data.get('exit_code')!r}")
    for key in ("passed", "failed", "errors", "skipped"):
        if not isinstance(data.get(key), int):
            problems.append(f"contagem '{key}' ausente")
    if isinstance(data.get("passed"), int) and data["passed"] <= 0:
        problems.append("nenhum teste passou")
    for key in ("failed", "errors"):
        if isinstance(data.get(key), int) and data[key] > 0:
            problems.append(f"{key}={data[key]}")
    if data.get("isolated") is not True:
        problems.append("execução não declara isolamento ativo")
    problems.extend(_evidence_commit_problems(root, data.get("commit")))
    problems.extend(_evidence_tree_problems(root, data.get("commit"), data.get("tree")))
    log_ref = data.get("log")
    log_path = (evidence.parent / log_ref) if isinstance(log_ref, str) else None
    if log_path is None or not log_path.is_file():
        problems.append("log referenciado ausente")
    elif _sha256(log_path) != data.get("log_sha256"):
        problems.append("hash do log diverge")
    problems.extend(_executor_evidence_problems(root, data, log_path))
    if problems:
        return Gate(name, FAIL, "; ".join(problems))
    return Gate(name, PASS, f"passed={data['passed']} skipped={data['skipped']} (executor oficial, commit == HEAD)")


def _changed_dlls(root: Path, base: str | None) -> list[str] | None:
    """DLLs de plugin alteradas desde a base; None se a base não resolver."""
    if not base:
        return None
    ok = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"], cwd=root,
                        capture_output=True, text=True, check=False)
    if ok.returncode != 0:
        return None
    proc = subprocess.run(["git", "diff", "--name-only", base, "HEAD", "--", "plugin/*/bin/*.dll"], cwd=root,
                          capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return None
    return [p for p in proc.stdout.splitlines() if p.strip()]


def gate_plugin_builds(root: Path, build_dir: Path, manifest: Path, base: str | None) -> Gate:
    name = "plugin_builds"
    dlls = _changed_dlls(root, base)
    if dlls is None:
        from scripts.sync_plugin_versions import ALL_PLUGINS
        dlls = [f"plugin/{p.name}/bin/{p.name}.dll" for p in ALL_PLUGINS]
        scope = "base não resolve: exige todos os plugins"
    else:
        scope = f"{len(dlls)} DLL(s) alterada(s) desde {base}"
    if not dlls:
        return Gate(name, PASS, scope)
    try:
        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
        entries: dict[str, Any] = manifest_data["artifacts"]
    except (OSError, json.JSONDecodeError, KeyError):
        return Gate(name, FAIL, "manifesto ausente/ilegível: não há hash para comparar a DLL")
    results: dict[str, tuple[float, dict[str, Any]]] = {}
    for rp in build_dir.glob("*.result.json") if build_dir.is_dir() else []:
        try:
            data = json.loads(rp.read_text(encoding="utf-8-sig"))
            results.setdefault(data["plugin"], (0.0, {}))
            if rp.stat().st_mtime >= results[data["plugin"]][0]:
                results[data["plugin"]] = (rp.stat().st_mtime, data)
        except (OSError, json.JSONDecodeError, KeyError):
            continue
    problems: list[str] = []
    for rel in dlls:
        plugin = rel.split("/")[1]
        found = results.get(plugin)
        dll = root / rel
        if found is None:
            problems.append(f"{plugin}: sem result.json de build")
            continue
        data = found[1]
        if data.get("exit_code") != 0:
            problems.append(f"{plugin}: exit_code={data.get('exit_code')!r}")
        if not dll.is_file():
            problems.append(f"{plugin}: DLL ausente")
            continue
        try:
            started = datetime.fromisoformat(str(data["started_at"])).timestamp()
        except (KeyError, ValueError):
            problems.append(f"{plugin}: started_at ausente/inválido")
            continue
        if dll.stat().st_mtime + 2 < started:
            problems.append(f"{plugin}: DLL anterior ao build (DLL pré-existente não é evidência)")
        entry = entries.get(rel)
        if entry is None or entry.get("sha256") != _sha256(dll):
            problems.append(f"{plugin}: hash da DLL diverge do manifesto")
    if problems:
        return Gate(name, FAIL, "; ".join(problems))
    return Gate(name, PASS, scope)


def gate_manifest(root: Path, manifest: Path, scripts_dir: Path) -> Gate:
    if not manifest.is_file():
        return Gate("manifest", FAIL, "manifesto de release ausente (fail-closed)")
    return run_script("manifest", scripts_dir, "release_manifest.py",
                      ["--root", str(root), "verify", "--manifest", str(manifest)], root)


REMOTE_PROOF_FLAGS = {"offline": ["--offline"], "local": [], "network": ["--allow-network-remote"]}


def run_gates(root: Path, scripts_dir: Path, mode: str, base: str, suite_evidence: Path,
              build_dir: Path, manifest: Path, remote_proof: str = "offline",
              anchor_ref: str | None = None, anchor_file: str | None = None) -> list[Gate]:
    r = str(root)  # TODOS os gates avaliam o MESMO repositório (--root), nunca o repositório do próprio script
    vargs = ["--root", r, "verify", "--canary", "--executing-scripts-dir", str(scripts_dir),
             "--evidence", str(suite_evidence)]
    if anchor_ref:
        vargs += ["--anchor-ref", anchor_ref]
    if anchor_file:
        vargs += ["--anchor-file", anchor_file]
    if mode == "release":
        vargs += ["--require-anchor", "--strict"]
    gates: list[Gate] = [
        run_script("validators", scripts_dir, "validator_integrity.py", vargs, root),
        run_script("continuity", scripts_dir, "check_release_continuity.py",
                   ["--mode", "release" if mode == "release" else "ci", "--repo", r, *REMOTE_PROOF_FLAGS[remote_proof]], root),
        run_script("secrets", scripts_dir, "check_secrets.py", (["--all"] if mode == "release" else []) + ["--repo", r], root),
        run_script("test_integrity", scripts_dir, "check_test_integrity.py",
                   ["--root", r, "--base", base, "--worktree"], root),
        run_script("changelog", scripts_dir, "check_changelog_evidence.py", ["--root", r, "--release"], root),
        run_script("static_baseline", scripts_dir, "static_analysis_baseline.py", ["--root", r, "compare"], root),
        run_script("strict_zero", scripts_dir, "static_analysis_baseline.py", ["--root", r, "strict-zero"], root),
        gate_full_suite(root, suite_evidence),
        gate_plugin_builds(root, build_dir, manifest, base),
        gate_manifest(root, manifest, scripts_dir),
    ]
    if mode == "prepare":
        for g in gates:
            if g.name in PREPARE_NONBLOCKING and g.status != PASS:
                g.blocking = False
                g.status = PENDING
    return gates


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--scripts-dir", default=str(SCRIPT_DIR))
    parser.add_argument("--mode", choices=("release", "prepare"), default="release")
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--suite-evidence", default=".local/evidence/full_suite_result.json")
    parser.add_argument("--build-dir", default=".local/build-logs")
    parser.add_argument("--manifest", default=".local/release/release_manifest.json")
    parser.add_argument("--state-out", help="grava o estado dos gates (JSON) para o manifesto")
    parser.add_argument("--remote-proof", choices=tuple(REMOTE_PROOF_FLAGS), default="offline",
                        help="offline (padrão, sem acesso ao remoto: release bloqueia), local (só remoto em caminho local) "
                             "ou network (exige autorização expressa do operador)")
    parser.add_argument("--anchor-ref", help="ref Git da âncora de confiança dos validadores (refs/trust/validators/<id>)")
    parser.add_argument("--anchor-file", help="arquivo externo protegido com a âncora dos validadores")
    parser.add_argument("--list-gates", action="store_true", help="imprime os gates (JSON) e sai; usado pela verificação de integridade")
    args = parser.parse_args(argv)
    if args.list_gates:
        print(json.dumps({"gates": list(GATE_NAMES), "prepare_nonblocking": sorted(PREPARE_NONBLOCKING)}))
        return 0
    root = Path(args.root).resolve()

    def rel(p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else root / path

    gates = run_gates(root, Path(args.scripts_dir).resolve(), args.mode, args.base, rel(args.suite_evidence),
                      rel(args.build_dir), rel(args.manifest),
                      args.remote_proof, args.anchor_ref, args.anchor_file)
    print(f"Gates de release (modo {args.mode}):")
    for g in gates:
        print(f"  [{g.status:8}] {g.name}: {g.detail}")
    blocked = [g for g in gates if g.blocking and g.status != PASS]
    if args.state_out:
        Path(args.state_out).write_text(json.dumps(
            {"mode": args.mode, "gates": [g.__dict__ for g in gates]}, indent=1, ensure_ascii=False) + "\n",
            encoding="utf-8")
    if blocked:
        print(f"BLOQUEIO: {len(blocked)} gate(s) sem evidência suficiente: "
              + ", ".join(g.name for g in blocked), file=sys.stderr)
        return 1
    if args.mode == "prepare":
        print("OK (prepare): gates anteriores ao build passaram; commit/push/tag exigem --mode release.")
    else:
        print("OK: todos os gates passaram")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _reconf = getattr(_stream, "reconfigure", None)
        if callable(_reconf):
            _reconf(encoding="utf-8", errors="replace")
    sys.exit(main())
