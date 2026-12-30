-- Study DB incremental migration: AUTH -> PRIVATE (preserva usuários, coleções e sessões DEMO)
ALTER TABLE sessions DROP CONSTRAINT IF EXISTS sessions_mode_check;
UPDATE sessions SET mode = 'PRIVATE' WHERE mode = 'AUTH';
ALTER TABLE sessions ADD CONSTRAINT sessions_mode_check CHECK (mode IN ('DEMO', 'PRIVATE'));
