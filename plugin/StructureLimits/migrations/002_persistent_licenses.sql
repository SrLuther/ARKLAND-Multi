-- Explicit migration on the WebStore database. Never run from DLL startup.
-- players and amber_ledger must already be present and transactional (InnoDB).
CREATE TABLE IF NOT EXISTS structure_limit_licenses (
  steam_id VARCHAR(17) NOT NULL PRIMARY KEY,
  expires_at BIGINT NOT NULL,
  revision BIGINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS structure_limit_license_receipts (
  id INTEGER NOT NULL AUTO_INCREMENT PRIMARY KEY,
  request_key VARCHAR(96) NOT NULL UNIQUE,
  steam_id VARCHAR(17) NOT NULL,
  actor_steam_id VARCHAR(17) NOT NULL,
  action VARCHAR(12) NOT NULL,
  price BIGINT NOT NULL,
  expires_at BIGINT NOT NULL,
  created_at BIGINT NOT NULL,
  INDEX structure_license_player_time (steam_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
