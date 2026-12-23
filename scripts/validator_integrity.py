#!/usr/bin/env python3
"""Integridade dos VALIDADORES e cadeia de confianca das evidencias (fail-closed, somente local).

Problema: um agente que altera um validador (ex.: faz-lo sempre retornar 0) tambem pode alterar o manifesto de
hashes. Por isso a verificacao usa uma RAIZ DE CONFIANCA independente da arvore avaliada:

  * ancora = SHA-256 do manifesto, guardada em uma ref Git (``refs/trust/validators/<id>``, lida do banco de
    objetos em .git, NUNCA da arvore de trabalho) e/ou em arquivo externo protegido (``--anchor-file``,
    fora da raiz do repositorio);
  * toda mudanca legitima de um arquivo critico exige uma entrada em ``docs/audits/protection_change_register.json``
    (autor, revisor != autor, hash do diff revisado, commit, justificativa) encadeando o hash do manifesto
    anterior -> novo. A ancora so e renovada (``anchor-create``) apos essa revisao.

LIMITES (nao ha inviolabilidade): quem puder alterar a ref de ancora / o arquivo externo E a arvore consegue
forjar tudo; a "revisao independente" e AUTODECLARADA no registro local (nenhum script prova que outra pessoa
revisou). A protecao remota (GitHub: rulesets, CODEOWNERS, revisao obrigatoria, protecao da ref) esta PENDENTE.

Subcomandos:
  generate         grava o manifesto (inventario SHA-256 dos arquivos criticos)
  verify           verifica arvore x manifesto x ancora x registro (+ canario, + evidencias)
  anchor-create    grava a ancora (ref Git ou arquivo) para o manifesto atual
  register-add     acrescenta entrada ao registro de alteracoes (calcula o hash do diff)
  bind-evidence    vincula uma evidencia (.json) ao commit/arvore/validadores
  hooks-status     detecta hooks .githooks ausentes/desativados (core.hooksPath) nesta worktree
Saida: 0 = integro; 1 = BLOQUEADO; 2 = erro de uso (tambem bloqueia).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_REL = "docs/audits/validator_integrity_manifest.json"
REGISTER_REL = "docs/audits/protection_change_register.json"
ANCHOR_REF_PREFIX = "refs/trust/validators/"
SCHEMA = 1
VOLATILE_KEYS = ("generated_at", "generated_from_commit")

# Padroes (relativos a raiz) dos arquivos criticos de validacao. O manifesto e o registro NAO se incluem
# (o manifesto e ancorado por hash; o registro e append-only verificado contra a ancora).
CRITICAL_PATTERNS: tuple[str, ...] = (
    "scripts/check_release_gates.py", "scripts/check_release_continuity.py", "scripts/check_secrets.py",
    "scripts/check_test_integrity.py", "scripts/check_changelog_evidence.py",
    "scripts/static_analysis_baseline.py", "scripts/release_manifest.py", "scripts/agent_task_registry.py",
    "scripts/validator_integrity.py", "scripts/run_tests_isolated.py", "scripts/run_plugin_build.ps1",
    "scripts/install_git_hooks.ps1", "scripts/check_plugin_release_gate.py", "_release.ps1",
    ".githooks/*", "ark_test_isolation/*.py", "ark_test_isolation/**/*.py", "pytest.ini",
    "docs/audits/static_baseline/config/*", "docs/audits/static_baseline/baseline*.json",
    "docs/audits/changelog_baseline.json", "docs/audits/continuity_known_exceptions.json",
    "docs/audits/test_change_justifications.json", "docs/audits/operator_acceptances.json",
    ".github/workflows/*", ".vscode/tasks.json",
    "AGENTS.md",
)
# Validadores executaveis checados pelo canario (argumento invalido => argparse deve sair != 0).
CANARY_SCRIPTS: tuple[str, ...] = (
    "scripts/check_release_gates.py", "scripts/check_release_continuity.py", "scripts/check_secrets.py",
    "scripts/check_test_integrity.py", "scripts/check_changelog_evidence.py",
    "scripts/static_analysis_baseline.py", "scripts/release_manifest.py", "scripts/agent_task_registry.py",
    "scripts/validator_integrity.py", "scripts/run_tests_isolated.py",
)
REQUIRED_GATES: tuple[str, ...] = (
    "validators", "continuity", "secrets", "test_integrity", "changelog", "static_baseline", "strict_zero",
    "full_suite", "plugin_builds", "manifest",
)
ALLOWED_PREPARE_NONBLOCKING = ("strict_zero", "plugin_builds", "manifest")
RELEASE_METADATA = ("src/version.py", "version.json", "setup.iss", "CHANGELOG.md",
                    "plugin/*/configs/PluginInfo.json", "plugin/*/bin/PluginInfo.json")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class IntegrityError(Exception):
    """Falha fechada: nao foi possivel obter/validar a evidencia."""


class Report:
    """Achados (todos bloqueiam, exceto 'warn')."""

    def __init__(self) -> None:
        self.findings: list[tuple[str, str, str]] = []  # (severidade, codigo, mensagem)
        self.ok_checks: list[str] = []

    def block(self, code: str, msg: str) -> None:
        self.findings.append(("block", code, msg))

    def warn(self, code: str, msg: str) -> None:
        self.findings.append(("warn", code, msg))

    @property
    def blocked(self) -> bool:
        return any(sev == "block" for sev, _, _ in self.findings)


# --------------------------------------------------------------------------- utilitarios
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_norm(path: Path) -> str:
    """SHA-256 com CRLF normalizado para LF (mesmo criterio de scripts/run_tests_isolated.py: guard_hashes).

    Necessario porque a arvore de trabalho no Windows costuma ter CRLF (autocrlf) e o blob Git tem LF: o hash cru
    faria o manifesto/evidencia divergirem entre checkouts e invalidaria TODA evidencia real do executor."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def canonical_hash(data: dict[str, Any]) -> str:
    """Hash do manifesto sem campos volateis (data de geracao)."""
    clean = {k: v for k, v in data.items() if k not in VOLATILE_KEYS}
    return hashlib.sha256(json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def git(root: Path, *args: str, check: bool = True, stdin: Optional[bytes] = None) -> subprocess.CompletedProcess[bytes]:
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, input=stdin, env=env,
                              timeout=300, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise IntegrityError(f"git {' '.join(args)}: {exc}") from exc
    if check and proc.returncode != 0:
        raise IntegrityError(f"git {' '.join(args)} falhou: {proc.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return proc


def git_text(root: Path, *args: str) -> str:
    return git(root, *args).stdout.decode("utf-8", "replace").strip()


def list_critical_files(root: Path) -> list[str]:
    """Arquivos existentes na arvore (nao so rastreados) que casam com os padroes criticos."""
    found: set[str] = set()
    for pattern in CRITICAL_PATTERNS:
        if "*" not in pattern and "?" not in pattern:
            if (root / pattern).is_file():
                found.add(pattern)
            continue
        base = pattern.split("*", 1)[0].rsplit("/", 1)[0] if "/" in pattern.split("*", 1)[0] else "."
        start = root / base
        if not start.is_dir():
            continue
        for p in start.rglob("*"):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            rel = p.relative_to(root).as_posix()
            if fnmatch.fnmatchcase(rel, pattern):
                found.add(rel)
    return sorted(found)


def build_manifest(root: Path) -> dict[str, Any]:
    files = {}
    for rel in list_critical_files(root):
        p = root / rel
        files[rel] = {"sha256": sha256_norm(p), "size": p.stat().st_size}
    head = git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).stdout.decode().strip()
    return {
        "schema": SCHEMA,
        "note": ("Inventario SHA-256 dos arquivos criticos de validacao. So tem valor se o hash deste manifesto "
                 "estiver ANCORADO fora da arvore (ref refs/trust/validators/<id> ou arquivo externo). "
                 "Protecao local nao e inviolavel; ver docs/audits/RELEASE_GATES.md."),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generated_from_commit": head or None,
        "critical_patterns": list(CRITICAL_PATTERNS),
        "required_gates": list(REQUIRED_GATES),
        "prepare_nonblocking": list(ALLOWED_PREPARE_NONBLOCKING),
        "files": files,
    }


# --------------------------------------------------------------------------- ancora
def read_anchor_ref(root: Path, ref: str) -> dict[str, Any]:
    """Le a ancora do banco de objetos Git (nunca da arvore de trabalho)."""
    if not ref.startswith(ANCHOR_REF_PREFIX):
        raise IntegrityError(f"ref de ancora deve comecar com {ANCHOR_REF_PREFIX}")
    kind = git(root, "cat-file", "-t", ref, check=False)
    if kind.returncode != 0:
        raise IntegrityError(f"ref de ancora ausente: {ref}")
    t = kind.stdout.decode().strip()
    if t == "blob":
        raw = git(root, "cat-file", "blob", ref).stdout
    elif t == "commit":
        raw = git(root, "show", f"{ref}:anchor.json").stdout
    else:
        raise IntegrityError(f"ref de ancora aponta para objeto inesperado ({t})")
    return _parse_anchor(raw)


def read_anchor_file(root: Path, path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise IntegrityError(f"arquivo de ancora ausente: {path}")
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        pass  # fora da raiz: correto
    else:
        raise IntegrityError("arquivo de ancora dentro da arvore avaliada nao e independente (guarde-o fora do repositorio)")
    return _parse_anchor(path.read_bytes())


def _parse_anchor(raw: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise IntegrityError(f"ancora ilegivel: {exc}") from exc
    if (not isinstance(data, dict) or data.get("schema") != SCHEMA
            or not HEX64.match(str(data.get("manifest_sha256", "")))
            or not isinstance(data.get("register_entry_count"), int)
            or not HEX64.match(str(data.get("register_prefix_sha256", "")))):
        raise IntegrityError("ancora com formato invalido/incompleta")
    return data


def register_prefix_hash(entries: list[Any], count: int) -> str:
    return hashlib.sha256(json.dumps(entries[:count], sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def load_register(root: Path) -> list[dict[str, Any]]:
    path = root / REGISTER_REL
    if not path.is_file():
        raise IntegrityError(f"registro de alteracoes ausente: {REGISTER_REL}")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise IntegrityError(f"registro de alteracoes ilegivel: {exc}") from exc
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise IntegrityError("registro de alteracoes com formato invalido (esperado {'entries': [..]})")
    return entries


def make_anchor(root: Path, manifest: dict[str, Any], anchor_id: str) -> dict[str, Any]:
    entries = load_register(root)
    return {
        "schema": SCHEMA, "id": anchor_id,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "manifest_sha256": canonical_hash(manifest),
        "register_entry_count": len(entries),
        "register_prefix_sha256": register_prefix_hash(entries, len(entries)),
        "note": ("Raiz de confianca local. Reflete o manifesto no momento da criacao; alteracoes posteriores "
                 "exigem entrada revisada em protection_change_register.json e nova ancora."),
    }


# --------------------------------------------------------------------------- registro
REQUIRED_ENTRY_KEYS = ("id", "date", "author", "reviewer", "base_commit", "commit", "files", "diff_sha256",
                       "justification", "manifest_sha256_before", "manifest_sha256_after", "review_kind")


EMPTY_DIFF_SHA256 = hashlib.sha256(b"").hexdigest()


def diff_hash(root: Path, base_commit: str, commit: str, files: list[str]) -> str:
    """Hash do diff dos arquivos revisados entre base_commit e commit (ou a arvore de trabalho se PENDING)."""
    args = ["-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "diff", "--binary", "--no-ext-diff",
            "--no-textconv", base_commit]
    if commit != "PENDING":
        args.append(commit)
    args += ["--", *sorted(files)]
    return hashlib.sha256(git(root, *args).stdout).hexdigest()


def check_register(root: Path, rep: Report, anchor: Optional[dict[str, Any]], manifest_hash: str, strict: bool) -> None:
    try:
        entries = load_register(root)
    except IntegrityError as exc:
        rep.block("VI-R01", str(exc))
        return
    problems = 0
    for i, e in enumerate(entries):
        miss = [k for k in REQUIRED_ENTRY_KEYS if not e.get(k)]
        if miss:
            rep.block("VI-R02", f"registro[{i}] incompleto: faltam {miss}")
            problems += 1
            continue
        if str(e["author"]).strip().lower() == str(e["reviewer"]).strip().lower():
            rep.block("VI-R03", f"registro[{i}] ({e['id']}): revisor == autor (revisao independente exigida; e AUTODECLARADA)")
            problems += 1
        if not isinstance(e["files"], list) or not all(isinstance(f, str) for f in e["files"]):
            rep.block("VI-R02", f"registro[{i}] files invalido")
            problems += 1
            continue
        pending = e["commit"] == "PENDING"
        if pending and (strict or i != len(entries) - 1):
            rep.block("VI-R04", f"registro[{i}] ({e['id']}): commit PENDING (so tolerado na ultima entrada fora de --strict)")
            problems += 1
            continue
        try:
            if not pending and not (SHA_RE.match(str(e["commit"])) and git(root, "cat-file", "-e", f"{e['commit']}^{{commit}}", check=False).returncode == 0):
                rep.block("VI-R05", f"registro[{i}] ({e['id']}): commit inexistente neste repositorio")
                problems += 1
                continue
            if git(root, "cat-file", "-e", f"{e['base_commit']}^{{commit}}", check=False).returncode != 0:
                rep.block("VI-R05", f"registro[{i}] ({e['id']}): base_commit inexistente")
                problems += 1
                continue
            real = diff_hash(root, e["base_commit"], e["commit"], e["files"])
        except IntegrityError as exc:
            rep.block("VI-R05", f"registro[{i}] ({e['id']}): {exc}")
            problems += 1
            continue
        if real != e["diff_sha256"]:
            rep.block("VI-R06", f"registro[{i}] ({e['id']}): hash do diff revisado nao confere com o diff real "
                                "(entrada nao descreve a alteracao efetiva)")
            problems += 1
    if anchor is None:
        if not problems:
            rep.ok_checks.append("register:format")
        return
    n = anchor["register_entry_count"]
    if len(entries) < n or register_prefix_hash(entries, n) != anchor["register_prefix_sha256"]:
        rep.block("VI-R07", "registro de alteracoes foi reescrito/encurtado em relacao a ancora (append-only violado)")
        return
    # cadeia: ancora -> entradas novas -> manifesto atual
    h = anchor["manifest_sha256"]
    for i, e in enumerate(entries[n:], start=n):
        if e.get("manifest_sha256_before") != h:
            rep.block("VI-R08", f"registro[{i}] nao encadeia com o manifesto anterior (esperado {h[:12]}...)")
            return
        h = str(e.get("manifest_sha256_after"))
    if h != manifest_hash:
        rep.block("VI-A02", "o manifesto atual NAO e alcancavel a partir da ancora pelo registro de alteracoes revisadas "
                            "(alteracao de arquivo critico nao registrada/revisada)")
        return
    unanchored = len(entries) - n
    if unanchored:
        msg = (f"{unanchored} alteracao(oes) registrada(s) e revisada(s) (autodeclarado) ainda nao refletida(s) na ancora; "
               "renove a ancora (anchor-create) apos a revisao humana")
        (rep.block if strict else rep.warn)("VI-A03", msg)
    if not problems:
        rep.ok_checks.append("register:chain")


# --------------------------------------------------------------------------- verificacoes
def _stub_reason(path: Path) -> Optional[str]:
    """Heuristica: validador esvaziado/forcado a sucesso. NAO e prova (so complementa o hash e o canario)."""
    import ast
    try:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    except (OSError, SyntaxError, ValueError) as exc:
        return f"nao analisavel ({type(exc).__name__})"
    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    stmts = sum(isinstance(n, ast.stmt) for n in ast.walk(tree))
    if stmts < 25 and len(funcs) <= 2:
        return f"quase vazio ({stmts} instrucoes, {len(funcs)} funcoes)"
    for node in tree.body:  # saida incondicional de sucesso no nivel de modulo
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            f = node.value.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            if name in ("exit", "_exit") and node.value.args and isinstance(node.value.args[0], ast.Constant) and node.value.args[0].value == 0:
                return "saida incondicional exit(0) no nivel de modulo"
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and getattr(node.exc.func, "id", "") == "SystemExit":
            return "raise SystemExit no nivel de modulo"
    return None


def check_tree_vs_manifest(root: Path, manifest: dict[str, Any], rep: Report, scripts_dir: Optional[Path]) -> None:
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        rep.block("VI-M02", "manifesto sem inventario de arquivos")
        return
    bad = 0
    for rel, meta in sorted(files.items()):
        p = root / rel
        if not p.is_file():
            rep.block("VI-F01", f"validador/arquivo critico REMOVIDO: {rel}")
            bad += 1
            continue
        if not isinstance(meta, dict) or sha256_norm(p) != meta.get("sha256"):
            rep.block("VI-F02", f"arquivo critico ALTERADO desde o manifesto: {rel}")
            bad += 1
        if rel.startswith("scripts/") and rel.endswith(".py"):
            reason = _stub_reason(p)
            if reason:
                rep.block("VI-F03", f"validador suspeito de esvaziamento ({reason}): {rel}")
                bad += 1
    current = set(list_critical_files(root))
    for rel in sorted(current - set(files)):
        rep.block("VI-F04", f"arquivo critico NOVO fora do manifesto (alteracao nao revisada): {rel}")
        bad += 1
    if scripts_dir is not None and scripts_dir.resolve() != (root / "scripts").resolve():
        for rel in sorted(files):
            if rel.startswith("scripts/"):
                alt = scripts_dir / rel.split("/", 1)[1]
                if not alt.is_file() or sha256_norm(alt) != files[rel].get("sha256"):
                    rep.block("VI-F05", f"o validador EXECUTADO ({alt}) difere do avaliado no repositorio: {rel}")
                    bad += 1
    if not bad:
        rep.ok_checks.append(f"tree:{len(files)} arquivos criticos conferem")


def check_canary(root: Path, manifest: dict[str, Any], rep: Report) -> None:
    """Um validador real rejeita argumento invalido (argparse => exit 2). Um 'exit 0' fixo nao rejeita."""
    bad = 0
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    for rel in CANARY_SCRIPTS:
        if rel not in manifest.get("files", {}):
            continue
        p = root / rel
        if not p.is_file():
            continue
        try:
            proc = subprocess.run([sys.executable, str(p), "--__canario_integridade_argumento_invalido__"],
                                  cwd=root, capture_output=True, text=True, timeout=60, env=env, check=False,
                                  stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            rep.block("VI-C01", f"canario nao executou {rel}: {exc}")
            bad += 1
            continue
        if proc.returncode == 0:
            rep.block("VI-C01", f"canario: {rel} aceitou argumento invalido com exit 0 (validador substituido por sucesso fixo?)")
            bad += 1
    if not bad:
        rep.ok_checks.append("canary")


def check_gates_listing(root: Path, manifest: dict[str, Any], rep: Report) -> None:
    """Gate obrigatorio desativado: o orquestrador deve listar exatamente os gates exigidos pelo manifesto."""
    p = root / "scripts/check_release_gates.py"
    if not p.is_file():
        return
    try:
        proc = subprocess.run([sys.executable, str(p), "--list-gates"], cwd=root, capture_output=True, text=True,
                              timeout=60, check=False, stdin=subprocess.DEVNULL)
        listing = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        rep.block("VI-G01", "orquestrador nao lista seus gates (--list-gates): impossivel provar que nenhum foi desativado")
        return
    req = manifest.get("required_gates") or []
    got = listing.get("gates") if isinstance(listing, dict) else None
    if not isinstance(got, list) or sorted(got) != sorted(req):
        missing = sorted(set(req) - set(got or []))
        extra = sorted(set(got or []) - set(req))
        rep.block("VI-G02", f"gates do orquestrador divergem do manifesto (ausentes {missing}, extras {extra})")
        return
    nb = set(listing.get("prepare_nonblocking") or [])
    if not nb <= set(manifest.get("prepare_nonblocking") or []):
        rep.block("VI-G03", f"gates nao bloqueantes em prepare ampliados indevidamente: {sorted(nb - set(manifest.get('prepare_nonblocking') or []))}")
        return
    rep.ok_checks.append("gates:lista exigida presente")


REQUIRED_HOOKS = ("pre-commit", "pre-push")


def hooks_status(root: Path, manifest: Optional[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Estado local dos hooks versionados (.githooks). Ausencia/desativacao e DETECTADA, nao impedida.

    core.hooksPath relativo e resolvido contra a RAIZ DE CADA WORKTREE (o hook so roda se o diretorio existir na
    worktree em questao); a config e do repositorio comum e vale para todas as worktrees (salvo
    extensions.worktreeConfig). Retorna lista (severidade, codigo, mensagem)."""
    out: list[tuple[str, str, str]] = []
    top = Path(git_text(root, "rev-parse", "--show-toplevel"))
    hp = git(root, "config", "--get", "core.hooksPath", check=False).stdout.decode().strip()
    if not hp:
        return [("block", "VI-H01", "core.hooksPath nao configurado: hooks versionados NAO estao ativos neste repositorio")]
    hooks_dir = Path(hp) if Path(hp).is_absolute() else top / hp
    if hp.replace("\\", "/").rstrip("/") != ".githooks":
        out.append(("block", "VI-H02", f"core.hooksPath='{hp}' nao e '.githooks' (hooks do ARKLAND desativados/substituidos)"))
    for name in REQUIRED_HOOKS:
        f = hooks_dir / name
        if not f.is_file():
            out.append(("block", "VI-H03", f"hook ausente nesta worktree: {f}"))
            continue
        want = (manifest or {}).get("files", {}).get(f".githooks/{name}", {}).get("sha256")
        if want and sha256_norm(f) != want:
            out.append(("block", "VI-H04", f"hook {name} difere do manifesto (alterado/desativado)"))
    if not out:
        out.append(("ok", "VI-H00", f"hooks ativos ({hp}) e conferem com o manifesto"))
    return out


def head_info(root: Path) -> tuple[str, str]:
    return git_text(root, "rev-parse", "--verify", "HEAD"), git_text(root, "rev-parse", "--verify", "HEAD^{tree}")


def files_changed_between(root: Path, a: str, b: str) -> list[str]:
    return [x for x in git_text(root, "diff", "--name-only", a, b).splitlines() if x]


# --------------------------------------------------------------------------- evidencias
def bind_evidence(root: Path, evidence: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """Acrescenta o bloco ``binding`` (commit, arvore, hash dos validadores) a uma evidencia JSON."""
    data = json.loads(evidence.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise IntegrityError("evidencia nao e um objeto JSON")
    commit, tree = head_info(root)
    data["binding"] = {"commit": commit, "tree": tree, "validators_manifest_sha256": canonical_hash(manifest),
                       "bound_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    evidence.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return data


_PYTEST_SUMMARY = re.compile(r"(\d+)\s+(passed|failed|skipped|errors?|xfailed|xpassed)")


def _log_counts(text: str) -> Optional[dict[str, int]]:
    lines = [ln for ln in text.splitlines() if re.search(r"\b\d+\s+(passed|failed|error|errors)\b", ln) and " in " in ln]
    if not lines:
        return None
    counts: dict[str, int] = {}
    for n, kind in _PYTEST_SUMMARY.findall(lines[-1]):
        counts["errors" if kind.startswith("error") else kind] = int(n)
    return counts


def _executor_canon_sha(d: dict[str, Any]) -> str:
    """Mesmo digest canonico gravado por scripts/run_tests_isolated.py (campo evidence_sha256)."""
    blob = json.dumps({k: v for k, v in d.items() if k not in ("evidence_sha256", "binding")}, sort_keys=True,
                      ensure_ascii=True, separators=(",", ":"))  # 'binding' e acrescentado depois, por bind-evidence
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


EXECUTOR_GUARD_FILES = ("ark_test_isolation/__init__.py", "ark_test_isolation/guard.py", "ark_test_isolation/plugin.py",
                        "ark_test_isolation/_sitecustomize.py", "ark_test_isolation/selftest.py", "pytest.ini",
                        "scripts/run_tests_isolated.py")


def check_executor_evidence(root: Path, evidence: Path, data: dict[str, Any], manifest_hash: str, rep: Report,
                            require_binding: bool) -> None:
    """Evidencia gravada pelo executor oficial (tool == run_tests_isolated). O executor NAO grava contagens de
    testes: a confianca vem de exit_code/isolamento/digest/hashes da guarda/commit+arvore (limitacao registrada)."""
    label = evidence.name
    n0 = len([f for f in rep.findings if f[0] == "block"])
    if data.get("schema_version") != 1:
        rep.block("VI-E02", f"evidencia {label}: schema_version desconhecido")
    if data.get("isolation_valid") is not True:
        rep.block("VI-E03", f"evidencia {label}: isolamento NAO comprovado/invalidado ({data.get('invalid_reasons')})")
    if data.get("exit_code") != 0 or data.get("pytest_exit_code") != 0:
        rep.block("VI-E04", f"evidencia {label}: exit_code={data.get('exit_code')!r} pytest_exit_code={data.get('pytest_exit_code')!r}")
    if data.get("invalid_reasons"):
        rep.block("VI-E04", f"evidencia {label}: invalid_reasons nao vazio")
    if data.get("suite") not in ("tests", "arkshop", "all"):
        rep.block("VI-E02", f"evidencia {label}: suite invalida ({data.get('suite')!r})")
    elif data.get("suite") != "all":
        rep.warn("VI-E10", f"evidencia {label}: cobre somente a suite '{data['suite']}' (exija 'all' para release)")
    if data.get("selection_narrowed"):
        rep.block("VI-E04", f"evidencia {label}: selecao de testes reduzida pelo usuario")
    if data.get("evidence_sha256") != _executor_canon_sha(data):
        rep.block("VI-E05", f"evidencia {label}: digest canonico diverge (conteudo adulterado)")
    if not data.get("provenance_complete") or data.get("dirty") is not False:
        rep.block("VI-E09", f"evidencia {label}: arvore suja ou proveniencia incompleta na execucao (nao vinculavel a um commit)")
    guard = data.get("guard_files_sha256")
    if not isinstance(guard, dict) or not guard:
        rep.block("VI-E02", f"evidencia {label}: guard_files_sha256 ausente")
    elif set(EXECUTOR_GUARD_FILES) - set(guard):
        rep.block("VI-E02", f"evidencia {label}: guard_files_sha256 incompleto (faltam {sorted(set(EXECUTOR_GUARD_FILES) - set(guard))})")
    else:
        for rel, want in sorted(guard.items()):
            f = root / rel
            if want is None or not f.is_file() or sha256_norm(f) != want:
                rep.block("VI-E08", f"evidencia {label} INVALIDADA: arquivo de guarda/executor mudou desde a execucao: {rel}")
    commit, tree = head_info(root)
    ev_commit = str(data.get("commit"))
    if ev_commit != commit or data.get("tree") != tree:
        anc = git(root, "merge-base", "--is-ancestor", ev_commit, "HEAD", check=False).returncode == 0 if SHA_RE.match(ev_commit) else False
        extra = [f for f in files_changed_between(root, ev_commit, "HEAD")
                 if not any(fnmatch.fnmatchcase(f, pat) for pat in RELEASE_METADATA)] if anc else ["?"]
        if not anc or extra:
            rep.block("VI-E09", f"evidencia {label} de OUTRO commit/arvore (nao e HEAD; ancestral so com metadados de release): {extra[:3]}")
    binding = data.get("binding")
    if not isinstance(binding, dict):
        (rep.block if require_binding else rep.warn)("VI-E07", f"evidencia {label} sem vinculo (binding) aos validadores")
    elif binding.get("validators_manifest_sha256") != manifest_hash:
        rep.block("VI-E08", f"evidencia {label} INVALIDADA: os validadores mudaram depois dela")
    if len([f for f in rep.findings if f[0] == "block"]) == n0:
        rep.ok_checks.append(f"evidence(executor):{label}")


def check_evidence(root: Path, evidence: Path, manifest_hash: str, rep: Report, require_binding: bool = True) -> None:
    label = evidence.name
    try:
        data = json.loads(evidence.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        rep.block("VI-E01", f"evidencia {label} ausente/ilegivel: {exc}")
        return
    if not isinstance(data, dict):
        rep.block("VI-E01", f"evidencia {label} nao e objeto JSON")
        return
    if data.get("tool") == "run_tests_isolated":
        check_executor_evidence(root, evidence, data, manifest_hash, rep, require_binding)
        return
    # schema e coerencia (resultados fabricados)
    ints = ("passed", "failed", "errors", "skipped")
    miss = [k for k in ("exit_code", *ints, "isolated", "commit", "log", "log_sha256") if k not in data]
    if miss:
        rep.block("VI-E02", f"evidencia {label} incompleta: faltam {miss}")
        return
    if not all(isinstance(data[k], int) and not isinstance(data[k], bool) and data[k] >= 0 for k in ints) or not isinstance(data["exit_code"], int):
        rep.block("VI-E02", f"evidencia {label}: contagens/exit_code com tipo/valor invalido")
        return
    if data["isolated"] is not True:
        rep.block("VI-E03", f"evidencia {label}: execucao sem isolamento declarado")
    if data["exit_code"] == 0 and (data["failed"] > 0 or data["errors"] > 0):
        rep.block("VI-E04", f"evidencia {label} incoerente: exit_code 0 com failed/errors > 0 (resultado fabricado?)")
    if data["exit_code"] != 0:
        rep.block("VI-E04", f"evidencia {label}: exit_code={data['exit_code']}")
    if data["passed"] <= 0:
        rep.block("VI-E04", f"evidencia {label}: nenhum teste passou")
    log = evidence.parent / str(data["log"])
    if not log.is_file():
        rep.block("VI-E05", f"evidencia {label}: log referenciado ausente")
    elif sha256_file(log) != data["log_sha256"]:
        rep.block("VI-E05", f"evidencia {label}: hash do log diverge (log adulterado/substituido)")
    else:
        counts = _log_counts(log.read_text(encoding="utf-8", errors="replace"))
        if counts is None:
            rep.block("VI-E06", f"evidencia {label}: log sem resumo pytest verificavel (impossivel cruzar contagens)")
        else:
            for k in ints:
                if counts.get(k, 0) != data[k]:
                    rep.block("VI-E06", f"evidencia {label}: contagem '{k}'={data[k]} nao confere com o log ({counts.get(k, 0)})")
    binding = data.get("binding")
    if not isinstance(binding, dict):
        (rep.block if require_binding else rep.warn)("VI-E07", f"evidencia {label} sem vinculo (binding) a commit/arvore/validadores")
        return
    commit, tree = head_info(root)
    if binding.get("validators_manifest_sha256") != manifest_hash:
        rep.block("VI-E08", f"evidencia {label} INVALIDADA: os validadores mudaram depois dela (hash do manifesto diverge)")
    if binding.get("commit") != data["commit"]:
        rep.block("VI-E09", f"evidencia {label}: commit do vinculo != commit declarado")
    if binding.get("tree") == tree and binding.get("commit") == commit:
        pass
    else:
        b = str(binding.get("commit"))
        anc = git(root, "merge-base", "--is-ancestor", b, "HEAD", check=False).returncode == 0 if SHA_RE.match(b) else False
        if not anc:
            rep.block("VI-E09", f"evidencia {label} de OUTRO commit (nao e HEAD nem ancestral): reaproveitamento recusado")
        else:
            extra = [f for f in files_changed_between(root, b, "HEAD")
                     if not any(fnmatch.fnmatchcase(f, pat) for pat in RELEASE_METADATA)]
            if extra:
                rep.block("VI-E09", f"evidencia {label} de commit anterior; HEAD alterou arquivos alem dos metadados de release: {extra[:3]}")
    if not any(sev == "block" for sev, c, m in rep.findings if label in m):
        rep.ok_checks.append(f"evidence:{label}")


# --------------------------------------------------------------------------- comandos
def load_manifest(root: Path, rel: str = MANIFEST_REL) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise IntegrityError(f"manifesto ausente: {rel} (fail-closed)")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise IntegrityError(f"manifesto ilegivel: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise IntegrityError("manifesto com formato invalido")
    return data


def cmd_generate(args: argparse.Namespace, root: Path) -> int:
    out = root / (args.out or MANIFEST_REL)
    if out.exists() and not args.update:
        print(f"BLOQUEIO: {out.name} ja existe; use --update (e registre a alteracao revisada em {REGISTER_REL})", file=sys.stderr)
        return 1
    manifest = build_manifest(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(f"manifesto gravado: {len(manifest['files'])} arquivos; sha256 canonico={canonical_hash(manifest)}")
    return 0


def cmd_verify(args: argparse.Namespace, root: Path) -> int:
    rep = Report()
    try:
        manifest = load_manifest(root)
    except IntegrityError as exc:
        print(f"BLOQUEIO (fail-closed): {exc}", file=sys.stderr)
        return 1
    mhash = canonical_hash(manifest)
    scripts_dir = Path(args.executing_scripts_dir) if args.executing_scripts_dir else None
    check_tree_vs_manifest(root, manifest, rep, scripts_dir)
    anchor: Optional[dict[str, Any]] = None
    anchored_by = ""
    try:
        if args.anchor_ref:
            anchor, anchored_by = read_anchor_ref(root, args.anchor_ref), f"ref {args.anchor_ref}"
        elif args.anchor_file:
            anchor, anchored_by = read_anchor_file(root, Path(args.anchor_file)), "arquivo externo"
    except IntegrityError as exc:
        rep.block("VI-A01", f"ancora invalida: {exc}")
    if anchor is None and not (args.anchor_ref or args.anchor_file):
        if args.require_anchor:
            rep.block("VI-A01", "ancora ausente (--anchor-ref/--anchor-file): sem raiz de confianca independente o manifesto "
                                "pode ter sido regenerado junto com o validador (fail-closed)")
        else:
            rep.warn("VI-A04", "SEM ANCORA: so se comprova coerencia arvore x manifesto, nao autenticidade")
    if anchor is not None:
        if anchor["manifest_sha256"] == mhash:
            rep.ok_checks.append(f"anchor:{anchored_by}: manifesto == ancora")
        check_register(root, rep, anchor, mhash, args.strict)
    else:
        check_register(root, rep, None, mhash, args.strict)
    if args.canary:
        check_canary(root, manifest, rep)
    check_gates_listing(root, manifest, rep)
    if args.require_hooks or args.hooks_warn:
        for sev, code, msg in hooks_status(root, manifest):
            if sev == "ok":
                rep.ok_checks.append(msg)
            elif args.require_hooks:
                rep.block(code, msg)
            else:
                rep.warn(code, msg)
    for ev in args.evidence or []:
        check_evidence(root, Path(ev) if Path(ev).is_absolute() else root / ev, mhash, rep, require_binding=not args.no_require_binding)
    for sev, code, msg in rep.findings:
        print(f"  {'BLOQ ' if sev == 'block' else 'AVISO'} {code} {msg}")
    for ok in rep.ok_checks:
        print(f"  OK    {ok}")
    print("RESULTADO: " + ("BLOQUEADO" if rep.blocked else "INTEGRO (dentro dos limites da raiz de confianca local; nao e inviolavel)"))
    return 1 if rep.blocked else 0


def cmd_anchor_create(args: argparse.Namespace, root: Path) -> int:
    manifest = load_manifest(root)
    anchor = make_anchor(root, manifest, args.id)
    raw = (json.dumps(anchor, indent=1, sort_keys=True) + "\n").encode()
    if args.file:
        target = Path(args.file)
        try:
            target.resolve().relative_to(root.resolve())
        except ValueError:
            pass
        else:
            print("BLOQUEIO: --file dentro do repositorio nao e independente", file=sys.stderr)
            return 1
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        print(f"ancora gravada em arquivo externo: {target}")
        return 0
    ref = args.ref or f"{ANCHOR_REF_PREFIX}{args.id}"
    if not ref.startswith(ANCHOR_REF_PREFIX):
        print(f"BLOQUEIO: ref deve comecar com {ANCHOR_REF_PREFIX}", file=sys.stderr)
        return 1
    exists = git(root, "cat-file", "-e", ref, check=False).returncode == 0
    if exists and not args.update:
        print(f"BLOQUEIO: ref {ref} ja existe (renovar exige --update apos revisao registrada)", file=sys.stderr)
        return 1
    oid = git(root, "hash-object", "-w", "--stdin", stdin=raw).stdout.decode().strip()
    git(root, "update-ref", ref, oid)
    print(f"ancora gravada: {ref} -> {oid} (manifest_sha256={anchor['manifest_sha256']})")
    return 0


def cmd_register_add(args: argparse.Namespace, root: Path) -> int:
    path = root / REGISTER_REL
    entries = load_register(root) if path.is_file() else []
    manifest = load_manifest(root)
    after = canonical_hash(manifest)
    before = args.manifest_before or (entries[-1]["manifest_sha256_after"] if entries else None)
    if not before:
        print("BLOQUEIO: informe --manifest-before (primeira entrada)", file=sys.stderr)
        return 1
    files = sorted(args.files)
    commit = args.commit
    if commit != "PENDING":
        rp = git(root, "rev-parse", "--verify", "-q", f"{commit}^{{commit}}", check=False)
        if rp.returncode != 0:
            print(f"BLOQUEIO: --commit '{commit}' nao resolve para um commit (use PENDING, HEAD ou um SHA)", file=sys.stderr)
            return 1
        commit = rp.stdout.decode().strip()
    untracked = [f for f in files if git(root, "ls-files", "--error-unmatch", "--", f, check=False).returncode != 0]
    if untracked:
        print(f"BLOQUEIO: arquivo(s) nao rastreado(s)/inexistente(s) no git: {untracked}. Um diff vazio (e3b0c442...) nao "
              "descreve alteracao alguma. Faca `git add` + commit e registre com --commit HEAD (--base-commit = pai).",
              file=sys.stderr)
        return 1
    dh = diff_hash(root, args.base_commit, commit, files)
    if dh == EMPTY_DIFF_SHA256:
        print("BLOQUEIO: o diff de --files entre --base-commit e --commit esta vazio (nada foi alterado). Para registrar "
              "uma alteracao ja commitada use --base-commit <pai> --commit HEAD.", file=sys.stderr)
        return 1
    entry = {
        "id": args.id, "date": datetime.now(timezone.utc).date().isoformat(), "author": args.author,
        "reviewer": args.reviewer, "base_commit": args.base_commit, "commit": commit, "files": files,
        "diff_sha256": dh,
        "justification": args.justification, "manifest_sha256_before": before, "manifest_sha256_after": after,
        "review_kind": "self-declared-local",
    }
    if entry["author"].strip().lower() == entry["reviewer"].strip().lower():
        print("BLOQUEIO: revisor deve ser diferente do autor", file=sys.stderr)
        return 1
    entries.append(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": SCHEMA, "entries": entries}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"registro acrescentado: {args.id} (diff_sha256={entry['diff_sha256'][:16]}...)")
    return 0


def cmd_hooks_status(args: argparse.Namespace, root: Path) -> int:
    try:
        manifest: Optional[dict[str, Any]] = load_manifest(root)
    except IntegrityError:
        manifest = None
    bad = False
    for sev, code, msg in hooks_status(root, manifest):
        print(f"  {sev.upper():5} {code} {msg}")
        bad = bad or sev == "block"
    return 1 if bad else 0


def cmd_bind(args: argparse.Namespace, root: Path) -> int:
    bind_evidence(root, Path(args.evidence), load_manifest(root))
    print(f"evidencia vinculada ao HEAD/arvore/validadores: {args.evidence}")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--out")
    g.add_argument("--update", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("--anchor-ref")
    v.add_argument("--anchor-file")
    v.add_argument("--require-anchor", action="store_true")
    v.add_argument("--strict", action="store_true", help="release: ancora deve igualar o manifesto; sem entradas PENDING")
    v.add_argument("--canary", action="store_true", help="executa cada validador com argumento invalido (deve sair != 0)")
    v.add_argument("--evidence", action="append", default=[])
    v.add_argument("--no-require-binding", action="store_true")
    v.add_argument("--executing-scripts-dir")
    v.add_argument("--require-hooks", action="store_true", help="bloqueia se os hooks .githooks nao estiverem ativos")
    v.add_argument("--hooks-warn", action="store_true", help="apenas avisa sobre hooks ausentes/desativados")
    sub.add_parser("hooks-status")
    a = sub.add_parser("anchor-create")
    a.add_argument("--id", required=True)
    a.add_argument("--ref")
    a.add_argument("--file")
    a.add_argument("--update", action="store_true")
    r = sub.add_parser("register-add", description=(
        "Acrescenta entrada ao registro. --reviewer e um NOME DECLARADO: nao e prova de revisao independente "
        "(review_kind=self-declared-local); a aprovacao real e do operador. Para alteracao ja commitada use "
        "--base-commit <pai> --commit HEAD; PENDING so serve a arquivos ja rastreados e modificados."))
    for name in ("id", "author", "reviewer", "base-commit", "commit", "justification"):
        r.add_argument(f"--{name}", required=True)
    r.add_argument("--files", nargs="+", required=True)
    r.add_argument("--manifest-before")
    b = sub.add_parser("bind-evidence")
    b.add_argument("--evidence", required=True)
    try:
        args = ap.parse_args(argv)
    except SystemExit as se:
        return 2 if se.code not in (0, None) else 0
    root = Path(args.root).resolve()
    try:
        return {"generate": cmd_generate, "verify": cmd_verify, "anchor-create": cmd_anchor_create,
                "register-add": cmd_register_add, "bind-evidence": cmd_bind,
                "hooks-status": cmd_hooks_status}[args.cmd](args, root)
    except IntegrityError as exc:
        print(f"BLOQUEIO (fail-closed): {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _reconf = getattr(_stream, "reconfigure", None)
        if callable(_reconf):
            _reconf(encoding="utf-8", errors="replace")
    sys.exit(main())
