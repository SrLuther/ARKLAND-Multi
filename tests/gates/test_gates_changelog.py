"""Cenários §17 5 (changelog sem evidência) e 15 (informação ausente => bloqueio)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from .gates_helpers import SCRIPTS, commit, git, init_repo, run_script, version_py, write

SCRIPT = SCRIPTS / "check_changelog_evidence.py"
HIST = [("1.0.0", ["Historico um."]), ("0.9.0", ["Historico sem commit proprio."])]


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    r = init_repo(tmp_path / "repo")
    write(r, "src/version.py", version_py("1.0.0", HIST))
    write(r, "tests/test_feature.py", "def test_feature():\n    assert 1 == 1\n")
    commit(r, "release: v1.0.0")
    assert run_script(SCRIPT, "--root", str(r), "freeze").returncode == 0
    commit(r, "chore: freeze changelog baseline")
    return r


def _add_entry(repo: Path, items: list[str], version: str = "1.0.1") -> None:
    write(repo, "src/version.py", version_py(version, [(version, items), *HIST]))


def _feature_commit(repo: Path) -> str:
    write(repo, "app/feature.py", "VALUE = 2\n")
    write(repo, "tests/test_feature.py", "def test_feature():\n    assert 1 == 1\n\n\nclass TestX:\n    def test_new(self):\n        assert 2 == 2\n")
    return commit(repo, "feat: feature")


def _check(repo: Path, *extra: str):
    return run_script(SCRIPT, "--root", str(repo), *extra)


def test_baseline_alone_passes_and_documents_exception(repo: Path) -> None:
    base = json.loads((repo / "docs/audits/changelog_baseline.json").read_text(encoding="utf-8"))
    assert "0.9.0" in base["exceptions"] and "1.0.0" not in base["exceptions"]
    assert _check(repo).returncode == 0


def test_scenario5_new_entry_without_evidence_blocks(repo: Path) -> None:
    _add_entry(repo, ["Nova funcionalidade sem prova."])
    commit(repo, "docs: changelog")
    proc = _check(repo)
    assert proc.returncode == 1
    assert "sem 'Evidência:'" in proc.stderr


def test_valid_evidence_passes(repo: Path) -> None:
    sha = _feature_commit(repo)
    _add_entry(repo, ["Nova funcionalidade.",
                      f"Evidência: commit {sha[:10]}; arquivos app/feature.py; requisito REQ-1 valor 2; "
                      "teste tests/test_feature.py::TestX::test_new"])
    commit(repo, "docs: changelog")
    proc = _check(repo)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("evidence, fragment", [
    ("commit {sha}; arquivos app/outro.py; requisito R; teste tests/test_feature.py::test_feature", "não foi alterado"),
    ("commit {sha}; arquivos app/feature.py; requisito R; teste tests/test_feature.py::test_inexistente", "teste inexistente"),
    ("commit deadbeef1234; arquivos app/feature.py; requisito R; teste tests/test_feature.py::test_feature", "inexistente"),
    ("commit {sha}; arquivos app/feature.py; teste tests/test_feature.py::test_feature", "requisito"),
])
def test_scenario5_invalid_evidence_blocks(repo: Path, evidence: str, fragment: str) -> None:
    sha = _feature_commit(repo)
    _add_entry(repo, ["Item.", "Evidência: " + evidence.format(sha=sha)])
    commit(repo, "docs: changelog")
    proc = _check(repo)
    assert proc.returncode == 1
    assert fragment in proc.stderr


def test_commit_not_ancestor_of_head_blocks(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "side")
    sha = _feature_commit(repo)
    git(repo, "checkout", "-q", "main")
    _add_entry(repo, ["Item.", f"Evidência: commit {sha}; arquivos app/feature.py; requisito R; teste tests/test_feature.py::test_feature"])
    commit(repo, "docs: changelog")
    proc = _check(repo)
    assert proc.returncode == 1 and "não é ancestral" in proc.stderr


def test_retroactive_edit_of_frozen_entry_blocks(repo: Path) -> None:
    write(repo, "src/version.py", version_py("1.0.0", [("1.0.0", ["Historico REESCRITO."]), HIST[1]]))
    commit(repo, "docs: rewrite history")
    proc = _check(repo)
    assert proc.returncode == 1 and "alteração retroativa" in proc.stderr


def test_unreleased_without_evidence_warns_but_blocks_in_release_mode(repo: Path) -> None:
    write(repo, "src/version.py", version_py("1.0.0", [("Unreleased", ["Trabalho em andamento."]), *HIST]))
    commit(repo, "docs: unreleased")
    assert _check(repo).returncode == 0
    assert _check(repo, "--release").returncode == 1


def test_scenario15_missing_baseline_blocks_fail_closed(repo: Path) -> None:
    (repo / "docs/audits/changelog_baseline.json").unlink()
    proc = _check(repo)
    assert proc.returncode == 2 and "ausente" in proc.stderr


def test_undocumented_version_without_commit_blocks(repo: Path) -> None:
    path = repo / "docs/audits/changelog_baseline.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["exceptions"] = {}
    path.write_text(json.dumps(data), encoding="utf-8")
    proc = _check(repo)
    assert proc.returncode == 1 and "sem commit correspondente" in proc.stderr


def _baseline_path(repo: Path) -> Path:
    return repo / "docs/audits/changelog_baseline.json"


def test_undocumented_duplicate_version_blocks_and_documented_one_passes(repo: Path) -> None:
    """1.12.45 aparece 3x no histórico real: só passa se documentada e com o mesmo conjunto de hashes."""
    dup = [("1.0.0", ["Historico um."]), ("0.9.0", ["Historico sem commit proprio."]),
           ("0.9.0", ["Copia duplicada da 0.9.0."])]
    write(repo, "src/version.py", version_py("1.0.0", dup))
    commit(repo, "docs: duplicata")
    proc = _check(repo)
    assert proc.returncode == 1 and "duplicada não documentada" in proc.stderr
    from scripts.check_changelog_evidence import entry_hash  # noqa: PLC0415
    base = json.loads(_baseline_path(repo).read_text(encoding="utf-8"))
    base["documented_duplicates"] = {"0.9.0": {"hashes": sorted(entry_hash({"date": "2026-01-01", "changes": c})
                                                               for _v, c in dup if _v == "0.9.0")}}
    _baseline_path(repo).write_text(json.dumps(base), encoding="utf-8")
    commit(repo, "docs: documenta duplicata")
    assert _check(repo).returncode == 0
    dup[2] = ("0.9.0", ["Copia ALTERADA."])  # cópia histórica alterada => bloqueia
    write(repo, "src/version.py", version_py("1.0.0", dup))
    commit(repo, "docs: altera copia")
    proc = _check(repo)
    assert proc.returncode == 1 and "diverge do congelado" in proc.stderr


def test_release_mode_does_not_honor_legacy_unreleased_items(repo: Path) -> None:
    write(repo, "src/version.py", version_py("1.0.0", [("Unreleased", ["Item legado."]), *HIST]))
    commit(repo, "docs: unreleased legado")
    base = json.loads(_baseline_path(repo).read_text(encoding="utf-8"))
    from scripts.check_changelog_evidence import item_hash  # noqa: PLC0415
    base["legacy_items"] = [item_hash("Item legado.")]
    _baseline_path(repo).write_text(json.dumps(base), encoding="utf-8")
    commit(repo, "docs: legado")
    assert _check(repo).returncode == 0  # desenvolvimento: aviso/legado tolerado
    proc = _check(repo, "--release")
    assert proc.returncode == 1 and "sem 'Evidência:'" in proc.stderr
