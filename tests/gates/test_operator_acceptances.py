"""Aceites explicitos do operador: fail-closed, escopo limitado e nunca equivalentes a revisao independente."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

from .gates_helpers import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import check_test_integrity as cti  # noqa: E402
import static_analysis_baseline as sab  # noqa: E402

REL = "docs/audits/operator_acceptances.json"
FULL = {"accepted_by": "operador (teste)", "date": "2026-01-01", "reason": "motivo de teste"}


def _write(root: Path, data: dict[str, object]) -> None:
    (root / REL).parent.mkdir(parents=True, exist_ok=True)
    (root / REL).write_text(json.dumps(data), encoding="utf-8")


def test_missing_file_accepts_nothing(tmp_path: Path) -> None:
    assert sab.load_acceptance(tmp_path, "strict_zero") == {}
    assert cti.operator_acceptance_for(tmp_path, "x") == ""


def test_unreadable_json_accepts_nothing(tmp_path: Path) -> None:
    (tmp_path / REL).parent.mkdir(parents=True)
    (tmp_path / REL).write_text("{nao e json", encoding="utf-8")
    assert sab.load_acceptance(tmp_path, "strict_zero") == {}
    assert cti.operator_acceptance_for(tmp_path, "x") == ""


def test_acceptance_without_who_when_why_is_ignored(tmp_path: Path) -> None:
    _write(tmp_path, {"strict_zero": {"max_totals": {"ruff": 1}},
                      "test_integrity": {"accepted_ids": ["a"], "accepted_by": "x", "date": "d"}})
    assert sab.load_acceptance(tmp_path, "strict_zero") == {}
    assert cti.operator_acceptance_for(tmp_path, "a") == ""


def test_test_integrity_acceptance_is_exact_id_and_not_independent(tmp_path: Path) -> None:
    _write(tmp_path, {"test_integrity": {**FULL, "accepted_ids": ["subject_mocked:t.py::f:x"]}})
    got = cti.operator_acceptance_for(tmp_path, "subject_mocked:t.py::f:x")
    assert "ACEITO PELO OPERADOR" in got and "NAO e revisao independente" in got
    assert cti.operator_acceptance_for(tmp_path, "subject_mocked:t.py::f:y") == ""
    assert cti.operator_acceptance_for(tmp_path, "subject_mocked:t.py::*") == ""


def test_strict_zero_accepts_only_up_to_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _write(tmp_path, {"strict_zero": {**FULL, "max_totals": {"ruff": 2, "mypy": 0, "pyright": 0}}})
    args = argparse.Namespace()
    monkeypatch.setattr(sab, "validate_configs", lambda root: {})
    monkeypatch.setattr(sab, "list_scope_files", lambda root: [])
    monkeypatch.setattr(sab, "selected", lambda a: ["ruff", "mypy", "pyright"])
    monkeypatch.setattr(sab, "collect", lambda files, root, tools: {"ruff": [1, 2], "mypy": [], "pyright": []})
    assert sab.cmd_strict_zero(args, tmp_path) == 0
    assert "ACEITO PELO OPERADOR" in capsys.readouterr().out
    monkeypatch.setattr(sab, "collect", lambda files, root, tools: {"ruff": [1, 2, 3], "mypy": [], "pyright": []})
    assert sab.cmd_strict_zero(args, tmp_path) == 1
    monkeypatch.setattr(sab, "collect", lambda files, root, tools: {"ruff": [], "mypy": [1], "pyright": []})
    assert sab.cmd_strict_zero(args, tmp_path) == 1


def test_strict_zero_without_acceptance_blocks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    args = argparse.Namespace()
    monkeypatch.setattr(sab, "validate_configs", lambda root: {})
    monkeypatch.setattr(sab, "list_scope_files", lambda root: [])
    monkeypatch.setattr(sab, "selected", lambda a: ["ruff"])
    monkeypatch.setattr(sab, "collect", lambda files, root, tools: {"ruff": [1]})
    assert sab.cmd_strict_zero(args, tmp_path) == 1
