#!/usr/bin/env python3
"""Integridade de testes: compara BASE x HEAD e exige justificativa para enfraquecimentos.

Detecta (por arquivo/função, via AST): testes removidos/renomeados; redução do
número de asserts (``assert``, ``self.assert*``/``mock.assert_*``,
``pytest.raises``/``warns``); novos ``skip``/``skipif``/``xfail``/
``importorskip``; aumento de tolerâncias (``approx(rel/abs)``, ``timeout``,
``delta``/``places``); ``except: pass`` e ``contextlib.suppress`` novos; novas
marcações ``# noqa``/``type: ignore``/``pyright: ignore`` em testes; remoção de
suítes do pipeline (``testpaths``, arquivos de teste citados em pytest.ini,
scripts e workflows) e novos ``--ignore``/``--deselect``/``-k "not ..."``.

Alterações legítimas (adicionar testes/asserts) NÃO bloqueiam. Cada item
enfraquecedor exige justificativa em ``docs/audits/test_change_justifications.json``
(entradas ``id`` glob + ``reason`` + ``evidence``) ou trailer de commit
``Test-Change: <motivo>; Evidence: <ref>`` num commit do intervalo que toque o
arquivo do item. Sem justificativa => exit 1. Base que não resolve => exit 2
(fail-closed). Só leitura.

Uso: check_test_integrity.py [--base origin/main] [--head HEAD | --worktree]
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JUSTIFICATIONS_REL = "docs/audits/test_change_justifications.json"
SKIP_NAMES = {"skip", "skipif", "xfail", "importorskip", "skipTest", "skipUnless"}
TOL_KW = {"rel", "abs", "delta", "places", "timeout"}
_TEST_DIR = re.compile(r"(^|/)tests?/")
_TEST_EXT = (".py", ".cjs", ".js", ".mjs")
_SUPPRESS = re.compile(r"#\s*(noqa|type:\s*ignore|pyright:\s*ignore)", re.I)
_PIPELINE_FILES = re.compile(r"^(pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml|_release\.ps1|build\.bat|"
                             r"scripts/[^/]+\.(ps1|bat|sh|py)|\.github/workflows/.+\.ya?ml|\.githooks/.+)$")
_SUITE_TOKEN = re.compile(r"[\w./\\-]*test_[\w.-]+\.py|[\w./\\-]*/tests?/?(?=[\s\"',;]|$)")
_SUPPRESSION_TOKEN = re.compile(r"--ignore(?:-glob)?[= ]\S+|--deselect[= ]\S+|-k\s+[\"']?not\s[^\"'\n]*|--no-header-skip")
_TRAILER = re.compile(r"^Test-Change:\s*(?P<reason>.+?);\s*Evidence:\s*(?P<evidence>.+?)\s*$", re.M)
_DEFAULT_TOL = {"rel": 1e-6, "abs": 1e-12}


class IntegrityError(Exception):
    """Falha fechada: base/head não resolvem ou justificativas ilegíveis."""


@dataclass
class Item:
    id: str
    kind: str
    path: str
    detail: str = ""
    justified_by: str | None = None
    open_risk: bool = False


@dataclass
class Result:
    items: list[Item] = field(default_factory=list)

    @property
    def blocked(self) -> list[Item]:
        return [i for i in self.items if not i.justified_by]


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False)
    if check and proc.returncode != 0:
        raise IntegrityError(f"git {' '.join(args)} falhou: {proc.stderr.strip()[:200]}")
    return proc


def is_test_path(path: str) -> bool:
    return bool(_TEST_DIR.search(path)) and path.endswith(_TEST_EXT)


# --------------------------------------------------------------------------- AST
@dataclass
class FuncStats:
    asserts: int = 0
    skips: Counter[str] = field(default_factory=Counter)
    tolerances: dict[str, float] = field(default_factory=dict)
    suppress: int = 0
    is_test: bool = False


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _scan(node: ast.AST, stats: FuncStats) -> None:
    for child in ast.walk(node):
        if isinstance(child, ast.Assert):
            stats.asserts += 1
        elif isinstance(child, ast.Call):
            name = _call_name(child.func)
            if name.startswith("assert") or name in ("raises", "warns"):
                stats.asserts += 1
            if name == "approx":
                for kw in child.keywords:
                    _record_tol(stats, f"approx.{kw.arg}", kw.value)
            for kw in child.keywords:
                if kw.arg in ("timeout", "delta", "places"):
                    _record_tol(stats, str(kw.arg), kw.value)
            if name == "suppress":
                stats.suppress += 1
        if isinstance(child, (ast.Attribute, ast.Name)):
            name = _call_name(child)
            if name in SKIP_NAMES:
                stats.skips[name] += 1
        elif isinstance(child, ast.ExceptHandler):
            body = child.body
            if len(body) == 1 and (isinstance(body[0], ast.Pass) or
                                   (isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                                    and body[0].value.value is Ellipsis)):
                stats.suppress += 1


def _record_tol(stats: FuncStats, kind: str, value: ast.AST) -> None:
    try:
        const = ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return
    if isinstance(const, (int, float)) and not isinstance(const, bool):
        stats.tolerances[kind] = max(stats.tolerances.get(kind, float("-inf")), float(const))


def analyze_python(source: str) -> dict[str, FuncStats]:
    """Estatísticas por função (qualname) + ``<module>`` para o nível de módulo."""
    tree = ast.parse(source)
    result: dict[str, FuncStats] = {}
    module = FuncStats()

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = f"{prefix}{node.name}"
                stats = FuncStats(is_test=node.name.startswith("test"))
                _scan(node, stats)
                result[qual] = stats
            elif isinstance(node, ast.ClassDef):
                for deco in node.decorator_list:
                    _scan(deco, module)
                visit(node.body, f"{prefix}{node.name}.")
            else:
                _scan(node, module)

    visit(tree.body, "")
    result["<module>"] = module
    return result


def analyze_text(source: str) -> dict[str, FuncStats]:
    """Arquivos JS: só marcadores de skip/only no nível do arquivo."""
    stats = FuncStats()
    for m in re.finditer(r"\b(?:it|test|describe)\.skip\b|\bxit\b|\bxdescribe\b|\bxtest\b", source):
        stats.skips[m.group(0)] += 1
    stats.asserts = len(re.findall(r"\bassert[\w.]*\(|\bexpect\(", source))
    return {"<module>": stats}


def analyze(path: str, source: str) -> dict[str, FuncStats]:
    if path.endswith(".py"):
        return analyze_python(source)
    return analyze_text(source)


# --------------------------------------------------------------------------- comparação
def compare_file(old_path: str, new_path: str, old_src: str | None, new_src: str | None) -> list[Item]:
    items: list[Item] = []
    if new_src is None:
        return [Item(f"test_file_removed:{old_path}", "test_file_removed", old_path, "arquivo de teste removido")]
    if old_path != new_path:
        items.append(Item(f"test_file_renamed:{old_path}->{new_path}", "test_file_renamed", new_path,
                          f"renomeado de {old_path}"))
    try:
        new = analyze(new_path, new_src)
        old = analyze(old_path, old_src) if old_src is not None else {}
    except SyntaxError as exc:
        return items + [Item(f"unparseable:{new_path}", "unparseable", new_path,
                             f"não foi possível analisar via AST: {exc}")]
    for qual, o in old.items():
        n = new.get(qual)
        if n is None:
            if o.is_test:
                items.append(Item(f"test_removed:{new_path}::{qual}", "test_removed", new_path,
                                  f"teste removido ({o.asserts} asserts)"))
            continue
        if n.asserts < o.asserts:
            items.append(Item(f"asserts_reduced:{new_path}::{qual}", "asserts_reduced", new_path,
                              f"{o.asserts} -> {n.asserts}"))
        for kind, val in n.tolerances.items():
            prev = o.tolerances.get(kind, _DEFAULT_TOL.get(kind.split(".")[-1]) if kind.startswith("approx") else None)
            if prev is not None and val > prev:
                items.append(Item(f"tolerance_increased:{new_path}::{qual}:{kind}", "tolerance_increased",
                                  new_path, f"{kind}: {prev} -> {val}"))
    for qual, n in new.items():
        o2 = old.get(qual, FuncStats())
        for marker, count in n.skips.items():
            if count > o2.skips.get(marker, 0):
                items.append(Item(f"skip_added:{new_path}::{qual}:{marker}", "skip_added", new_path,
                                  f"{marker} {o2.skips.get(marker, 0)} -> {count}"))
        if old_src is not None and n.suppress > o2.suppress:
            items.append(Item(f"suppress_added:{new_path}::{qual}", "suppress_added", new_path,
                              f"{o2.suppress} -> {n.suppress}"))
    old_marks = len(_SUPPRESS.findall(old_src or ""))
    new_marks = len(_SUPPRESS.findall(new_src))
    if old_src is not None and new_marks > old_marks:
        items.append(Item(f"lint_suppression_added:{new_path}", "lint_suppression_added", new_path,
                          f"noqa/type:ignore {old_marks} -> {new_marks}"))
    return items


def compare_pipeline(path: str, old_src: str | None, new_src: str | None) -> list[Item]:
    if old_src is None:
        return []
    if new_src is None:
        return [Item(f"pipeline_removed:{path}", "pipeline_removed", path, "arquivo de pipeline removido")]
    items: list[Item] = []
    old_tokens = {t.replace("\\", "/").strip() for t in _SUITE_TOKEN.findall(old_src)}
    new_tokens = {t.replace("\\", "/").strip() for t in _SUITE_TOKEN.findall(new_src)}
    for tok in sorted(old_tokens - new_tokens):
        items.append(Item(f"pipeline_removed:{path}:{tok}", "pipeline_removed", path, f"suíte removida: {tok}"))
    for tok in sorted(set(_SUPPRESSION_TOKEN.findall(new_src)) - set(_SUPPRESSION_TOKEN.findall(old_src))):
        items.append(Item(f"pipeline_suppression_added:{path}:{tok.strip()}", "pipeline_suppression_added",
                          path, f"supressão adicionada: {tok.strip()}"))

    def testpaths(text: str) -> set[str]:
        m = re.search(r"^testpaths\s*=\s*(.+)$", text, re.M)
        return set(m.group(1).split()) if m else set()

    for tp in sorted(testpaths(old_src) - testpaths(new_src)):
        items.append(Item(f"pipeline_removed:{path}:testpaths:{tp}", "pipeline_removed", path,
                          f"testpaths perdeu {tp}"))
    norecurse_old = re.search(r"^norecursedirs\s*=\s*(.+)$", old_src, re.M)
    norecurse_new = re.search(r"^norecursedirs\s*=\s*(.+)$", new_src, re.M)
    if norecurse_new:
        added = set(norecurse_new.group(1).split()) - set(norecurse_old.group(1).split() if norecurse_old else [])
        for d in sorted(added):
            items.append(Item(f"pipeline_suppression_added:{path}:norecursedirs:{d}", "pipeline_suppression_added",
                              path, f"norecursedirs ganhou {d}"))
    return items


# --------------------------------------------------------------------------- git/infra
def resolve(root: Path, ref: str, what: str) -> str:
    proc = _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise IntegrityError(f"{what} '{ref}' não resolve (fail-closed): informe --{what} válido")
    return proc.stdout.strip()


def _show(root: Path, ref: str, path: str) -> str | None:
    proc = _git(root, "show", f"{ref}:{path}", check=False)
    return proc.stdout if proc.returncode == 0 else None


def _read_worktree(root: Path, path: str) -> str | None:
    p = root / path
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None


def changed_files(root: Path, base: str, head: str | None) -> list[tuple[str, str, str]]:
    """[(status, old_path, new_path)]; head=None compara com a worktree."""
    args = ["diff", "--name-status", "-M", "-z", base] + ([head] if head else [])
    out = _git(root, *args).stdout.split("\0")
    entries: list[tuple[str, str, str]] = []
    i = 0
    while i < len(out) and out[i]:
        status = out[i][0]
        if status in "RC":
            entries.append((status, out[i + 1], out[i + 2]))
            i += 3
        else:
            entries.append((status, out[i + 1], out[i + 1]))
            i += 2
    if head is None:
        for p in _git(root, "ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0"):
            if p:
                entries.append(("A", p, p))
    return entries


def load_justifications(root: Path) -> list[dict[str, str]]:
    path = root / JUSTIFICATIONS_REL
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data["justifications"]
        if not isinstance(rows, list):
            raise TypeError("justifications deve ser lista")
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise IntegrityError(f"{JUSTIFICATIONS_REL} ilegível/inválido: {exc}") from exc
    return rows


def trailers(root: Path, base: str, head: str | None) -> list[tuple[str, str, set[str]]]:
    """[(reason, evidence, arquivos tocados)] dos commits base..head com trailer Test-Change."""
    if head is None:
        head = "HEAD"
    out: list[tuple[str, str, set[str]]] = []
    shas = _git(root, "rev-list", f"{base}..{head}").stdout.split()
    for sha in shas:
        body = _git(root, "show", "-s", "--format=%B", sha).stdout
        m = _TRAILER.search(body)
        if m:
            files = set(_git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-m", sha).stdout.split("\n"))
            out.append((m["reason"], m["evidence"], files))
    return out


def apply_justifications(root: Path, result: Result, base: str, head: str | None) -> None:
    rows = load_justifications(root)
    for row in rows:
        if not (row.get("id") and str(row.get("reason", "")).strip() and str(row.get("evidence", "")).strip()):
            raise IntegrityError(f"justificativa inválida (id/reason/evidence obrigatórios): {row!r}")
    trail = trailers(root, base, head)
    for item in result.items:
        for row in rows:
            if fnmatch.fnmatchcase(item.id, row["id"]):
                item.justified_by = f"{row['reason']} [evidência: {row['evidence']}]"
                item.open_risk = row.get("status") == "open_risk"
                break
        else:
            for reason, evidence, files in trail:
                if item.path in files:
                    item.justified_by = f"trailer Test-Change: {reason} [evidência: {evidence}]"
                    break


def run(root: Path, base: str, head: str | None) -> Result:
    base_sha = resolve(root, base, "base")
    head_sha = resolve(root, head, "head") if head else None
    result = Result()
    for status, old_path, new_path in changed_files(root, base_sha, head_sha):
        read_new = (lambda p: _read_worktree(root, p)) if head_sha is None else (lambda p: _show(root, head_sha, p))
        if is_test_path(old_path) or is_test_path(new_path):
            # Arquivo novo: só skip/xfail são sinalizados (novos testes não enfraquecem nada).
            old_src = None if status == "A" else _show(root, base_sha, old_path)
            new_src = read_new(new_path) if status != "D" else None
            result.items.extend(compare_file(old_path, new_path, old_src, new_src))
        elif _PIPELINE_FILES.match(new_path) or _PIPELINE_FILES.match(old_path):
            result.items.extend(compare_pipeline(
                new_path, _show(root, base_sha, old_path), read_new(new_path) if status != "D" else None))
    apply_justifications(root, result, base_sha, head_sha)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--worktree", action="store_true", help="compara a base com a worktree (inclui não commitado)")
    args = parser.parse_args(argv)
    try:
        result = run(Path(args.root).resolve(), args.base, None if args.worktree else args.head)
    except IntegrityError as exc:
        print(f"BLOQUEIO (fail-closed): {exc}", file=sys.stderr)
        return 2
    justified = [i for i in result.items if i.justified_by]
    for i in justified:
        flag = " [RISCO ABERTO]" if i.open_risk else ""
        print(f"JUSTIFICADO{flag}: {i.id} ({i.detail}) -> {i.justified_by}")
    if result.blocked:
        print("BLOQUEIO: alterações de teste sem justificativa:", file=sys.stderr)
        for i in result.blocked:
            print(f"  - {i.id}: {i.detail}", file=sys.stderr)
        print(f"Registre em {JUSTIFICATIONS_REL} ou use trailer 'Test-Change: <motivo>; Evidence: <ref>'.",
              file=sys.stderr)
        return 1
    print(f"OK: {len(justified)} alteração(ões) justificada(s), nenhuma sem justificativa")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _reconf = getattr(_stream, "reconfigure", None)
        if callable(_reconf):
            _reconf(encoding="utf-8", errors="replace")
    sys.exit(main())
