"""Fixtures: repositorios git DESCARTAVEIS em tmp_path (remoto = bare local, sem rede/credenciais reais)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pytest

import helpers_git  # noqa: F401  (ajusta sys.path para scripts/)
import check_release_continuity as crc  # noqa: E402
from helpers_git import FAKE_EMAIL, FAKE_NAME, Env


@pytest.fixture(autouse=True)
def _isolated_git_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Isola o git de config global/sistema e do HOME/APPDATA reais do operador."""
    home = tmp_path / "home"
    home.mkdir()
    for var in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(home))
    empty = home / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    monkeypatch.setenv("GIT_AUTHOR_NAME", FAKE_NAME)
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", FAKE_EMAIL)
    monkeypatch.setenv("GIT_COMMITTER_NAME", FAKE_NAME)
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", FAKE_EMAIL)
    monkeypatch.delenv("ARKLAND_AGENT_SESSION", raising=False)
    _allow_local_git_remotes(monkeypatch)


def _allow_local_git_remotes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Estes testes usam remoto BARE LOCAL (file path, sem rede). A guarda global
    (ark_test_isolation) bloqueia por nome os subcomandos git push/fetch/clone/remote/ls-remote;
    aqui, e somente neste diretorio, a lista e esvaziada. Escrita continua restrita as raizes
    autorizadas e a guarda de sockets (rede) permanece ativa."""
    try:
        from ark_test_isolation import guard
    except ImportError:  # guarda ausente (execucao fora da suite oficial)
        return
    monkeypatch.setattr(guard, "GIT_NETWORK_SUBCOMMANDS", frozenset())


@pytest.fixture()
def env(tmp_path: Path) -> Env:
    return Env(tmp_path / "scn")


@pytest.fixture()
def run_check(capsys: pytest.CaptureFixture[str]) -> Callable[..., tuple[int, dict]]:
    """Roda o verificador em-processo; retorna (exit_code, json)."""

    def _run(repo: Path, *extra: str, mode: str = "release") -> tuple[int, dict]:
        code = crc.main(["--mode", mode, "--repo", str(repo), "--json", *extra])
        out = capsys.readouterr().out
        return code, json.loads(out)

    return _run


