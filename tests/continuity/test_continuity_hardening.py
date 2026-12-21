"""Endurecimento do verificador: excecoes explicitas, ls-remote obrigatorio em release, auditoria
historica, hook real em repo descartavel, instalador de hooks e recuperacao do bundle REAL (somente leitura).

Mapeamento (secao 17): 1 branch desatualizada, 2 historico divergente, 3 versao duplicada, 4 tag inconsistente,
14 recuperacao de backup (bundle real, se existir nesta maquina; caso contrario, skip explicito).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import check_release_continuity as crc
from helpers_git import ROOT, Env, codes, commit, git

REAL_BUNDLE = Path(r"C:\Users\Ciano\ARKLAND-recovery-backups\BK-20261221-0130\bundle\arkland-all-refs.bundle")


# ------------------------------------------------------------------ excecoes explicitas
def _exc(tmp_path: Path, payload: dict) -> Path:
    p = tmp_path / "exc.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


@pytest.mark.parametrize("entry", [
    {"tag": "v1.0.0", "note": "justificativa suficiente"},  # sem date (sha preenchido abaixo)
    {"tag": "v1.0.0", "date": "2026-12-21"},  # sem justificativa
    {"tag": "v1.0.0", "date": "21/12/2026", "note": "justificativa suficiente"},  # data mal formada
    {"tag": "v1.0.0", "date": "2026-12-21", "note": "curta"},  # justificativa curta
])
def test_exception_entries_must_be_dated_and_justified(env: Env, run_check, tmp_path: Path, entry: dict) -> None:
    env.release_commit("1.0.1")
    entry = {**entry, "sha": git(env.work, "rev-parse", "v1.0.0")}
    code, rep = run_check(env.work, "--exceptions", str(_exc(tmp_path, {"tag_pins": [entry]})))
    assert code == 1 and "CONT-X01" in codes(rep)


def test_branch_exception_without_date_blocks(env: Env, run_check, tmp_path: Path) -> None:
    env.release_commit("1.0.1")
    entry = {"ref": "release/x", "sha": git(env.work, "rev-parse", "HEAD"), "note": "justificativa suficiente"}
    code, rep = run_check(env.work, "--exceptions", str(_exc(tmp_path, {"branch_exceptions": [entry]})))
    assert code == 1 and "CONT-X01" in codes(rep)


def test_known_gaps_are_documentary_and_never_relax(env: Env, run_check, tmp_path: Path) -> None:
    git(env.work, "checkout", "-q", "--detach", "HEAD")
    side = commit(env.work, "lado", **{"side.txt": "s"})
    git(env.work, "tag", "v1.0.5", side)
    git(env.work, "checkout", "-q", "main")
    env.release_commit("1.0.6")
    gaps = {"known_gaps": [{"id": "GAP-X", "description": "v1.0.5 desconectada (documental)"}]}
    code, rep = run_check(env.work, "--exceptions", str(_exc(tmp_path, gaps)))
    assert code == 1 and "CONT-B02" in codes(rep)


def test_pin_alone_does_not_exempt_tag_ancestry(env: Env, run_check, tmp_path: Path) -> None:
    git(env.work, "checkout", "-q", "--detach", "HEAD")
    side = commit(env.work, "lado", **{"side.txt": "s"})
    git(env.work, "tag", "v1.0.5", side)
    git(env.work, "checkout", "-q", "main")
    env.release_commit("1.0.6")
    pin = {"tag": "v1.0.5", "sha": side, "date": "2026-12-21", "note": "pin sem isencao explicita"}
    code, rep = run_check(env.work, "--exceptions", str(_exc(tmp_path, {"tag_pins": [pin]})))
    assert code == 1 and "CONT-B02" in codes(rep)
    code, rep = run_check(env.work, "--exceptions", str(_exc(tmp_path, {"tag_pins": [{**pin, "ancestry_exempt": True}]})))
    assert code == 0, rep
    assert any(f["severity"] == "info" and "isenta" in f["message"] for f in rep["findings"])  # nunca silencioso


def test_real_exceptions_file_loads_and_is_fully_dated() -> None:
    exc = crc.load_exceptions(ROOT / "docs" / "audits" / "continuity_known_exceptions.json", required=True)
    assert exc["tag_pins"] and all(p["date"] for p in exc["tag_pins"])
    assert not any(p.get("ancestry_exempt") for p in exc["tag_pins"])  # nenhuma isencao ativa hoje


# ------------------------------------------------------------------ release exige prova via ls-remote
def test_release_mode_requires_ls_remote_even_without_flag(env: Env, run_check) -> None:
    env.release_commit("1.0.1")
    code, rep = run_check(env.work)
    assert code == 0 and "a:remote-ref" in rep["passed_checks"]
    git(env.work, "remote", "set-url", "origin", str(env.base / "nao_existe.git"))  # remoto indisponivel
    code, rep = run_check(env.work)
    assert code == 1 and "CONT-A04" in codes(rep)  # fail-closed
    code, rep = run_check(env.work, mode="ci")  # ci continua offline-friendly (opt-in)
    assert "CONT-A04" not in codes(rep)


# ------------------------------------------------------------------ auditoria historica
def test_audit_mode_reports_duplicate_release_lines_and_tag_mismatch(env: Env, run_check) -> None:
    base = git(env.work, "rev-parse", "HEAD")
    env.release_commit("1.0.1")
    git(env.work, "tag", "v1.0.1")
    git(env.work, "checkout", "-q", "--detach", base)
    commit(env.work, "release: v1.0.1", **{"other.txt": "o"})  # segunda linha com mesma versao
    git(env.work, "tag", "v1.0.7")  # tag cujo version.json diz 1.0.0
    git(env.work, "checkout", "-q", "main")
    code, rep = run_check(env.work, mode="audit")
    assert code == 0  # auditoria nao e gate
    msgs = " ".join(f["message"] for f in rep["findings"])
    assert "versao 1.0.1 cortada por 2 commits" in msgs and "tag v1.0.7" in msgs


# ------------------------------------------------------------------ hook real em repo descartavel
def _cp(src: Path, dst: Path) -> None:
    """Copia por bytes (shutil.copy dispara auditoria copymode na ORIGEM, falso positivo da guarda de isolamento)."""
    dst.write_bytes(src.read_bytes())


def _install_hook(env: Env) -> None:
    (env.work / ".githooks").mkdir()
    _cp(ROOT / ".githooks" / "pre-push", env.work / ".githooks" / "pre-push")
    (env.work / "scripts").mkdir()
    _cp(ROOT / "scripts" / "check_release_continuity.py", env.work / "scripts" / "check_release_continuity.py")
    git(env.work, "config", "--local", "core.hooksPath", ".githooks")


def test_real_hook_blocks_force_push_but_no_verify_bypasses_it(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cenarios 1/2 via hook REAL: bloqueia force-push local; --no-verify o contorna (limitacao documentada)."""
    monkeypatch.setenv("ARKLAND_PYTHON", sys.executable)
    _install_hook(env)
    commit(env.other, "remote side", **{"r.txt": "r"})
    git(env.other, "push", "-q", "origin", "main")
    remote_before = git(env.bare, "rev-parse", "main")
    git(env.work, "fetch", "-q", "origin")
    commit(env.work, "meu", **{"m.txt": "m"})
    p = subprocess.run(["git", "-C", str(env.work), "push", "--force", "origin", "main"], capture_output=True, text=True, check=False)
    assert p.returncode != 0 and "CONT-P01" in (p.stdout + p.stderr)
    assert git(env.bare, "rev-parse", "main") == remote_before  # remoto intacto
    p = subprocess.run(["git", "-C", str(env.work), "push", "--force", "--no-verify", "origin", "main"], capture_output=True, text=True, check=False)
    assert p.returncode == 0  # PROVA da limitacao: hook local nao protege o remoto
    assert git(env.bare, "rev-parse", "main") != remote_before


def test_real_hook_blocks_branch_delete_and_tag_move(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARKLAND_PYTHON", sys.executable)
    _install_hook(env)
    p = subprocess.run(["git", "-C", str(env.work), "push", "origin", "--delete", "main"], capture_output=True, text=True, check=False)
    assert p.returncode != 0 and "CONT-P02" in (p.stdout + p.stderr)
    new = commit(env.work, "n", **{"n.txt": "n"})
    p = subprocess.run(["git", "-C", str(env.work), "push", "--force", "origin", f"{new}:refs/tags/v1.0.0"], capture_output=True, text=True, check=False)
    assert p.returncode != 0 and "CONT-P04" in (p.stdout + p.stderr)


# ------------------------------------------------------------------ instalador de hooks
def test_install_script_is_local_idempotent_and_non_destructive_statically() -> None:
    """A guarda de isolamento proibe iniciar powershell dentro do pytest; o comportamento real do instalador
    e comprovado por execucao manual em repo descartavel (docs/audits/phase01_evidence/continuity/).
    Aqui: verificacao estatica das garantias."""
    txt = (ROOT / "scripts" / "install_git_hooks.ps1").read_text(encoding="utf-8")
    assert "config --local core.hooksPath .githooks" in txt  # unica escrita, local
    assert "--global" not in txt and "--system" not in txt and "--add" not in txt
    assert "idempotente" in txt and "ABORTADO" in txt and "-Force" in txt  # nao sobrescreve sem -Force
    assert "if ($current -eq '.githooks')" in txt  # uninstall so remove o proprio valor
    assert "Remove-Item" not in txt and "rm " not in txt  # nao apaga hooks do operador
    assert "NAO protege contra sobrescrita remota" in txt


# ------------------------------------------------------------------ cenario 14: bundle REAL (leitura)
@pytest.mark.skipif(not REAL_BUNDLE.is_file(), reason="bundle real de backup ausente nesta maquina (skip explicito, nao e aprovacao)")
def test_scn14_real_bundle_verify_fetch_fsck_readonly(tmp_path: Path) -> None:
    mtime_before = REAL_BUNDLE.stat().st_mtime_ns
    size_before = REAL_BUNDLE.stat().st_size
    dest = tmp_path / "restored"
    dest.mkdir()
    git(dest, "init", "-q")
    git(dest, "bundle", "verify", str(REAL_BUNDLE))
    heads = git(dest, "bundle", "list-heads", str(REAL_BUNDLE)).splitlines()
    assert any(h.endswith("refs/remotes/origin/main") or h.endswith("refs/heads/main") for h in heads)
    # refspecs curtos: refs profundas do bundle (codex/turn-diffs/...) estouram MAX_PATH no Windows
    git(dest, "fetch", "-q", str(REAL_BUNDLE), "+refs/heads/*:refs/r/heads/*", "+refs/remotes/*:refs/r/remotes/*",
        "+refs/tags/*:refs/r/tags/*", "+refs/preserve/*:refs/r/preserve/*")
    git(dest, "fsck", "--no-progress")
    restored_main = git(dest, "rev-parse", "refs/r/remotes/origin/main")
    assert restored_main == "28c0db956b983ef6b7475231bbaffc210033de56"
    assert git(dest, "cat-file", "-t", "c4c720ad83aa5b5cb7b2116ea8cbcd1a3f116d5b") == "commit"  # orfao v1.12.54 recuperavel
    assert REAL_BUNDLE.stat().st_mtime_ns == mtime_before and REAL_BUNDLE.stat().st_size == size_before  # bundle intocado
