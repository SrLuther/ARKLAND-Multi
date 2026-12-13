from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event, text

from chat_arkland_service import ensure_chat_schema

ROOT = Path(__file__).resolve().parents[3]


def test_versioned_sqlite_migrations_provision_chat_and_runtime_only_reads(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'chat-schema.db'}", future=True)
    migration_dir = ROOT / "plugin" / "ChatArkland" / "migrations"
    raw_connection = engine.raw_connection()
    try:
        raw_connection.executescript((migration_dir / "001_up_sqlite.sql").read_text(encoding="utf-8"))
        raw_connection.executescript((migration_dir / "004_discord_channel_sources_sqlite.sql").read_text(encoding="utf-8"))
    finally:
        raw_connection.close()
    with engine.begin() as connection:
        connection.execute(text("""CREATE TABLE game_players (
            steam_id TEXT PRIMARY KEY, player_name TEXT, character_id TEXT, tribe_id TEXT,
            tribe_name TEXT, server_id TEXT, first_seen_at DATETIME, last_seen_at DATETIME
        )"""))
        connection.execute(text("""CREATE TABLE game_player_sessions (
            session_id TEXT PRIMARY KEY, server_id TEXT, steam_id TEXT, connected_at DATETIME,
            last_seen_at DATETIME, disconnected_at DATETIME, duration_seconds INTEGER
        )"""))

    statements: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def record_statement(_conn, _cursor, statement, _parameters, _context, _many) -> None:
        statements.append(statement.lstrip().upper())

    ensure_chat_schema(engine)

    assert not any(statement.startswith(("CREATE", "ALTER", "DROP", "INSERT", "UPDATE", "DELETE")) for statement in statements)
    engine.dispose()
