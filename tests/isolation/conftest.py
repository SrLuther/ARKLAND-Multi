"""Fixtures dos testes do isolamento (somente dados FICTICIOS; nada de dados reais)."""
from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from _iso_helpers import PY, REPO_ROOT  # noqa: F401

from ark_test_isolation import guard


@pytest.fixture(scope="session")
def sandbox() -> Path:
    """Sandbox da sessao (criado pelo plugin antes de qualquer import)."""
    return Path(os.environ["ARKLAND_TEST_SANDBOX"]).resolve()


@pytest.fixture
def blocked() -> object:
    """Context manager: exige que o bloco gere >=1 violacao NOVA e a consome.

    A violacao e removida de ``guard.VIOLATIONS`` para nao reprovar a sessao (o plugin falha a
    sessao quando violacoes nao esperadas existem, mesmo que o teste as engula).
    """

    @contextlib.contextmanager
    def _ctx() -> Iterator[None]:
        before = len(guard.VIOLATIONS)
        with pytest.raises(guard.IsolationViolation):
            yield
        assert len(guard.VIOLATIONS) > before, "violacao nao foi registrada"
        del guard.VIOLATIONS[before:]

    return _ctx


@pytest.fixture
def child_env(sandbox: Path) -> dict[str, str]:
    """Env para filhos python: herda o sandbox e acrescenta a raiz do repo ao PYTHONPATH."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.environ["PYTHONPATH"] + os.pathsep + str(REPO_ROOT)
    return env


@pytest.fixture
def fresh_child_env(sandbox: Path, child_env: dict[str, str]) -> dict[str, str]:
    """Como ``child_env`` mas com variavel de sandbox 'obsoleta' (dentro do sandbox atual),
    forcando o filho a criar o PROPRIO sandbox (prova de isolamento estabelecido no inicio)."""
    env = dict(child_env)
    env["ARKLAND_TEST_SANDBOX"] = str(sandbox / "stale_does_not_exist")
    env.pop("ARKLAND_TEST_SANDBOX_TOKEN", None)
    env.pop("ARKLAND_TEST_SANDBOX_OWNER", None)
    return env

