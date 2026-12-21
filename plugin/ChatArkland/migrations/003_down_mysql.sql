-- REQUER BACKUP. Reverte somente a migração 003: remove chat_arkland_instances.snapshot_json
-- (o snapshot do SDK é regenerado pelo plugin; nenhuma mensagem, ID ou sessão é removida).
SET @ca_has_snapshot = (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='chat_arkland_instances' AND column_name='snapshot_json');
SET @ca_snapshot_ddl = IF(@ca_has_snapshot=1, 'ALTER TABLE chat_arkland_instances DROP COLUMN snapshot_json', 'SELECT ''snapshot_json já ausente''');
PREPARE ca_snapshot_stmt FROM @ca_snapshot_ddl;
EXECUTE ca_snapshot_stmt;
DEALLOCATE PREPARE ca_snapshot_stmt;
