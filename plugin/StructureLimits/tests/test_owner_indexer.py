import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

_spec = importlib.util.spec_from_file_location("owner_indexer_under_test", Path(__file__).resolve().parents[1] / "owner_indexer.py")
indexer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(indexer)
STEAM = "76561198171864983"


@pytest.fixture
def world(tmp_path):
    root = tmp_path / "Mapas" / "05"
    saved = root / "ShooterGame" / "Saved" / "savegame"
    plugin = root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "StructureLimits"
    saved.mkdir(parents=True)
    plugin.mkdir(parents=True)
    (saved / "123.arktribe").write_text(json.dumps({"tribe_id": 123, "member_ids": [10], "name": "Tribo de teste", "is_asa": False, "parse_errors": []}), encoding="utf-8")
    (saved / (STEAM + ".arkprofile")).write_text(json.dumps({"player_id": 10, "raw_tribe_id": 123, "unique_id": STEAM, "is_asa": False, "parse_errors": []}), encoding="utf-8")
    return root, saved, plugin / "offline-owners.json"


def load(data):
    assert isinstance(data, bytes)  # The parser never receives a live file path.
    return SimpleNamespace(**json.loads(data))


def refresh(world, **kwargs):
    root, _, output = world
    return indexer.refresh(root, "09THE05", output, tribe_loader=kwargs.get("tribe_loader", load), profile_loader=load)


def test_detects_offline_tribe_and_rebuilds_changed_source(world):
    result = refresh(world)
    assert result["tribes"] == [{"tribe_id": 123, "source": "123.arktribe", "name": "Tribo de teste"}]
    assert result["solos"] == []
    assert len(result["sources"]) == 2
    assert result["enforcement_authority"] is False
    assert result["automatic_refresh"] is True
    root, saved, output = world
    before = output.read_bytes()
    data = json.loads((saved / "123.arktribe").read_text())
    data["name"] = "Tribo atualizada"
    (saved / "123.arktribe").write_text(json.dumps(data), encoding="utf-8")
    after = refresh(world)
    assert after["tribes"][0]["name"] == "Tribo atualizada"
    assert after["sources"] != result["sources"] and output.read_bytes() != before


def test_solo_requires_explicit_zero_and_no_contradictory_membership(world):
    _, saved, _ = world
    profile = saved / (STEAM + ".arkprofile")
    value = json.loads(profile.read_text())
    value.update(player_id=20, raw_tribe_id=0)
    profile.write_text(json.dumps(value), encoding="utf-8")
    assert refresh(world)["solos"][0]["player_data_id"] == 20
    value["player_id"] = 10
    profile.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError, match="Contradictory solo"):
        refresh(world)


@pytest.mark.parametrize("changes", [{"tribe_id": 124}, {"is_asa": True}, {"parse_errors": ["partial"]}])
def test_invalid_or_mismatched_source_preserves_previous_index(world, changes):
    _, saved, output = world
    refresh(world)
    before = output.read_bytes()
    path = saved / "123.arktribe"
    value = json.loads(path.read_text())
    value.update(changes)
    path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError):
        refresh(world)
    assert output.read_bytes() == before


def test_source_changed_during_parse_never_replaces_index(world):
    _, saved, output = world
    refresh(world)
    before = output.read_bytes()
    def mutating_parser(data):
        result = load(data)
        (saved / "123.arktribe").write_bytes(data + b" ")
        return result
    with pytest.raises(ValueError, match="changed_during_parse"):
        refresh(world, tribe_loader=mutating_parser)
    assert output.read_bytes() == before


def test_new_source_during_parse_never_replaces_index(world):
    _, saved, output = world
    refresh(world)
    before = output.read_bytes()
    def adding_parser(data):
        (saved / "456.arktribe").write_bytes(data)
        return load(data)
    with pytest.raises(ValueError, match="set_changed"):
        refresh(world, tribe_loader=adding_parser)
    assert output.read_bytes() == before


def test_ambiguous_save_folder_requires_existing_scoped_location(world):
    root, saved, output = world
    other = saved.parent / "other"
    other.mkdir()
    (other / "456.arktribe").write_bytes((saved / "123.arktribe").read_bytes())
    with pytest.raises(ValueError, match="ambiguous"):
        refresh(world)
    assert not output.exists()


def test_corrupt_index_can_be_recovered_without_trusting_old_facts(world):
    _, _, output = world
    output.write_text("corrupt", encoding="utf-8")
    assert refresh(world)["tribes"][0]["tribe_id"] == 123


def test_output_cannot_replace_game_or_configuration_files(world):
    root, saved, output = world
    for target in (saved / "123.arktribe", output.parent / "config.json", root / "outside.json"):
        with pytest.raises(ValueError, match="output_scope"):
            indexer.refresh(root, "09THE05", target, tribe_loader=load, profile_loader=load)


def test_source_budget_fails_without_publishing_partial_result(world, monkeypatch):
    _, _, output = world
    monkeypatch.setattr(indexer, "MAX_TOTAL", 1)
    with pytest.raises(ValueError, match="budget"):
        refresh(world)
    assert not output.exists()
