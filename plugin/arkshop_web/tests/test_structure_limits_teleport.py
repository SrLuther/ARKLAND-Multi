import copy
import json
import sys
import time
from pathlib import Path

import pytest
from flask import Flask, request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor"))
from structure_limits_control import register_structure_limits_control

SID = "76561198171864983"


@pytest.fixture
def setup(tmp_path):
    plugins = tmp_path / "ArkApi" / "Plugins"
    custom = plugins / "CustomShop" / "config.json"
    custom.parent.mkdir(parents=True)
    custom.write_text("{}")
    native = plugins / "StructureLimits"
    native.mkdir()
    (native / "config.json").write_text("{}")
    observed = {"updated_at_unix": time.time(), "runtime_healthy": True, "journal_healthy": True,
                "run_id": "current-run", "canonical_instance_path": "E:/Mapas/05",
                "capabilities": {"verified_teleport_spot": True},
                "structures": [{"structure_id": "106145572", "position": {"x": 100, "y": 200, "z": 300}}]}
    (native / "observed-inventory.json").write_text(json.dumps(observed))
    reply = {"verified": True, "run_id": "current-run", "canonical_instance_path": "E:/Mapas/05",
             "steam_id": SID, "structure_id": "106145572", "checked_at_unix": time.time(),
             "checks": "character_collision_and_supported_floor_v1", "position": {"x": 300, "y": 200, "z": 400}}
    calls = []
    def query(server, seen, steam, structure):
        calls.append((server["server_id"], steam, structure))
        return copy.deepcopy(reply)
    def auth(fn):
        def wrapped(*args, **kwargs):
            return fn(*args, **kwargs) if request.headers.get("X-Test-Admin") == "yes" else ({"ok": False}, 403)
        wrapped.__name__ = fn.__name__
        return wrapped
    app = Flask(__name__)
    register_structure_limits_control(app, state_path=lambda: tmp_path / "state.json",
        load_servers=lambda: [{"server_id": "05", "plugin_config_path": str(custom)}],
        login_required=auth, admin_required=auth, actor_getter=lambda: SID, rcon_teleport_spot=query)
    return app.test_client(), reply, calls, native


def test_only_native_verified_coordinates_and_session_player(setup):
    client, reply, calls, _ = setup
    response = client.post("/api/admin/structure-limits/teleport-spot/05/106145572",
        headers={"X-Test-Admin": "yes"}, json={"steam_id": "76561190000000000", "position": {"x": 0}})
    assert response.status_code == 200
    assert response.json["position"] == reply["position"]
    assert calls == [("05", SID, "106145572")]
    assert response.headers["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize("change", [
    {"verified": False, "error": "Nenhum ponto livre"}, {"run_id": "old-run"},
    {"canonical_instance_path": "E:/Mapas/03"}, {"steam_id": "76561190000000000"},
    {"structure_id": "999"}, {"checked_at_unix": 0}, {"checked_at_unix": float("nan")},
    {"checks": "guessed_height"}, {"position": {"x": float("nan"), "y": 200, "z": 300}},
    {"position": {"x": 100000, "y": 200, "z": 300}},
])
def test_unverified_or_mismatched_destinations_fail_closed(setup, change):
    client, reply, _, _ = setup
    reply.update(change)
    response = client.post("/api/admin/structure-limits/teleport-spot/05/106145572", headers={"X-Test-Admin": "yes"})
    assert response.status_code == 400
    assert "position" not in response.json


def test_old_plugin_and_unauthenticated_requests_never_query_game(setup):
    client, _, calls, native = setup
    assert client.post("/api/admin/structure-limits/teleport-spot/05/106145572").status_code == 403
    path = native / "observed-inventory.json"
    data = json.loads(path.read_text())
    data["capabilities"] = {}
    path.write_text(json.dumps(data))
    assert client.post("/api/admin/structure-limits/teleport-spot/05/106145572", headers={"X-Test-Admin": "yes"}).status_code == 400
    assert not calls
