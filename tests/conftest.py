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


@pytest.fixture(autouse=True)
def _isolate_webstore_data_dir(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sem ``ARKSHOP_DATA_DIR``, ``webstore_data_dir()`` cai em ``plugin/arkshop_web`` (diretorio versionado do repo)
    e o codigo cria/grava arquivos ali. Cada teste recebe um diretorio de dados proprio em tmp; testes que
    exercitam a resolucao do diretorio removem/sobrescrevem a variavel explicitamente."""
    monkeypatch.setenv("ARKSHOP_DATA_DIR", str(tmp_path_factory.mktemp("webstore_data")))


@pytest.fixture(autouse=True)
def _no_lan_ip_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """``get_local_ip`` abre um socket UDP para 8.8.8.8 (descobre o IP da LAN): rede externa nao e permitida nos
    testes. Valor fixo e igual ao fallback do proprio codigo quando a sonda falha (loopback)."""
    import src.shop_integration as shop_integration

    monkeypatch.setattr(shop_integration, "get_local_ip", lambda: "127.0.0.1")
