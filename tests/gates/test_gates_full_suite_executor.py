"""Gate full_suite com evidencia do executor oficial (scripts/run_tests_isolated.py), Fase 1.1.

Repositorios descartaveis em tmp_path; nenhum dado real. Cobre: evidencia valida do executor passa; cada campo
forte ausente/invalido bloqueia (fail-closed).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

from .gates_helpers import SCRIPTS, commit, git, init_repo, write


def _load_gates() -> ModuleType:
    spec = importlib.util.spec_from_file_location("_check_release_gates_under_test", SCRIPTS / "check_release_gates.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


GATES = _load_gates()


def _evidence(tmp_path: Path, **over: object) -> tuple[Path, Path]:
    repo = init_repo(tmp_path / "repo")
    write(repo, "README.md", "x\n")
    commit(repo, "base")
    out = tmp_path / "ev"
    out.mkdir()
    junit = b"<testsuite tests='3'/>"
    (out / "run.junit.xml").write_bytes(junit)
    data: dict[str, object] = {
        "tool": "run_tests_isolated", "exit_code": 0, "passed": 3, "failed": 0, "errors": 0, "skipped": 0,
        "isolated": True, "isolation_valid": True, "nested": False, "dirty": False, "selection_narrowed": False,
        "commit": git(repo, "rev-parse", "HEAD"), "log": "run.junit.xml",
        "log_sha256": hashlib.sha256(junit).hexdigest()}
    data.update(over)
    path = out / "run.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return repo, path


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
