"""Cenários §17 12 (falha de validação antes de release => orquestrador bloqueia) e 15."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import pytest

from .gates_helpers import SCRIPTS, commit, git, init_repo, run_script, write

SCRIPT = SCRIPTS / "check_release_gates.py"
STUBS = ("check_release_continuity.py", "check_secrets.py", "check_test_integrity.py",
         "check_changelog_evidence.py", "static_analysis_baseline.py", "release_manifest.py", "validator_integrity.py")
DLL = "plugin/CustomShop/bin/CustomShop.dll"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture()
def env(tmp_path: Path) -> dict[str, Path]:
    repo = init_repo(tmp_path / "repo")
    write(repo, "README.md", "x\n")
    write(repo, ".gitignore", ".local/\n")
    write(repo, DLL, b"dll-v1")
    commit(repo, "base")
    git(repo, "branch", "base")
    stubs = tmp_path / "stubs"
    for name in STUBS:  # stubs: exit code controlado por arquivo <script>.rc (padrão 0)
        write(stubs, name, "import sys, pathlib\n"
                           "rc = pathlib.Path(__file__).with_suffix('.rc')\n"
                           "print('stub ' + pathlib.Path(__file__).name + ' ' + ' '.join(sys.argv[1:]))\n"
                           "sys.exit(int(rc.read_text()) if rc.exists() else 0)\n")
    return {"repo": repo, "stubs": stubs}


def _evidence(repo: Path, **over: object) -> Path:
    log = repo / ".local/evidence/suite.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_bytes(b"log da suite")
    data: dict[str, object] = {"exit_code": 0, "passed": 10, "failed": 0, "errors": 0, "skipped": 1,
                               "isolated": True, "commit": git(repo, "rev-parse", "HEAD"),
                               "log": "suite.log", "log_sha256": _sha(b"log da suite")}
    data.update(over)
    path = repo / ".local/evidence/full_suite_result.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _run(env: dict[str, Path], *extra: str):
    return run_script(SCRIPT, "--root", str(env["repo"]), "--scripts-dir", str(env["stubs"]),
                      "--base", "base", "--manifest", str(env["repo"] / ".local/m.json"), *extra)


def _manifest_file(repo: Path) -> None:
    (repo / ".local").mkdir(exist_ok=True)
    (repo / ".local/m.json").write_text(json.dumps({"artifacts": {DLL: {"sha256": _sha((repo / DLL).read_bytes())}}}),
                                        encoding="utf-8")


def test_all_gates_pass_with_complete_evidence(env: dict[str, Path]) -> None:
    repo = env["repo"]
    _evidence(repo)
    _manifest_file(repo)
    proc = _run(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.count("[PASS") == 10  # 9 gates originais + validators (Fase 1.1)


def test_scenario12_failing_validation_blocks_release(env: dict[str, Path]) -> None:
    _evidence(env["repo"])
    _manifest_file(env["repo"])
    (env["stubs"] / "check_test_integrity.rc").write_text("1")
    proc = _run(env)
    assert proc.returncode == 1
    assert "[FAIL    ] test_integrity" in proc.stdout


@pytest.mark.parametrize("script", STUBS[:5])
def test_scenario15_missing_gate_script_blocks(env: dict[str, Path], script: str) -> None:
    _evidence(env["repo"])
    _manifest_file(env["repo"])
    (env["stubs"] / script).unlink()
    proc = _run(env)
    assert proc.returncode == 1
    assert "script ausente (fail-closed)" in proc.stdout


def test_strict_zero_failing_keeps_release_blocked(env: dict[str, Path]) -> None:
    _evidence(env["repo"])
    _manifest_file(env["repo"])
    # static_analysis_baseline.py é chamado em 'check' e 'strict-zero': o stub falha só no segundo.
    write(env["stubs"], "static_analysis_baseline.py",
          "import sys\nsys.exit(1 if 'strict-zero' in sys.argv else 0)\n")
    proc = _run(env)
    assert proc.returncode == 1 and "[FAIL    ] strict_zero" in proc.stdout
    assert "[PASS    ] static_baseline" in proc.stdout


def test_prepare_mode_never_passes_without_prior_gates_but_defers_late_ones(env: dict[str, Path]) -> None:
    _evidence(env["repo"])
    write(env["stubs"], "static_analysis_baseline.py", "import sys\nsys.exit(1 if 'strict-zero' in sys.argv else 0)\n")
    proc = _run(env, "--mode", "prepare")  # sem manifesto, sem builds, strict-zero falhando
    assert proc.returncode == 0 and "[PENDENTE] strict_zero" in proc.stdout and "[PENDENTE] manifest" in proc.stdout
    assert _run(env).returncode == 1  # mesmo estado em modo release bloqueia
    (env["stubs"] / "check_secrets.rc").write_text("1")
    assert _run(env, "--mode", "prepare").returncode == 1  # gates anteriores continuam bloqueando


@pytest.mark.parametrize("mutation, fragment", [
    ("missing", "ausente"),
    ("exit_code", "exit_code=1"),
    ("not_isolated", "isolamento"),
    ("other_commit", "commit da evidência ausente/HEAD indeterminado"),
    ("bad_log_hash", "hash do log diverge"),
    ("no_counts", "contagem 'passed' ausente"),
])
def test_scenario15_suite_evidence_insufficient_blocks(env: dict[str, Path], mutation: str, fragment: str) -> None:
    repo = env["repo"]
    _manifest_file(repo)
    table: dict[str, dict[str, object]] = {
        "exit_code": {"exit_code": 1}, "not_isolated": {"isolated": False},
        "other_commit": {"commit": ""}, "bad_log_hash": {"log_sha256": "0" * 64}}
    over = table.get(mutation, {})
    path = _evidence(repo, **over)
    if mutation == "missing":
        path.unlink()
    if mutation == "no_counts":
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["passed"]
        path.write_text(json.dumps(data), encoding="utf-8")
    proc = _run(env)
    assert proc.returncode == 1
    assert fragment in proc.stdout


def _change_dll_and_commit(repo: Path) -> float:
    write(repo, DLL, b"dll-v2")
    commit(repo, "novo binario")
    return time.time()


def test_plugin_build_gate_requires_result_json_and_matching_hash(env: dict[str, Path]) -> None:
    repo = env["repo"]
    started = time.time() - 60
    _change_dll_and_commit(repo)
    _manifest_file(repo)
    _evidence(repo)
    assert "sem result.json de build" in _run(env).stdout  # DLL alterada sem evidência de build
    builds = repo / ".local/build-logs"
    builds.mkdir(parents=True)
    result = builds / "CustomShop-1.result.json"
    iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(started))
    result.write_text(json.dumps({"plugin": "CustomShop", "exit_code": 1, "started_at": iso}), encoding="utf-8")
    assert "exit_code=1" in _run(env).stdout
    result.write_text(json.dumps({"plugin": "CustomShop", "exit_code": 0, "started_at": iso}), encoding="utf-8")
    proc = _run(env)
    assert proc.returncode == 0, proc.stdout
    # DLL pré-existente (anterior ao build) não é evidência
    old = time.time() - 3600
    os.utime(repo / DLL, (old, old))
    assert "DLL anterior ao build" in _run(env).stdout
    os.utime(repo / DLL, None)
    # hash divergente do manifesto
    (repo / ".local/m.json").write_text(json.dumps({"artifacts": {DLL: {"sha256": "0" * 64}}}), encoding="utf-8")
    assert "hash da DLL diverge do manifesto" in _run(env).stdout


def test_unresolvable_base_requires_every_plugin_build(env: dict[str, Path]) -> None:
    _evidence(env["repo"])
    _manifest_file(env["repo"])
    proc = run_script(SCRIPT, "--root", str(env["repo"]), "--scripts-dir", str(env["stubs"]), "--base", "origin/main",
                      "--manifest", str(env["repo"] / ".local/m.json"))
    assert proc.returncode == 1 and "base não resolve" not in proc.stdout.split("plugin_builds")[0]
    assert "sem result.json de build" in proc.stdout


def test_suite_evidence_of_parent_commit_accepted_only_if_head_changed_release_metadata(env: dict[str, Path]) -> None:
    repo = env["repo"]
    _manifest_file(repo)
    _evidence(repo)  # commit atual
    write(repo, "src/version.py", 'APP_VERSION: str = "9.9.9"\n')
    commit(repo, "release: metadados")
    assert _run(env).returncode == 0
    write(repo, "app/codigo.py", "x = 1\n")
    commit(repo, "codigo novo depois da suite")
    proc = _run(env)
    assert proc.returncode == 1 and "além dos metadados de release" in proc.stdout


def test_test_integrity_gate_compares_the_worktree_not_only_committed_head(env: dict[str, Path]) -> None:
    """Alterações de teste ainda não commitadas (pré-commit do _release.ps1) também são inspecionadas."""
    _evidence(env["repo"])
    _manifest_file(env["repo"])
    proc = _run(env)
    assert "--base base --worktree" in proc.stdout and "stub check_test_integrity.py --root" in proc.stdout


def test_gates_receive_the_target_root_and_mode_specific_arguments(env: dict[str, Path]) -> None:
    """Todos os gates avaliam o repositório alvo (--root/--repo), não o do próprio script; secrets usa --all só em
    release (pós-commit o stage é vazio) e continuidade usa --mode ci no prepare (árvore suja pela própria versão)."""
    _evidence(env["repo"])
    _manifest_file(env["repo"])
    rel = _run(env).stdout
    prep = _run(env, "--mode", "prepare").stdout
    repo = str(env["repo"].resolve())
    for line in ("check_changelog_evidence.py --root", "check_test_integrity.py --root", "static_analysis_baseline.py --root"):
        assert line in rel and repo in rel
    assert "check_release_continuity.py --mode release --repo" in rel and "check_secrets.py --all --repo" in rel
    assert "check_release_continuity.py --mode ci --repo" in prep and "check_secrets.py --repo" in prep
