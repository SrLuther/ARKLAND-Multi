"""Regressões do instalador oficial do Chat Arkland."""

from pathlib import Path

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
