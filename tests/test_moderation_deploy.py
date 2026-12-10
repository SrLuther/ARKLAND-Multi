from pathlib import Path

from src.shop_integration import (
    bundled_moderation_files,
    install_moderation_to_server,
)


def test_bundled_moderation_dll_present() -> None:
    bundled = bundled_moderation_files()
    assert "Moderation.dll" in bundled
    assert bundled["Moderation.dll"].is_file()


def test_install_moderation_preserves_existing_config(tmp_path: Path) -> None:
    root = tmp_path / "ShooterGame"
    root.mkdir()
    dest = root / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "Moderation"
    dest.mkdir(parents=True)
    config = dest / "config.json"
    config.write_text('{"AdminSteamIds":["76561198000000001"]}', encoding="utf-8")

    copied, notes = install_moderation_to_server(str(tmp_path), overwrite_dlls=True)

    assert (dest / "Moderation.dll").is_file()
    assert (dest / "PluginInfo.json").is_file()
    assert config.read_text(encoding="utf-8") == '{"AdminSteamIds":["76561198000000001"]}'
    assert any("Moderation.dll" in value for value in copied)
    assert not any("config.json padrão criado" in value for value in copied)
