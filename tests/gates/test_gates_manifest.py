"""Cenários §17 6 (binário incompatível com o manifesto) e 7 (árvore inadequada)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from .gates_helpers import PLUGIN_NAMES, SCRIPTS, commit, git, init_repo, run_script, write

SCRIPT = SCRIPTS / "release_manifest.py"


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    r = init_repo(tmp_path / "repo")
    write(r, "src/version.py", 'APP_VERSION: str = "9.9.9"\n')
    for name in PLUGIN_NAMES:
        write(r, f"plugin/{name}/plugin_version.txt", "0.1.0\n")
    write(r, "plugin/CustomShop/bin/CustomShop.dll", b"FAKE-DLL-A 0.1.0")
    write(r, "plugin/ArkPlayer/bin/ArkPlayer.dll", b"FAKE-DLL-B 0.1.0")
    write(r, "docs/audits/report.md", "relatorio\n")
    write(r, "docs/audits/tests.json", json.dumps({"exit_code": 0, "passed": 3, "failed": 0}))
    write(r, "docs/audits/gates.json", json.dumps({"gates": []}))
    commit(r, "base")
    return r


def _gen(repo: Path, out: Path, *extra: str):
    return run_script(SCRIPT, "--root", str(repo), "generate", "--out", str(out),
                      "--test-evidence", str(repo / "docs/audits/tests.json"),
                      "--audit-report", str(repo / "docs/audits/report.md"),
                      "--gates-state", str(repo / "docs/audits/gates.json"), *extra)


def _verify(repo: Path, manifest: Path, *extra: str):
    return run_script(SCRIPT, "--root", str(repo), "verify", "--manifest", str(manifest), *extra)


def test_generate_and_verify_roundtrip(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "m.json"
    assert _gen(repo, out).returncode == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["project_version"] == "9.9.9"
    assert data["plugins"]["CustomShop"]["version"] == "0.1.0"
    assert data["source"]["commit"] == git(repo, "rev-parse", "HEAD")
    assert set(data["artifacts"]) == {"plugin/CustomShop/bin/CustomShop.dll", "plugin/ArkPlayer/bin/ArkPlayer.dll"}
    assert _verify(repo, out).returncode == 0


def test_scenario6_binary_incompatible_with_manifest_blocks(repo: Path, tmp_path: Path) -> None:
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"installer-v1")
    out = tmp_path / "m.json"
    assert _gen(repo, out, "--artifact", f"setup={exe}").returncode == 0
    assert _verify(repo, out, "--artifact", f"setup={exe}").returncode == 0
    exe.write_bytes(b"installer-TROCADO")
    proc = _verify(repo, out, "--artifact", f"setup={exe}")
    assert proc.returncode == 1 and "binário incompatível" in proc.stderr
    assert "caminho não informado" in _verify(repo, out).stderr  # artefato externo sem caminho => bloqueia


def test_scenario6_tracked_dll_changed_blocks(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "m.json"
    assert _gen(repo, out).returncode == 0
    write(repo, "plugin/CustomShop/bin/CustomShop.dll", b"OUTRO-BINARIO")
    proc = _verify(repo, out)
    assert proc.returncode == 1
    assert "hash diverge" in proc.stderr and "árvore suja" in proc.stderr


def test_scenario7_dirty_tree_blocks_generate_and_verify(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "m.json"
    assert _gen(repo, out).returncode == 0
    write(repo, "untracked.txt", "x")
    assert "árvore suja" in _verify(repo, out).stderr
    out2 = tmp_path / "m2.json"
    proc = _gen(repo, out2)
    assert proc.returncode == 1 and "árvore suja" in proc.stderr and not out2.exists()


def test_scenario7_commit_and_tree_divergence_blocks(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "m.json"
    assert _gen(repo, out).returncode == 0
    write(repo, "docs/extra.md", "novo\n")
    commit(repo, "outra coisa")
    proc = _verify(repo, out)
    assert proc.returncode == 1
    assert "commit diverge" in proc.stderr and "tree diverge" in proc.stderr


def test_scenario15_missing_or_corrupt_manifest_blocks(repo: Path, tmp_path: Path) -> None:
    assert _verify(repo, tmp_path / "nao_existe.json").returncode == 1
    bad = tmp_path / "bad.json"
    bad.write_text("{nao json", encoding="utf-8")
    assert _verify(repo, bad).returncode == 1
    partial = tmp_path / "partial.json"
    partial.write_text(json.dumps({"schema": 1, "project_version": "9.9.9"}), encoding="utf-8")
    proc = _verify(repo, partial)
    assert proc.returncode == 1 and "incompleto" in proc.stderr


def test_plugin_version_change_blocks(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "m.json"
    assert _gen(repo, out).returncode == 0
    write(repo, "plugin/Moderation/plugin_version.txt", "0.2.0\n")
    commit(repo, "bump")
    assert "plugin Moderation: versão diverge" in _verify(repo, out).stderr


def test_version_reuse_by_other_release_commit_or_tag_blocks(repo: Path, tmp_path: Path) -> None:
    """Versão já publicada por outro commit "release: vX" (inclusive em outro ref) ou por tag não pode ser reutilizada."""
    git(repo, "branch", "-m", "main")
    write(repo, "marker.txt", "1")
    commit(repo, "release: v9.9.9")  # a versão 9.9.9 já foi 'publicada' neste commit
    out = tmp_path / "m.json"
    assert _gen(repo, out).returncode == 0  # HEAD é o próprio commit de release: permitido
    write(repo, "marker.txt", "2")
    commit(repo, "feat: novo codigo sem bump de versao")
    proc = _gen(repo, tmp_path / "m2.json")
    assert proc.returncode == 1 and "já usada pelo commit de release" in proc.stderr
    assert "já usada" in _verify(repo, out).stderr  # manifesto antigo + HEAD novo também bloqueia
    git(repo, "checkout", "-q", "-b", "outra")
    write(repo, "src/version.py", 'APP_VERSION: str = "9.9.10"\n')
    commit(repo, "release: v9.9.10")
    git(repo, "checkout", "-q", "main")
    write(repo, "src/version.py", 'APP_VERSION: str = "9.9.10"\n')
    commit(repo, "feat: bump manual")
    assert "já usada" in _gen(repo, tmp_path / "m3.json").stderr  # usada em OUTRO ref (órfão/branch)
    git(repo, "tag", "v9.9.11")
    write(repo, "src/version.py", 'APP_VERSION: str = "9.9.11"\n')
    commit(repo, "feat: bump para versao com tag antiga")
    assert "tag v9.9.11 já existe" in _gen(repo, tmp_path / "m4.json").stderr


def test_dll_without_declared_plugin_version_blocks(repo: Path, tmp_path: Path) -> None:
    """Codigo x binario: a DLL deve conter a versao declarada do plugin (binario desatualizado bloqueia)."""
    write(repo, "plugin/CustomShop/plugin_version.txt", "0.2.0\n")
    commit(repo, "bump plugin sem rebuild")
    proc = _gen(repo, tmp_path / "m.json")
    assert proc.returncode == 1 and "binário não contém a versão 0.2.0" in proc.stderr
    write(repo, "plugin/CustomShop/bin/CustomShop.dll", b"REBUILT 0.2.0")
    commit(repo, "rebuild")
    assert _gen(repo, tmp_path / "m.json").returncode == 0


def test_tracked_dll_missing_from_manifest_blocks(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "m.json"
    assert _gen(repo, out).returncode == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    del data["artifacts"]["plugin/ArkPlayer/bin/ArkPlayer.dll"]
    out.write_text(json.dumps(data), encoding="utf-8")
    assert "DLL rastreada sem entrada no manifesto: plugin/ArkPlayer/bin/ArkPlayer.dll" in _verify(repo, out).stderr


def test_version_json_mismatch_and_duplicate_changelog_section_block(repo: Path, tmp_path: Path) -> None:
    write(repo, "version.json", json.dumps({"version": "9.9.8"}))
    commit(repo, "version.json desatualizado")
    assert "version.json ('9.9.8') != APP_VERSION ('9.9.9')" in _gen(repo, tmp_path / "m.json").stderr
    write(repo, "version.json", json.dumps({"version": "9.9.9"}))
    write(repo, "CHANGELOG.md", "# Changelog\n\n## [9.9.9] - 2026-01-01\n\n## [9.9.9] - 2026-01-02\n")
    commit(repo, "changelog duplicado")
    assert "2 seções para a versão 9.9.9 (duplicada)" in _gen(repo, tmp_path / "m.json").stderr
    write(repo, "CHANGELOG.md", "# Changelog\n\n## [9.9.9] - 2026-01-01\n")
    commit(repo, "changelog ok")
    assert _gen(repo, tmp_path / "m.json").returncode == 0
