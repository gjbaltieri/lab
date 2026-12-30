ALTER TABLE materials
    ADD COLUMN name text,
    ADD COLUMN current_version_id uuid,
    ADD COLUMN revision bigint NOT NULL DEFAULT 0;

ALTER TABLE material_versions
    ADD COLUMN media_type text,
    ADD COLUMN pages_without_text integer[] NOT NULL DEFAULT '{}',
    ADD COLUMN error_code text,
    ADD COLUMN attempts integer NOT NULL DEFAULT 0,
    ADD COLUMN run_id uuid,
    ADD COLUMN lease_until timestamptz;

ALTER TABLE chunks ADD COLUMN fts tsvector
    GENERATED ALWAYS AS (to_tsvector('portuguese', content)) STORED;
CREATE INDEX chunks_search ON chunks USING gin(fts);
CREATE INDEX chunks_version ON chunks(version_id);
CREATE INDEX materials_owner ON materials(owner_id, collection_id);
CREATE INDEX versions_material ON material_versions(material_id, content_hash);
CREATE UNIQUE INDEX materials_active_name ON materials(collection_id, name)
    WHERE status NOT IN ('DELETED', 'DELETING');
ALTER TABLE outbox_events ADD COLUMN available_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX outbox_pending ON outbox_events(available_at) WHERE published_at IS NULL;
CREATE TABLE consumed_events (
    event_id uuid PRIMARY KEY,
    consumed_at timestamptz NOT NULL DEFAULT now()
);

-- Texto público original, sem arquivo de usuário associado.
DO $$
DECLARE
    material uuid := gen_random_uuid();
    version uuid := gen_random_uuid();
BEGIN
    INSERT INTO materials(id, collection_id, owner_id, status, name, current_version_id)
    VALUES(material, '00000000-0000-4000-8000-000000000001',
           '00000000-0000-4000-8000-000000000099', 'READY', 'Como estudar.md', version);
    INSERT INTO material_versions(id, material_id, content_hash, status, media_type)
    VALUES(version, material, 'demo-v1', 'READY', 'text/markdown');
    INSERT INTO chunks(id, version_id, page_or_section, content) VALUES
    (gen_random_uuid(), version, 'Memória e revisão',
     'Na revisão espaçada, você retoma uma ideia em intervalos crescentes. Tente explicar o conceito de memória antes de consultar suas anotações.'),
    (gen_random_uuid(), version, 'Prática de recuperação',
     'Para praticar a recuperação ativa, feche o material, escreva uma pergunta e tente responder sem consultar a fonte. Depois compare sua resposta com o texto.');
END $$;
