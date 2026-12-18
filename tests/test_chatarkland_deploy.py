"""Regressões do instalador oficial do Chat Arkland."""

import json
from pathlib import Path

import pytest

from src import shop_integration
from src.plugin_versions import expected_plugin_version
from src.shop_integration import install_chatarkland_to_server


def test_chatarkland_version_is_registered() -> None:
    """O catálogo deve expor a versão independente do plugin."""
    assert expected_plugin_version("ChatArkland") == "0.1.4"


def test_chatarkland_admin_page_loads_utf8_script_assets() -> None:
    """Prevent broken localized strings or missing page assets in the admin UI."""
    root = Path(__file__).resolve().parents[1]
    index = (root / "plugin/arkshop_web/static/index.html").read_text(encoding="utf-8")
    script = (root / "plugin/arkshop_web/static/chat-arkland.js").read_text(encoding="utf-8")

    assert 'id="chat-arkland-root"' in index
    assert 'src="chat-arkland.js?v=__WEB_BUILD__"' in index
    assert 'href="chat-arkland.css?v=__WEB_BUILD__"' in index
    assert "licenças" in script
    assert "Acesso restrito à administração." in script
    assert "├" not in script
    assert "ÔÇª" not in script


def test_install_chatarkland_preserves_existing_config(tmp_path: Path) -> None:
    """A instalação copia artefatos oficiais sem substituir configuração local."""
    plugin_dir = (
        tmp_path
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "ChatArkland"
    )
    plugin_dir.mkdir(parents=True)
    config = plugin_dir / "config.json"
    config.write_text('{"custom":true}\n', encoding="utf-8")

    copied, notes = install_chatarkland_to_server(str(tmp_path))

    assert notes == []
    assert "ChatArkland.dll" in " ".join(copied)
    assert (plugin_dir / "ChatArkland.dll").is_file()
    assert (plugin_dir / "PluginInfo.json").is_file()
    assert config.read_text(encoding="utf-8") == '{"custom":true}\n'


def test_install_chatarkland_copies_default_config_from_frozen_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A frozen manager creates config.json from its bundled default when absent."""
    bundle = tmp_path / "bundle"
    bundle_plugin_dir = bundle / "plugins" / "chatarkland"
    bundle_plugin_dir.mkdir(parents=True)
    (bundle_plugin_dir / "ChatArkland.dll").write_bytes(b"test-dll")
    expected_config = '{"Settings":{"ShowTimestamp":false}}\n'
    (bundle_plugin_dir / "config.json").write_text(expected_config, encoding="utf-8")
    monkeypatch.setattr(shop_integration.sys, "frozen", True, raising=False)
    monkeypatch.setattr(shop_integration.sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(
        shop_integration, "_DEV_CHATARKLAND_BIN_DIR", tmp_path / "missing-bin",
    )
    monkeypatch.setattr(
        shop_integration, "_DEFAULT_CHATARKLAND_CONFIG", tmp_path / "missing-config.json",
    )

    server_root = tmp_path / "server"
    server_root.mkdir()
    copied, notes = install_chatarkland_to_server(str(server_root))

    installed_config = (
        server_root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi"
        / "Plugins" / "ChatArkland" / "config.json"
    )
    assert "ChatArkland.dll" in " ".join(copied)
    assert installed_config.read_text(encoding="utf-8") == expected_config
    assert not notes


def test_shop_panel_has_chat_install_button_in_equal_width_grid() -> None:
    """The Loja quick actions expose ChatArkland in the shared multi-row grid."""
    panel = Path(__file__).resolve().parents[1] / "src" / "pages" / "customshop_panel.py"
    source = panel.read_text(encoding="utf-8")

    assert '("💬  Instalar ChatArkland"' in source
    assert 'act_row.grid_columnconfigure(column, weight=1, uniform="shop-actions")' in source
    assert "row=index // 4" in source


def _chat_plugin_dir(root: Path) -> Path:
    return root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "ChatArkland"


def test_install_chatarkland_seeds_server_identity_in_new_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A per-server install writes ServerKey/ApiUrl/ApiKey in ObserveOnly mode."""
    monkeypatch.setattr(
        shop_integration, "resolve_plugin_api_url", lambda _shop: "http://10.0.0.5:27199",
    )

    class _Shop:
        api_key = "unit-test-key"

    copied, notes = install_chatarkland_to_server(
        str(tmp_path), server_key="tek:map-05", shop=_Shop(),  # type: ignore[arg-type]  # minimal stand-in for ShopGlobalConfig
    )

    data = json.loads((_chat_plugin_dir(tmp_path) / "config.json").read_text(encoding="utf-8"))
    assert notes == []
    assert "ChatArkland.dll" in " ".join(copied)
    assert data["Local"]["ServerKey"] == "tek:map-05"
    assert data["Local"]["ApiUrl"] == "http://10.0.0.5:27199"
    assert data["Local"]["ApiKey"] == "unit-test-key"
    assert data["Local"]["ObserveOnly"] is True
    assert "Shared" in data


def test_native_installers_refuse_running_selected_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ChatArkland and Moderation never replace DLLs of the running map."""
    import psutil

    exe = tmp_path / "ShooterGame" / "Binaries" / "Win64" / "ShooterGameServer.exe"

    class _Proc:
        info = {"name": "ShooterGameServer.exe", "exe": str(exe)}

    monkeypatch.setattr(psutil, "process_iter", lambda *_args, **_kwargs: [_Proc()])

    chat_copied, chat_notes = install_chatarkland_to_server(str(tmp_path))
    mod_copied, mod_notes = shop_integration.install_moderation_to_server(str(tmp_path))

    assert chat_copied == [] and mod_copied == []
    assert "Pare somente o servidor selecionado" in chat_notes[0]
    assert "Pare somente o servidor selecionado" in mod_notes[0]
    assert not _chat_plugin_dir(tmp_path).exists()


def test_install_chatarkland_all_passes_server_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Batch installs from the Loja tab seed the same identity as per-server installs."""
    calls: list[tuple[str, str, object]] = []

    def _fake_install(install_dir: str, **kwargs: object) -> tuple[list[str], list[str]]:
        calls.append((install_dir, str(kwargs.get("server_key")), kwargs.get("shop")))
        return ["ChatArkland.dll"], []

    class _Srv:
        id = "map-01"
        name = "Mapa 01"
        install_dir = "X:/fake"

    class _Cm:
        class config:  # noqa: N801 - mirrors ConfigManager.config attribute
            shop = object()

        servers = [_Srv()]

    monkeypatch.setattr(shop_integration, "install_chatarkland_to_server", _fake_install)
    ok, errors = shop_integration.install_chatarkland_all(_Cm())  # type: ignore[arg-type]  # duck-typed ConfigManager stub

    assert errors == []
    assert ok and calls == [("X:/fake", "classic:map-01", _Cm.config.shop)]
