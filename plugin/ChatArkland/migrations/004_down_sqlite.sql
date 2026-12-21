-- REQUER BACKUP. Reverte somente a migração 004 (fontes de canais do Discord).
-- Remove chat_arkland_discord_sources e o registro de versão 4; mensagens, IDs e sessões das
-- migrações 001-003 não são tocados. Nunca recrie IDs do zero sobre um cluster ativo.
DROP INDEX IF EXISTS ix_ca_sources_work;
DROP TABLE IF EXISTS chat_arkland_discord_sources;
DELETE FROM chat_arkland_schema WHERE version = 4;
