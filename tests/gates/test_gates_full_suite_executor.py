"""Gate full_suite com evidencia do executor oficial (scripts/run_tests_isolated.py), Fase 1.1.

Repositorios descartaveis em tmp_path; nenhum dado real. Cobre: evidencia valida do executor passa; cada campo
forte ausente/invalido bloqueia (fail-closed).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from .gates_helpers import SCRIPTS, commit, init_repo, make_executor_evidence, write


def _load_gates() -> ModuleType:
    spec = importlib.util.spec_from_file_location("_check_release_gates_under_test", SCRIPTS / "check_release_gates.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


GATES = _load_gates()


def _evidence(tmp_path: Path, **over: Any) -> tuple[Path, Path]:
    repo = init_repo(tmp_path / "repo")
    write(repo, "README.md", "x\n")
    commit(repo, "base")
    return repo, make_executor_evidence(repo, tmp_path / "ev", "run.junit.xml", **over)


def test_executor_evidence_valid_passes(tmp_path: Path) -> None:
    repo, path = _evidence(tmp_path)
    gate = GATES.gate_full_suite(repo, path)
    assert gate.status == GATES.PASS, gate.detail


@pytest.mark.parametrize("override", [
    {"isolation_valid": False},
    {"isolation_valid": None},
    {"nested": True},
    {"nested": None},
    {"dirty": True},
    {"dirty": None},
    {"selection_narrowed": True},
    {"selection_narrowed": None},
])
def test_executor_evidence_weak_fields_block(tmp_path: Path, override: dict[str, object]) -> None:
    repo, path = _evidence(tmp_path, **override)
    gate = GATES.gate_full_suite(repo, path)
    assert gate.status == GATES.FAIL
    assert "executor" in gate.detail


def test_executor_evidence_with_tampered_log_blocks(tmp_path: Path) -> None:
    repo, path = _evidence(tmp_path)
    (path.parent / "run.junit.xml").write_bytes(b"<testsuite tests='999'/>")
    gate = GATES.gate_full_suite(repo, path)
    assert gate.status == GATES.FAIL
    assert "hash do log" in gate.detail


def test_legacy_or_handwritten_evidence_without_tool_is_refused(tmp_path: Path) -> None:
    """R-02: evidencia manuscrita/legada (sem tool == run_tests_isolated) nao passa, mesmo com contagens perfeitas."""
    repo, path = _evidence(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["tool"]
    path.write_text(json.dumps(data), encoding="utf-8")
    gate = GATES.gate_full_suite(repo, path)
    assert gate.status == GATES.FAIL and "legada/manuscrita" in gate.detail


@pytest.mark.parametrize("override, fragment", [
    ({"suite": "tests"}, "suíte"),
    ({"pytest_exit_code": 1}, "pytest_exit_code"),
    ({"handshake_end": {"violations": 2, "guard_blocks_at_end": True}}, "violações"),
    ({"selftest": {"passed": False}}, "autoteste"),
    ({"passed": 9999}, "contagens divergem"),
    ({"provenance_complete": False}, "proveniência"),
])
def test_executor_strong_fields_are_recomputed(tmp_path: Path, override: dict[str, object], fragment: str) -> None:
    repo, path = _evidence(tmp_path, **override)
    gate = GATES.gate_full_suite(repo, path)
    assert gate.status == GATES.FAIL and fragment in gate.detail, gate.detail


def test_handedited_evidence_digest_mismatch_blocks(tmp_path: Path) -> None:
    repo, path = _evidence(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["skipped"] = 0  # edicao manual sem recalcular o digest
    path.write_text(json.dumps(data), encoding="utf-8")
    gate = GATES.gate_full_suite(repo, path)
    assert gate.status == GATES.FAIL and "digest" in gate.detail


def test_guard_file_changed_after_run_invalidates_evidence(tmp_path: Path) -> None:
    repo, path = _evidence(tmp_path)
    write(repo, "ark_test_isolation/guard.py", "# alterado depois da execucao\n")
    gate = GATES.gate_full_suite(repo, path)
    assert gate.status == GATES.FAIL and "guarda mudou" in gate.detail


def test_evidence_from_other_tree_or_other_commit_is_rejected(tmp_path: Path) -> None:
    """Evidencia vinculada ao commit/arvore efetivamente testado: arvore divergente, ausente ou commit alheio bloqueiam."""
    for name, tree in (("diverge", "0" * 40), ("ausente", None)):
        repo, path = _evidence(tmp_path / name, tree=tree)
        gate = GATES.gate_full_suite(repo, path)
        assert gate.status == GATES.FAIL and "árvore" in gate.detail, gate.detail
    repo, path = _evidence(tmp_path / "ok")
    assert GATES.gate_full_suite(repo, path).status == GATES.PASS
    write(repo, "code.py", "x = 2\n")
    commit(repo, "novo codigo depois da evidencia")  # evidencia do commit anterior; HEAD alterou codigo
    gate = GATES.gate_full_suite(repo, path)
    assert gate.status == GATES.FAIL and "além dos metadados de release" in gate.detail
