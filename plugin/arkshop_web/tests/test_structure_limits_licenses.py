import concurrent.futures
import json
import time
import sys
from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy import create_engine, select, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor"))
from amber_ledger import ensure_amber_schema
from structure_limits_control import register_structure_limits_control, _atomic
from structure_limits_licenses import LicenseStore, metadata, receipts

STEAM = "76561198000000001"
OTHER = "76561198000000002"
KEY = "purchase-request-0001"


@pytest.fixture
def store(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "licenses.db"), connect_args={"timeout": 20})
    metadata.create_all(engine)
    ensure_amber_schema(engine, run_backfill=False)
    with engine.begin() as db:
        db.execute(text("CREATE TABLE players (steam_id VARCHAR(17) PRIMARY KEY, points INTEGER NOT NULL)"))
        db.execute(text("INSERT INTO players VALUES (:sid,10000),(:other,10000)"), {"sid": STEAM, "other": OTHER})
    yield LicenseStore(lambda: engine)
    engine.dispose()


def balance(store, steam=STEAM):
    with store.engine().connect() as db:
        return db.execute(text("SELECT points FROM players WHERE steam_id=:sid"), {"sid": steam}).scalar_one()


def test_purchase_renewal_expiry_and_player_isolation(store):
    store.purchase(STEAM, KEY, 2500, now=100)
    assert balance(store) == 7500
    assert store.get(STEAM, now=100)["expires_at_unix"] == 100 + 30 * 86400
    assert store.get(OTHER, now=100)["active"] is False
    store.purchase(STEAM, "renew-request-00001", 2500, now=200)
    assert store.get(STEAM, now=200)["expires_at_unix"] == 100 + 60 * 86400
    assert store.get(STEAM, now=100 + 60 * 86400)["active"] is False
    store.purchase(STEAM, "expired-request-01", 2500, now=100 + 70 * 86400)
    assert store.get(STEAM, now=100 + 70 * 86400)["expires_at_unix"] == 100 + 100 * 86400


def test_concurrent_duplicate_is_debited_once(store):
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: store.purchase(STEAM, KEY, 2500), range(4)))
    assert balance(store) == 7500
    assert len({r["receipt_id"] for r in results}) == 1
    with store.engine().connect() as db:
        assert len(db.execute(select(receipts)).all()) == 1
        assert db.execute(text("SELECT COUNT(*) FROM amber_ledger")).scalar_one() == 1


def test_concurrent_renewals_accumulate_and_cannot_overspend(store):
    now = int(time.time())
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: store.purchase(STEAM, f"renewal-request-{i:04}", 2500, now=now), range(4)))
    assert balance(store) == 0
    assert store.get(STEAM)["expires_at_unix"] == now + 120 * 86400
    with pytest.raises(ValueError, match="Saldo"):
        store.purchase(STEAM, "overdraft-request-01", 2500)
    assert store.purchase(STEAM, "renewal-request-0000", 2500)["replayed"] is True


def test_failed_financial_ledger_rolls_back_debit_and_license(store, monkeypatch):
    monkeypatch.setattr("amber_ledger.record_movement", lambda *a, **k: False)
    with pytest.raises(RuntimeError, match="financeiro"):
        store.purchase(STEAM, KEY, 2500)
    assert balance(store) == 10000
    assert store.get(STEAM)["expires_at_unix"] == 0
    assert store.receipt(STEAM, KEY) is None


def test_persistent_restart_and_revoke_export(store):
    first = store.purchase(STEAM, KEY, 2500)
    restarted = LicenseStore(store.engine_getter)
    assert restarted.get(STEAM)["active"] is True
    old = restarted.snapshot("D:/Maps/05")
    result = restarted.revoke(STEAM, "revoke-request-0001")
    new = restarted.snapshot("D:/Maps/05")
    assert result["receipt_id"] > first["receipt_id"]
    assert new["revision"] > old["revision"] and new["digest"] != old["digest"]
    assert new["licenses"][STEAM] == 0
    assert restarted.get(STEAM)["active"] is False
    assert balance(store) == 7500


@pytest.fixture
def web(store, tmp_path):
    app = Flask(__name__)
    instance = tmp_path / "05"
    plugins = instance / "ShooterGame/Binaries/Win64/ArkApi/Plugins"
    custom = plugins / "CustomShop/config.json"
    root = plugins / "StructureLimits"
    _atomic(custom, {})
    _atomic(root / "config.json", {"StructureLimits": {
        "PersistentLicensesEnabled": True, "PersistentLicensesFile": str(root / "licenses.json"),
        "LicenseOfflinePolicy": "confirmed_until_expiry", "LPG": 2500, "ExtraPercentage": 25}})
    initial = store.snapshot(str(instance))
    observed = {"format": "arkland-structure-limits-observed-v2", "canonical_instance_path": str(instance),
        "updated_at_unix": time.time(), "runtime_healthy": True, "journal_healthy": True,
        "complete_inventory": True, "inventory_certificate_state": "certified_current", "enforcement": True,
        "capabilities": {"persistent_license_sync": True, "general_enforcement": True},
        "placement": {"persistent_licenses": {"healthy": True, "revision": initial["revision"], "digest": initial["digest"]}}}
    _atomic(root / "observed-inventory.json", observed)
    state = tmp_path / "control.json"
    _atomic(state, {"format": 1, "license_policy": {"price": 2500, "duration_days": 30, "enabled": True}, "servers": {}})
    actor = {"steam": STEAM}
    servers = [{"server_id": "05", "plugin_config_path": str(custom)}]
    app.config["TEST_SERVERS"] = servers
    register_structure_limits_control(app, state_path=lambda: state,
        load_servers=lambda: servers,
        login_required=lambda f: f, admin_required=lambda f: f,
        actor_getter=lambda: actor["steam"], license_store=store)
    return app.test_client(), app, root, observed, actor


def test_global_license_launch_with_four_maps_deploying_is_one_charge_and_one_expiry(web, store):
    client, app, root, _, _ = web
    app.config["TEST_SERVERS"].extend({"server_id": str(i)} for i in range(1, 5))
    policy = client.get("/api/player/structure-limits/policy").json["license_policy"]
    assert policy["sale_available"] is True and policy["blockers"] == []
    assert len(policy["deployment_pending"]) == 4
    assert policy["scope"] == "global_all_five_maps"
    result = client.post("/api/player/structure-limits/license", json={"request_id": KEY, "expected_revision": policy["revision"]})
    assert result.status_code == 200
    expiry = store.get(STEAM)["expires_at_unix"]
    assert 29 * 86400 < expiry - time.time() <= 30 * 86400
    for number in range(1, 6):
        assert store.snapshot(f"D:/Maps/{number:02}")["licenses"][STEAM] == expiry
    assert balance(store) == 7500


def test_real_readiness_checkout_export_and_retry_after_readiness_changes(web, store):
    client, app, root, observed, actor = web
    policy = client.get("/api/player/structure-limits/policy").json["license_policy"]
    assert policy["sale_available"] is True
    body = {"request_id": KEY, "expected_revision": policy["revision"]}
    result = client.post("/api/player/structure-limits/license", json=body)
    assert result.status_code == 200 and result.json["ok"]
    assert json.loads((root / "licenses.json").read_text())["licenses"][STEAM] > time.time()
    # A new revision waits for game ACK, but retrying this receipt still works.
    assert client.get("/api/player/structure-limits/policy").json["license_policy"]["sale_available"] is True
    assert client.post("/api/player/structure-limits/license", json=body).json["replayed"] is True
    assert balance(store) == 7500
    status = client.get("/api/player/structure-limits").json["license"]
    assert status["active"] is True and status["activation_confirmed"] is False
    confirmed = store.snapshot(str(root.parents[5]))
    observed["placement"]["persistent_licenses"] = {"healthy": True, "revision": confirmed["revision"], "digest": confirmed["digest"]}
    _atomic(root / "observed-inventory.json", observed)
    assert client.get("/api/player/structure-limits").json["license"]["activation_confirmed"] is True
    actor["steam"] = OTHER
    assert client.get("/api/player/structure-limits").json["license"]["active"] is False


@pytest.mark.parametrize("field,value", [("complete_inventory", False), ("enforcement", False), ("updated_at_unix", 1), ("canonical_instance_path", "D:/wrong")])
def test_unready_map_is_deployment_notice_not_a_global_license_gate(web, store, field, value):
    client, _, root, observed, _ = web
    observed[field] = value
    _atomic(root / "observed-inventory.json", observed)
    policy = client.get("/api/player/structure-limits/policy").json["license_policy"]
    assert policy["sale_available"] is True
    result = client.post("/api/player/structure-limits/license", json={"request_id": KEY, "expected_revision": policy["revision"]})
    assert result.status_code == 200 and balance(store) == 7500


def test_all_visible_blockers_are_reported_together(web, store, monkeypatch):
    client, _, root, observed, _ = web
    observed["complete_inventory"] = False
    observed["enforcement"] = False
    observed["capabilities"]["persistent_license_sync"] = False
    _atomic(root / "observed-inventory.json", observed)
    monkeypatch.setattr(store, "available", lambda: False)
    policy = client.get("/api/player/structure-limits/policy").json["license_policy"]
    assert "license_storage_unavailable" in {b["code"] for b in policy["blockers"]}
    assert {b["code"] for b in policy["deployment_pending"]} >= {"inventory_uncertified", "persistent_sync_disabled", "enforcement_pending"}


def test_pending_projection_target_does_not_change_global_license_validity(web, store):
    client, _, root, _, _ = web
    native = json.loads((root / "config.json").read_text())
    native["StructureLimits"]["PersistentLicensesFile"] = str(root / "different.json")
    _atomic(root / "config.json", native)
    policy = client.get("/api/player/structure-limits/policy").json["license_policy"]
    assert "license_target_invalid" in {b["code"] for b in policy["deployment_pending"]}
    response = client.post("/api/player/structure-limits/license", json={"request_id": KEY, "expected_revision": policy["revision"]})
    assert response.status_code == 200 and balance(store) == 7500
