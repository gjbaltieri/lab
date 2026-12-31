-- T-007.1 B4: Isolamento de falhas na reconciliação legada com backoff por versão.

ALTER TABLE material_versions
    ADD COLUMN IF NOT EXISTS reconcile_attempts integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS reconcile_retry_at timestamptz NULL;

CREATE INDEX IF NOT EXISTS versions_reconcile_pending
    ON material_versions(reconcile_retry_at, created_at)
    WHERE status = 'READY';
