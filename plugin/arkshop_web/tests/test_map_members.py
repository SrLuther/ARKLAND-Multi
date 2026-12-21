"""Testes — membros por mapa (staff) + player_data_id."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest
from flask import jsonify, request
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as _app_module
from app import app
from map_members_service import (
    build_map_members_payload,
    get_member_detail,
    list_members_for_server,
)
from tribe_service import ensure_tribe_schema, record_presence

ADMIN_STEAM = "76561198000000001"
USER_STEAM = "76561198000000002"
USER_A = "76561198000000011"
USER_B = "76561198000000012"
SERVER_BR = "brighamia"
SERVER_ALPS = "alps"


@pytest.fixture()
def engine(tmp_path):
    path = tmp_path / "map_members.db"
    eng = create_engine(f"sqlite:///{path}", future=True)
    with eng.connect() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS players "
            "(steam_id TEXT PRIMARY KEY, points INTEGER DEFAULT 0, kits TEXT DEFAULT '{}')"
        ))
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS market_listings "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT, seller_steam_id TEXT, "
            "effective_price INTEGER, tribe_split_id INTEGER, split_snapshot TEXT)"
        ))
        conn.commit()
    ensure_tribe_schema(eng)
    return eng


@pytest.fixture()
def db(engine):
    Session = sessionmaker(bind=engine)
    s = Session()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def _admin_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ARKSHOP_WEB_SECRET", "test-secret")
    monkeypatch.setattr(_app_module, "_ADMIN_FILE", tmp_path / "admin_steamids.json")
    monkeypatch.setattr(_app_module, "_STATE_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(_app_module, "_SERVERS_FILE", tmp_path / "servers.json")
    (tmp_path / "admin_steamids.json").write_text(json.dumps([ADMIN_STEAM]), encoding="utf-8")
    (tmp_path / "servers.json").write_text(
        json.dumps([
            {"server_id": SERVER_BR, "label": "Brighamia", "show_on_home": True},
            {"server_id": SERVER_ALPS, "label": "Alps", "show_on_home": True},
        ]),
        encoding="utf-8",
    )
    yield


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def _login(client, steam_id: str) -> None:
    with client.session_transaction() as sess:
        sess["steam_id"] = steam_id


def _seed_two_maps(db):
    record_presence(
        db,
        steam_id=USER_A,
        server_id=SERVER_BR,
        map_name="Brighamia",
        tribe_id=1001,
        tribe_name="ArkLand",
        is_owner=True,
        member_rank="Owner",
        members=[{
            "steam_id": USER_A,
            "player_data_id": 543086853,
            "character_name": "oCiano",
            "is_owner": True,
            "rank_name": "Owner",
        }],
    )
    record_presence(
        db,
        steam_id=USER_A,
        server_id=SERVER_ALPS,
        map_name="Alps",
        tribe_id=2002,
        tribe_name="ArkLand FOB",
        is_owner=True,
        member_rank="Owner",
        members=[{
            "steam_id": USER_A,
            "player_data_id": 543086853,
            "character_name": "oCiano",
            "is_owner": True,
            "rank_name": "Owner",
        }],
    )
    record_presence(
        db,
        steam_id=USER_B,
        server_id=SERVER_BR,
        map_name="Brighamia",
        tribe_id=1001,
        tribe_name="ArkLand",
        is_owner=False,
        member_rank="Member",
        members=[{
            "steam_id": USER_B,
            "player_data_id": 111,
            "character_name": "Bob",
            "is_owner": False,
            "rank_name": "Member",
        }],
    )


def test_schema_has_player_data_id(engine):
    with engine.connect() as conn:
        cols = [r[1] for r in conn.execute(text("PRAGMA table_info(tribe_members)")).fetchall()]
    assert "player_data_id" in cols


def test_upsert_persists_player_data_id(db):
    _seed_two_maps(db)
    row = db.execute(
        text("""
            SELECT player_data_id, character_name FROM tribe_members
            WHERE steam_id = :sid AND server_id = :svid
        """),
        {"sid": USER_A, "svid": SERVER_BR},
    ).fetchone()
    assert row is not None
    assert int(row[0]) == 543086853
    assert row[1] == "oCiano"


def test_list_members_by_map(db):
    _seed_two_maps(db)
    block = list_members_for_server(db, server_id=SERVER_BR)
    assert block["total"] >= 2
    steam_ids = {i["steam_id"] for i in block["items"]}
    assert USER_A in steam_ids
    assert USER_B in steam_ids
    a = next(i for i in block["items"] if i["steam_id"] == USER_A)
    assert a["player_data_id"] == 543086853
    assert a["tribe_id"] == 1001


def test_detail_associated_maps(db):
    _seed_two_maps(db)
    labels = {SERVER_BR: "Brighamia", SERVER_ALPS: "Alps"}
    detail = get_member_detail(
        db, server_id=SERVER_BR, steam_id=USER_A, map_labels=labels,
    )
    assert detail is not None
    assert detail["player_data_id"] == 543086853
    assert detail["tribe_id"] == 1001
    assert detail["tribe_name"] == "ArkLand"
    assert detail["map_label"] == "Brighamia"
    assoc_ids = {m["server_id"] for m in detail["associated_maps"]}
    assert SERVER_ALPS in assoc_ids
    assert SERVER_BR not in assoc_ids
    alps = next(m for m in detail["associated_maps"] if m["server_id"] == SERVER_ALPS)
    assert alps["label"] == "Alps"
    assert alps["tribe_id"] == 2002


def test_detail_null_player_data_id_ok(db):
    db.execute(text("""
        INSERT INTO tribe_members
          (server_id, tribe_id, tribe_name, steam_id, character_name, is_owner,
           rank_name, player_data_id, joined_at, last_seen_at, updated_at)
        VALUES (:svid, 9, 'X', :sid, 'NoId', 0, 'M', NULL,
                CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
    """), {"svid": SERVER_BR, "sid": USER_B})
    db.commit()
    detail = get_member_detail(db, server_id=SERVER_BR, steam_id=USER_B, map_labels={})
    assert detail is not None
    assert detail["player_data_id"] is None


def test_build_payload_all_servers(db):
    _seed_two_maps(db)
    servers = [
        {"server_id": SERVER_BR, "label": "Brighamia"},
        {"server_id": SERVER_ALPS, "label": "Alps"},
    ]
    payload = build_map_members_payload(db, servers=servers)
    assert payload["ok"] is True
    assert len(payload["maps"]) == 2
    by_id = {m["server_id"]: m for m in payload["maps"]}
    assert by_id[SERVER_BR]["label"] == "Brighamia"
    assert by_id[SERVER_BR]["total"] >= 2
    assert by_id[SERVER_ALPS]["total"] >= 1


def test_offline_player_data_identity_is_visible(db):
    db.execute(text("""
        INSERT INTO tribe_members
          (server_id, tribe_id, tribe_name, steam_id, character_name, is_owner,
           rank_name, player_data_id, joined_at, last_seen_at, updated_at)
        VALUES ('alps', 9, 'Offline Tribe', 'pdid:54321', 'Offline Player', 0,
                'Member', 54321, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
    """))
    db.commit()
    result = list_members_for_server(db, server_id=SERVER_ALPS)
    player = next(item for item in result["items"] if item["steam_id"] == "pdid:54321")
    assert player["character_name"] == "Offline Player"
    assert player["player_data_id"] == 54321
    assert player["is_offline_identity"] is True


def test_payload_separates_plugin_server_ids_missing_from_catalog(db):
    db.execute(text("""
        INSERT INTO tribe_members
          (server_id, tribe_id, tribe_name, steam_id, character_name, is_owner,
           rank_name, player_data_id, joined_at, last_seen_at, updated_at)
        VALUES ('plugin-only-map-id', 10, 'Tribe', 'pdid:12345', 'Player', 0,
                'Member', 12345, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
    """))
    db.commit()
    payload = build_map_members_payload(db, servers=[{"server_id": SERVER_BR, "label": "Brighamia"}])
    assert [item["server_id"] for item in payload["maps"]] == [SERVER_BR]
    unknown = next(item for item in payload["unregistered"] if item["server_id"] == "plugin-only-map-id")
    assert unknown["total"] == 1


def test_api_requires_admin(client):
    r = client.get("/api/admin/map-members")
    assert r.status_code in (401, 403)
    _login(client, USER_STEAM)
    r2 = client.get("/api/admin/map-members")
    assert r2.status_code == 403


def test_api_admin_list_and_detail(client, db, monkeypatch, engine):
    _seed_two_maps(db)
    Session = sessionmaker(bind=engine)

    def admin_list():
        sid = _app_module._steam_id_from_session() or ""
        if not _app_module._is_admin_steamid(sid):
            return jsonify({"ok": False, "error": "Admin only"}), 403
        s = Session()
        try:
            payload = build_map_members_payload(
                s,
                servers=_app_module._load_servers(),
                server_id=str(request.args.get("server_id") or "").strip() or None,
                limit=int(request.args.get("limit") or 200),
                offset=int(request.args.get("offset") or 0),
            )
            return jsonify(payload)
        finally:
            s.close()

    def admin_detail(server_id, steam_id):
        sid = _app_module._steam_id_from_session() or ""
        if not _app_module._is_admin_steamid(sid):
            return jsonify({"ok": False, "error": "Admin only"}), 403
        s = Session()
        try:
            labels = {
                str(x.get("server_id")): str(x.get("label") or x.get("server_id"))
                for x in _app_module._load_servers()
            }
            detail = get_member_detail(
                s, server_id=server_id, steam_id=steam_id, map_labels=labels,
            )
            if not detail:
                return jsonify({"ok": False, "error": "not found"}), 404
            return jsonify({"ok": True, **detail})
        finally:
            s.close()

    monkeypatch.setitem(app.view_functions, "admin_map_members_list", admin_list)
    monkeypatch.setitem(app.view_functions, "admin_map_member_detail", admin_detail)

    _login(client, ADMIN_STEAM)
    r = client.get("/api/admin/map-members")
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert len(data["maps"]) == 2

    r2 = client.get(f"/api/admin/map-members/{SERVER_BR}/{USER_A}")
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["ok"] is True
    assert d2["player_data_id"] == 543086853
    assert any(m["server_id"] == SERVER_ALPS for m in d2["associated_maps"])


def test_admin_live_players_uses_read_only_rcon_and_labels_map(client, monkeypatch):
    _login(client, ADMIN_STEAM)
    monkeypatch.setattr(_app_module, "_load_servers", lambda: [
        {"server_id": SERVER_BR, "label": "Brighamia", "rcon_host": "127.0.0.1", "rcon_port": 27020, "rcon_password": "secret"},
    ])
    monkeypatch.setattr(_app_module, "_load_settings", lambda: {})
    monkeypatch.setattr(_app_module, "_get_server_settings", lambda _sid: {"rcon_password": "secret", "rcon_port": 27020})
    monkeypatch.setattr(_app_module, "_rcon_hosts_to_try", lambda *_args: ["127.0.0.1"])
    calls = []

    def fake_rcon(host, port, password, command, **_kwargs):
        calls.append((host, port, password, command))
        return "0. Ciano, 76561198000000011"

    monkeypatch.setattr(_app_module, "_rcon_command", fake_rcon)
    response = client.get("/api/admin/map-members/online")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["servers"][0]["label"] == "Brighamia"
    assert payload["servers"][0]["status"] == "online"
    assert payload["servers"][0]["players"] == [{"name": "Ciano", "steam_id": "76561198000000011"}]
    assert calls == [("127.0.0.1", 27020, "secret", "ListPlayers")]


def test_command_center_copy_audit_is_admin_only_and_omits_arguments(client, monkeypatch):
    events = []
    monkeypatch.setattr(_app_module, "_log", lambda *args, **kwargs: events.append((args, kwargs)))
    response = client.post("/api/admin/command-center/audit", json={
        "command_name": "GiveEngrams",
        "server_id": SERVER_BR,
        "arguments": ["must-not-be-logged"],
    })
    assert response.status_code == 401
    _login(client, ADMIN_STEAM)
    response = client.post("/api/admin/command-center/audit", json={
        "command_name": "GiveEngrams",
        "server_id": SERVER_BR,
        "arguments": ["must-not-be-logged"],
    })
    assert response.status_code == 200
    assert response.get_json() == {"ok": True}
    assert [event for event in events if event[0] == ("admin_command_copied",)] == [(('admin_command_copied',), {
        "admin": ADMIN_STEAM,
        "command": "GiveEngrams",
        "server_id": SERVER_BR,
    })]


def _monitor_rows(db, rows):
    db.execute(text("CREATE TABLE IF NOT EXISTS game_players (steam_id TEXT PRIMARY KEY, "
                    "player_name TEXT, character_id TEXT, tribe_id TEXT, tribe_name TEXT, "
                    "server_id TEXT, last_seen_at TEXT)"))
    # Data relativa (WEB-08): o monitor é sempre a observação mais recente das linhas semeadas
    # com CURRENT_TIMESTAMP, independente do dia em que a suíte roda.
    seen = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
    for steam, server, name, pdid, tribe in rows:
        db.execute(text("INSERT INTO game_players VALUES (:steam,:name,:pdid,:tribe,'Tribo',:server,:seen)"),
                   dict(steam=steam, server=server, name=name, pdid=str(pdid), tribe=str(tribe), seen=seen))
    db.commit()


def test_current_plugin_id_maps_monitor_players_and_preserves_old_world(db, tmp_path):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"Settings": {"ServerId": "03_alps_omega_9dd54f"}}), encoding="utf-8")
    servers = [{"server_id": "03_alps_omg", "label": "03 Alps Omega", "plugin_config_path": str(config)}]
    _monitor_rows(db, [(USER_A, "03_alps_omega_9dd54f", "Atual", 123, 456),
                       (USER_B, "03_tunguska_9dd54f", "Mundo antigo", 987, 654)])
    payload = build_map_members_payload(db, servers=servers)
    current = payload["maps"][0]
    assert current["server_id"] == "03_alps_omg"
    assert current["total"] == 1
    player = current["items"][0]
    assert (player["character_name"], player["player_data_id"], player["tribe_id"]) == ("Atual", 123, 456)
    assert player["source"] == "monitor"
    assert player["source_server_id"] == "03_alps_omega_9dd54f"
    assert [(m["server_id"], m["total"]) for m in payload["unregistered"]] == [("03_tunguska_9dd54f", 1)]
    detail = get_member_detail(db, server_id="03_alps_omg", steam_id=USER_A, servers=servers)
    assert detail["map_label"] == "03 Alps Omega"
    assert detail["player_data_id"] == 123
    assert get_member_detail(db, server_id="03_alps_omg", steam_id=USER_B, servers=servers) is None


def test_merged_sources_paginate_without_duplicate_players_and_include_solo(db):
    _seed_two_maps(db)
    _monitor_rows(db, [(USER_A, SERVER_BR, "Atualizado", 700, 0),
                       ("76561198000000013", SERVER_BR, "Novo", 701, 2),
                       ("76561198000000014", SERVER_BR, "Outro", 702, 3)])
    first = list_members_for_server(db, server_id=SERVER_BR, limit=2)
    second = list_members_for_server(db, server_id=SERVER_BR, limit=2, offset=2)
    assert first["total"] == second["total"] == 4
    items = first["items"] + second["items"]
    assert len({p["steam_id"] for p in items}) == 4
    player = next(p for p in items if p["steam_id"] == USER_A)
    assert player["character_name"] == "Atualizado"
    assert player["player_data_id"] == 700
    assert player["tribe_id"] is None
    detail = get_member_detail(db, server_id=SERVER_BR, steam_id=USER_A)
    assert detail["player_data_id"] == 700
    assert any(m["server_id"] == SERVER_ALPS for m in detail["associated_maps"])


def test_presence_history_is_deduplicated_before_pagination(db):
    for _ in range(5):
        db.execute(text("INSERT INTO tribe_presences (steam_id,server_id,map_name,tribe_id,captured_at,source) "
                        "VALUES (:steam,'empty','empty',9,CURRENT_TIMESTAMP,'plugin_sync')"), {"steam": USER_A})
    db.execute(text("INSERT INTO tribe_presences (steam_id,server_id,map_name,tribe_id,captured_at,source) "
                    "VALUES (:steam,'empty','empty',0,CURRENT_TIMESTAMP,'plugin_leave')"), {"steam": USER_B})
    db.commit()
    pages = [list_members_for_server(db, server_id="empty", limit=1, offset=i) for i in (0, 1)]
    assert [p["total"] for p in pages] == [2, 2]
    assert {p["items"][0]["steam_id"] for p in pages} == {USER_A, USER_B}


def test_shared_plugin_id_does_not_mix_maps(db, tmp_path):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"Settings": {"ServerId": "duplicated-id"}}), encoding="utf-8")
    _monitor_rows(db, [(USER_A, "duplicated-id", "Jogador", 123, 456)])
    payload = build_map_members_payload(db, servers=[
        {"server_id": "map-a", "plugin_config_path": str(config)},
        {"server_id": "map-b", "plugin_config_path": str(config)},
    ])
    assert all(m["total"] == 0 and m["identity_warning"] for m in payload["maps"])
    assert payload["unregistered"][0]["total"] == 1


def test_changed_plugin_configuration_invalidates_identity_cache(db, tmp_path):
    import os
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"Settings": {"ServerId": "old-world"}}), encoding="utf-8")
    _monitor_rows(db, [(USER_A, "old-world", "Antigo", 1, 2), (USER_B, "new-world", "Novo", 3, 4)])
    servers = [{"server_id": "map", "plugin_config_path": str(config)}]
    assert build_map_members_payload(db, servers=servers)["maps"][0]["items"][0]["steam_id"] == USER_A
    stat = config.stat()
    config.write_text(json.dumps({"Settings": {"ServerId": "new-world"}}), encoding="utf-8")
    os.utime(config, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    payload = build_map_members_payload(db, servers=servers)
    assert payload["maps"][0]["items"][0]["steam_id"] == USER_B
    assert payload["unregistered"][0]["server_id"] == "old-world"


def test_partial_presence_does_not_erase_character_identity(db):
    _seed_two_maps(db)
    db.execute(text("INSERT INTO tribe_presences (steam_id,server_id,map_name,tribe_id,captured_at,source) "
                    "VALUES (:steam,:server,:server,1001,'2099-01-01 00:00:00','plugin_sync')"),
               {"steam": USER_A, "server": SERVER_BR})
    db.commit()
    detail = get_member_detail(db, server_id=SERVER_BR, steam_id=USER_A)
    assert detail["character_name"] == "oCiano"
    assert detail["player_data_id"] == 543086853
