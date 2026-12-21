from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Segunda barreira (fail-closed): o plugin ark_test_isolation.plugin deve ter sido carregado
# via pytest.ini ANTES deste conftest. Se alguem sobrescrever addopts, a sessao aborta aqui.
from ark_test_isolation import require_active  # noqa: E402
from ark_test_isolation.userdirs import redirect_user_dirs  # noqa: E402

require_active()


@pytest.fixture(autouse=True)
def _redirect_user_dirs(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """WEB-09: APPDATA/LOCALAPPDATA/USERPROFILE/HOME por teste em tmp (nunca credenciais/estado reais do operador)."""
    redirect_user_dirs(monkeypatch, tmp_path_factory.mktemp("userdirs"))
