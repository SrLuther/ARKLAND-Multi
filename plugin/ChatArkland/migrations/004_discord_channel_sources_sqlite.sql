-- Additive schema migration. Apply only through the approved database procedure.
CREATE TABLE IF NOT EXISTS chat_arkland_discord_sources (
  source_id VARCHAR(32) PRIMARY KEY,
  guild_id VARCHAR(32) NOT NULL,
  channel_id VARCHAR(32) NOT NULL,
  author_id VARCHAR(32) NOT NULL,
  lumo BOOLEAN NOT NULL,
  snapshot_json TEXT NOT NULL,
  state VARCHAR(16) NOT NULL,
  copy_ids_json TEXT NOT NULL,
  owner VARCHAR(40),
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  claimed_at DATETIME,
  retry_at DATETIME,
  last_error VARCHAR(80) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ca_sources_work
  ON chat_arkland_discord_sources (state, retry_at, created_at);
INSERT OR IGNORE INTO chat_arkland_schema (version, applied_at)
VALUES (4, CURRENT_TIMESTAMP);
