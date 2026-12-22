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

ADMIN = "76561198000000001"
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
    stranger = "76561198000000099"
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
    unauthorized = dict(payload, admin_steam_id="76561198000000002")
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
    from moderation_cooldown import configure_server_catalog, maps, public_maps

    configure_server_catalog(lambda: [
        {"server_id": "05_the_island_hybrido", "label": "05 The Island", "rcon_port": 32334,
         "plugin_config_path": "E:/Mapas/05/ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation/config.json"},
        {"server_id": "01_the_island", "label": "01 The Island", "rcon_port": 32330,
         "root": "E:/Mapas/01"},
    ])
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    monkeypatch.delenv("MODERATION_PILOT05_ROOT", raising=False)
    result = {row["id"]: row["name"] for row in public_maps()}
    assert result == {"05_the_island_hybrido": "05 The Island", "01_the_island": "01 The Island"}
    assert maps()["05_the_island_hybrido"]["root"] == "E:/Mapas/05"


def test_moderation_map_catalog_collapses_duplicate_ids_but_keeps_aliases(monkeypatch):
    from moderation_cooldown import configure_server_catalog, maps, public_maps

    catalog = [
        {
            "server_id": f"catalog-{number:02}",
            "label": name,
            "rcon_port": 32329 + number,
            "plugin_config_path": f"E:/Mapas/{number:02}/ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation/config.json",
        }
        for number, name in enumerate(
            ("01 Alps Primal Fear", "02 Ragnarok Primal Fear", "03 Alps Omega",
             "04 Valguero Omega", "05 Crystal VIET NAM"),
            start=1,
        )
    ]
    overrides = {
        f"legacy-{number:02}": {
            "name": server["label"],
            "root": f"E:/Mapas/{number:02}",
            "port": server["rcon_port"],
        }
        for number, server in enumerate(catalog, start=1)
    }
    configure_server_catalog(lambda: catalog)
    monkeypatch.setenv("MODERATION_ITEM_MAPS", json.dumps(overrides))

    resolved = maps()
    assert len(public_maps()) == 5
    for number in range(1, 6):
        assert resolved[f"catalog-{number:02}"]["root"] == f"E:/Mapas/{number:02}"
        assert resolved[f"legacy-{number:02}"]["root"] == f"E:/Mapas/{number:02}"
        assert public_maps()[number - 1]["aliases"] == [
            f"catalog-{number:02}", f"legacy-{number:02}",
        ]


def test_moderation_maps_accept_install_dir_as_server_root(monkeypatch):
    from moderation_cooldown import configure_server_catalog, maps, public_maps

    configure_server_catalog(lambda: [
        {"server_id": "test-map-alpha", "label": "Test Map Alpha", "rcon_port": 32334,
         "plugin_config_path": "C:/Servers/Alpha/ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation/config.json"},
        {"server_id": "test-map-beta", "label": "Test Map Beta", "rcon_port": 32330,
         "install_dir": "C:/Servers/Beta"},
    ])
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    result = {row["id"]: row["name"] for row in public_maps()}
    assert result == {"test-map-alpha": "Test Map Alpha", "test-map-beta": "Test Map Beta"}
    assert maps()["test-map-alpha"]["root"] == "C:/Servers/Alpha"
    assert maps()["test-map-beta"]["root"] == "C:/Servers/Beta"


def test_moderation_maps_reject_non_object_override(monkeypatch):
    from moderation_cooldown import configure_server_catalog, maps

    configure_server_catalog(lambda: [])
    monkeypatch.setenv("MODERATION_ITEM_MAPS", json.dumps([{"name": "Lista"}]))
    with pytest.raises(ValueError, match="Catálogo de mapas do ItemManager inválido"):
        maps()


def test_moderation_maps_log_catalog_loader_failure(monkeypatch, caplog):
    from moderation_cooldown import configure_server_catalog, maps

    def broken_catalog():
        raise RuntimeError("catalog unavailable")

    configure_server_catalog(broken_catalog)
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    with caplog.at_level("ERROR", logger="moderation_cooldown"):
        assert maps() == {}
    assert "catálogo de servidores" in caplog.text


def test_item_manager_catalog_collapses_partial_legacy_ids_to_five_maps(monkeypatch):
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
    assert public[0]["aliases"] == ["catalog-01"]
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


def test_item_map_rules_are_written_to_plugin_folder_and_reloaded(tmp_path, monkeypatch):
    from moderation_cooldown import configure_server_catalog, rules_for, save_report

    root = tmp_path / "server"
    plugin = root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "Moderation"
    plugin.mkdir(parents=True)
    (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
    (plugin / "Moderation.dll").touch()
    configure_server_catalog(lambda: [{
        "server_id": "map-01",
        "label": "01 Alps",
        "rcon_port": 32330,
        "plugin_config_path": str(plugin / "config.json"),
    }])
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    monkeypatch.delenv("MODERATION_PILOT05_ROOT", raising=False)
    snapshot = {
        "server_id": "old-plugin-server-id",
        "server_name": "01 Alps",
        "class_path": "/Game/Items/PrimalItemConsumable.PrimalItemConsumable_C",
    }

    save_report(snapshot, {"stack": 200, "stack_weight": 1.5})

    rules_path = plugin / "item_attributes.json"
    assert rules_path.is_file()
    assert rules_for("map-01") == [{
        "class_path": snapshot["class_path"],
        "stack": 200,
        "stack_weight": 1.5,
    }]


def test_item_map_rule_errors_identify_disabled_module_and_missing_plugin(tmp_path, monkeypatch):
    from moderation_cooldown import _map, _path, configure_server_catalog

    root = tmp_path / "server"
    plugin = root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "Moderation"
    plugin.mkdir(parents=True)
    config_path = plugin / "config.json"
    config_path.write_text('{"EnableItemAttributes": false}', encoding="utf-8")
    configure_server_catalog(lambda: [{
        "server_id": "map-01",
        "label": "01 Alps",
        "rcon_port": 32330,
        "plugin_config_path": str(config_path),
    }])
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    monkeypatch.delenv("MODERATION_PILOT05_ROOT", raising=False)

    with pytest.raises(ValueError, match="EnableItemAttributes=false"):
        _path(_map("map-01"))

    config_path.write_text('{"EnableItemAttributes": true}', encoding="utf-8")
    with pytest.raises(ValueError, match="Moderation.dll não instalada"):
        _path(_map("map-01"))


def test_map_rule_route_returns_saved_rules_for_configured_server(tmp_path, monkeypatch):
    from moderation_cooldown import configure_server_catalog

    root = tmp_path / "server"
    plugin = root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "Moderation"
    plugin.mkdir(parents=True)
    (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
    (plugin / "Moderation.dll").touch()
    rule = {
        "class_path": "/Game/Items/PrimalItemConsumable.PrimalItemConsumable_C",
        "stack": 200,
        "stack_weight": 1.5,
    }
    (plugin / "item_attributes.json").write_text(json.dumps([rule]), encoding="utf-8")
    catalog = [{
        "server_id": "catalog-map-01",
        "label": "01 Alps Primal Fear",
        "rcon_port": 32330,
        "plugin_config_path": str(plugin / "config.json"),
    }]
    configure_server_catalog(lambda: catalog)
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    monkeypatch.delenv("MODERATION_PILOT05_ROOT", raising=False)
    app = Flask(__name__)

    def admin_required(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if request.headers.get("Authorization") != "test":
                return jsonify(ok=False), 403
            return fn(*args, **kwargs)
        return wrapped

    register_moderation_routes(
        app,
        db_ready=lambda: True,
        session_factory=lambda: None,
        admin_required=admin_required,
        api_key_required=lambda: admin_required,
        steam_id_from_session=lambda: ADMIN,
        is_admin_steamid=lambda sid: sid == ADMIN,
        load_servers=lambda: catalog,
    )

    response = app.test_client().get(
        "/api/admin/moderation/item-maps/catalog-map-01/rules",
        headers={"Authorization": "test"},
    )

    assert response.status_code == 200
    assert response.json["rules"] == [rule]


def test_loopback_console_isolation(tmp_path):
    from moderation_preview import create_preview

    app = create_preview(tmp_path)
    app.config["TESTING"] = True
    client = app.test_client()
    assert client.get("/api/admin/moderation/item-reports").status_code == 401
    assert client.get("/", base_url="http://malicious.example").status_code == 403
    assert client.get("/", environ_base={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
    assert client.get("/").status_code == 200
    assert client.get("/api/admin/moderation/item-reports").status_code == 200
    assert client.post("/api/plugin/moderation/item-reports", json={}).status_code == 401
    assert client.get("/api/public/moderation/notifications").json["total"] == 1
    assert client.get("/api/public/moderation/item-reports").status_code == 404


def _item_payload(**overrides):
    base = dict(player_name="Jogador", steam_id=ADMIN, player_id="123",
                server_id="test05", server_name="ARKLAND 05", map_name="TheIsland",
                item_name="Metal", class_path="/Game/Resources/Metal.Metal_C",
                description="Peso", quantity=1, stacks=1,
                properties=dict(max_quantity=100, base_unit_weight=1.0,
                                effective_unit_weight=1.0, current_durability=0,
                                minimum_use_interval=0))
    base.update(overrides)
    return base


def test_primal_fear_reports_are_rejected_and_purgeable(db):
    from moderation_service import delete_item_reports, item_reports

    with pytest.raises(ValueError):
        collect_item_report(db, _item_payload(class_path="/Game/Mods/PrimalFear/Item.Item_C"))
    keep = collect_item_report(db, _item_payload())
    # Legacy rows stored before the filter existed.
    legacy = collect_item_report(db, _item_payload(class_path="/Game/Mods/Other/Item.Item_C"))
    db.execute(item_reports.update().where(item_reports.c.id == legacy).values(
        snapshot_json=json.dumps(dict(_item_payload(class_path="/Game/Mods/Primal_Fear/X.X_C")))))
    assert delete_item_reports(db, ADMIN, primal_fear=True) == 1
    assert [r["id"] for r in list_item_reports(db)] == [keep]
    assert audit_history(db, legacy)[-1]["action"] == "item_delete"


def test_selected_item_reports_can_be_deleted(db):
    from moderation_service import delete_item_reports

    first = collect_item_report(db, _item_payload())
    second = collect_item_report(db, _item_payload(class_path="/Game/Resources/Stone.Stone_C"))
    with pytest.raises(ValueError):
        delete_item_reports(db, ADMIN, ids=[])
    assert delete_item_reports(db, ADMIN, ids=[first]) == 1
    assert [r["id"] for r in list_item_reports(db)] == [second]


def test_item_rule_is_saved_in_every_map(tmp_path, monkeypatch):
    from moderation_cooldown import configure_server_catalog, rules_for, save_report_all_maps

    catalog = []
    for number in (1, 2):
        plugin = tmp_path / f"s{number}" / "ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation"
        plugin.mkdir(parents=True)
        (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
        (plugin / "Moderation.dll").touch()
        catalog.append({"server_id": f"map-0{number}", "label": f"0{number} Map",
                        "rcon_port": 32330 + number, "plugin_config_path": str(plugin / "config.json")})
    configure_server_catalog(lambda: catalog)
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    monkeypatch.delenv("MODERATION_PILOT05_ROOT", raising=False)
    snapshot = {"class_path": "/Game/Items/Potion.Potion_C"}
    results = save_report_all_maps(snapshot, {"stack": 50})
    assert [r["ok"] for r in results] == [True, True]
    for server_id in ("map-01", "map-02"):
        assert rules_for(server_id) == [{"class_path": snapshot["class_path"], "stack": 50}]


def _single_map(tmp_path, monkeypatch):
    from moderation_cooldown import configure_server_catalog

    plugin = tmp_path / "s" / "ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation"
    plugin.mkdir(parents=True)
    (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
    (plugin / "Moderation.dll").touch()
    configure_server_catalog(lambda: [{"server_id": "map-01", "label": "01 Map",
                                       "rcon_port": 32331, "plugin_config_path": str(plugin / "config.json")}])
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    monkeypatch.delenv("MODERATION_PILOT05_ROOT", raising=False)


def test_blank_draft_field_clears_saved_map_rule_field(tmp_path, monkeypatch):
    """Regression: a null (blank) cooldown must drop the stored value, not keep the last one."""
    from moderation_cooldown import rules_for, save_report

    _single_map(tmp_path, monkeypatch)
    snapshot = {"server_id": "map-01", "class_path": "/Game/Items/Potion.Potion_C"}
    save_report(snapshot, {"stack": 100000, "stack_weight": 100, "cooldown_seconds": 0})
    save_report(snapshot, {"stack": 100000, "stack_weight": 100, "cooldown_seconds": None})
    assert rules_for("map-01") == [{"class_path": snapshot["class_path"], "stack": 100000, "stack_weight": 100}]


def test_blank_draft_field_clears_field_in_every_map(tmp_path, monkeypatch):
    from moderation_cooldown import rules_for, save_report_all_maps

    _single_map(tmp_path, monkeypatch)
    snapshot = {"class_path": "/Game/Items/Potion.Potion_C"}
    save_report_all_maps(snapshot, {"stack": 10, "cooldown_seconds": 0})
    save_report_all_maps(snapshot, {"stack": 10, "cooldown_seconds": None})
    assert rules_for("map-01") == [{"class_path": snapshot["class_path"], "stack": 10}]


def _two_maps(tmp_path, monkeypatch):
    from moderation_cooldown import configure_server_catalog

    catalog = []
    for number in (1, 2):
        plugin = tmp_path / f"s{number}" / "ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation"
        plugin.mkdir(parents=True)
        (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
        (plugin / "Moderation.dll").touch()
        catalog.append({"server_id": f"map-0{number}", "label": f"0{number} Map",
                        "rcon_port": 32330 + number, "plugin_config_path": str(plugin / "config.json")})
    configure_server_catalog(lambda: catalog)
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    monkeypatch.delenv("MODERATION_PILOT05_ROOT", raising=False)


def test_delete_rules_removes_only_selected_classes_from_chosen_maps(tmp_path, monkeypatch):
    from moderation_cooldown import delete_rules, rules_for, save_report_all_maps

    _two_maps(tmp_path, monkeypatch)
    potion = {"class_path": "/Game/Items/Potion.Potion_C"}
    essence = {"class_path": "/Game/Items/Essence.Essence_C"}
    save_report_all_maps(potion, {"stack": 10, "cooldown_seconds": 0})
    save_report_all_maps(essence, {"stack": 20})

    results = delete_rules(["/game/items/potion.potion_c"], ["map-01"])

    assert results == [{"id": "map-01", "ok": True, "removed": 1}]
    assert [r["class_path"] for r in rules_for("map-01")] == [essence["class_path"]]
    assert len(rules_for("map-02")) == 2


def test_delete_rules_is_idempotent_and_reports_missing_rules(tmp_path, monkeypatch):
    from moderation_cooldown import delete_rules, rules_for

    _two_maps(tmp_path, monkeypatch)
    results = delete_rules(["/Game/Items/Nope.Nope_C"], ["map-01", "map-02"])
    assert [(r["ok"], r["removed"]) for r in results] == [(True, 0), (True, 0)]
    assert rules_for("map-01") == []


def test_delete_rules_validates_selection(tmp_path, monkeypatch):
    from moderation_cooldown import delete_rules

    _two_maps(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        delete_rules([], ["map-01"])
    with pytest.raises(ValueError):
        delete_rules(["/Game/Items/A.A_C"], ["unknown-map"])


def test_map_delete_route_removes_rule_and_requires_origin(tmp_path, monkeypatch):
    from moderation_cooldown import rules_for, save_report_all_maps

    _two_maps(tmp_path, monkeypatch)
    item = {"class_path": "/Game/Items/Potion.Potion_C"}
    save_report_all_maps(item, {"stack": 10})
    catalog = [{"server_id": f"map-0{n}", "label": f"0{n} Map", "rcon_port": 32330 + n,
                "plugin_config_path": str(tmp_path / f"s{n}/ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation/config.json")}
               for n in (1, 2)]
    app = Flask(__name__)
    register_moderation_routes(
        app, db_ready=lambda: True, session_factory=lambda: None,
        admin_required=lambda fn: fn, api_key_required=lambda: (lambda fn: fn),
        steam_id_from_session=lambda: ADMIN, is_admin_steamid=lambda sid: sid == ADMIN,
        load_servers=lambda: catalog,
    )
    client = app.test_client()
    payload = {"items": [item["class_path"]], "targets": ["map-01", "map-02"]}
    assert client.post("/api/admin/moderation/item-maps/delete", json=payload).status_code == 403
    response = client.post("/api/admin/moderation/item-maps/delete", json=payload,
                           headers={"Origin": "https://arkland.com.br"})
    assert response.status_code == 200
    assert [r["removed"] for r in response.get_json()["results"]] == [1, 1]
    assert rules_for("map-01") == rules_for("map-02") == []


ANCIENT_ESSENCE = (
    "/Game/Mods/ArkOmega/Items/Essence/PrimalItem_AncientEssence.PrimalItem_AncientEssence_C"
)


def _essence_map(tmp_path, monkeypatch):
    from moderation_cooldown import configure_server_catalog

    root = tmp_path / "server"
    plugin = root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "Moderation"
    plugin.mkdir(parents=True)
    (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
    (plugin / "Moderation.dll").touch()
    configure_server_catalog(lambda: [{
        "server_id": "map-05", "label": "05 Map", "rcon_port": 32334,
        "plugin_config_path": str(plugin / "config.json"),
    }])
    monkeypatch.delenv("MODERATION_ITEM_MAPS", raising=False)
    return plugin


def test_ancient_essence_class_path_is_accepted_and_written_verbatim(tmp_path, monkeypatch):
    """The in-game class path of Ancient Essence passes web validation unchanged (C++ requires /Game/ + _C)."""
    from moderation_cooldown import rules_for, save_report

    plugin = _essence_map(tmp_path, monkeypatch)
    save_report({"server_id": "map-05", "class_path": ANCIENT_ESSENCE}, {"stack": 100, "stack_weight": 0.5})
    rows = json.loads((plugin / "item_attributes.json").read_text(encoding="utf-8"))
    assert rows == [{"class_path": ANCIENT_ESSENCE, "stack": 100, "stack_weight": 0.5}]
    assert rules_for("map-05")[0]["class_path"].startswith("/Game/")
    assert rows[0]["class_path"].endswith("_C")


def test_ancient_essence_rule_case_variant_replaces_instead_of_duplicating(tmp_path, monkeypatch):
    """Rules key by casefold: a case-variant path updates the rule; C++ rejects duplicates (case-sensitive), so none are written."""
    from moderation_cooldown import rules_for, save_report

    _essence_map(tmp_path, monkeypatch)
    save_report({"server_id": "map-05", "class_path": ANCIENT_ESSENCE}, {"stack": 100})
    save_report({"server_id": "map-05", "class_path": ANCIENT_ESSENCE.replace("Essence/", "essence/")}, {"stack": 200})
    rows = rules_for("map-05")
    assert len(rows) == 1 and rows[0]["stack"] == 200


@pytest.mark.parametrize("bad", [
    "/Game/Mods/ArkOmega/Items/Essence/PrimalItem_AncientEssence.PrimalItem_AncientEssence",
    "Game/Mods/ArkOmega/Items/Essence/PrimalItem_AncientEssence.PrimalItem_AncientEssence_C",
    ANCIENT_ESSENCE + " ",
])
def test_ancient_essence_malformed_class_paths_are_rejected(tmp_path, monkeypatch, bad):
    from moderation_cooldown import save_report

    _essence_map(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        save_report({"server_id": "map-05", "class_path": bad}, {"stack": 100})
