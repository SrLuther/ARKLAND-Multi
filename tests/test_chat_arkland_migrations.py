"""Reversão das migrações do Chat Arkland em SQLite temporário (PLG-16)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parent.parent / "plugin" / "ChatArkland" / "migrations"


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {row[0] for row in rows}


def _apply(conn: sqlite3.Connection, name: str) -> None:
    conn.executescript((MIGRATIONS / name).read_text(encoding="utf-8"))


def test_004_down_removes_only_discord_sources_and_version(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "chat.db")
    try:
        _apply(conn, "001_up_sqlite.sql")
        _apply(conn, "004_discord_channel_sources_sqlite.sql")
        base = _tables(conn) - {"chat_arkland_discord_sources"}
        assert "chat_arkland_discord_sources" in _tables(conn)
        assert (4,) in conn.execute("SELECT version FROM chat_arkland_schema").fetchall()

        _apply(conn, "004_down_sqlite.sql")
        assert _tables(conn) == base
        assert (4,) not in conn.execute("SELECT version FROM chat_arkland_schema").fetchall()

        # reaplicável (up depois de down)
        _apply(conn, "004_discord_channel_sources_sqlite.sql")
        assert "chat_arkland_discord_sources" in _tables(conn)
        # down é idempotente
        _apply(conn, "004_down_sqlite.sql")
        _apply(conn, "004_down_sqlite.sql")
    finally:
        conn.close()


def test_every_forward_mysql_migration_has_a_documented_down() -> None:
    for up in ("002_monitor_unicode_mysql.sql", "003_instance_session_ledger_mysql.sql",
               "004_discord_channel_sources_mysql.sql"):
        number = up.split("_", 1)[0]
        assert (MIGRATIONS / f"{number}_down_mysql.sql").is_file(), number
    assert not any(
        line.strip() and not line.startswith("--")
        for line in (MIGRATIONS / "002_down_mysql.sql").read_text(encoding="utf-8").splitlines()
    ), "a reversão da 002 é manual e não pode conter comandos"
