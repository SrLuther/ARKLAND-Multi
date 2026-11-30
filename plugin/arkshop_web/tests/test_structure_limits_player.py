import copy
import json
import sys
from pathlib import Path

from flask import Flask
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor"))
from structure_limits_player import player_map
from structure_limits_control import register_structure_limits_control

SID = "76561198171864983"
CONFIG = {"LPG": 2500, "ExtraPercentage": 25, "SpecificBlueprints": [
    {"Blueprint": "/game/mods/test/box.box", "Name": "Especial", "LEG": 15, "LEE": 15}]}


def observation():
    return {"format": "arkland-structure-limits-observed-v2", "canonical_instance_path": "E:/Mapas/04",
            "updated_at_unix": 1000, "runtime_healthy": True, "journal_healthy": True,
            "completed_scans": 2, "complete_inventory": False, "configuration": copy.deepcopy(CONFIG),
            "player_memberships": [{"steam_id": SID, "tribe_id": "123", "source": "native_connected"}],
            "structures": [{"tribe_id": "123", "blueprint": "/game/mods/test/box.box_C"},
                           {"tribe_id": "999", "steam_id": SID, "blueprint": "/game/mods/test/box.box"},
                           {"tribe_id": "", "steam_id": "76561190000000000", "blueprint": "other"}]}


def project(data):
    return player_map({"server_id": "04", "label": "Omega"}, CONFIG, data, SID, "e:\\Mapas\\04", now=1000)


def test_current_tribe_counts_only_and_custom_extra():
    result = project(observation())
    assert result["scope"] == "tribe"
    assert result["inventory_state"] == "observed"
    assert result["global_used"] == 1
    assert result["global_primary"] == 2500
    assert result["lpe"] == 625
    assert result["specific"][0]["used"] == 1
    assert result["specific"][0]["lee"] == 15
    assert "123" not in json.dumps(result)


@pytest.mark.parametrize("field,value", [
    ("updated_at_unix", 800), ("updated_at_unix", 1001), ("updated_at_unix", True),
    ("canonical_instance_path", "E:/Mapas/05"), ("journal_healthy", False),
    ("runtime_healthy", False), ("completed_scans", 0), ("identity_conflicts", 1),
    ("actor_watch_overflow", True), ("scan_duplicate_ids", 1), ("format", "unknown")])
def test_stale_mismatched_partial_or_unhealthy_data_never_shows_counts(field, value):
    data = observation()
    data[field] = value
    result = project(data)
    assert result["global_used"] is None
    assert result["specific"][0]["used"] is None


def test_unknown_membership_does_not_expose_tribal_records_or_invent_zero():
    data = observation()
    data["player_memberships"] = []
    assert project(data)["global_used"] is None
    data["structures"].append({"tribe_id": "", "steam_id": SID, "blueprint": "solo"})
    result = project(data)
    assert result["scope"] == "solo"
    assert result["global_used"] == 1
    assert result["specific"][0]["used"] == 0


def test_conflicting_or_untrusted_membership_never_exposes_tribe():
    data = observation()
    data["player_memberships"].append({"steam_id": SID, "tribe_id": "999", "source": "native_connected"})
    assert project(data)["global_used"] is None
    data["player_memberships"] = [{"steam_id": SID, "tribe_id": "123", "source": "database"}]
    assert project(data)["global_used"] is None


def test_uninstalled_maps_show_saved_configuration_without_fake_counts():
    result = project(None)
    assert result["global_used"] is None
    assert result["global_primary"] == 2500
    assert result["inventory_state"] == "unavailable"


def test_pilot_complete_flag_is_not_full_inventory_certification():
    data = observation()
    data["complete_inventory"] = True
    assert project(data)["inventory_state"] == "observed"
    data["inventory_certificate_state"] = "certified_current"
    assert project(data)["inventory_state"] == "validated"


def test_endpoint_never_uses_a_requested_steam_id_to_select_a_tribe(tmp_path):
    import time
    instance = tmp_path / "map04"
    plugins = instance / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins"
    custom = plugins / "CustomShop" / "config.json"
    custom.parent.mkdir(parents=True)
    custom.write_text("{}")
    native = plugins / "StructureLimits"
    native.mkdir()
    (native / "config.json").write_text(json.dumps({"StructureLimits": CONFIG}))
    data = observation()
    data["canonical_instance_path"] = str(instance)
    data["updated_at_unix"] = time.time()
    (native / "observed-inventory.json").write_text(json.dumps(data))
    app = Flask(__name__)
    session_steam = [SID]
    register_structure_limits_control(app, state_path=lambda: tmp_path / "absent.json",
        load_servers=lambda: [{"server_id": "04", "plugin_config_path": str(custom)}],
        login_required=lambda f: f, admin_required=lambda f: f, actor_getter=lambda: session_steam[0])
    client = app.test_client()
    assert client.get("/api/player/structure-limits").json["maps"][0]["global_used"] == 1
    session_steam[0] = "76561190000000001"
    denied = client.get("/api/player/structure-limits?steam_id=" + SID).json
    assert denied["maps"][0]["global_used"] is None
    assert denied["maps"][0]["scope"] == "unavailable"


def test_endpoint_is_authenticated_session_scoped_and_no_store(tmp_path):
    app = Flask(__name__)
    logged_in = [False]
    def auth(fn):
        def wrapped(*args, **kwargs):
            return fn(*args, **kwargs) if logged_in[0] else ({"ok": False}, 401)
        wrapped.__name__ = fn.__name__
        return wrapped
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"format": 1, "servers": {"04": {"config": CONFIG}}}))
    register_structure_limits_control(app, state_path=lambda: state,
        load_servers=lambda: [{"server_id": "04", "label": "Omega"}],
        login_required=auth, admin_required=auth, actor_getter=lambda: SID)
    client = app.test_client()
    assert client.get("/api/player/structure-limits").status_code == 401
    logged_in[0] = True
    response = client.get("/api/player/structure-limits?steam_id=76561190000000000")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json["maps"][0]["global_primary"] == 2500
    assert response.json["license"] is None
    assert response.json["history_available"] is False
