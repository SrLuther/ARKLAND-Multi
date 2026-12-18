import json
from pathlib import Path

from src.shop_integration import (
    bundled_moderation_files,
    install_moderation_to_server,
)


def test_install_moderation_creates_default_config(tmp_path: Path) -> None:
    (tmp_path / "ShooterGame").mkdir()

    installed, errors = install_moderation_to_server(str(tmp_path))

    destination = (
        tmp_path
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "Moderation"
    )
    config = json.loads((destination / "config.json").read_text(encoding="utf-8"))
    assert not errors
    assert (destination / "Moderation.dll").is_file()
    assert "config.json criado" in installed
    assert config["EnableItemManager"] is False


def test_bundled_moderation_dll_present() -> None:
    bundled = bundled_moderation_files()
    assert "Moderation.dll" in bundled
    assert bundled["Moderation.dll"].is_file()


def test_install_moderation_preserves_existing_config(tmp_path: Path) -> None:
    (tmp_path / "ShooterGame").mkdir()
    destination = (
        tmp_path
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "Moderation"
    )
    destination.mkdir(parents=True)
    config = destination / "config.json"
    original_config = '{"AdminSteamIds":["76561198000000001"]}'
    config.write_text(original_config, encoding="utf-8")

    installed, errors = install_moderation_to_server(str(tmp_path), overwrite_dlls=True)

    assert not errors
    assert (destination / "Moderation.dll").is_file()
    assert (destination / "PluginInfo.json").is_file()
    assert config.read_text(encoding="utf-8") == original_config
    assert "Moderation.dll" in installed
    assert "config.json preservado" in installed
    assert "config.json criado" not in installed
