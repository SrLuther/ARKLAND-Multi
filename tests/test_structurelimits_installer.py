"""Regressions for the manager's StructureLimits install/upgrade path."""

import json
import hashlib
from pathlib import Path

from src import shop_integration
from src.plugin_auto_update import update_outdated_official_plugins
from src.plugin_versions import OFFICIAL_PLUGINS


def _server_root(tmp_path: Path) -> Path:
    """Create the minimum recognizable server tree without real server state."""
    root = tmp_path / "instance"
    (root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi").mkdir(parents=True)
    return root


def _prepare_bundle(tmp_path: Path, monkeypatch) -> None:
    """Provide isolated fake release assets for installer tests."""
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    payload = {}
    for filename in shop_integration._STRUCTURELIMITS_FILES:
        path = bundle / filename
        path.write_bytes((filename + " payload").encode("utf-8"))
        payload[filename] = path

    plugin_info = bundle / "PluginInfo.json"
    plugin_info.write_text('{"VersionLabel":"0.9.20-dev"}\n', encoding="utf-8")
    template = bundle / "config.json.example"
    template.write_text(
        json.dumps({"StructureLimits": {"LPG": 0, "SpecificBlueprints": []}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(shop_integration, "bundled_structurelimits_files", lambda: payload)
    monkeypatch.setattr(shop_integration, "bundled_plugin_info_path", lambda _name: plugin_info)
    monkeypatch.setattr(shop_integration, "_structurelimits_config_template", lambda: template)
    monkeypatch.setattr(
        shop_integration,
        "_structurelimits_server_is_running",
        lambda _root: (True, None),
    )


def test_structurelimits_is_registered_with_official_plugin_catalog() -> None:
    """Version detection and automatic updates must recognize the plugin."""
    assert OFFICIAL_PLUGINS["StructureLimits"] == {
        "folder": "StructureLimits",
        "dll": "StructureLimits.dll",
    }


def test_install_creates_observer_config_with_absolute_instance_paths(
    tmp_path: Path, monkeypatch
) -> None:
    """Fresh install registers /limites without enabling any construction veto."""
    _prepare_bundle(tmp_path, monkeypatch)
    root = _server_root(tmp_path)

    copied, notes = shop_integration.install_structurelimits_to_server(
        str(root), map_name="Valguero_P"
    )

    plugin_dir = shop_integration.structurelimits_plugin_dir(str(root))
    config = json.loads((plugin_dir / "config.json").read_text(encoding="utf-8"))[
        "StructureLimits"
    ]
    assert notes == []
    assert all(
        (plugin_dir / filename).is_file()
        for filename in shop_integration._STRUCTURELIMITS_FILES
    )
    assert (plugin_dir / "PluginInfo.json").is_file()
    assert config["Enabled"] is True
    assert config["LiveInventoryEnabled"] is True
    assert config["GeneralEnforcementEnabled"] is False
    assert config["PlacementPilotEnabled"] is False
    assert config["PersistentLicensesEnabled"] is False
    assert config["MapName"] == "Valguero_P"
    assert config["LPG"] == 0
    assert Path(config["InstancePath"]).is_absolute()
    assert Path(config["LocalSnapshotFile"]).is_absolute()
    assert Path(config["LocalOutboxDirectory"]).is_absolute()
    assert Path(config["OfflineOwnersFile"]).is_absolute()
    assert any("modo observação" in item for item in copied)


def test_install_preserves_existing_config_and_makes_hashed_external_backup(
    tmp_path: Path, monkeypatch
) -> None:
    """Replacing files preserves operator config and records backup hashes."""
    _prepare_bundle(tmp_path, monkeypatch)
    root = _server_root(tmp_path)
    plugin_dir = shop_integration.structurelimits_plugin_dir(str(root))
    plugin_dir.mkdir(parents=True)
    config_path = plugin_dir / "config.json"
    original_config = '{"StructureLimits":{"Enabled":false,"LPG":0}}\n'
    config_path.write_text(original_config, encoding="utf-8")
    original_dll = plugin_dir / "StructureLimits.dll"
    original_dll.write_bytes(b"previous dll")

    _copied, notes = shop_integration.install_structurelimits_to_server(
        str(root), map_name="Valguero_P"
    )

    backups = list(
        (
            root
            / "ShooterGame"
            / "Binaries"
            / "Win64"
            / "ArkApi"
            / "Backups"
            / "StructureLimits"
        ).glob("*")
    )
    assert any("/limites exige Enabled=true" in note for note in notes)
    assert config_path.read_text(encoding="utf-8") == original_config
    assert len(backups) == 1
    manifest = json.loads((backups[0] / "manifest.json").read_text(encoding="utf-8"))
    assert manifest == [{
        "file": "StructureLimits.dll",
        "size_bytes": len(b"previous dll"),
        "sha256": hashlib.sha256(b"previous dll").hexdigest(),
    }]


def test_install_refuses_running_server_before_writing_files(
    tmp_path: Path, monkeypatch
) -> None:
    """An active selected server cannot have its plugin files replaced."""
    _prepare_bundle(tmp_path, monkeypatch)
    root = _server_root(tmp_path)
    monkeypatch.setattr(
        shop_integration,
        "_structurelimits_server_is_running",
        lambda _root: (False, "Pare o servidor selecionado."),
    )

    copied, notes = shop_integration.install_structurelimits_to_server(
        str(root), map_name="Valguero_P"
    )

    assert copied == []
    assert notes == ["Pare o servidor selecionado."]
    assert not shop_integration.structurelimits_plugin_dir(str(root)).exists()


def test_auto_update_does_not_install_structurelimits_when_missing(tmp_path: Path) -> None:
    """The maintenance updater is update-only and skips absent plugins."""
    root = _server_root(tmp_path)

    result = update_outdated_official_plugins(str(root))

    assert "Atualizados: nenhum" in result
    assert not shop_integration.structurelimits_plugin_dir(str(root)).exists()
