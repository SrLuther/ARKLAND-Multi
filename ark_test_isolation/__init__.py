"""Isolamento central da suite de testes ARKLAND (plugin pytest + guarda de auditoria).

Carregado por ``-p ark_test_isolation.plugin`` em ``pytest.ini`` ANTES de qualquer conftest
ou modulo do projeto. Use ``python -m pytest`` (a raiz do repo precisa estar no sys.path).
"""
from __future__ import annotations

import os

ENV_SANDBOX = "ARKLAND_TEST_SANDBOX"


def require_active() -> None:
    """Falha (fail-closed) se o isolamento nao estiver ativo neste processo.

    Chamada pelos conftest como segunda barreira (ex.: ``-o addopts=`` removeu o plugin).
    """
    from . import guard

    sb = os.environ.get(ENV_SANDBOX)
    if not sb or not guard.is_installed():
        raise RuntimeError(
            "ARKLAND-ISOLAMENTO: isolamento de testes NAO esta ativo (plugin "
            "ark_test_isolation.plugin ausente?). Sessao abortada (fail-closed). "
            "Rode: python -m pytest (sem sobrescrever addopts)."
        )
