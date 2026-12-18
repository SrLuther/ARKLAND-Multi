import json

import psutil

from src import shop_integration as integration


def test_native_package_requires_and_delivers_owner_helper(tmp_path, monkeypatch):
    monkeypatch.setattr(integration, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(integration.sys, "frozen", False, raising=False)
    binary = tmp_path / "plugin" / "StructureLimits" / "bin"
    binary.mkdir(parents=True)
    (binary / "StructureLimits.dll").write_bytes(b"new DLL")
    assert integration.bundled_structurelimits_files() == {}
    (binary / "ARKLAND-OwnerIndexer.exe").write_bytes(b"new helper")
    assert set(integration.bundled_structurelimits_files()) == {"StructureLimits.dll", "ARKLAND-OwnerIndexer.exe"}


def test_install_preserves_config_runtime_and_backs_up_helper(tmp_path, monkeypatch):
    monkeypatch.setattr(integration, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(integration.sys, "frozen", False, raising=False)
    monkeypatch.setattr(psutil, "process_iter", lambda *_: [])
    binary = tmp_path / "plugin" / "StructureLimits" / "bin"
    configs = binary.parent / "configs"
    binary.mkdir(parents=True)
    configs.mkdir()
    (binary / "StructureLimits.dll").write_bytes(b"new DLL")
    (binary / "ARKLAND-OwnerIndexer.exe").write_bytes(b"new helper")
    info = configs / "PluginInfo.json"
    info.write_text(json.dumps({"VersionLabel": "0.9.12-dev"}), encoding="utf-8")
    (configs / "config.json.example").write_text('{"StructureLimits":{"Enabled":false}}', encoding="utf-8")
    monkeypatch.setattr(integration, "bundled_plugin_info_path", lambda _: info)
    server = tmp_path / "Mapas" / "05"
    target = server / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "StructureLimits"
    target.mkdir(parents=True)
    (target / "StructureLimits.dll").write_bytes(b"old DLL")
    (target / "ARKLAND-OwnerIndexer.exe").write_bytes(b"old helper")
    (target / "config.json").write_bytes(b'{"StructureLimits":{"LPG":1000}}')
    (target / "observed-inventory.json").write_bytes(b"runtime evidence")
    (target / "offline-owners.json").write_bytes(b"owner evidence")
    copied, notes = integration.install_structurelimits_to_server(str(server))
    # A preserved legacy config only yields an informational note: the
    # installer never rewrites it to enable /limites.
    assert all("config.json preservado" in note for note in notes), notes
    assert copied
    assert "config.json existente preservado" in copied
    assert (target / "StructureLimits.dll").read_bytes() == b"new DLL"
    assert (target / "ARKLAND-OwnerIndexer.exe").read_bytes() == b"new helper"
    assert (target / "config.json").read_bytes() == b'{"StructureLimits":{"LPG":1000}}'
    assert (target / "observed-inventory.json").read_bytes() == b"runtime evidence"
    assert (target / "offline-owners.json").read_bytes() == b"owner evidence"
    backups = target.parent.parent / "Backups" / "StructureLimits"
    assert next(backups.glob("*/ARKLAND-OwnerIndexer.exe")).read_bytes() == b"old helper"


def test_new_install_requires_map_name(tmp_path, monkeypatch):
    """A map name is only mandatory when a new config.json must be seeded."""
    monkeypatch.setattr(psutil, "process_iter", lambda *_: [])
    server = tmp_path / "server"
    (server / "ShooterGame" / "Binaries" / "Win64" / "ArkApi").mkdir(parents=True)

    copied, notes = integration.install_structurelimits_to_server(str(server))

    assert copied == []
    assert "Mapa não identificado" in notes[0]
