"""Regression tests for player presence and permanent chat map identity."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from map_members_service import server_identity_catalog
from player_monitoring_routes import _ensure_schema, ingest_session_event
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker

import app as app_module
from chat_arkland_service import ChatArklandService, ensure_chat_schema

STEAM_ID = "76561198000000001"


def test_chat_schema_checks_are_read_only_when_database_is_unprovisioned(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'unprovisioned.db'}", future=True)
    statements: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def record_statement(_conn, _cursor, statement, _parameters, _context, _many) -> None:
        statements.append(statement.lstrip().upper())

    with pytest.raises(RuntimeError, match="not provisioned"):
        _ensure_schema(engine)
    with pytest.raises(RuntimeError, match="not provisioned"):
        ensure_chat_schema(engine)

    assert set(inspect(engine).get_table_names()) == set()
    assert not any(statement.startswith(("CREATE", "ALTER", "DROP", "INSERT", "UPDATE", "DELETE")) for statement in statements)
    engine.dispose()


def test_identity_catalog_preserves_permanent_keys_and_safe_aliases() -> None:
    servers = [{
        "arkland_ref": "tek:g2-id",
        "server_id": "genesis_2",
        "label": "Genesis 2",
        "identity_server_ids": ["genesis_2", "GENESIS 2"],
        "rcon_password": "test-sentinel",
    }, {"server_id": "legacy", "label": "No permanent ID"}]
    result = server_identity_catalog(servers)
    assert result == [{
        "arkland_ref": "tek:g2-id",
        "server_id": "genesis_2",
        "label": "Genesis 2",
        "identity_server_ids": ["genesis_2", "GENESIS 2"],
    }]
    assert "test-sentinel" not in repr(result)


def test_identity_catalog_rejects_cross_map_alias_collisions() -> None:
    servers = [
        {"arkland_ref": "tek:a", "server_id": "map_a", "identity_server_ids": ["GENESIS 2"]},
        {"arkland_ref": "tek:b", "server_id": "map_b", "identity_server_ids": ["genesis 2"]},
    ]
    with pytest.raises(ValueError, match="mais de um mapa"):
        server_identity_catalog(servers)


def test_chat_catalog_uses_registered_server_ids_without_credentials() -> None:
    service = ChatArklandService(
        session_factory=lambda: None,
        engine_getter=lambda: None,
        servers=lambda: [{
            "arkland_ref": "tek:g2-id", "server_id": "genesis_2",
            "identity_server_ids": ["GENESIS 2"], "rcon_password": "test-sentinel",
        }],
    )
    catalog = service.catalog()
    assert list(catalog) == ["tek:g2-id"]
    assert catalog["tek:g2-id"]["identity_server_ids"] == ["genesis_2", "GENESIS 2"]
    assert "test-sentinel" not in repr(catalog)


def test_chat_discord_messages_resolve_only_verified_account_links() -> None:
    engine = create_engine("sqlite://", future=True)
    app_module.Base.metadata.create_all(
        engine, tables=[app_module.SupportTicketDiscordLink.__table__],
    )
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        db.add(app_module.SupportTicketDiscordLink(
            steam_id=STEAM_ID,
            discord_user_id="123456789012345678",
            discord_username="CianoDiscord",
            link_method="verified",
        ))
        db.commit()
        assert app_module._chat_arkland_discord_identity(
            db, "123456789012345678",
        ) == {
            "steam_id": STEAM_ID,
            "name": "CianoDiscord",
            "tribe_name": "",
            "tribe_id": "",
        }
        assert app_module._chat_arkland_discord_identity(
            db, "223456789012345678",
        ) is None
        assert app_module._chat_arkland_discord_identity(db, "invalid") is None
        db.add(app_module.SupportTicketDiscordLink(
            steam_id="76561198000000002",
            discord_user_id="123456789012345678",
            discord_username="CianoDiscord",
            link_method="verified",
        ))
        db.commit()
        assert app_module._chat_arkland_discord_identity(
            db, "123456789012345678",
        ) is None
    engine.dispose()


def test_chat_license_contract_is_read_only_and_verifies_empty_listings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[object, list[str], bool]] = []
    expiry = datetime(2027, 1, 2, 3, 4, tzinfo=UTC).isoformat()

    def load_entitlements(
        db: object, steam_ids: list[str], *, allow_ddl: bool,
    ) -> dict[str, list[dict[str, object]]]:
        calls.append((db, steam_ids, allow_ddl))
        return {
            STEAM_ID: [{"group": "Spirit", "expires_at": expiry}],
            "76561198000000003": [],
        }

    monkeypatch.setattr(app_module, "_get_player_entitlements_batch", load_entitlements)
    db = object()
    licenses = app_module._chat_arkland_license_provider(db, [STEAM_ID])
    assert licenses[STEAM_ID][0]["group"] == "Spirit"
    assert calls == [(db, [STEAM_ID], False)]

    listing = app_module._chat_arkland_license_listing_provider(
        db, [STEAM_ID, "76561198000000003"],
    )
    assert listing[STEAM_ID] == [{
        "group": "Spirit", "expires_epoch": int(datetime(2027, 1, 2, 3, 4, tzinfo=UTC).timestamp()),
    }]
    assert listing["76561198000000003"] == []
    assert calls[-1] == (db, [STEAM_ID, "76561198000000003"], False)


def test_chat_uses_canonical_session_transition_without_committing_other_work(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'sessions.db'}", future=True)
    sessions = sessionmaker(bind=engine)
    with engine.begin() as connection:
        connection.execute(text("""CREATE TABLE game_players (
            steam_id TEXT PRIMARY KEY, player_name TEXT, character_id TEXT, tribe_id TEXT,
            tribe_name TEXT, server_id TEXT, first_seen_at DATETIME, last_seen_at DATETIME
        )"""))
        connection.execute(text("""CREATE TABLE game_player_sessions (
            session_id TEXT PRIMARY KEY, server_id TEXT, steam_id TEXT, connected_at DATETIME,
            last_seen_at DATETIME, disconnected_at DATETIME, duration_seconds INTEGER
        )"""))
    now = datetime.now(UTC).replace(tzinfo=None)
    old = {
        "steam_id": STEAM_ID, "server_id": "GENESIS 2", "session_id": "old-session",
        "player_name": "Survivor", "character_id": "1", "tribe_id": "", "tribe_name": "",
    }
    with sessions() as db:
        result, status = ingest_session_event(db, old, "connect", now=now)
        assert (result, status) == ({"ok": True}, 200)
        db.commit()
        replay, status = ingest_session_event(db, old, "connect", now=now)
        assert (replay, status) == ({"ok": True}, 200)
        db.commit()

        current = {**old, "server_id": "ALPS", "session_id": "new-session"}
        result, status = ingest_session_event(db, current, "connect", now=now + timedelta(seconds=1))
        assert (result, status) == ({"ok": True}, 200)
        db.commit()
        result, status = ingest_session_event(
            db, old, "disconnect", now=now + timedelta(seconds=2), update_profile=False,
        )
        assert (result, status) == ({"ok": True}, 200)
        db.commit()
        profile = db.execute(text("SELECT server_id FROM game_players WHERE steam_id=:sid"), {"sid": STEAM_ID}).scalar_one()
        assert profile == "ALPS"
        old_disconnected = db.execute(text(
            "SELECT disconnected_at FROM game_player_sessions WHERE session_id='old-session'"
        )).scalar_one()
        assert old_disconnected is not None
    engine.dispose()


def test_server_sync_persists_aliases_and_rejects_ambiguous_maps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    servers_path = tmp_path / "servers.json"
    monkeypatch.setattr(app_module, "_SERVERS_FILE", servers_path)
    monkeypatch.setattr(app_module, "_ARKSHOP_API_KEY", "test-key")
    client = app_module.app.test_client()
    valid = client.post("/api/servers/sync", json={
        "machine_label": "audit-node",
        "servers": [{
            "arkland_ref": "tek:g2-id", "server_id": "genesis_2",
            "identity_server_ids": ["genesis_2", "GENESIS 2"],
            "label": "Genesis 2",
        }],
        "active_refs": ["tek:g2-id"],
    }, headers={"X-API-Key": "test-key"})
    assert valid.status_code == 200
    saved = json.loads(servers_path.read_text(encoding="utf-8"))
    assert saved[0]["identity_server_ids"] == ["genesis_2", "GENESIS 2"]

    invalid = client.post("/api/servers/sync", json={
        "machine_label": "audit-node",
        "servers": [{
            "arkland_ref": "tek:other-id", "server_id": "other",
            "identity_server_ids": ["GENESIS 2"],
        }],
        "active_refs": ["tek:g2-id", "tek:other-id"],
    }, headers={"X-API-Key": "test-key"})
    assert invalid.status_code == 400
    assert json.loads(servers_path.read_text(encoding="utf-8")) == saved
