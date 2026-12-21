#!/usr/bin/env python3
"""Baseline de ACOMPANHAMENTO de análise estática (ruff, mypy, pyright).

A baseline NÃO aprova nada: ela só impede que o número de diagnósticos CRESÇA
enquanto a dívida existente é paga. A meta documentada é ZERO erros legítimos;
``--strict-zero`` é o bloqueio definitivo de release e falha enquanto houver
qualquer diagnóstico (logo, a release oficial permanece bloqueada).

Escopo (nunca reduzido por configuração): src, plugin/arkshop_web, scripts,
tests e plugin/*/**/*.py. As configurações ficam em
docs/audits/static_baseline/config/ e são validadas: ``exclude``, ``ignore``,
``per-file-ignores``, ``ignore_errors`` etc. são REJEITADOS (exclusões
artificiais).

Subcomandos:
  check         falha se houver aumento por ferramenta/componente/regra, ou se a
                baseline estiver ausente/ilegível/divergente (fail-closed).
                ``--touched`` verifica só os .py alterados/novos da worktree
                contra a baseline por arquivo (novos diagnósticos introduzidos).
  update        reescreve a baseline; só permite REDUZIR. Aumentar exige
                ``--allow-increase --justification "<texto>"`` (registrado).
  strict-zero   falha se existir qualquer diagnóstico.
  bootstrap     cria venv de ferramentas em %TEMP% (nunca no .python-full).

Ferramentas: ARKLAND_STATIC_TOOL_<RUFF|MYPY|PYRIGHT> (lista JSON de argv) substitui o
executável (testes com fakes); STATICBL_TOOLS_DIR aponta a pasta Scripts da venv.
``--tools ruff,mypy`` restringe as ferramentas (padrão: as três; a baseline guarda as usadas).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASELINE_DIR_REL = "docs/audits/static_baseline"
CONFIG_DIR_REL = f"{BASELINE_DIR_REL}/config"
PYRIGHT_SIBLING_PATHS = ("tests/continuity", "tests/isolation", "tests/gates", "scripts")
BASELINE_REL = f"{BASELINE_DIR_REL}/baseline.json"
SCHEMA = 1
TOOLS = ("ruff", "mypy", "pyright")
PINNED = {"ruff": "0.17.8", "mypy": "2.5.0", "pyright": "1.1.414"}

# Escopo: (componente, prefixo/glob). A primeira regra que casar define o componente.
SCOPE_DIRS = ("src/", "plugin/", "scripts/", "tests/")
COMPONENT_RULES: tuple[tuple[str, str], ...] = (
    ("src", "src/*"),
    ("plugin/arkshop_web", "plugin/arkshop_web/*"),
    ("scripts", "scripts/*"),
    ("tests", "tests/*"),
    ("plugin_other", "plugin/*"),
)
COMPONENTS = tuple(name for name, _ in COMPONENT_RULES)

DOC_NOTE = (
    "BASELINE DE ACOMPANHAMENTO. Nao aprova nada: apenas impede crescimento do numero de "
    "diagnosticos. Meta final: zero erros legitimos (scripts/static_analysis_baseline.py "
    "strict-zero e o bloqueio definitivo de release e FALHA enquanto o total for > 0)."
)

_FORBIDDEN_RUFF = re.compile(r"^\s*(exclude|extend-exclude|per-file-ignores|ignore|extend-ignore|extend-per-file-ignores|"
                             r"exclude-patterns|noqa|unfixable)\s*=", re.M)
_FORBIDDEN_MYPY = re.compile(r"^\s*(exclude|ignore_errors|follow_imports\s*=\s*skip|disable_error_code|"
                             r"\[mypy-[^\]]+\])", re.M)


class BaselineError(Exception):
    """Falha fechada: configuração, ferramenta ou baseline inutilizável."""


# --------------------------------------------------------------------------- escopo
def component_of(rel: str) -> str:
    for name, pattern in COMPONENT_RULES:
        if fnmatch.fnmatch(rel, pattern):
            return name
    return "outros"


def in_scope(rel: str) -> bool:
    return rel.endswith(".py") and rel.startswith(SCOPE_DIRS)


def list_scope_files(root: Path) -> list[str]:
    """Todos os .py rastreados ou novos (não ignorados) no escopo, ordenados."""
    proc = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root, capture_output=True, check=False,
    )
    if proc.returncode != 0:
        raise BaselineError("git ls-files falhou; escopo indeterminado")
    names = [n.decode("utf-8", "replace") for n in proc.stdout.split(b"\0") if n]
    return sorted({n for n in names if in_scope(n) and (root / n).is_file()})


def touched_files(root: Path) -> list[str]:
    proc = subprocess.run(["git", "status", "--porcelain", "-z", "--untracked-files=all"],
                          cwd=root, capture_output=True, check=False)
    if proc.returncode != 0:
        raise BaselineError("git status falhou; arquivos tocados indeterminados")
    out: set[str] = set()
    parts = [p.decode("utf-8", "replace") for p in proc.stdout.split(b"\0") if p]
    i = 0
    while i < len(parts):
        entry = parts[i]
        status, path = entry[:2], entry[3:]
        if status[0] in "RC":
            i += 1  # próximo item é o caminho de origem
        if "D" not in status and in_scope(path) and (root / path).is_file():
            out.add(path)
        i += 1
    return sorted(out)


# --------------------------------------------------------------------------- configuração
def config_dir(root: Path) -> Path:
    return root / CONFIG_DIR_REL


def validate_configs(root: Path) -> dict[str, str]:
    """Valida ausência de exclusões artificiais; devolve sha256 de cada config."""
    cdir = config_dir(root)
    hashes: dict[str, str] = {}
    for name in ("ruff.toml", "mypy.ini", "pyrightconfig.json"):
        path = cdir / name
        if not path.is_file():
            raise BaselineError(f"configuração ausente: {CONFIG_DIR_REL}/{name}")
        text = path.read_text(encoding="utf-8")
        hashes[name] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if name == "ruff.toml":
            bad = _FORBIDDEN_RUFF.search(text)
            if bad:
                raise BaselineError(f"ruff.toml: chave proibida (reduz escopo/regras): {bad.group(1)}")
            if not re.search(r'select\s*=\s*\[\s*"E4"\s*,\s*"E7"\s*,\s*"E9"\s*,\s*"F"\s*\]', text):
                raise BaselineError("ruff.toml: select deve ser exatamente [E4, E7, E9, F]")
        elif name == "mypy.ini":
            bad = _FORBIDDEN_MYPY.search(text)
            if bad:
                raise BaselineError(f"mypy.ini: opção proibida (reduz escopo): {bad.group(1).strip()}")
        else:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise BaselineError(f"pyrightconfig.json ilegível: {exc}") from exc
            for key in ("exclude", "ignore", "include", "strict"):
                if data.get(key):
                    raise BaselineError(f"pyrightconfig.json: '{key}' não vazio (reduz escopo)")
            if data.get("typeCheckingMode", "basic") == "off":
                raise BaselineError("pyrightconfig.json: typeCheckingMode off")
    return hashes


# --------------------------------------------------------------------------- ferramentas
def tool_command(tool: str) -> list[str]:
    override = os.environ.get(f"ARKLAND_STATIC_TOOL_{tool.upper()}")
    if override:
        try:
            cmd = json.loads(override)
        except json.JSONDecodeError as exc:
            raise BaselineError(f"ARKLAND_STATIC_TOOL_{tool.upper()} não é JSON válido") from exc
        if not (isinstance(cmd, list) and cmd and all(isinstance(c, str) for c in cmd)):
            raise BaselineError(f"ARKLAND_STATIC_TOOL_{tool.upper()} deve ser lista JSON de strings")
        return cmd
    candidates = []
    tools_dir = os.environ.get("STATICBL_TOOLS_DIR")
    if tools_dir:
        for ext in (".exe", ""):
            candidates.append(Path(tools_dir) / f"{tool}{ext}")
    temp = os.environ.get("TEMP") or tempfile.gettempdir()
    for venv in (Path(temp) / "aud" / "venv_tools", Path(temp) / "arkland_static_tools"):
        for sub in ("Scripts", "bin"):
            for ext in (".exe", ""):
                candidates.append(venv / sub / f"{tool}{ext}")
    for cand in candidates:
        if cand.is_file():
            # Preferir `python -m <ferramenta>` da própria venv (mesmo resultado; funciona sob guardas
            # de subprocesso que só permitem o interpretador Python).
            py = cand.parent / "python.exe"
            if not py.is_file():
                py = cand.parent / "python"
            return [str(py), "-m", tool] if py.is_file() else [str(cand)]
    raise BaselineError(f"ferramenta '{tool}' não encontrada (rode: static_analysis_baseline.py bootstrap)")


def project_python() -> str | None:
    """Interpretador cujo site-packages o pyright usa para resolver imports (varia o total do pyright)."""
    return os.environ.get("STATICBL_PROJECT_PYTHON") or shutil.which("python")


def environment_fingerprint() -> dict[str, Any]:
    """Impressão do ambiente de resolução de imports. Totais do pyright (reportMissingImports,
    tipos de bibliotecas) dependem dele; sem a impressão, comparar totais entre máquinas é enganoso."""
    py = project_python()
    if not py:
        return {"python": "indeterminado", "packages": 0, "packages_sha256": "indeterminado"}
    try:
        ver = subprocess.run([py, "-c", "import sys;print(sys.version.split()[0])"], capture_output=True,
                             text=True, check=False, timeout=60).stdout.strip() or "?"
        freeze = subprocess.run([py, "-m", "pip", "list", "--format=freeze"], capture_output=True, text=True,
                                check=False, timeout=120).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return {"python": "indeterminado", "packages": 0, "packages_sha256": "indeterminado"}
    pkgs = sorted(p.lower() for p in freeze)
    return {"python": ver, "packages": len(pkgs),
            "packages_sha256": hashlib.sha256("\n".join(pkgs).encode()).hexdigest()}


def tool_version(tool: str) -> str:
    try:
        proc = subprocess.run([*tool_command(tool), "--version"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", check=False, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BaselineError(f"{tool} --version falhou: {exc}") from exc
    text = (proc.stdout or proc.stderr).strip().splitlines()
    return text[0] if text else "?"


def bootstrap() -> int:
    target = Path(os.environ.get("TEMP") or tempfile.gettempdir()) / "arkland_static_tools"
    if str(target).lower().startswith(str(ROOT / ".python-full").lower()):
        raise BaselineError("recusado: venv dentro de .python-full")
    subprocess.run([sys.executable, "-m", "venv", str(target)], check=True)
    py = target / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    pkgs = [f"{n}=={v}" for n, v in PINNED.items()]
    subprocess.run([str(py), "-m", "pip", "install", *pkgs], check=True)
    print(f"venv de ferramentas criada em {target}")
    return 0


def _run(cmd: list[str], cwd: Path, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(env_extra or {})
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, check=False)
    except OSError as exc:
        raise BaselineError(f"falha ao executar {cmd[0]}: {exc}") from exc


Diag = tuple[str, str, str, str]  # (arquivo_relativo, regra, mensagem, local)


def _rel(path: str, root: Path) -> str:
    p = Path(path)
    try:
        return p.resolve().relative_to(root.resolve()).as_posix() if p.is_absolute() else p.as_posix()
    except ValueError:
        return p.as_posix()


def run_ruff(files: list[str], root: Path) -> list[Diag]:
    cfg = config_dir(root) / "ruff.toml"
    data: list[dict[str, Any]] = []
    for i in range(0, len(files), 100):  # limite de linha de comando do Windows
        proc = _run([*tool_command("ruff"), "check", "--config", str(cfg), "--no-cache",
                     "--output-format", "json", "--exit-zero", *files[i:i + 100]], root)
        if proc.returncode not in (0, 1):  # --exit-zero: qualquer rc != 0 é falha da ferramenta
            raise BaselineError(f"ruff falhou rc={proc.returncode}: {proc.stderr[:300]}")
        try:
            data.extend(json.loads(proc.stdout))
        except json.JSONDecodeError as exc:
            raise BaselineError(f"ruff: saída ilegível (rc={proc.returncode}): {proc.stderr[:300]}") from exc
    out: list[Diag] = []
    for item in data:
        loc = item.get("location") or {}
        out.append((_rel(item["filename"], root), item.get("code") or "syntax-error",
                    item.get("message", ""), f"{loc.get('row', 0)}:{loc.get('column', 0)}"))
    return out


_MYPY_LINE = re.compile(r"^(?P<file>.+?):(?P<line>\d+)(?::\d+)?: error: (?P<msg>.*?)(?:\s+\[(?P<code>[\w-]+)\])?\s*$")


def _argsfile(files: list[str], tmp: Path) -> Path:
    path = tmp / f"args_{abs(hash(tuple(files)))}.txt"
    path.write_text("\n".join(files) + "\n", encoding="utf-8")
    return path


def run_mypy(files: list[str], root: Path, tmp: Path) -> list[Diag]:
    if not files:
        return []
    cfg = config_dir(root) / "mypy.ini"
    proc = _run([*tool_command("mypy"), "--config-file", str(cfg), "--cache-dir", str(tmp / "mypy_cache"),
                 "--explicit-package-bases", f"@{_argsfile(files, tmp)}"], root, {"MYPYPATH": str(root)})
    if proc.returncode not in (0, 1):
        raise BaselineError(f"mypy falhou rc={proc.returncode}: {(proc.stderr or proc.stdout)[-400:]}")
    wanted = set(files)
    out: list[Diag] = []
    for line in proc.stdout.splitlines():
        m = _MYPY_LINE.match(line)
        if not m:
            continue
        rel = _rel(m.group("file"), root)
        if rel not in wanted:
            continue
        out.append((rel, m.group("code") or "no-code", m.group("msg"), m.group("line")))
    return out


def run_pyright(files: list[str], root: Path, tmp: Path) -> list[Diag]:
    if not files:
        return []
    # Pyright não aceita arquivo de argumentos nem include absoluto: config temporária =
    # config versionada + extraPaths na raiz; arquivos na linha de comando, em lotes.
    data = json.loads((config_dir(root) / "pyrightconfig.json").read_text(encoding="utf-8"))
    data.pop("$comment", None)
    # Imports entre módulos irmãos de teste funcionam em runtime (pytest insere a pasta do teste em sys.path);
    # declarar os mesmos caminhos aqui não suprime nenhuma regra nem reduz o escopo.
    data["extraPaths"] = [str(root), *(str(root / rel) for rel in PYRIGHT_SIBLING_PATHS)]
    cfg = tmp / "pyrightconfig.json"
    cfg.write_text(json.dumps(data), encoding="utf-8")
    out: list[Diag] = []
    for i in range(0, len(files), 200):
        py_arg = ["--pythonpath", project_python() or ""] if os.environ.get("STATICBL_PROJECT_PYTHON") else []
        proc = _run([*tool_command("pyright"), "-p", str(cfg), *py_arg, "--outputjson", *files[i:i + 200]], root)
        try:
            parsed = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise BaselineError(f"pyright: saída ilegível (rc={proc.returncode}): {(proc.stderr or proc.stdout)[:300]}") from exc
        for item in parsed.get("generalDiagnostics", []):
            if item.get("severity") != "error":
                continue
            start = (item.get("range") or {}).get("start") or {}
            out.append((_rel(item["file"], root), item.get("rule") or "syntax-or-unruled",
                        item.get("message", ""), f"{start.get('line', 0) + 1}"))
    return out


def collect(files: list[str], root: Path, tools: tuple[str, ...] = TOOLS) -> dict[str, list[Diag]]:
    results: dict[str, list[Diag]] = {}
    files = [f for f in files if (root / f).is_file()]  # arquivos transitórios de outras sessões
    with tempfile.TemporaryDirectory(prefix="arkland_static_") as td:
        tmp = Path(td)
        for tool in tools:
            if tool == "ruff":
                results[tool] = run_ruff(files, root)
            elif tool == "pyright":
                results[tool] = run_pyright(files, root, tmp)
            else:
                diags: list[Diag] = []
                for comp in COMPONENTS:  # por componente: evita colisão de nomes de módulos
                    comp_files = [f for f in files if component_of(f) == comp]
                    diags.extend(run_mypy(comp_files, root, tmp))
                results[tool] = diags
    return results


# --------------------------------------------------------------------------- contagens
def summarize(results: dict[str, list[Diag]]) -> dict[str, Any]:
    totals: dict[str, int] = {}
    by_component: dict[str, dict[str, int]] = {}
    by_rule: dict[str, dict[str, dict[str, int]]] = {}
    by_file_rule: dict[str, dict[str, int]] = {}
    for tool, diags in results.items():
        totals[tool] = len(diags)
        comp_c: Counter[str] = Counter()
        rule_c: dict[str, Counter[str]] = {}
        file_c: Counter[str] = Counter()
        for rel, rule, _msg, _loc in diags:
            comp = component_of(rel)
            comp_c[comp] += 1
            rule_c.setdefault(comp, Counter())[rule] += 1
            file_c[f"{rel}::{rule}"] += 1
        by_component[tool] = dict(sorted(comp_c.items()))
        by_rule[tool] = {c: dict(sorted(r.items())) for c, r in sorted(rule_c.items())}
        by_file_rule[tool] = dict(sorted(file_c.items()))
    return {"totals": totals, "by_component": by_component, "by_rule": by_rule, "by_file_rule": by_file_rule}


def compare(current: dict[str, Any], base: dict[str, Any]) -> list[str]:
    """Regressões (aumentos) por ferramenta, componente e regra."""
    problems: list[str] = []
    for tool, total in current["totals"].items():
        old = base.get("totals", {}).get(tool)
        if old is None:
            problems.append(f"{tool}: ausente na baseline (fail-closed)")
            continue
        if total > old:
            problems.append(f"{tool}: total {old} -> {total}")
        for comp, n in current["by_component"].get(tool, {}).items():
            o = base.get("by_component", {}).get(tool, {}).get(comp, 0)
            if n > o:
                problems.append(f"{tool}/{comp}: {o} -> {n}")
        for comp, rules in current["by_rule"].get(tool, {}).items():
            for rule, n in rules.items():
                o = base.get("by_rule", {}).get(tool, {}).get(comp, {}).get(rule, 0)
                if n > o:
                    problems.append(f"{tool}/{comp}/{rule}: {o} -> {n}")
    return problems


def new_diagnostics(results: dict[str, list[Diag]], base: dict[str, Any]) -> list[str]:
    """Diagnósticos em pares (arquivo, regra) que excedem a baseline por arquivo."""
    lines: list[str] = []
    for tool, diags in results.items():
        allowed = dict(base.get("by_file_rule", {}).get(tool, {}))
        seen: Counter[str] = Counter()
        for rel, rule, msg, loc in diags:
            key = f"{rel}::{rule}"
            seen[key] += 1
            if seen[key] > allowed.get(key, 0):
                lines.append(f"  [{tool}] {rel}:{loc} {rule}: {msg}")
    return lines


def load_baseline(root: Path) -> dict[str, Any]:
    path = root / BASELINE_REL
    if not path.is_file():
        raise BaselineError(f"baseline ausente: {BASELINE_REL}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError(f"baseline ilegível: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or "totals" not in data:
        raise BaselineError("baseline com formato inválido")
    return data


def build_baseline(results: dict[str, list[Diag]], files: list[str], root: Path,
                   cfg_hashes: dict[str, str], previous: dict[str, Any] | None,
                   justification: str | None) -> dict[str, Any]:
    summary = summarize(results)
    history = list((previous or {}).get("history", []))
    if justification:
        history.append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "justification": justification, "totals": summary["totals"]})
    return {
        "schema": SCHEMA,
        "note": DOC_NOTE,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool_versions": {t: tool_version(t) for t in results},
        "config_sha256": cfg_hashes,
        "environment": environment_fingerprint(),
        "scope": {"dirs": ["src", "plugin/arkshop_web", "scripts", "tests", "plugin/*/**/*.py"],
                  "file_count": len(files),
                  "files_sha256": hashlib.sha256("\n".join(files).encode()).hexdigest(),
                  "components": list(COMPONENTS)},
        **summary,
        "history": history,
    }


# --------------------------------------------------------------------------- comandos
def selected(args: argparse.Namespace) -> tuple[str, ...]:
    chosen = tuple(t for t in (args.tools or "").split(",") if t) or TOOLS
    bad = [t for t in chosen if t not in TOOLS]
    if bad:
        raise BaselineError(f"ferramenta desconhecida: {bad}")
    return chosen


def cmd_check(args: argparse.Namespace, root: Path) -> int:
    cfg_hashes = validate_configs(root)
    base = load_baseline(root)
    if base.get("config_sha256") != cfg_hashes:
        raise BaselineError("configuração de análise diverge da baseline (atualize com justificativa)")
    if args.touched or args.files:
        files = sorted(set(args.files)) if args.files else touched_files(root)
        files = [f for f in files if in_scope(f)]
        if not files:
            print("OK: nenhum .py do escopo alterado")
            return 0
        results = collect(files, root, selected(args))
        extra = new_diagnostics(results, base)
        if extra:
            print(f"BLOQUEIO: {len(extra)} diagnóstico(s) novo(s) em arquivos tocados:")
            print("\n".join(extra))
            return 1
        print(f"OK: {len(files)} arquivo(s) tocado(s) sem diagnósticos além da baseline")
        return 0
    files = list_scope_files(root)
    results = collect(files, root, selected(args))
    summary = summarize(results)
    if getattr(args, "json_out", None):
        Path(args.json_out).write_text(json.dumps({"tool_versions": {t: tool_version(t) for t in results},
                                                   "environment": environment_fingerprint(), **summary},
                                                  indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    problems = compare(summary, base)
    print("Totais atuais:", json.dumps(summary["totals"]), "| baseline:", json.dumps(base["totals"]))
    env_now = environment_fingerprint()
    env_base = base.get("environment")
    if env_base is None:
        print("AVISO: baseline sem impressão do ambiente; totais do pyright dependem dos pacotes instalados.")
    elif env_base != env_now:
        print(f"AVISO: ambiente de resolução difere da baseline (python {env_base.get('python')} -> "
              f"{env_now['python']}, pacotes {env_base.get('packages')} -> {env_now['packages']}); "
              "diferenças no pyright podem ser do ambiente, não do código.")
    if problems:
        print("BLOQUEIO: aumento de diagnósticos em relação à baseline:")
        for p in problems:
            print("  -", p)
        print("Novos diagnósticos:")
        print("\n".join(new_diagnostics(results, base)[:200]))
        return 1
    print("OK: nenhum aumento em relação à baseline (isto NÃO aprova o código).")
    return 0


def cmd_update(args: argparse.Namespace, root: Path) -> int:
    cfg_hashes = validate_configs(root)
    files = list_scope_files(root)
    results = collect(files, root, selected(args))
    summary = summarize(results)
    path = root / BASELINE_REL
    previous: dict[str, Any] | None = None
    if path.is_file():
        previous = load_baseline(root)
        problems = compare(summary, previous)
        if problems:
            if not (args.allow_increase and args.justification and args.justification.strip()):
                print("BLOQUEIO: update não pode aumentar a baseline sem --allow-increase "
                      "--justification '<texto>':")
                for p in problems:
                    print("  -", p)
                return 1
    elif not args.initial:
        print("BLOQUEIO: baseline ausente; criação inicial exige --initial")
        return 1
    data = build_baseline(results, files, root, cfg_hashes, previous, args.justification)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")
    print("baseline gravada:", json.dumps(summary["totals"]))
    return 0


def cmd_strict_zero(args: argparse.Namespace, root: Path) -> int:
    validate_configs(root)
    results = collect(list_scope_files(root), root, selected(args))
    totals = {t: len(d) for t, d in results.items()}
    print("Totais:", json.dumps(totals))
    if any(totals.values()):
        print("BLOQUEIO (strict-zero): ainda há diagnósticos; release oficial permanece bloqueada.")
        return 1
    print("OK: zero diagnósticos")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--tools", default="", help="lista separada por vírgula (padrão: ruff,mypy,pyright)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_check = sub.add_parser("check")
    p_check.add_argument("--touched", action="store_true")
    p_check.add_argument("--json-out", help="grava o resumo medido (totais/componentes/regras/arquivo+regra) em JSON")
    p_check.add_argument("--files", nargs="*", default=[])
    p_update = sub.add_parser("update")
    p_update.add_argument("--initial", action="store_true")
    p_update.add_argument("--allow-increase", action="store_true")
    p_update.add_argument("--justification")
    sub.add_parser("strict-zero")
    sub.add_parser("bootstrap")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.cmd == "bootstrap":
            return bootstrap()
        return {"check": cmd_check, "update": cmd_update, "strict-zero": cmd_strict_zero}[args.cmd](args, root)
    except BaselineError as exc:
        print(f"BLOQUEIO (fail-closed): {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _reconf = getattr(_stream, "reconfigure", None)
        if callable(_reconf):
            _reconf(encoding="utf-8", errors="replace")
    sys.exit(main())
