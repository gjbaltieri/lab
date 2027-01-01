-- T-007.2: Identidade de conteúdo compartilhado, trechos por conteúdo e idempotência persistente.

CREATE TABLE IF NOT EXISTS material_contents (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    content_hash text NOT NULL,
    media_type text NOT NULL,
    storage_key text,
    pages_without_text integer[] NOT NULL DEFAULT '{}',
    page_count integer,
    word_count integer NOT NULL DEFAULT 0,
    chunk_count integer NOT NULL DEFAULT 0,
    top_terms text[] NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_id, content_hash, media_type)
);

ALTER TABLE material_versions
    ADD COLUMN IF NOT EXISTS content_id uuid REFERENCES material_contents(id);

CREATE INDEX IF NOT EXISTS versions_content
    ON material_versions(content_id)
    WHERE content_id IS NOT NULL;

ALTER TABLE chunks
    ALTER COLUMN version_id DROP NOT NULL;

ALTER TABLE chunks
    ADD COLUMN IF NOT EXISTS content_id uuid REFERENCES material_contents(id) ON DELETE CASCADE;

CREATE INDEX IF NOT EXISTS chunks_content
    ON chunks(content_id)
    WHERE content_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS chunks_content_order
    ON chunks(content_id, chunk_index)
    WHERE content_id IS NOT NULL AND chunk_index IS NOT NULL;

CREATE TABLE IF NOT EXISTS organization_idempotency (
    owner_id uuid NOT NULL,
    operation text NOT NULL,
    idempotency_key text NOT NULL,
    request_hash text NOT NULL,
    status_code integer NOT NULL,
    response_body jsonb NOT NULL,
    source_material_id uuid,
    target_material_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, operation, idempotency_key)
);

ALTER TABLE organization_idempotency
    ADD COLUMN IF NOT EXISTS source_material_id uuid,
    ADD COLUMN IF NOT EXISTS target_material_id uuid;

UPDATE organization_idempotency
SET response_body = '{}'::jsonb
WHERE source_material_id IS NULL
  AND response_body <> '{}'::jsonb;

CREATE INDEX IF NOT EXISTS organization_idempotency_source_material
    ON organization_idempotency(owner_id, source_material_id)
    WHERE source_material_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS organization_idempotency_target_material
    ON organization_idempotency(owner_id, target_material_id)
    WHERE target_material_id IS NOT NULL;
