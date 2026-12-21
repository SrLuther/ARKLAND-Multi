"""Isolamento central da suite de testes ARKLAND (plugin pytest + guarda de auditoria).

Carregado por ``-p ark_test_isolation.plugin`` em ``pytest.ini`` ANTES de qualquer conftest
ou modulo do projeto. Use ``python -m pytest`` (a raiz do repo precisa estar no sys.path) ou,
para execucoes OFICIAIS, ``python scripts/run_tests_isolated.py`` (ver docs/audits/phase01_1_evidence/isolation).
"""
from __future__ import annotations

import os
import sys

ENV_SANDBOX = "ARKLAND_TEST_SANDBOX"

# Quando o interpretador ja nasceu com a guarda (sitecustomize do sandbox => modulo ``_ark_guard``,
# caso do executor oficial), reutiliza ESSE modulo como ``ark_test_isolation.guard``: um unico hook
# de auditoria, uma unica lista de violacoes e a guarda ativa antes de importar pytest/plugins.
if "_ark_guard" in sys.modules and "ark_test_isolation.guard" not in sys.modules:
    sys.modules["ark_test_isolation.guard"] = sys.modules["_ark_guard"]
    guard = sys.modules["_ark_guard"]


def require_active() -> None:
    """Falha (fail-closed) se o isolamento nao estiver ativo neste processo.

    Chamada pelos conftest como segunda barreira (ex.: ``-o addopts=`` removeu o plugin).
    """
    from . import guard

    sb = os.environ.get(ENV_SANDBOX)
    plug = sys.modules.get("ark_test_isolation.plugin")  # a guarda sozinha (sitecustomize) nao basta: exige o plugin
    if not sb or not guard.is_installed() or plug is None or not getattr(plug, "_STATE", {}).get("sandbox"):
        raise RuntimeError(
            "ARKLAND-ISOLAMENTO: isolamento de testes NAO esta ativo (plugin "
            "ark_test_isolation.plugin ausente?). Sessao abortada (fail-closed). "
            "Rode: python -m pytest (sem sobrescrever addopts)."
        )
