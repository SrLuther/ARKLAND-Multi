#!/usr/bin/env python3
"""Integridade de testes: compara BASE x HEAD e exige justificativa para enfraquecimentos.

Detecta (por arquivo/funcao, via AST; ANALISE ESTATICA, nao prova equivalencia semantica):

* legado (Fase 1): testes removidos/renomeados; reducao do numero de asserts (``assert``, ``self.assert*``/
  ``mock.assert_*``, ``pytest.raises``/``warns``); novos ``skip``/``skipif``/``xfail``/``importorskip``;
  aumento de tolerancias (``approx(rel/abs)``, ``timeout``, ``delta``/``places``); ``except: pass`` e
  ``contextlib.suppress`` novos; novas marcacoes ``# noqa``/``type: ignore``/``pyright: ignore``; suites
  removidas do pipeline e novos ``--ignore``/``--deselect``/``-k "not ..."``;
* Fase 1.1: asserts constantes/tautologicos (``assert True``, ``assert 1``, ``assert x == x``,
  ``assert (cond, "msg")``, ``assert x or True``...) ``tautology_added``; asserts trocados por verificacoes mais
  fracas com a mesma contagem ``assert_weakened``; valores esperados literais substituidos
  ``expected_value_changed`` (revisao); patches/mocks do proprio sujeito sob teste ``subject_mocked`` (heuristica);
  excecoes largas engolidas / ``pytest.raises(Exception)`` sem ``match`` ``exception_swallowed_added`` /
  ``broad_raises_added``; ``__test__ = False``/``collect_ignore`` ``skip_added``; tolerancias ``atol``/``rtol``/
  ``abs(a-b) < k``; fixtures/``conftest`` alterados ``conftest_changed``/``fixture_changed``/``fixture_removed``/
  ``autouse_fixture_added``; ``# pragma: no cover``/``pylint: disable``; alteracao dos proprios mecanismos de
  protecao ``protection_changed`` (este script, executor, guarda, testes dos gates...).

Todo item bloqueia salvo justificativa. Fontes aceitas:

1. ``docs/audits/test_change_justifications.json`` (``id`` glob + ``reason`` + ``evidence``). Formato LEGADO
   continua valido (regime transitorio) APENAS para os tipos da Fase 1 e sem ``--strict-justifications``.
2. Tipos NOVOS (Fase 1.1) e ``--strict-justifications`` exigem ``id`` EXATO e revisao independente:
   ``reviewer``, ``reviewer_independent: true``, ``diff_sha256`` (hash do diff base..head do arquivo; o script
   imprime o valor esperado), ``commit`` (commit da revisao; ancestral de HEAD). O revisor nao pode ser autor
   das alteracoes do arquivo. Mudou o arquivo depois => o hash deixa de bater => justificativa invalida.
3. Trailer ``Test-Change: <motivo>; Evidence: <ref>`` (somente tipos legados, regime transitorio).

Sem justificativa => exit 1. Base que nao resolve => exit 2 (fail-closed). So leitura.

Limites HONESTOS: a analise e sintatica. Falsos positivos conhecidos: reformatar/reescrever uma expressao esperada
de modo equivalente (``== 5`` -> ``== 2 + 3``), renomear variavel dentro de asserts com literal. Falsos negativos
conhecidos: mudancas no ARRANJO do teste (setup/dados/fixtures de dados) que alteram o comportamento sem tocar o
assert; asserts delegados a helpers; equivalencia semantica; testes JS (so marcadores de skip); ``if cond: return``
no inicio do teste; reducao de cobertura. A revisao independente do autor e DECLARADA no JSON e comparada por nome/
e-mail com os autores git: nao ha como provar independencia real offline.

Uso: check_test_integrity.py [--base origin/main] [--head HEAD | --worktree] [--strict-justifications]
                             [--protect GLOB]... [--json-out PATH]
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
JUSTIFICATIONS_REL = "docs/audits/test_change_justifications.json"
SKIP_NAMES = {"skip", "skipif", "xfail", "importorskip", "skipTest", "skipUnless"}
TOL_KW = {"rel", "abs", "delta", "places", "timeout"}
_TOL_EXTRA_KW = {"atol", "rtol", "rel_tol", "abs_tol", "tolerance", "tol", "eps", "epsilon"}
_TEST_DIR = re.compile(r"(^|/)tests?/")
_TEST_EXT = (".py", ".cjs", ".js", ".mjs")
_SUPPRESS = re.compile(r"#\s*(noqa|type:\s*ignore|pyright:\s*ignore|pragma:\s*no\s*cover|pylint:\s*disable|"
                       r"mypy:\s*ignore-errors|ruff:\s*noqa|fmt:\s*(off|skip))", re.I)
_PIPELINE_FILES = re.compile(r"^(pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml|_release\.ps1|build\.bat|"
                             r"scripts/[^/]+\.(ps1|bat|sh|py)|\.github/workflows/.+\.ya?ml|\.githooks/.+)$")
_SUITE_TOKEN = re.compile(r"[\w./\\-]*test_[\w.-]+\.py|[\w./\\-]*/tests?/?(?=[\s\"',;]|$)")
_SUPPRESSION_TOKEN = re.compile(r"--ignore(?:-glob)?[= ]\S+|--deselect[= ]\S+|-k\s+[\"']?not\s[^\"'\n]*|--no-header-skip")
_TRAILER = re.compile(r"^Test-Change:\s*(?P<reason>.+?);\s*Evidence:\s*(?P<evidence>.+?)\s*$", re.M)
_DEFAULT_TOL = {"rel": 1e-6, "abs": 1e-12}
# Mecanismos de protecao: qualquer alteracao exige justificativa com revisao independente.
DEFAULT_PROTECTED = (
    "scripts/check_test_integrity.py", "scripts/run_tests_isolated.py", "ark_test_isolation/*",
    "pytest.ini", "tests/gates/test_gates_test_integrity.py", "tests/executor/*", "tests/isolation/*",
)
# Tipos introduzidos na Fase 1.1: exigem justificativa com revisao independente e id EXATO (sem glob).
REVIEW_KINDS = frozenset({
    "tautology_added", "assert_weakened", "expected_value_changed", "subject_mocked",
    "exception_swallowed_added", "broad_raises_added", "conftest_changed", "fixture_changed", "fixture_removed",
    "autouse_fixture_added", "protection_changed",
})
REVIEW_FIELDS = ("reviewer", "reviewer_independent", "diff_sha256", "commit")
_PATCH_FUNCS = {"patch", "setattr", "object", "dict", "multiple"}
_NOT_SUBJECT = {"patch", "object", "setattr", "Mock", "MagicMock", "AsyncMock", "monkeypatch", "raises", "warns",
                "approx", "fixture", "len", "print", "isinstance", "str", "int", "list", "dict", "set", "tuple"}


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
    legacy: bool = False
    review_error: str = ""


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
    tautologies: int = 0
    weak: int = 0
    strong: int = 0
    literal_asserts: Counter[str] = field(default_factory=Counter)
    swallow_broad: int = 0
    broad_raises: int = 0
    subject_patches: Counter[str] = field(default_factory=Counter)
    is_fixture: bool = False
    autouse: bool = False
    fixture_hash: str = ""


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _src(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001 - nó exótico: usa dump estrutural
        return ast.dump(node)


def _is_const(node: ast.AST) -> bool:
    """Literal puro (constantes, e coleções/unários de literais)."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd, ast.Not)):
        return _is_const(node.operand)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return all(_is_const(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(k is not None and _is_const(k) for k in node.keys) and all(_is_const(v) for v in node.values)
    return False


def _const_value(node: ast.AST) -> tuple[bool, Any]:
    try:
        return True, ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return False, None


def _is_tautology(test: ast.AST) -> bool:
    """Assert que NUNCA pode falhar (constante verdadeira, x == x, tupla, ``... or True``)."""
    if isinstance(test, ast.Tuple):
        return bool(test.elts)  # assert (cond, "msg"): tupla nao vazia e sempre verdadeira
    ok, val = _const_value(test) if _is_const(test) else (False, None)
    if ok and not isinstance(test, ast.Tuple):
        return bool(val)
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        ok2, v2 = _const_value(test.operand) if _is_const(test.operand) else (False, None)
        return ok2 and not v2
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
        return any(_is_tautology(v) for v in test.values)
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        return all(_is_tautology(v) for v in test.values)
    if isinstance(test, ast.Compare):
        left = test.left
        if all(isinstance(op, (ast.Eq, ast.Is, ast.LtE, ast.GtE)) for op in test.ops):
            prev = left
            same = True
            for comp in test.comparators:
                same = same and _src(prev) == _src(comp)
                prev = comp
            pure = not any(isinstance(n, ast.Call) for n in ast.walk(test))  # f() == f() pode nao ser tautologia
            if same and pure:
                return True
        if (isinstance(left, ast.Call) and _call_name(left.func) == "len" and len(test.ops) == 1
                and isinstance(test.ops[0], ast.GtE) and isinstance(test.comparators[0], ast.Constant)
                and test.comparators[0].value == 0):
            return True
        if all(_is_const(c) for c in [left, *test.comparators]) and len(test.ops) == 1:
            try:
                return bool(eval(compile(ast.Expression(test), "<assert>", "eval"), {"__builtins__": {}}))  # noqa: S307 - so literais (verificado acima)
            except Exception:  # noqa: BLE001
                return False
    return False


def _is_weak(test: ast.AST) -> bool:
    """Verificacao fraca: truthiness de nome/atributo, ``is not None``, isinstance, ``len(x) > 0``."""
    if isinstance(test, (ast.Name, ast.Attribute)):
        return True
    if isinstance(test, ast.Call) and _call_name(test.func) in ("isinstance", "callable", "hasattr"):
        return True
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        op, comp = test.ops[0], test.comparators[0]
        if isinstance(op, (ast.IsNot, ast.NotEq)) and isinstance(comp, ast.Constant) and comp.value is None:
            return True
        if (isinstance(test.left, ast.Call) and _call_name(test.left.func) == "len" and isinstance(op, ast.Gt)
                and isinstance(comp, ast.Constant) and comp.value == 0):
            return True
    return False


def _literal_signature(test: ast.AST) -> str | None:
    """Assinatura ``esq OP literal`` de um assert de comparacao contra literal (valor esperado)."""
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        left, right = test.left, test.comparators[0]
        if _is_const(right) and not _is_const(left):
            return f"{_src(left)} {type(test.ops[0]).__name__} {_src(right)}"
        if _is_const(left) and not _is_const(right):
            return f"{_src(right)} {type(test.ops[0]).__name__} {_src(left)}"
    return None


def _record_tol(stats: FuncStats, kind: str, value: ast.AST) -> None:
    try:
        const = ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return
    if isinstance(const, (int, float)) and not isinstance(const, bool):
        v = float(const)
        if kind == "places":
            v = -v  # mais casas decimais = mais rigor; guardado negado: "maior" = mais frouxo
        stats.tolerances[kind] = max(stats.tolerances.get(kind, float("-inf")), v)


def _called_names(node: ast.AST) -> set[str]:
    out: set[str] = set()
    for c in ast.walk(node):
        if isinstance(c, ast.Call):
            n = _call_name(c.func)
            if n and n not in _NOT_SUBJECT and not n.startswith("assert"):
                out.add(n)
    return out


def _patch_target(call: ast.Call) -> tuple[str, str] | None:
    """Alvo textual de ``patch``/``patch.object``/``monkeypatch.setattr``: (nome final, caminho completo)."""
    name = _call_name(call.func)
    if name not in _PATCH_FUNCS or not call.args:
        return None
    a0 = call.args[0]
    if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
        if name == "patch" or name == "setattr":
            path = a0.value
            return path.rsplit(".", 1)[-1], path
    if len(call.args) > 1 and isinstance(call.args[1], ast.Constant) and isinstance(call.args[1].value, str):
        return call.args[1].value, f"{_src(a0)}.{call.args[1].value}"
    return None


def _broad_exc(type_node: ast.AST | None) -> bool:
    if type_node is None:
        return True
    if isinstance(type_node, ast.Tuple):
        return any(_broad_exc(e) for e in type_node.elts)
    return _call_name(type_node) in ("Exception", "BaseException")


def _handler_swallows(body: list[ast.stmt]) -> bool:
    for n in ast.walk(ast.Module(body=body, type_ignores=[])):
        if isinstance(n, (ast.Raise, ast.Assert)):
            return False
        if isinstance(n, ast.Call) and _call_name(n.func) in ("fail", "skip", "xfail", "exit", "_exit", "abort"):
            return False
    return True


def _scan(node: ast.AST, stats: FuncStats, subject: str = "") -> None:
    called = _called_names(node)
    for child in ast.walk(node):
        if isinstance(child, ast.Assert):
            stats.asserts += 1
            if _is_tautology(child.test):
                stats.tautologies += 1
            elif _is_weak(child.test):
                stats.weak += 1
            else:
                stats.strong += 1
            sig = _literal_signature(child.test)
            if sig:
                stats.literal_asserts[sig] += 1
            t = child.test
            if (isinstance(t, ast.Compare) and len(t.ops) == 1 and isinstance(t.ops[0], (ast.Lt, ast.LtE))
                    and isinstance(t.left, ast.Call) and _call_name(t.left.func) == "abs"):
                _record_tol(stats, "abs_cmp", t.comparators[0])
        elif isinstance(child, ast.Call):
            name = _call_name(child.func)
            if name.startswith("assert") or name in ("raises", "warns"):
                stats.asserts += 1
                if name in ("assertTrue", "assertFalse", "assertIsNotNone", "assertIsInstance"):
                    if child.args and name == "assertTrue" and _is_const(child.args[0]) and _const_value(child.args[0])[1]:
                        stats.tautologies += 1
                    elif child.args and name == "assertFalse" and _is_const(child.args[0]) and not _const_value(child.args[0])[1]:
                        stats.tautologies += 1
                    else:
                        stats.weak += 1
                elif name.startswith("assert"):
                    if (name in ("assertEqual", "assertEquals", "assertIs") and len(child.args) >= 2
                            and _src(child.args[0]) == _src(child.args[1])):
                        stats.tautologies += 1
                    else:
                        stats.strong += 1
            if name == "raises" and child.args and _broad_exc(child.args[0]) and not any(
                    kw.arg == "match" for kw in child.keywords):
                stats.broad_raises += 1
            if name == "approx":
                for kw in child.keywords:
                    _record_tol(stats, f"approx.{kw.arg}", kw.value)
            for kw in child.keywords:
                if kw.arg in ("timeout", "delta", "places"):
                    _record_tol(stats, str(kw.arg), kw.value)
                elif kw.arg in _TOL_EXTRA_KW:
                    _record_tol(stats, str(kw.arg), kw.value)
            if name == "suppress":
                stats.suppress += 1
            tgt = _patch_target(child)
            if tgt and subject:
                last, path = tgt
                parts = path.replace("/", ".").split(".")
                if last in called or subject in parts:
                    stats.subject_patches[path] += 1
        if isinstance(child, (ast.Attribute, ast.Name)):
            name = _call_name(child)
            if name in SKIP_NAMES:
                stats.skips[name] += 1
        if isinstance(child, ast.Assign):
            for tgt_node in child.targets:
                if isinstance(tgt_node, ast.Name) and tgt_node.id in ("__test__", "collect_ignore", "collect_ignore_glob"):
                    stats.skips[f"disabled:{tgt_node.id}"] += 1
        elif isinstance(child, ast.ExceptHandler):
            body = child.body
            if len(body) == 1 and (isinstance(body[0], ast.Pass) or
                                   (isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                                    and body[0].value.value is Ellipsis)):
                stats.suppress += 1
            elif _broad_exc(child.type) and _handler_swallows(body):
                stats.swallow_broad += 1
    del called


def _fixture_info(node: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[bool, bool]:
    for deco in node.decorator_list:
        target = deco.func if isinstance(deco, ast.Call) else deco
        if _call_name(target) == "fixture":
            autouse = isinstance(deco, ast.Call) and any(
                kw.arg == "autouse" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                for kw in deco.keywords)
            return True, autouse
    return False, False


def analyze_python(source: str, subject: str = "") -> dict[str, FuncStats]:
    """Estatísticas por função (qualname) + ``<module>`` para o nível de módulo."""
    tree = ast.parse(source)
    result: dict[str, FuncStats] = {}
    module = FuncStats()

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = f"{prefix}{node.name}"
                stats = FuncStats(is_test=node.name.startswith("test"))
                stats.is_fixture, stats.autouse = _fixture_info(node)
                if stats.is_fixture:
                    stats.fixture_hash = hashlib.sha256(ast.dump(node).encode("utf-8")).hexdigest()
                _scan(node, stats, subject)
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


def _subject_of(path: str) -> str:
    stem = Path(path).stem
    return stem[5:] if stem.startswith("test_") else (stem[:-5] if stem.endswith("_test") else "")


def analyze(path: str, source: str) -> dict[str, FuncStats]:
    if path.endswith(".py"):
        return analyze_python(source, _subject_of(path))
    return analyze_text(source)


def _weaker_tol(kind: str, new: float, prev: float) -> bool:
    return new > prev  # "places" e armazenado negado, entao a regra e uniforme


def _ast_equal(a: str, b: str) -> bool:
    try:
        return ast.dump(ast.parse(a)) == ast.dump(ast.parse(b))
    except SyntaxError:
        return False


# --------------------------------------------------------------------------- comparação
def compare_file(old_path: str, new_path: str, old_src: str | None, new_src: str | None) -> list[Item]:
    items: list[Item] = []
    if new_src is None:
        return [Item(f"test_file_removed:{old_path}", "test_file_removed", old_path, "arquivo de teste removido")]
    if old_path != new_path:
        items.append(Item(f"test_file_renamed:{old_path}->{new_path}", "test_file_renamed", new_path,
                          f"renomeado de {old_path}"))
    if Path(new_path).name == "conftest.py" and (old_src is None or not _ast_equal(old_src, new_src)):
        items.append(Item(f"conftest_changed:{new_path}", "conftest_changed", new_path,
                          "conftest novo" if old_src is None else "conftest alterado (fixtures/hooks globais)"))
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
            if o.is_fixture:
                items.append(Item(f"fixture_removed:{new_path}::{qual}", "fixture_removed", new_path,
                                  "fixture removida"))
            continue
        if n.asserts < o.asserts:
            items.append(Item(f"asserts_reduced:{new_path}::{qual}", "asserts_reduced", new_path,
                              f"{o.asserts} -> {n.asserts}"))
        elif n.asserts >= o.asserts and o.literal_asserts:
            lost = o.literal_asserts - n.literal_asserts
            if lost:
                items.append(Item(f"expected_value_changed:{new_path}::{qual}", "expected_value_changed", new_path,
                                  "assert(s) com valor esperado literal alterado/removido: "
                                  + "; ".join(sorted(lost)[:3]) + " (revisar: pode ser reescrita equivalente)"))
        if n.weak > o.weak and n.strong < o.strong:
            items.append(Item(f"assert_weakened:{new_path}::{qual}", "assert_weakened", new_path,
                              f"verificacoes fortes {o.strong} -> {n.strong}; fracas {o.weak} -> {n.weak}"))
        for kind, val in n.tolerances.items():
            prev = o.tolerances.get(kind, _DEFAULT_TOL.get(kind.split(".")[-1]) if kind.startswith("approx") else None)
            if prev is not None and _weaker_tol(kind, val, prev):
                items.append(Item(f"tolerance_increased:{new_path}::{qual}:{kind}", "tolerance_increased",
                                  new_path, f"{kind}: {abs(prev) if kind == 'places' else prev} -> "
                                  f"{abs(val) if kind == 'places' else val}"))
        if o.is_fixture and n.is_fixture and o.fixture_hash != n.fixture_hash:
            items.append(Item(f"fixture_changed:{new_path}::{qual}", "fixture_changed", new_path,
                              "corpo/decoradores da fixture alterados (pode mascarar falhas)"))
    for qual, n in new.items():
        o2 = old.get(qual, FuncStats())
        for marker, count in n.skips.items():
            if count > o2.skips.get(marker, 0):
                items.append(Item(f"skip_added:{new_path}::{qual}:{marker}", "skip_added", new_path,
                                  f"{marker} {o2.skips.get(marker, 0)} -> {count}"))
        if old_src is not None and n.suppress > o2.suppress:
            items.append(Item(f"suppress_added:{new_path}::{qual}", "suppress_added", new_path,
                              f"{o2.suppress} -> {n.suppress}"))
        if n.tautologies > o2.tautologies:
            items.append(Item(f"tautology_added:{new_path}::{qual}", "tautology_added", new_path,
                              f"asserts constantes/tautologicos {o2.tautologies} -> {n.tautologies}"))
        if n.swallow_broad > o2.swallow_broad:
            items.append(Item(f"exception_swallowed_added:{new_path}::{qual}", "exception_swallowed_added", new_path,
                              f"except largo sem raise/assert {o2.swallow_broad} -> {n.swallow_broad}"))
        if n.broad_raises > o2.broad_raises:
            items.append(Item(f"broad_raises_added:{new_path}::{qual}", "broad_raises_added", new_path,
                              f"pytest.raises(Exception) sem match {o2.broad_raises} -> {n.broad_raises}"))
        for tgt, count in n.subject_patches.items():
            if count > o2.subject_patches.get(tgt, 0):
                items.append(Item(f"subject_mocked:{new_path}::{qual}:{tgt}", "subject_mocked", new_path,
                                  f"patch/mock do sujeito sob teste ({tgt}) — heuristica, revisar"))
        if n.is_fixture and n.autouse and not o2.autouse:
            items.append(Item(f"autouse_fixture_added:{new_path}::{qual}", "autouse_fixture_added", new_path,
                              "fixture autouse nova/alterada (afeta todos os testes)"))
    old_marks = len(_SUPPRESS.findall(old_src or ""))
    new_marks = len(_SUPPRESS.findall(new_src))
    if old_src is not None and new_marks > old_marks:
        items.append(Item(f"lint_suppression_added:{new_path}", "lint_suppression_added", new_path,
                          f"noqa/type:ignore/pragma {old_marks} -> {new_marks}"))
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


ACCEPTANCES_REL = "docs/audits/operator_acceptances.json"


def operator_acceptance_for(root: Path, item_id: str) -> str:
    """Texto do aceite EXPLICITO do operador para ``item_id`` (vazio se nao houver).

    Nao e revisao independente: o item continua marcado como risco aberto. Fail-closed: sem accepted_by/date/reason
    ou com JSON ilegivel nada e aceito."""
    try:
        sec = json.loads((root / ACCEPTANCES_REL).read_text(encoding="utf-8"))["test_integrity"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    if not isinstance(sec, dict) or not all(str(sec.get(k, "")).strip() for k in ("accepted_by", "date", "reason")):
        return ""
    if item_id not in sec.get("accepted_ids", []):
        return ""
    return f"ACEITO PELO OPERADOR em {sec['date']} ({sec['accepted_by']}): {sec['reason']} [NAO e revisao independente]"


def load_justifications(root: Path) -> list[dict[str, Any]]:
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


def diff_sha256(root: Path, base: str, head: str | None, path: str) -> str:
    """Hash do diff base..head (ou base..worktree) de ``path``: liga a justificativa ao conteúdo exato revisado."""
    args = ["diff", "--no-ext-diff", "--no-color", "--no-renames", "--binary", base] + ([head] if head else []) + ["--", path]
    out = _git(root, *args).stdout
    if not out and head is None:  # arquivo nao rastreado na worktree
        p = root / path
        if p.is_file():
            out = "UNTRACKED\n" + p.read_text(encoding="utf-8", errors="replace")
    return hashlib.sha256(out.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _authors(root: Path, base: str, head: str | None, path: str) -> set[str]:
    out = _git(root, "log", "--format=%an%n%ae", f"{base}..{head or 'HEAD'}", "--", path, check=False).stdout
    names = {ln.strip().lower() for ln in out.splitlines() if ln.strip()}
    if head is None:  # alteracoes nao commitadas: o autor provavel e o usuario git configurado
        for key in ("user.name", "user.email"):
            v = _git(root, "config", key, check=False).stdout.strip().lower()
            if v:
                names.add(v)
    return names


def verify_review(root: Path, row: dict[str, Any], item: Item, base: str, head: str | None) -> str:
    """'' se a justificativa tem revisao independente valida; senao o motivo da rejeicao."""
    missing = [f for f in REVIEW_FIELDS if not row.get(f)]
    if missing:
        return f"campos de revisao ausentes: {', '.join(missing)}"
    if row.get("reviewer_independent") is not True:
        return "reviewer_independent deve ser true (declaracao explicita)"
    reviewer = str(row["reviewer"]).strip().lower()
    if not reviewer:
        return "reviewer vazio"
    if reviewer in _authors(root, base, head, item.path):
        return "revisor e autor das alteracoes do arquivo (nao independente)"
    expected = diff_sha256(root, base, head, item.path)
    if str(row["diff_sha256"]).strip().lower() != expected:
        return f"diff_sha256 nao confere (diff atual do arquivo: {expected})"
    commit = _git(root, "rev-parse", "--verify", "--quiet", f"{row['commit']}^{{commit}}", check=False)
    if commit.returncode != 0:
        return "commit da revisao nao resolve"
    anc = _git(root, "merge-base", "--is-ancestor", commit.stdout.strip(), head or "HEAD", check=False)
    if anc.returncode != 0:
        return "commit da revisao nao e ancestral de HEAD"
    return ""


def new_justification_rows(root: Path, base: str, head: str | None) -> list[dict[str, Any]]:
    """Linhas do JSON de justificativas que NAO existem (identicas) na base: novas ou alteradas."""
    old_text = _show(root, base, JUSTIFICATIONS_REL)
    try:
        old_rows = json.loads(old_text)["justifications"] if old_text else []
    except (ValueError, KeyError, TypeError):
        old_rows = []
    old = {json.dumps(r, sort_keys=True) for r in old_rows if isinstance(r, dict)}
    return [r for r in load_justifications(root) if json.dumps(r, sort_keys=True) not in old]


def apply_justifications(root: Path, result: Result, base: str, head: str | None, *, strict: bool = False) -> None:
    rows = load_justifications(root)
    for row in rows:
        if not (row.get("id") and str(row.get("reason", "")).strip() and str(row.get("evidence", "")).strip()):
            raise IntegrityError(f"justificativa inválida (id/reason/evidence obrigatórios): {row!r}")
    trail = trailers(root, base, head)
    for item in result.items:
        needs_review = strict or item.kind in REVIEW_KINDS
        for row in rows:
            rid = str(row["id"])
            if needs_review:
                if rid != item.id:  # sem glob/curinga para tipos que exigem revisao
                    continue
                why = verify_review(root, row, item, base, head)
                if why:
                    item.review_error = why
                    continue
                item.justified_by = (f"{row['reason']} [evidência: {row['evidence']}] [revisor independente "
                                     f"declarado: {row['reviewer']}; commit {str(row['commit'])[:10]}]")
                item.open_risk = row.get("status") == "open_risk"
                item.review_error = ""
                break
            if fnmatch.fnmatchcase(item.id, rid):
                if all(row.get(f) for f in REVIEW_FIELDS):
                    # Fase 1.1: campos de revisao presentes => a revisao PRECISA ser valida. Uma justificativa que
                    # declara revisor independente nao pode ser aceita sem verificacao (nem cair em regime legado).
                    why = verify_review(root, row, item, base, head)
                    if why:
                        item.review_error = why
                        break
                    item.justified_by = (f"{row['reason']} [evidência: {row['evidence']}] [revisor independente "
                                         f"declarado: {row['reviewer']}; commit {str(row['commit'])[:10]}]")
                    item.review_error = ""
                else:
                    item.justified_by = (f"{row['reason']} [evidência: {row['evidence']}] "
                                         "[LEGADO: sem revisor independente]")
                    item.legacy = True
                item.open_risk = row.get("status") == "open_risk"
                break
        else:
            if not needs_review:
                for reason, evidence, files in trail:
                    if item.path in files:
                        item.justified_by = f"trailer Test-Change: {reason} [evidência: {evidence}] [LEGADO: autodeclarado]"
                        item.legacy = True
                        break
        if not item.justified_by:
            accepted = operator_acceptance_for(root, item.id)
            if accepted:
                item.justified_by = accepted
                item.open_risk = True
                item.review_error = ""
        if not item.justified_by and needs_review and not item.review_error:
            item.review_error = ("exige justificativa com id EXATO e revisao independente (reviewer, "
                                 "reviewer_independent, diff_sha256, commit)")


def run(root: Path, base: str, head: str | None, *, strict: bool = False,
        protected: tuple[str, ...] = DEFAULT_PROTECTED) -> Result:
    base_sha = resolve(root, base, "base")
    head_sha = resolve(root, head, "head") if head else None
    result = Result()
    for status, old_path, new_path in changed_files(root, base_sha, head_sha):
        read_new = (lambda p: _read_worktree(root, p)) if head_sha is None else (lambda p: _show(root, head_sha, p))
        if is_test_path(old_path) or is_test_path(new_path):
            # Arquivo novo: skip/xfail, tautologias, conftest etc. (novos testes legitimos nao enfraquecem nada).
            old_src = None if status == "A" else _show(root, base_sha, old_path)
            new_src = read_new(new_path) if status != "D" else None
            result.items.extend(compare_file(old_path, new_path, old_src, new_src))
        elif _PIPELINE_FILES.match(new_path) or _PIPELINE_FILES.match(old_path):
            result.items.extend(compare_pipeline(
                new_path, _show(root, base_sha, old_path), read_new(new_path) if status != "D" else None))
        for pth in {old_path, new_path}:
            if any(fnmatch.fnmatchcase(pth, g) for g in protected) and pth != JUSTIFICATIONS_REL:
                result.items.append(Item(f"protection_changed:{pth}", "protection_changed", pth,
                                         "mecanismo de protecao alterado (status "
                                         f"{status}): exige revisao independente"))
                break
    apply_justifications(root, result, base_sha, head_sha, strict=strict)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--worktree", action="store_true", help="compara a base com a worktree (inclui não commitado)")
    parser.add_argument("--strict-justifications", action="store_true",
                        help="todos os tipos exigem revisao independente (fim do regime transitorio)")
    parser.add_argument("--protect", action="append", default=[], help="glob adicional de arquivo protegido")
    parser.add_argument("--json-out", default=None, help="grava relatorio JSON (itens, hash deste script, refs)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    protected = (*DEFAULT_PROTECTED, *args.protect)
    try:
        result = run(root, args.base, None if args.worktree else args.head, strict=args.strict_justifications,
                     protected=protected)
    except IntegrityError as exc:
        print(f"BLOQUEIO (fail-closed): {exc}", file=sys.stderr)
        return 2
    justified = [i for i in result.items if i.justified_by]
    for i in justified:
        flag = " [RISCO ABERTO]" if i.open_risk else ""
        print(f"JUSTIFICADO{flag}: {i.id} ({i.detail}) -> {i.justified_by}")
    legacy = [i for i in justified if i.legacy]
    if legacy:
        print(f"AVISO: {len(legacy)} justificativa(s) em formato LEGADO (sem revisor independente); "
              "migrar para o formato revisado e usar --strict-justifications", file=sys.stderr)
    try:
        fresh = new_justification_rows(root, resolve(root, args.base, "base"), None if args.worktree else "HEAD")
    except IntegrityError:
        fresh = []
    unreviewed = [r for r in fresh if not all(r.get(f) for f in REVIEW_FIELDS)]
    if unreviewed:
        print(f"AVISO: {len(unreviewed)} justificativa(s) NOVA(S)/ALTERADA(S) em relacao a base sem revisao independente "
              f"({', '.join(str(r.get('id'))[:60] for r in unreviewed[:3])}...); com --strict-justifications nao "
              "justificam nada", file=sys.stderr)
    if args.json_out:
        try:
            self_hash = hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            Path(args.json_out).write_text(json.dumps({
                "schema_version": 1, "tool": "check_test_integrity", "tool_sha256": self_hash,
                "base": args.base, "head": None if args.worktree else args.head, "strict": args.strict_justifications,
                "new_justification_rows": len(fresh), "new_rows_without_review": len(unreviewed),
                "items": [{"id": i.id, "kind": i.kind, "path": i.path, "detail": i.detail,
                           "justified": bool(i.justified_by), "legacy": i.legacy, "review_error": i.review_error}
                          for i in result.items]}, indent=2, sort_keys=True), encoding="utf-8")
        except OSError as exc:
            print(f"BLOQUEIO (fail-closed): nao foi possivel gravar --json-out: {exc}", file=sys.stderr)
            return 2
    if result.blocked:
        print("BLOQUEIO: alterações de teste sem justificativa:", file=sys.stderr)
        base_sha = resolve(root, args.base, "base")
        head_sha = None if args.worktree else resolve(root, args.head, "head")
        for i in result.blocked:
            extra = ""
            if i.kind in REVIEW_KINDS or args.strict_justifications:
                extra = f" [diff_sha256 esperado={diff_sha256(root, base_sha, head_sha, i.path)}]"
            why = f" | motivo da rejeicao: {i.review_error}" if i.review_error else ""
            print(f"  - {i.id}: {i.detail}{extra}{why}", file=sys.stderr)
        print(f"Registre em {JUSTIFICATIONS_REL} (tipos novos: id exato + reviewer/reviewer_independent/diff_sha256/"
              "commit) ou use trailer 'Test-Change: <motivo>; Evidence: <ref>' (somente tipos legados).",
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
