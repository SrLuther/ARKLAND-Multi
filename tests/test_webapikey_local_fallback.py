"""WebApiKey do CustomShop: a chave vem de configuracao local protegida, nunca de arquivo versionado.

Nenhum valor real e usado: os testes empregam valores ficticios ``FAKE-NOT-A-SECRET-*``.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src import shop_integration as si

ROOT = Path(__file__).resolve().parent.parent
SECRET_FIELDS = ("WebApiKey", "ApiKey")


@pytest.fixture()
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.delenv("ARKSHOP_API_KEY", raising=False)
    monkeypatch.setattr(si, "_PROJECT_ROOT", tmp_path)
    return tmp_path


def test_priority_tek_config_then_env_then_local_dotenv(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert si.resolve_shop_api_key(SimpleNamespace(api_key="")) == ""
    (clean_env / ".env").write_text("ARKSHOP_API_KEY=FAKE-NOT-A-SECRET-DOTENV\n", encoding="utf-8")
    assert si.resolve_shop_api_key(SimpleNamespace(api_key="")) == "FAKE-NOT-A-SECRET-DOTENV"
    monkeypatch.setenv("ARKSHOP_API_KEY", "FAKE-NOT-A-SECRET-ENV")
    assert si.resolve_shop_api_key(SimpleNamespace(api_key="")) == "FAKE-NOT-A-SECRET-ENV"
    assert si.resolve_shop_api_key(SimpleNamespace(api_key=" FAKE-NOT-A-SECRET-TEK ")) == "FAKE-NOT-A-SECRET-TEK"
    assert si.resolve_shop_api_key(None) == "FAKE-NOT-A-SECRET-ENV"


def test_subprocess_env_for_webstore_uses_local_fallback(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(si, "webstore_data_dir", lambda: clean_env / "data")
    monkeypatch.setattr(si, "resolve_web_secret", lambda: "FAKE-NOT-A-SECRET-WEB")
    monkeypatch.setattr(si, "resolve_webstore_steam_api_key", lambda shop=None: "")
    monkeypatch.setattr(si, "build_orders_database_url", lambda shop: "")
    (clean_env / ".env").write_text("ARKSHOP_API_KEY=FAKE-NOT-A-SECRET-DOTENV\n", encoding="utf-8")
    shop = SimpleNamespace(api_key="", port=0, catalog_config_path="")
    monkeypatch.setattr(si, "resolve_persistent_catalog_path", lambda *a, **k: clean_env / "nao-existe.json")
    assert si.get_shop_subprocess_env(shop)["ARKSHOP_API_KEY"] == "FAKE-NOT-A-SECRET-DOTENV"


def test_empty_versioned_catalog_does_not_blank_the_local_key() -> None:
    """Com o catalogo versionado sem chave, a config local do mapa continua recebendo a chave do Server Manager."""
    catalog = {"Settings": {"ShopName": "x", "WebApiKey": ""}, "Items": {}}
    local = si.build_local_plugin_config({"Settings": {"WebApiKey": "FAKE-NOT-A-SECRET-OLD"}}, catalog,
                                         shared_catalog_path="C:/x/catalog.json", api_key="FAKE-NOT-A-SECRET-NEW")
    assert local["Settings"]["WebApiKey"] == "FAKE-NOT-A-SECRET-NEW"
    kept = si.build_local_plugin_config({"Settings": {"WebApiKey": "FAKE-NOT-A-SECRET-OLD"}}, catalog,
                                        shared_catalog_path="C:/x/catalog.json", api_key="")
    assert kept["Settings"]["WebApiKey"] == "FAKE-NOT-A-SECRET-OLD"  # sem chave nova, preserva a do mapa
    merged: dict = {}
    si.merge_settings_from_catalog(merged, catalog, {"Settings": {}}, api_key="FAKE-NOT-A-SECRET-NEW")
    assert merged["Settings"]["WebApiKey"] == "FAKE-NOT-A-SECRET-NEW"


def _secret_values(obj: object) -> list[str]:
    out: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in SECRET_FIELDS and isinstance(v, str):
                out.append(v)
            else:
                out.extend(_secret_values(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_secret_values(v))
    return out


@pytest.mark.parametrize("rel", ["docs/config.json", "plugin/CustomShop/catalog.json", "plugin/CustomShop/catalogo.json",
                                 "plugin/CustomShop/bin/config.json"])
def test_versioned_catalogs_and_configs_carry_no_web_api_key(rel: str) -> None:
    data = json.loads((ROOT / rel).read_text(encoding="utf-8-sig"))
    assert [v for v in _secret_values(data) if v.strip()] == []


def test_example_templates_have_no_real_credential() -> None:
    allowed = ("CHANGE_ME", "FAKE-NOT-A-SECRET", "GERAR_CHAVE")
    for path in sorted(ROOT.glob("plugin/**/*.example")) + sorted(ROOT.glob("plugin/**/*.example.json")):
        if "node_modules" in path.parts or path.suffix == ".py":
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            continue
        for value in _secret_values(data):
            assert value.strip() == "" or value.startswith(allowed) or (value.startswith("<") and value.endswith(">")), path
