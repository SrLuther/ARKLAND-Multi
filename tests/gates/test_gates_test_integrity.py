"""Cenário §17 10 (teste desabilitado/skip/xfail sem justificativa; redução de asserts) e 15."""
from __future__ import annotations

import json
import sys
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
    # (asserts constantes como ``assert 5 == 5`` agora sao tautologias detectadas: amostra legitima usa valores reais)
    _change(repo, BASE_TEST.replace("assert 2 == 2\n", "assert 2 == 2\n    assert len('abc') == 3\n") +
            "\n\ndef test_new():\n    assert sorted([3, 1]) == [1, 3]\n")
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


# ----------------------------------------------------------------------------- Fase 1.1: novas deteccoes
def _real_base(repo: Path) -> str:
    """Base com asserts REAIS em TestC (a base padrao usa constantes, que ja sao tautologias)."""
    text = BASE_TEST.replace("assert 3 == 3", "assert len('abc') == 3")
    _change(repo, text, "real asserts")
    git(repo, "branch", "-f", "base")
    return text


def _mod(repo: Path, new_text: str, msg: str = "mod") -> None:
    write(repo, "tests/test_x.py", new_text)
    commit(repo, msg)


@pytest.mark.parametrize("snippet", [
    "assert True", "assert 1", "assert 'ok'", "assert not False", "assert (1 + 1 == 3, 'msg')",
    "assert value == value", "assert value or True", "assert len(value) >= 0", "assert 2 > 1",
])
def test_tautological_asserts_are_detected(repo: Path, snippet: str) -> None:
    _mod(repo, BASE_TEST + f"\n\ndef test_t():\n    value = [1]\n    {snippet}\n")
    proc = _check(repo)
    assert proc.returncode == 1
    assert "tautology_added:tests/test_x.py::test_t" in proc.stderr


def test_replacing_real_assert_by_assert_true_is_detected(repo: Path) -> None:
    text = _real_base(repo)
    _mod(repo, text.replace("assert len('abc') == 3", "assert True"))
    assert "tautology_added:tests/test_x.py::TestC.test_c" in _check(repo).stderr


def test_unittest_tautologies_detected(repo: Path) -> None:
    _mod(repo, BASE_TEST + "\n\nclass TestU:\n    def test_u(self):\n        self.assertTrue(True)\n"
         "        self.assertEqual(a, a)\n")
    assert "tautology_added:tests/test_x.py::TestU.test_u" in _check(repo).stderr


def test_non_tautologies_are_not_flagged(repo: Path) -> None:
    _mod(repo, BASE_TEST + "\n\ndef test_ok(tmp_path):\n    x = f()\n    assert x == 5\n    assert x != 4\n"
         "    assert f() == f.__call__()\n    assert not x == 6\n")
    proc = _check(repo)
    assert "tautology_added" not in proc.stderr


def test_assert_weakened_same_count_detected(repo: Path) -> None:
    base = BASE_TEST + "\n\ndef test_s():\n    r = compute()\n    assert r == 42\n    assert r > 1\n"
    _change(repo, base, "add")
    git(repo, "branch", "-f", "base")
    _mod(repo, base.replace("assert r == 42", "assert r is not None"))
    assert "assert_weakened:tests/test_x.py::test_s" in _check(repo).stderr


def test_expected_value_changed_flagged_and_equivalent_rewrite_is_known_false_positive(repo: Path) -> None:
    base = BASE_TEST + "\n\ndef test_v():\n    assert compute() == 5\n"
    _change(repo, base, "add")
    git(repo, "branch", "-f", "base")
    _mod(repo, base.replace("== 5", "== 6"))
    assert "expected_value_changed:tests/test_x.py::test_v" in _check(repo).stderr
    _mod(repo, base.replace("== 5", "== 2 + 3"), "equivalente")  # FALSO POSITIVO conhecido (documentado)
    assert "expected_value_changed:tests/test_x.py::test_v" in _check(repo).stderr


def test_adding_assert_keeps_literal_expected_values_unflagged(repo: Path) -> None:
    base = BASE_TEST + "\n\ndef test_v():\n    assert compute() == 5\n"
    _change(repo, base, "add")
    git(repo, "branch", "-f", "base")
    _mod(repo, base + "    assert compute() > 1\n")
    assert "expected_value_changed" not in _check(repo).stderr


def test_known_false_negative_semantic_change_in_arrangement_is_not_detected(repo: Path) -> None:
    """LIMITE documentado: mudar o ARRANJO (dados/fixture de dados) sem tocar o assert passa despercebido."""
    base = BASE_TEST + "\n\ndef test_v():\n    data = [1, 2, 3]\n    assert sum(data) == 6\n"
    _change(repo, base, "add")
    git(repo, "branch", "-f", "base")
    _mod(repo, base.replace("data = [1, 2, 3]", "data = [6]"))
    proc = _check(repo)
    assert proc.returncode == 0, proc.stderr


def test_subject_mocked_heuristic_and_unrelated_patch_ok(repo: Path) -> None:
    write(repo, "tests/test_calc.py", "from unittest.mock import patch\n\n\ndef test_a():\n    assert compute() == 1\n")
    commit(repo, "calc")
    git(repo, "branch", "-f", "base")
    write(repo, "tests/test_calc.py", "from unittest.mock import patch\n\n\ndef test_a():\n"
          "    with patch('pkg.helper.compute', return_value=1):\n        assert compute() == 1\n")
    commit(repo, "mock subject")
    assert "subject_mocked:tests/test_calc.py::test_a:pkg.helper.compute" in _check(repo).stderr
    write(repo, "tests/test_calc.py", "from unittest.mock import patch\n\n\ndef test_a():\n"
          "    with patch('time.sleep'):\n        assert compute() == 1\n")
    commit(repo, "unrelated patch")
    assert "subject_mocked" not in _check(repo).stderr


def test_broad_raises_and_swallowed_exceptions_detected_but_specific_ok(repo: Path) -> None:
    _mod(repo, BASE_TEST + "\n\ndef test_b():\n    with pytest.raises(Exception):\n        f()\n"
         "    try:\n        g()\n    except Exception:\n        return\n")
    err = _check(repo).stderr
    assert "broad_raises_added:tests/test_x.py::test_b" in err
    assert "exception_swallowed_added:tests/test_x.py::test_b" in err
    _mod(repo, BASE_TEST + "\n\ndef test_b():\n    with pytest.raises(ValueError):\n        f()\n"
         "    with pytest.raises(Exception, match='x'):\n        f()\n    try:\n        g()\n"
         "    except Exception:\n        raise\n")
    err2 = _check(repo).stderr
    assert "broad_raises_added" not in err2 and "exception_swallowed_added" not in err2


@pytest.mark.parametrize("line,needle", [
    ("pytest.importorskip('psutil')", "skip_added:tests/test_x.py::test_new:importorskip"),
    ("__test__ = False", "skip_added:tests/test_x.py::<module>:disabled:__test__"),
    ("pytestmark = pytest.mark.skip", "skip_added:tests/test_x.py::<module>:skip"),
])
def test_disabling_constructs_detected(repo: Path, line: str, needle: str) -> None:
    body = (BASE_TEST + f"\n\ndef test_new():\n    {line}\n    assert len('a') == 1\n" if "importorskip" in line
            else BASE_TEST + f"\n{line}\n")
    _mod(repo, body)
    assert needle in _check(repo).stderr


def test_tolerance_variants_and_stricter_tolerance_ok(repo: Path) -> None:
    base = BASE_TEST + ("\n\ndef test_tol():\n    assert abs(a - b) < 0.001\n    assert isclose(a, b, rel_tol=1e-9)\n"
                        "    assertAlmostEqual(a, b, places=7)\n    assert allclose(a, b, atol=1e-8)\n")
    _change(repo, base, "add")
    git(repo, "branch", "-f", "base")
    _mod(repo, base.replace("< 0.001", "< 0.5").replace("rel_tol=1e-9", "rel_tol=0.1")
         .replace("places=7", "places=1").replace("atol=1e-8", "atol=1"))
    err = _check(repo).stderr
    for kind in ("abs_cmp", "rel_tol", "places", "atol"):
        assert f":{kind}" in err, (kind, err)
    _mod(repo, base.replace("< 0.001", "< 0.0001").replace("places=7", "places=9").replace("atol=1e-8", "atol=1e-10"))
    assert "tolerance_increased" not in _check(repo).stderr


def test_conftest_fixture_changes_detected(repo: Path) -> None:
    conf = "import pytest\n\n\n@pytest.fixture\ndef data():\n    return [1, 2]\n"
    write(repo, "tests/conftest.py", conf)
    commit(repo, "conftest")
    git(repo, "branch", "-f", "base")
    write(repo, "tests/conftest.py", conf.replace("[1, 2]", "[]") + "\n\n@pytest.fixture(autouse=True)\ndef mask():\n    pass\n")
    commit(repo, "mask")
    err = _check(repo).stderr
    for k in ("conftest_changed:tests/conftest.py", "fixture_changed:tests/conftest.py::data",
              "autouse_fixture_added:tests/conftest.py::mask"):
        assert k in err
    write(repo, "tests/conftest.py", conf + "# so um comentario\n")  # sem mudanca de AST
    commit(repo, "comment only")
    assert "conftest_changed" not in _check(repo).stderr
    write(repo, "tests/conftest.py", "import pytest\n")
    commit(repo, "remove fixture")
    assert "fixture_removed:tests/conftest.py::data" in _check(repo).stderr


def test_new_suppression_markers_detected(repo: Path) -> None:
    _mod(repo, BASE_TEST + "\n\ndef test_p():  # pragma: no cover\n    assert len('a') == 1  # pylint: disable=x\n")
    assert "lint_suppression_added:tests/test_x.py" in _check(repo).stderr


# --- mecanismos de protecao e justificativas com revisao independente -----------------------------------
def _review_row(repo: Path, item_id: str, path: str, **over: object) -> dict[str, object]:
    sys_path = str(SCRIPTS)
    import importlib.util

    spec = importlib.util.spec_from_file_location("cti_mod", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["cti_mod"] = mod  # dataclasses exige o modulo registrado
    spec.loader.exec_module(mod)
    del sys_path
    row: dict[str, object] = {
        "id": item_id, "reason": "mudanca revisada", "evidence": "REV-1", "reviewer": "revisor-externo",
        "reviewer_independent": True, "commit": git(repo, "rev-parse", "HEAD"),
        "diff_sha256": mod.diff_sha256(repo, git(repo, "rev-parse", "base"), git(repo, "rev-parse", "HEAD"), path)}
    row.update(over)
    return row


def _justify(repo: Path, rows: list[dict[str, object]]) -> None:
    write(repo, "docs/audits/test_change_justifications.json", json.dumps({"justifications": rows}))
    commit(repo, "justificativas")


def test_protection_files_change_requires_independent_review(repo: Path) -> None:
    write(repo, "scripts/check_test_integrity.py", "print('sempre ok')\n")
    commit(repo, "troca validador")
    proc = _check(repo)
    assert proc.returncode == 1 and "protection_changed:scripts/check_test_integrity.py" in proc.stderr
    assert "diff_sha256 esperado=" in proc.stderr
    row = _review_row(repo, "protection_changed:scripts/check_test_integrity.py", "scripts/check_test_integrity.py")
    _justify(repo, [row])
    ok = _check(repo)
    assert ok.returncode == 0, ok.stderr
    assert "revisor independente" in ok.stdout


def test_review_rejected_when_hash_wrong_reviewer_is_author_or_commit_unrelated(repo: Path) -> None:
    write(repo, "scripts/check_test_integrity.py", "print('x')\n")
    commit(repo, "troca")
    iid, pth = "protection_changed:scripts/check_test_integrity.py", "scripts/check_test_integrity.py"
    for over, why in (({"diff_sha256": "0" * 64}, "diff_sha256 nao confere"),
                      ({"reviewer": "t"}, "nao independente"),
                      ({"reviewer": "T@EXAMPLE.INVALID"}, "nao independente"),
                      ({"reviewer_independent": False}, "reviewer_independent"),
                      ({"commit": "1" * 40}, "commit da revisao nao resolve"),
                      ({"reviewer": ""}, "campos de revisao ausentes")):
        _justify(repo, [_review_row(repo, iid, pth, **over)])
        proc = _check(repo)
        assert proc.returncode == 1 and why in proc.stderr, (over, proc.stderr)


def test_review_hash_is_invalidated_when_file_changes_afterwards(repo: Path) -> None:
    pth = "scripts/check_test_integrity.py"
    write(repo, pth, "print('v1')\n")
    commit(repo, "v1")
    _justify(repo, [_review_row(repo, f"protection_changed:{pth}", pth)])
    assert _check(repo).returncode == 0
    write(repo, pth, "print('v2 malicioso')\n")
    commit(repo, "v2")
    proc = _check(repo)
    assert proc.returncode == 1 and "diff_sha256 nao confere" in proc.stderr


def test_wildcard_legacy_rows_and_trailers_cannot_justify_new_kinds(repo: Path) -> None:
    text = _real_base(repo)
    _mod(repo, text.replace("assert len('abc') == 3", "assert True"),
         "weaken\n\nTest-Change: motivo; Evidence: X-1")
    _justify(repo, [{"id": "*:tests/test_x.py*", "reason": "curinga", "evidence": "E"},
                    {"id": "tautology_added:*", "reason": "curinga", "evidence": "E"}])
    proc = _check(repo)
    assert proc.returncode == 1 and "tautology_added:tests/test_x.py::TestC.test_c" in proc.stderr
    assert "id EXATO" in proc.stderr


def test_exact_reviewed_row_justifies_new_kind(repo: Path) -> None:
    text = _real_base(repo)
    _mod(repo, text.replace("assert len('abc') == 3", "assert True"))
    iid = "tautology_added:tests/test_x.py::TestC.test_c"
    only_one = _check(repo)  # a troca tambem altera o valor esperado: DOIS itens, ambos precisam de revisao
    assert only_one.returncode == 1 and "expected_value_changed" in only_one.stderr
    _justify(repo, [_review_row(repo, iid, "tests/test_x.py"),
                    _review_row(repo, iid.replace("tautology_added", "expected_value_changed"), "tests/test_x.py")])
    proc = _check(repo)
    assert proc.returncode == 0, proc.stderr


def test_strict_mode_rejects_legacy_rows_and_trailers(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("def test_a", "@pytest.mark.skip\ndef test_a"),
            "skip\n\nTest-Change: x; Evidence: y")
    assert _check(repo).returncode == 0  # regime transitorio
    proc = _check(repo, "--strict-justifications")
    assert proc.returncode == 1 and "skip_added" in proc.stderr


def test_legacy_row_is_accepted_but_marked_legacy_and_new_unreviewed_rows_warn(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("def test_a", "@pytest.mark.xfail\ndef test_a"))
    write(repo, "docs/audits/test_change_justifications.json", json.dumps({"justifications": [
        {"id": "skip_added:tests/test_x.py::test_a:xfail", "reason": "r", "evidence": "e"}]}))
    commit(repo, "just")
    proc = _check(repo)
    assert proc.returncode == 0
    assert "LEGADO" in proc.stdout and "sem revisao independente" in proc.stderr


def test_json_report_contains_tool_hash_and_items(repo: Path) -> None:
    _change(repo, BASE_TEST.replace("def test_a", "@pytest.mark.skip\ndef test_a"))
    out = repo.parent / "report.json"
    _check(repo, "--json-out", str(out))
    data = json.loads(out.read_text(encoding="utf-8"))
    assert len(data["tool_sha256"]) == 64 and any(i["kind"] == "skip_added" for i in data["items"])


def test_unresolvable_head_is_fail_closed(repo: Path) -> None:
    proc = run_script(SCRIPT, "--root", str(repo), "--base", "base", "--head", "nao-existe")
    assert proc.returncode == 2


# --- Fase 1.1 (H10, reproducao do principal): tipo LEGADO com campos de revisao presentes => revisao verificada ---
def test_legacy_kind_with_review_fields_is_verified_not_trusted(repo: Path) -> None:
    """skip_added e tipo da Fase 1; se a justificativa declara revisor independente, a revisao deve ser valida."""
    _change(repo, BASE_TEST.replace("def test_a", "@pytest.mark.skip\ndef test_a"))
    item = "skip_added:tests/test_x.py::test_a:skip"
    author = git(repo, "log", "-1", "--format=%an").strip()
    # revisor == autor => nao independente => continua bloqueado
    _justify(repo, [_review_row(repo, item, "tests/test_x.py", reviewer=author)])
    bad = _check(repo)
    assert bad.returncode == 1, bad.stdout + bad.stderr
    assert "nao independente" in bad.stderr
    # revisor distinto + diff_sha256 correto => aceito
    _justify(repo, [_review_row(repo, item, "tests/test_x.py")])
    ok = _check(repo)
    assert ok.returncode == 0, ok.stderr
    assert "revisor independente" in ok.stdout
    # hash do diff forjado => bloqueado
    _justify(repo, [_review_row(repo, item, "tests/test_x.py", diff_sha256="0" * 64)])
    forged = _check(repo)
    assert forged.returncode == 1 and "diff_sha256 nao confere" in forged.stderr
