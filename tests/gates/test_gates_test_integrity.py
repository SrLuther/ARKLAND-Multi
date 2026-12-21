"""Cenário §17 10 (teste desabilitado/skip/xfail sem justificativa; redução de asserts) e 15."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from .gates_helpers import SCRIPTS, commit, git, init_repo, run_script, write

SCRIPT = SCRIPTS / "check_test_integrity.py"

BASE_TEST = '''import pytest


def test_a():
    assert 1 == 1
    assert 2 == 2


def test_b():
    assert pytest.approx(1.0, rel=1e-6) == 1.0
    assert True


class TestC:
    def test_c(self):
        assert 3 == 3
'''


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    r = init_repo(tmp_path / "repo")
    write(r, "tests/test_x.py", BASE_TEST)
    write(r, "pytest.ini", "[pytest]\ntestpaths = tests plugin/web/tests\n")
    commit(r, "base")
    git(r, "branch", "base")
    return r


def _check(repo: Path, *extra: str):
    return run_script(SCRIPT, "--root", str(repo), "--base", "base", *extra)


def _change(repo: Path, text: str, msg: str = "change") -> None:
    write(repo, "tests/test_x.py", text)
    commit(repo, msg)


def test_adding_tests_and_asserts_is_legitimate(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("assert 2 == 2\n", "assert 2 == 2\n    assert 5 == 5\n") +
            "\n\ndef test_new():\n    assert 9 == 9\n")
    proc = _check(repo)
    assert proc.returncode == 0, proc.stderr


def test_scenario10_skip_and_xfail_without_justification_block(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("def test_a", "@pytest.mark.skip(reason='x')\ndef test_a")
            .replace("def test_b", "@pytest.mark.xfail(strict=True)\ndef test_b"))
    proc = _check(repo)
    assert proc.returncode == 1
    assert "skip_added:tests/test_x.py::test_a:skip" in proc.stderr
    assert "skip_added:tests/test_x.py::test_b:xfail" in proc.stderr


def test_scenario10_assert_reduction_and_removed_test_block(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("    assert 2 == 2\n", "").replace(
        "\n\nclass TestC:\n    def test_c(self):\n        assert 3 == 3\n", "\n"))
    proc = _check(repo)
    assert proc.returncode == 1
    assert "asserts_reduced:tests/test_x.py::test_a" in proc.stderr
    assert "test_removed:tests/test_x.py::TestC.test_c" in proc.stderr


def test_scenario10_tolerance_suppression_and_noqa_block(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("rel=1e-6", "rel=0.5") +
            "\n\ndef test_swallow():\n    try:\n        assert False\n    except Exception:\n        pass\n")
    write(repo, "tests/test_x.py", (repo / "tests/test_x.py").read_text(encoding="utf-8").replace(
        "import pytest\n", "import pytest  # noqa: F401\n"))
    commit(repo, "more")
    proc = _check(repo)
    assert proc.returncode == 1
    for needle in ("tolerance_increased:tests/test_x.py::test_b:approx.rel",
                   "suppress_added:tests/test_x.py::test_swallow",
                   "lint_suppression_added:tests/test_x.py"):
        assert needle in proc.stderr, proc.stderr


def test_scenario10_file_removed_renamed_and_pipeline_suite_removed_block(repo: Path) -> None:
    git(repo, "mv", "tests/test_x.py", "tests/test_y.py")
    write(repo, "pytest.ini", "[pytest]\ntestpaths = tests\n")
    commit(repo, "rename and shrink pipeline")
    proc = _check(repo)
    assert proc.returncode == 1
    assert "test_file_renamed:tests/test_x.py->tests/test_y.py" in proc.stderr
    assert "pipeline_removed:pytest.ini:testpaths:plugin/web/tests" in proc.stderr
    write(repo, "pytest.ini", "[pytest]\naddopts = --ignore=tests/test_y.py\ntestpaths = tests plugin/web/tests\n")
    commit(repo, "ignore")
    assert "pipeline_suppression_added:pytest.ini:--ignore=tests/test_y.py" in _check(repo).stderr


def test_justification_file_unblocks_and_lists(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("def test_a", "@pytest.mark.xfail(strict=True)\ndef test_a"))
    write(repo, "docs/audits/test_change_justifications.json", json.dumps({"justifications": [
        {"id": "skip_added:tests/test_x.py::test_a:xfail", "reason": "risco aberto", "evidence": "AUD-1",
         "status": "open_risk"}]}))
    commit(repo, "just")
    proc = _check(repo)
    assert proc.returncode == 0, proc.stderr
    assert "JUSTIFICADO [RISCO ABERTO]: skip_added:tests/test_x.py::test_a:xfail" in proc.stdout


def test_justification_without_evidence_is_rejected(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("def test_a", "@pytest.mark.xfail\ndef test_a"))
    write(repo, "docs/audits/test_change_justifications.json", json.dumps({"justifications": [
        {"id": "skip_added:*", "reason": "x", "evidence": ""}]}))
    commit(repo, "just")
    assert _check(repo).returncode == 2


def test_commit_trailer_justifies_items_in_touched_files(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("def test_a", "@pytest.mark.skip\ndef test_a"),
            "skip a\n\nTest-Change: depende de hardware; Evidence: ISSUE-42")
    proc = _check(repo)
    assert proc.returncode == 0, proc.stderr
    assert "trailer Test-Change: depende de hardware" in proc.stdout


def test_scenario15_unresolvable_base_fails_closed(repo: Path) -> None:
    proc = run_script(SCRIPT, "--root", str(repo), "--base", "origin/main")
    assert proc.returncode == 2 and "não resolve" in proc.stderr


def test_worktree_mode_sees_uncommitted_weakening(repo: Path) -> None:
    write(repo, "tests/test_x.py", BASE_TEST.replace("def test_a", "@pytest.mark.skip\ndef test_a"))
    assert _check(repo).returncode == 0  # HEAD == base
    assert _check(repo, "--worktree").returncode == 1
