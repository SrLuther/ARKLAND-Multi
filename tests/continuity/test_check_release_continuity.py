"""Testes do verificador de continuidade (repos descartaveis, remoto bare local, sem rede).

Mapeamento (secao 17, numeracao conforme briefing da Fase 1):
  1 = branch local desatualizada, 2 = historico divergente, 3 = versao duplicada,
  4 = tag inconsistente, 15 = indisponibilidade de informacoes (fail-closed).
  14 (recuperacao de bundle) esta em test_bundle_recovery.py.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

import check_release_continuity as crc
from helpers_git import ROOT, Env, codes, commit, git

ZERO = "0" * 40


def _push_lines(monkeypatch: pytest.MonkeyPatch, *lines: str) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines) + "\n"))


# ------------------------------------------------------------------ release feliz
def test_happy_release_passes(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    code, rep = run_check(env.work)
    assert code == 0, rep
    assert rep["ok"] is True
    assert {"a:remote-ref", "b:ancestry", "d:version", "e:clean-worktree"} <= set(rep["passed_checks"])


def test_ci_mode_ignores_dirty_tree_but_keeps_ancestry(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    (env.work / "src" / "version.py").write_text("# sujo\n" + (env.work / "src" / "version.py").read_text(encoding="utf-8"), encoding="utf-8")
    code, rep = run_check(env.work, mode="ci")
    assert code == 0, rep
    code, rep = run_check(env.work, mode="release")
    assert code == 1 and "CONT-E01" in codes(rep)


# ------------------------------------------------------------------ cenario 1: branch desatualizada
def test_scn1_local_branch_stale_vs_origin_blocks(env: Env, run_check) -> None:
    # outra maquina publica um commit; o clone local busca (manualmente) e fica atras
    commit(env.other, "remote advance", **{"x.txt": "1"})
    git(env.other, "push", "-q", "origin", "main")
    git(env.work, "fetch", "-q", "origin")
    env.release_commit("1.0.1")  # HEAD baseado em main antigo
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-B01" in codes(rep)


def test_scn1_ref_not_fetched_detected_by_verify_remote(env: Env, run_check) -> None:
    commit(env.other, "remote advance", **{"x.txt": "1"})
    git(env.other, "push", "-q", "origin", "main")  # work NAO buscou
    env.release_commit("1.0.1")
    code, rep = run_check(env.work, "--verify-remote")
    assert code == 1 and "CONT-A04" in codes(rep)


def test_stale_fetch_age_blocks(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    code, rep = run_check(env.work, "--max-ref-age-hours", "0")
    # idade ~0h mas limite 0 => qualquer idade positiva excede; garante comportamento fail-closed
    assert code == 1 and "CONT-A03" in codes(rep)


def test_allow_fetch_is_opt_in_and_only_fetches(env: Env, run_check) -> None:
    commit(env.other, "remote advance", **{"x.txt": "1"})
    git(env.other, "push", "-q", "origin", "main")
    before = git(env.work, "rev-parse", "origin/main")
    env.release_commit("1.0.1")
    head = git(env.work, "rev-parse", "HEAD")
    code, rep = run_check(env.work)  # sem --allow-fetch: nao busca
    assert git(env.work, "rev-parse", "origin/main") == before
    code, rep = run_check(env.work, "--allow-fetch")
    assert git(env.work, "rev-parse", "origin/main") != before  # buscou
    assert git(env.work, "rev-parse", "HEAD") == head  # nunca mexe em HEAD
    assert code == 1 and "CONT-B01" in codes(rep)  # e continua bloqueando (HEAD nao descende)


# ------------------------------------------------------------------ cenario 2: historico divergente
def test_scn2_diverged_history_blocks(env: Env, run_check) -> None:
    commit(env.other, "remote side", **{"remote.txt": "r"})
    git(env.other, "push", "-q", "origin", "main")
    git(env.work, "fetch", "-q", "origin")
    env.release_commit("1.0.1")
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-B01" in codes(rep)
    assert git(env.work, "rev-parse", "--abbrev-ref", "HEAD") == "main"  # nada foi mesclado/rebaseado


def test_divergent_release_branch_with_code_blocks_and_exception_allows(env: Env, run_check, tmp_path: Path) -> None:
    git(env.work, "checkout", "-q", "-b", "release/9.9.9")
    sha = commit(env.work, "codigo fora", **{"src__feature.py": "x = 1\n"})
    git(env.work, "checkout", "-q", "main")
    env.release_commit("1.0.1")
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-C01" in codes(rep)
    exc = tmp_path / "exc.json"
    exc.write_text(json.dumps({"branch_exceptions": [{"ref": "release/9.9.9", "sha": sha, "note": "excecao de teste documentada", "date": "2026-12-21"}]}), encoding="utf-8")
    code, rep = run_check(env.work, "--exceptions", str(exc))
    assert code == 0, rep


def test_divergent_release_branch_docs_only_is_tolerated(env: Env, run_check) -> None:
    git(env.work, "checkout", "-q", "-b", "release/9.9.8")
    commit(env.work, "so docs", **{"docs__nota.md": "x"})
    git(env.work, "checkout", "-q", "main")
    env.release_commit("1.0.1")
    code, rep = run_check(env.work)
    assert code == 0, rep


# ------------------------------------------------------------------ cenario 3: versao duplicada
def test_scn3_duplicate_version_tag_other_commit_blocks(env: Env, run_check) -> None:
    git(env.work, "tag", "v1.0.0-never")  # ruido
    env.release_commit("1.0.1")
    first = git(env.work, "rev-parse", "HEAD")
    git(env.work, "tag", "v1.0.1", first)
    commit(env.work, "mais um", **{"y.txt": "y"})
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-D03" in codes(rep)


def test_scn3_version_already_in_changelog_at_other_commit_blocks(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    commit(env.work, "follow-up", **{"y.txt": "y"})  # versao 1.0.1 ja registrada em commit anterior, sem tag
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-D04" in codes(rep)


def test_version_files_inconsistent_blocks(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    (env.work / "version.json").write_text(json.dumps({"version": "1.0.2"}), encoding="utf-8")
    git(env.work, "commit", "-q", "-am", "mismatch")
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-D02" in codes(rep)


def test_existing_tag_on_expected_commit_passes(env: Env, run_check) -> None:
    head = env.release_commit("1.0.1")
    git(env.work, "tag", "v1.0.1", head)
    code, rep = run_check(env.work)
    assert code == 0, rep


# ------------------------------------------------------------------ cenario 4: tag inconsistente
def test_scn4_tag_not_ancestor_of_head_blocks(env: Env, run_check) -> None:
    git(env.work, "checkout", "-q", "--detach", "HEAD")
    side = commit(env.work, "lado", **{"side.txt": "s"})
    git(env.work, "tag", "v1.0.5", side)
    git(env.work, "checkout", "-q", "main")
    env.release_commit("1.0.6")
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-B02" in codes(rep)


def test_scn4_pinned_tag_moved_blocks(env: Env, run_check, tmp_path: Path) -> None:
    base = git(env.work, "rev-parse", "v1.0.0")
    other = env.release_commit("1.0.1")
    exc = tmp_path / "exc.json"
    exc.write_text(json.dumps({"tag_pins": [{"tag": "v1.0.0", "sha": other, "note": "pin errado de teste", "date": "2026-12-21"}]}), encoding="utf-8")
    assert base != other
    code, rep = run_check(env.work, "--exceptions", str(exc))
    assert code == 1 and "CONT-B04" in codes(rep)


def test_malformed_exceptions_file_blocks(env: Env, run_check, tmp_path: Path) -> None:
    env.release_commit("1.0.1")
    exc = tmp_path / "exc.json"
    exc.write_text("{nao e json", encoding="utf-8")
    code, rep = run_check(env.work, "--exceptions", str(exc))
    assert code == 1 and "CONT-X01" in codes(rep)


# ------------------------------------------------------------------ origem/estado
def test_origin_missing_blocks_fail_closed(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    git(env.work, "remote", "remove", "origin")
    code, rep = run_check(env.work)
    assert code != 0 and "CONT-A01" in codes(rep)


def test_remote_ref_missing_blocks_fail_closed(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    git(env.work, "update-ref", "-d", "refs/remotes/origin/main")
    code, rep = run_check(env.work)
    assert code != 0 and "CONT-A02" in codes(rep)
    assert "git fetch" in json.dumps(rep)


def test_dirty_tree_blocks(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    (env.work / "CHANGELOG.md").write_text("alterado", encoding="utf-8")
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-E01" in codes(rep)


def test_untracked_relevant_blocks_but_ignored_and_build_dirs_do_not(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    (env.work / "obj").mkdir()
    (env.work / "obj" / "a.obj").write_text("x", encoding="utf-8")
    (env.work / "plugin__X").mkdir(exist_ok=True)
    (env.work / "ignored.log").write_text("x", encoding="utf-8")
    (env.work / "bin2").mkdir()
    code, rep = run_check(env.work)
    assert code == 0, rep
    (env.work / "novo.py").write_text("x", encoding="utf-8")
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-E02" in codes(rep)


def test_operation_in_progress_blocks(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    gitdir = Path(git(env.work, "rev-parse", "--absolute-git-dir"))
    (gitdir / "MERGE_HEAD").write_text(git(env.work, "rev-parse", "HEAD") + "\n", encoding="utf-8")
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-F01" in codes(rep)


def test_agent_session_lock_active_blocks_and_absent_tolerated(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    code, _ = run_check(env.work)
    assert code == 0  # ausencia tolerada
    d = env.work / ".local" / "agent-sessions"
    d.mkdir(parents=True)
    (d / "s1.json").write_text(json.dumps({"status": "active", "session_id": "agente-x", "worktree": str(env.work)}), encoding="utf-8")
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-G01" in codes(rep)
    (d / "s1.json").write_text("{lixo", encoding="utf-8")  # formato desconhecido: tolera com aviso
    code, rep = run_check(env.work)
    assert code == 0 and any(f["severity"] == "warn" for f in rep["findings"])


# ------------------------------------------------------------------ cenario 15: indisponibilidade => bloqueio
def test_scn15_not_a_repository_blocks(tmp_path: Path, run_check) -> None:
    empty = tmp_path / "nao_repo"
    empty.mkdir()
    code, rep = run_check(empty)
    assert code != 0 and "CONT-Z99" in codes(rep)


def test_scn15_missing_version_files_blocks(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    (env.work / "setup.iss").unlink()
    git(env.work, "add", "-A")
    git(env.work, "commit", "-q", "-m", "remove iss")
    code, rep = run_check(env.work)
    assert code != 0 and "CONT-D01" in codes(rep)


def test_scn15_cli_exit_code_via_subprocess_is_nonzero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    empty = tmp_path / "nao_repo2"
    empty.mkdir()
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_release_continuity.py"), "--repo", str(empty), "--json"],
                       capture_output=True, text=True, check=False)
    assert p.returncode != 0
    assert json.loads(p.stdout)["ok"] is False


def test_bad_arguments_exit_nonzero() -> None:
    assert crc.main(["--mode", "inexistente"]) == 2


# ------------------------------------------------------------------ pre-push
def _pp(env: Env, monkeypatch: pytest.MonkeyPatch, capsys, *lines: str) -> tuple[int, dict]:
    _push_lines(monkeypatch, *lines)
    code = crc.main(["--mode", "pre-push", "--repo", str(env.work), "--json", "origin", str(env.bare)])
    return code, json.loads(capsys.readouterr().out)


def test_prepush_fast_forward_allowed(env: Env, monkeypatch, capsys) -> None:
    old = git(env.work, "rev-parse", "HEAD")
    new = commit(env.work, "ff", **{"f.txt": "f"})
    code, rep = _pp(env, monkeypatch, capsys, f"refs/heads/main {new} refs/heads/main {old}")
    assert code == 0, rep


def test_prepush_non_fast_forward_blocked(env: Env, monkeypatch, capsys) -> None:
    commit(env.other, "remote side", **{"r.txt": "r"})
    git(env.other, "push", "-q", "origin", "main")
    remote_sha = git(env.other, "rev-parse", "HEAD")
    git(env.work, "fetch", "-q", "origin")
    mine = commit(env.work, "meu", **{"m.txt": "m"})
    code, rep = _pp(env, monkeypatch, capsys, f"refs/heads/main {mine} refs/heads/main {remote_sha}")
    assert code == 1 and "CONT-P01" in codes(rep)


def test_prepush_unknown_remote_commit_blocks(env: Env, monkeypatch, capsys) -> None:
    mine = commit(env.work, "meu", **{"m.txt": "m"})
    code, rep = _pp(env, monkeypatch, capsys, f"refs/heads/main {mine} refs/heads/main {'ab' * 20}")
    assert code == 1 and "CONT-P01" in codes(rep)


def test_prepush_branch_delete_blocked(env: Env, monkeypatch, capsys) -> None:
    sha = git(env.work, "rev-parse", "HEAD")
    code, rep = _pp(env, monkeypatch, capsys, f"(delete) {ZERO} refs/heads/release/x {sha}")
    assert code == 1 and "CONT-P02" in codes(rep)


def test_prepush_tag_overwrite_blocked_new_tag_allowed(env: Env, monkeypatch, capsys) -> None:
    sha = git(env.work, "rev-parse", "HEAD")
    new = commit(env.work, "n", **{"n.txt": "n"})
    code, rep = _pp(env, monkeypatch, capsys, f"refs/tags/v1.0.0 {new} refs/tags/v1.0.0 {sha}")
    assert code == 1 and "CONT-P04" in codes(rep)
    code, rep = _pp(env, monkeypatch, capsys, f"refs/tags/v1.0.9 {new} refs/tags/v1.0.9 {ZERO}")
    assert code == 0, rep


def test_prepush_protected_requires_descent_from_tracking_ref(env: Env, monkeypatch, capsys) -> None:
    # historia nao relacionada empurrada para main existente seria nao-FF; para nova release/* sem tracking e permitida
    orphan = git(env.work, "commit-tree", "-m", "orfao", git(env.work, "rev-parse", "HEAD^{tree}"))
    code, rep = _pp(env, monkeypatch, capsys, f"{orphan} {orphan} refs/heads/release/novo {ZERO}")
    assert code == 0, rep
    code, rep = _pp(env, monkeypatch, capsys, f"{orphan} {orphan} refs/heads/main {ZERO}")  # main sem rsha mas tracking existe
    assert code == 1 and "CONT-P03" in codes(rep)


def test_prepush_malformed_input_blocks(env: Env, monkeypatch, capsys) -> None:
    code, rep = _pp(env, monkeypatch, capsys, "lixo")
    assert code == 1 and "CONT-P05" in codes(rep)


def test_hook_script_calls_checker_in_prepush_mode() -> None:
    hook = (ROOT / ".githooks" / "pre-push").read_text(encoding="utf-8")
    assert "--mode pre-push" in hook
    assert "--no-verify" in hook  # aviso explicito de que o hook e contornavel
    assert "NAO e protecao suficiente" in hook
