-- T-007.2: Organização de materiais — nome original, conteúdo imutável compartilhado e idempotência persistente.

ALTER TABLE materials
    ADD COLUMN IF NOT EXISTS original_name text;

UPDATE materials
SET original_name = name
WHERE original_name IS NULL
  AND name IS NOT NULL;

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
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, operation, idempotency_key)
);
