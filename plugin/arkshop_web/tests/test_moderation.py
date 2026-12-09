"""Initial backend acceptance tests, without a running game or production DB."""
import json
from datetime import datetime, timedelta
from functools import wraps

import pytest
from flask import Flask, jsonify, request
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from moderation_routes import register_moderation_routes
from moderation_service import (
    acknowledge_deliveries, claim_deliveries,
    Conflict, audit_history, collect, ensure_moderation_schema, list_notices,
    notifications, parse_deadline, transition, collect_item_report,
    list_item_reports, review_item_report,
)

ADMIN = "11111111111111111"
NOW = datetime(2026, 12, 5, 12)


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'moderation.db'}")
    ensure_moderation_schema(engine)
    ensure_moderation_schema(engine)
    with sessionmaker(engine)() as db:
        yield db
    engine.dispose()


@pytest.fixture
def payload():
    person = {"name": "Sobrevivente", "steam_id": ADMIN, "player_id": "12345"}
    return dict(tribe_id="9999", tribe_name="Tribo", server_id="map-01", server_name="ARKLAND 01",
                map_name="TheIsland", admin_steam_id=ADMIN, owner=person, members=[person],
                latitude=50.0, longitude=60.0, world_x=123.0)


def published(db, payload):
    nid = collect(db, payload, now=NOW)
    transition(db, nid, "edit", dict(version=1, theme="Bloqueio de recursos", deadline="2026-12-06"), ADMIN, now=NOW)
    transition(db, nid, "publish", dict(version=2), ADMIN, now=NOW)
    return nid


def test_delivery_waits_for_publication_and_session(db, payload):
    nid = published(db, payload)
    stranger = "22222222222222222"
    assert not claim_deliveries(db, {ADMIN: 3600}, now=NOW + timedelta(minutes=14))
    ready = NOW + timedelta(minutes=15)
    assert not claim_deliveries(db, {ADMIN: 899, stranger: 3600}, now=ready)
    result, = claim_deliveries(db, {ADMIN: 900, stranger: 3600}, now=ready)
    assert (result["steam_id"], result["id"]) == (ADMIN, nid)
    assert not claim_deliveries(db, {ADMIN: 900}, now=ready)
    acknowledge_deliveries(db, [result["lease"]], now=ready)
    assert not claim_deliveries(db, {ADMIN: 10800}, now=ready + timedelta(hours=2))
    assert not claim_deliveries(db, {ADMIN: 1}, now=ready + timedelta(hours=4))
    retry, = claim_deliveries(db, {ADMIN: 900}, now=ready + timedelta(hours=4))
    assert retry["lease"] != result["lease"]


def test_unconfirmed_notice_retries_but_resolved_stops(db, payload):
    nid = published(db, payload)
    ready = NOW + timedelta(minutes=15)
    first, = claim_deliveries(db, {ADMIN: 900}, now=ready)
    next_attempt = ready + timedelta(seconds=46)
    retried, = claim_deliveries(db, {ADMIN: 946}, now=next_attempt)
    assert first["lease"] != retried["lease"]
    transition(db, nid, "resolve", dict(version=3), ADMIN, now=next_attempt)
    assert not claim_deliveries(db, {ADMIN: 3600}, now=next_attempt + timedelta(minutes=1))


def test_draft_hidden_and_snapshot_immutable(db, payload):
    nid = collect(db, payload, now=NOW)
    payload["tribe_name"] = "Outro nome"
    assert list_notices(db)["total"] == 0
    row = list_notices(db, public=False)["items"][0]
    assert row["snapshot"]["tribe_name"] == "Tribo"
    assert audit_history(db, nid)[0]["actor"] == ADMIN


def test_public_privacy(db, payload):
    published(db, payload)
    public = list_notices(db)
    serialized = json.dumps(public)
    for private in (ADMIN, '"12345"', '"9999"', "steam_id", "player_id", "tribe_id", "server_id", "admin_steam_id", "snapshot", "world_x"):
        assert private not in serialized
    assert public["items"][0]["member_names"] == ["Sobrevivente"]


def test_deadline_end_of_day_brasilia():
    assert parse_deadline("2026-12-06") == datetime(2026, 12, 7, 2, 59, 59, 999999)
    assert parse_deadline("2026-12-06T18:00:00-03:00") == datetime(2026, 12, 6, 21)


def test_expiration_and_required_measures(db, payload):
    nid = published(db, payload)
    later = NOW + timedelta(days=4)
    with pytest.raises(ValueError, match="Providências"):
        transition(db, nid, "resolve", dict(version=3), ADMIN, now=later)
    result = transition(db, nid, "resolve", dict(version=3, administrative_measures="Estruturas removidas manualmente"), ADMIN, now=later)
    assert result["status"] == "resolved"
    assert result["resolved_at"]


def test_optional_measures_and_terminal_status(db, payload):
    nid = published(db, payload)
    assert transition(db, nid, "resolve", dict(version=3), ADMIN, now=NOW)["status"] == "resolved"
    with pytest.raises(ValueError):
        transition(db, nid, "extend", dict(version=4, deadline="2027-01-01"), ADMIN, now=NOW)


def test_extension_history_and_conflicts(db, payload):
    nid = published(db, payload)
    for version, date in ((3, "2026-12-08"), (4, "2026-12-10")):
        transition(db, nid, "extend", dict(version=version, deadline=date), ADMIN, now=NOW)
    events = [e for e in audit_history(db, nid) if e["action"] == "extend"]
    assert len(events) == 2
    assert events[0]["details"]["previous_deadline"] != events[1]["details"]["previous_deadline"]
    with pytest.raises(Conflict):
        transition(db, nid, "cancel", dict(version=3), ADMIN, now=NOW)
    assert transition(db, nid, "cancel", dict(version=5), ADMIN, now=NOW)["status"] == "cancelled"


def test_unfilled_publish_blocked(db, payload):
    nid = collect(db, payload, now=NOW)
    with pytest.raises(ValueError):
        transition(db, nid, "publish", dict(version=1), ADMIN, now=NOW)


@pytest.mark.parametrize("key,value", [("latitude", float("nan")), ("longitude", 101), ("members", []), ("owner", {}), ("tribe_id", 123)])
def test_invalid_collection(db, payload, key, value):
    payload[key] = value
    with pytest.raises(ValueError):
        collect(db, payload, now=NOW)


def test_filters(db, payload):
    published(db, payload)
    assert list_notices(db, filters={"tribe_name": "trib"})["total"] == 1
    assert list_notices(db, filters={"server_name": "outro"})["total"] == 0
    assert list_notices(db, offset=1)["items"] == []


def test_routes_auth_and_rollback(db, payload):
    app = Flask(__name__)

    def auth(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if request.headers.get("Authorization") != "test":
                return jsonify(ok=False), 403
            return fn(*args, **kwargs)
        return wrapped
    register_moderation_routes(
        app,
        db_ready=lambda: True,
        session_factory=sessionmaker(db.get_bind()),
        admin_required=auth,
        api_key_required=lambda: auth,
        steam_id_from_session=lambda: ADMIN,
        is_admin_steamid=lambda sid: sid == ADMIN,
    )
    client = app.test_client()
    assert client.get("/api/admin/moderation/notifications").status_code == 403
    endpoint = "/api/plugin/moderation/collections"
    assert client.post(endpoint, json=payload).status_code == 403
    headers = {"Authorization": "test"}
    assert client.post(endpoint, json=[], headers=headers).status_code == 400
    unauthorized = dict(payload, admin_steam_id="33333333333333333")
    assert client.post(endpoint, json=unauthorized, headers=headers).status_code == 403
    response = client.post(endpoint, json=payload, headers=headers)
    assert response.status_code == 201
    nid = response.json["id"]
    root = f"/api/admin/moderation/notifications/{nid}"
    assert client.post(root + "/publish", json={"version": 1}, headers=headers).status_code == 400
    assert client.get("/api/public/moderation/notifications").json["total"] == 0
    assert client.get("/api/public/moderation/notifications?limit=abc").status_code == 400
    assert client.post(root + "/edit", json={"version": 9}, headers=headers).status_code == 409
    with sessionmaker(db.get_bind())() as check:
        assert check.execute(select(notifications.c.version)).scalar_one() == 1


def test_item_reports_preserve_snapshot_and_review_history(db):
    payload = dict(player_name="Jogador", steam_id=ADMIN, player_id="123",
                   server_id="test05", server_name="ARKLAND 05", map_name="TheIsland",
                   item_name="Metal", class_path="/Game/Resources/Metal.Metal_C",
                   description="Peso excessivo", quantity=100, stacks=1,
                   properties=dict(max_quantity=100, base_unit_weight=1.0,
                                   effective_unit_weight=1.0, current_durability=0,
                                   minimum_use_interval=0))
    nid = collect_item_report(db, payload)
    review_item_report(db, nid, "deny", dict(version=1, note="Avaliando"), ADMIN)
    assert list_item_reports(db)[0]["status"] == "denied"
    with pytest.raises(Conflict):
        review_item_report(db, nid, "recover", dict(version=1), ADMIN)
    review_item_report(db, nid, "recover", dict(version=2), ADMIN)
    report = list_item_reports(db)[0]
    assert report["status"] == "pending"
    assert report["snapshot"]["description"] == payload["description"]
    assert report["snapshot"]["properties"]["minimum_use_interval"] == 0
    assert len(audit_history(db, nid)) == 3
    review_item_report(db, nid, "adjust", {
        "version": 3, "stack": 500, "stack_weight": 5, "cooldown_seconds": 0,
    }, ADMIN)
    adjusted = list_item_reports(db)[0]
    assert adjusted["adjustment"]["unit_weight_preview"] == 0.01
    assert adjusted["adjustment"]["cooldown_seconds"] == 0
    assert adjusted["snapshot"]["properties"]["max_quantity"] == 100
    with pytest.raises(ValueError):
        review_item_report(db, nid, "approve", dict(version=4), ADMIN)
    with pytest.raises(ValueError):
        collect_item_report(db, dict(payload, properties={"max_quantity": float("nan")}))


def test_moderation_maps_merge_complete_server_catalog(monkeypatch):
    from moderation_cooldown import configure_server_catalog, public_maps

    configure_server_catalog(lambda: [
        {"server_id": "test-map-alpha", "label": "Test Map Alpha", "rcon_port": 32334,
         "plugin_config_path": "C:/Servers/Alpha/ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation/config.json"},
        {"server_id": "test-map-beta", "label": "Test Map Beta", "rcon_port": 32330,
         "install_dir": "C:/Servers/Beta"},
    ])
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    result = {row["id"]: row["name"] for row in public_maps()}
    assert result == {"test-map-alpha": "Test Map Alpha", "test-map-beta": "Test Map Beta"}


def test_item_manager_catalog_collapses_legacy_ids_to_five_maps(monkeypatch):
    import moderation_cooldown

    labels = (
        "01 Alps Primal Fear",
        "02 Ragnarok Primal Fear",
        "03 Alps Omega",
        "04 Valguero Omega",
        "05 Crystal VIET NAM",
    )
    catalog = [
        {
            "server_id": f"catalog-{index:02}",
            "label": label,
            "rcon_port": 32329 + index,
            "plugin_config_path": (
                f"E:/Mapas/{index:02}/ShooterGame/Binaries/Win64/"
                "ArkApi/Plugins/Moderation/config.json"
            ),
        }
        for index, label in enumerate(labels, start=1)
    ]
    legacy = {
        f"legacy-{index:02}": {
            "name": label,
            "root": f"E:/Mapas/{index:02}",
            "port": 32329 + index,
        }
        for index, label in ((3, labels[2]), (5, labels[4]))
    }
    monkeypatch.setattr(moderation_cooldown, "_SERVER_CATALOG", None)
    moderation_cooldown.configure_server_catalog(lambda: catalog)
    monkeypatch.setenv("MODERATION_ITEM_MAPS", json.dumps(legacy))

    public = moderation_cooldown.public_maps()

    assert len(public) == 5
    assert public[2]["aliases"] == ["catalog-03", "legacy-03"]
    assert public[4]["aliases"] == ["catalog-05", "legacy-05"]
    assert moderation_cooldown.maps()["legacy-05"]["root"] == "E:/Mapas/05"


def test_item_manager_reads_rules_for_historical_report_id(tmp_path, monkeypatch):
    import moderation_cooldown

    root = tmp_path / "server-05"
    plugin = root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "Moderation"
    plugin.mkdir(parents=True)
    (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
    (plugin / "Moderation.dll").touch()
    catalog = [{
        "server_id": "catalog-map-05",
        "label": "05 Crystal VIET NAM",
        "rcon_port": 32334,
        "plugin_config_path": str(plugin / "config.json"),
    }]
    monkeypatch.setattr(moderation_cooldown, "_SERVER_CATALOG", None)
    moderation_cooldown.configure_server_catalog(lambda: catalog)
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    snapshot = {
        "server_id": "pre-migration-server-id",
        "server_name": "05 Crystal VIET NAM",
        "class_path": "/Game/Items/PrimalItemConsumable.PrimalItemConsumable_C",
    }

    moderation_cooldown.save_report(snapshot, {"stack": 200, "stack_weight": 1.5})

    assert moderation_cooldown.rules_for("catalog-map-05") == [{
        "class_path": snapshot["class_path"],
        "stack": 200,
        "stack_weight": 1.5,
    }]
