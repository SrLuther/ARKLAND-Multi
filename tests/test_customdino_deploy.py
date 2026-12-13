"""CustomDinoDeliver DLL deploy durante sync."""
from __future__ import annotations

import time
import sys
from pathlib import Path

import pytest

import src.shop_integration as shop_integration
from src.shop_integration import (
    bundled_customdino_files,
    deploy_customdino_dll_to_server,
    install_customdino_to_server,
    sync_customdino_at_path,
)


def test_deploy_customdino_dll_overwrites(tmp_path: Path) -> None:
    install_dir = tmp_path / "server"
    install_dir.mkdir()
    bundled = bundled_customdino_files()
    assert "CustomDinoDeliver.dll" in bundled

    ok1, notes1 = deploy_customdino_dll_to_server(str(install_dir), overwrite=True)
    assert not notes1
    assert any("CustomDinoDeliver.dll" in line for line in ok1)

    dest = (
        install_dir
        / "ShooterGame/Binaries/Win64/ArkApi/Plugins/CustomDinoDeliver/CustomDinoDeliver.dll"
    )
    assert dest.is_file()
    old_mtime = dest.stat().st_mtime
    time.sleep(0.05)

    ok2, notes2 = deploy_customdino_dll_to_server(str(install_dir), overwrite=True)
    assert not notes2
    assert dest.stat().st_mtime >= old_mtime


def test_sync_customdino_only_updates_config(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cfg.write_text('{"WebApiUrl": "http://old"}', encoding="utf-8")
    sync_customdino_at_path(cfg, "http://new", "key123")
    data = __import__("json").loads(cfg.read_text(encoding="utf-8"))
    assert data["WebApiUrl"] == "http://new"
    assert data["WebApiKey"] == "key123"


def test_sync_customdino_propagates_spawn_exact_flag(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cfg.write_text('{"UseSpawnExact": false}', encoding="utf-8")
    sync_customdino_at_path(
        cfg,
        "http://new",
        "key123",
        settings={"custom_dino_spawn_exact": True},
    )
    data = __import__("json").loads(cfg.read_text(encoding="utf-8"))
    assert data["UseSpawnExact"] is True

    sync_customdino_at_path(
        cfg,
        "http://new",
        "key123",
        settings={"custom_dino_spawn_exact": False},
    )
    data = __import__("json").loads(cfg.read_text(encoding="utf-8"))
    assert data["UseSpawnExact"] is False


def test_frozen_customdino_install_uses_bundled_config_and_preserves_custom_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meipass = tmp_path / "_MEI"
    bundled_config = meipass / "plugins" / "customdino" / "config.json"
    bundled_config.parent.mkdir(parents=True)
    bundled_config.write_text(
        '{"WebApiUrl":"http://127.0.0.1:5177","WebApiKey":""}',
        encoding="utf-8",
    )
    (bundled_config.parent / "PluginInfo.json").write_text(
        '{"VersionLabel":"1.0.0"}', encoding="utf-8"
    )
    bundled_dll = tmp_path / "CustomDinoDeliver.dll"
    bundled_dll.write_bytes(b"isolated test dll")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(
        shop_integration,
        "bundled_customdino_files",
        lambda: {"CustomDinoDeliver.dll": bundled_dll},
    )
    monkeypatch.setattr(shop_integration, "_DEFAULT_DINO_CONFIG", tmp_path / "missing.json")
    monkeypatch.setattr(shop_integration, "_DEV_DINO_BIN_DIR", tmp_path / "missing-bin")

    install_dir = tmp_path / "new-server"
    install_dir.mkdir()
    installed, notes = install_customdino_to_server(str(install_dir))
    assert not notes
    assert any("config.json" in item for item in installed)
    destination = (
        install_dir
        / "ShooterGame/Binaries/Win64/ArkApi/Plugins/CustomDinoDeliver/config.json"
    )
    assert destination.read_text(encoding="utf-8") == bundled_config.read_text(encoding="utf-8")

    destination.write_text('{"WebApiKey":"custom"}', encoding="utf-8")
    install_customdino_to_server(str(install_dir))
    assert destination.read_text(encoding="utf-8") == '{"WebApiKey":"custom"}'
