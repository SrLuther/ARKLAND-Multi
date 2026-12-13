"""Regressões do instalador oficial do Chat Arkland."""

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
