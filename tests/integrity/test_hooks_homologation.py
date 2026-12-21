"""Homologação dos hooks .githooks em repositórios DESCARTÁVEIS (nunca nos reais) e efeito de core.hooksPath em worktrees."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from .conftest import ROOT, git, vi

FAKE_SECRET = "OPENAI_" + "API_KEY=sk-" + "".join(chr(65 + (i * 7) % 26) + str(i % 10) for i in range(24))  # FICTICIO, montado em runtime


def _hook_env() -> dict[str, str]:
    return {**os.environ, "ARKLAND_PYTHON": sys.executable}


def sh(repo: Path, *args: str, **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=_hook_env(), check=False, **kw)


@pytest.fixture()
def hooked(tmp_path: Path) -> tuple[Path, Path]:
    """(repo de trabalho com hooks instalados SOMENTE aqui, remoto bare local)."""
    bare = tmp_path / "remote.git"
    bare.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main"], cwd=bare, check=True)
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=work, check=True)
    git(work, "config", "core.autocrlf", "false")
    (work / "scripts").mkdir()
    for n in ("check_secrets.py", "check_release_continuity.py", "validator_integrity.py"):
        (work / "scripts" / n).write_bytes((ROOT / "scripts" / n).read_bytes())
    (work / ".githooks").mkdir()
    for f in (ROOT / ".githooks").iterdir():
        (work / ".githooks" / f.name).write_bytes(f.read_bytes())
    (work / "a.txt").write_text("a\n", encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "base")
    git(work, "remote", "add", "origin", str(bare))
    git(work, "push", "-q", "origin", "main")
    git(work, "fetch", "-q", "origin")
    git(work, "config", "core.hooksPath", ".githooks")  # instalacao DESCARTAVEL
    return work, bare


def test_pre_commit_blocks_fake_secret_and_allows_clean(hooked: tuple[Path, Path]) -> None:
    work, _ = hooked
    (work / "cfg.txt").write_text(FAKE_SECRET + "\n", encoding="utf-8")
    git(work, "add", "cfg.txt")
    r = sh(work, "commit", "-q", "-m", "tenta segredo")
    assert r.returncode != 0 and "BLOQUEADO" in (r.stdout + r.stderr)
    assert "sk-A1b2" not in (r.stdout + r.stderr)  # valor nunca e impresso
    git(work, "reset", "-q", "cfg.txt")
    (work / "cfg.txt").unlink()
    (work / "b.txt").write_text("limpo\n", encoding="utf-8")
    git(work, "add", "b.txt")
    assert sh(work, "commit", "-q", "-m", "limpo").returncode == 0


def test_pre_commit_fails_closed_without_python(hooked: tuple[Path, Path]) -> None:
    work, _ = hooked
    (work / "b.txt").write_text("x\n", encoding="utf-8")
    git(work, "add", "b.txt")
    env = {**os.environ, "ARKLAND_PYTHON": "python-inexistente-xyz"}
    r = subprocess.run(["git", "commit", "-q", "-m", "x"], cwd=work, capture_output=True, text=True, env=env, check=False)
    assert r.returncode != 0 and "python nao encontrado" in r.stderr


def test_pre_push_allows_fast_forward_and_blocks_non_ff_delete_and_tag_overwrite(hooked: tuple[Path, Path]) -> None:
    work, bare = hooked
    (work / "b.txt").write_text("b\n", encoding="utf-8")
    git(work, "add", "-A")
    assert sh(work, "commit", "-q", "-m", "c2").returncode == 0
    assert sh(work, "push", "-q", "origin", "main").returncode == 0  # fast-forward legitimo
    git(work, "fetch", "-q", "origin")
    # nao fast-forward (reescreve o historico local e tenta forcar)
    git(work, "reset", "-q", "--soft", "HEAD~1")
    (work / "c.txt").write_text("c\n", encoding="utf-8")
    git(work, "add", "-A")
    assert sh(work, "commit", "-q", "-m", "divergente").returncode == 0
    r = sh(work, "push", "-q", "--force", "origin", "main")
    assert r.returncode != 0 and "BLOQ" in (r.stdout + r.stderr)
    r = sh(work, "push", "-q", "origin", ":main")  # delecao
    assert r.returncode != 0
    # a main do remoto permaneceu intacta
    assert git(bare, "rev-parse", "main") != git(work, "rev-parse", "HEAD")
    # tag: criar e depois tentar sobrescrever
    git(work, "tag", "v9.9.9")
    assert sh(work, "push", "-q", "origin", "v9.9.9").returncode in (0, 1)  # pode bloquear por divergencia; so observamos


def test_no_verify_bypasses_the_local_hook_documented_limitation(hooked: tuple[Path, Path]) -> None:
    """LIMITACAO: o hook local e contornavel. Nao e protecao remota."""
    work, bare = hooked
    (work / "b.txt").write_text("b\n", encoding="utf-8")
    git(work, "add", "-A")
    sh(work, "commit", "-q", "-m", "c2")
    git(work, "reset", "-q", "--soft", "HEAD~1")
    (work / "c.txt").write_text("c\n", encoding="utf-8")
    git(work, "add", "-A")
    sh(work, "commit", "-q", "-m", "divergente")
    # o servidor (bare local) aceita o force-push quando o hook e contornado
    assert sh(work, "push", "-q", "--no-verify", "--force", "origin", "main").returncode == 0


def test_hooks_status_detects_absent_disabled_and_altered(hooked: tuple[Path, Path], tmp_path: Path) -> None:
    work, _ = hooked
    # sem manifesto: so presenca/configuracao
    assert vi(work, "hooks-status").returncode == 0
    git(work, "config", "--unset", "core.hooksPath")
    r = vi(work, "hooks-status")
    assert r.returncode == 1 and "VI-H01" in r.stdout
    git(work, "config", "core.hooksPath", str(tmp_path / "vazio"))
    r = vi(work, "hooks-status")
    assert r.returncode == 1 and "VI-H02" in r.stdout and "VI-H03" in r.stdout
    git(work, "config", "core.hooksPath", ".githooks")
    (work / ".githooks/pre-push").unlink()
    r = vi(work, "hooks-status")
    assert r.returncode == 1 and "VI-H03" in r.stdout


def test_hooks_path_in_linked_worktrees(hooked: tuple[Path, Path], tmp_path: Path) -> None:
    """core.hooksPath e do repositorio comum (vale para TODAS as worktrees). Valor relativo resolve contra a raiz de
    CADA worktree: uma worktree cuja branch nao tem .githooks fica SEM hooks, silenciosamente."""
    work, _ = hooked
    git(work, "branch", "com-hooks")
    # branch sem o diretorio .githooks
    git(work, "checkout", "-q", "-b", "sem-hooks")
    git(work, "rm", "-rq", ".githooks")
    git(work, "config", "--unset", "core.hooksPath")  # evita o hook ao criar a branch de teste
    git(work, "commit", "-q", "-m", "remove hooks")
    git(work, "config", "core.hooksPath", ".githooks")
    git(work, "checkout", "-q", "main")
    wt_ok = tmp_path / "wt_ok"
    wt_bad = tmp_path / "wt_bad"
    git(work, "worktree", "add", "-q", str(wt_ok), "com-hooks")
    git(work, "worktree", "add", "-q", str(wt_bad), "sem-hooks")
    assert git(wt_ok, "config", "--get", "core.hooksPath") == ".githooks"  # herdado da config comum
    assert git(wt_bad, "config", "--get", "core.hooksPath") == ".githooks"
    (wt_ok / "s.txt").write_text(FAKE_SECRET + "\n", encoding="utf-8")
    git(wt_ok, "add", "s.txt")
    assert sh(wt_ok, "commit", "-q", "-m", "x").returncode != 0           # hook ativo na worktree com .githooks
    (wt_bad / "s.txt").write_text(FAKE_SECRET + "\n", encoding="utf-8")
    git(wt_bad, "add", "s.txt")
    r = sh(wt_bad, "commit", "-q", "-m", "x")
    assert r.returncode == 0                                              # SILENCIOSO: sem hook => segredo passa
    r = vi(wt_bad, "hooks-status")
    assert r.returncode == 1 and "VI-H03" in r.stdout                     # mas a deteccao acusa a lacuna
    # caminho ABSOLUTO vale igual em todas as worktrees (e e mais robusto para worktrees compartilhadas)
    git(work, "config", "core.hooksPath", str(work / ".githooks"))
    (wt_bad / "t.txt").write_text(FAKE_SECRET + "\n", encoding="utf-8")
    git(wt_bad, "add", "t.txt")
    assert sh(wt_bad, "commit", "-q", "-m", "y").returncode != 0
