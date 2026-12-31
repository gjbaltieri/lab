-- T-007.1: Reading UX — ordem de trechos, número de versão amigável, estatísticas e termos frequentes.

ALTER TABLE chunks
    ADD COLUMN IF NOT EXISTS chunk_index integer;

CREATE UNIQUE INDEX IF NOT EXISTS chunks_version_order
    ON chunks(version_id, chunk_index)
    WHERE chunk_index IS NOT NULL;

ALTER TABLE material_versions
    ADD COLUMN IF NOT EXISTS version_number integer,
    ADD COLUMN IF NOT EXISTS page_count integer,
    ADD COLUMN IF NOT EXISTS word_count integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS chunk_count integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS top_terms text[] NOT NULL DEFAULT '{}';

CREATE UNIQUE INDEX IF NOT EXISTS versions_material_number
    ON material_versions(material_id, version_number)
    WHERE version_number IS NOT NULL;

WITH ranked AS (
    SELECT id,
           COALESCE(MAX(version_number) OVER (PARTITION BY material_id), 0)
               + ROW_NUMBER() OVER (PARTITION BY material_id ORDER BY created_at, id) AS seq
    FROM material_versions
    WHERE version_number IS NULL
)
UPDATE material_versions v
SET version_number = ranked.seq
FROM ranked
WHERE v.id = ranked.id;

UPDATE chunks c
SET chunk_index = CASE c.page_or_section
    WHEN 'Memória e revisão' THEN 0
    WHEN 'Prática de recuperação' THEN 1
    ELSE c.chunk_index
END
FROM material_versions v
WHERE c.version_id = v.id
  AND v.content_hash = 'demo-v1'
  AND c.chunk_index IS NULL;

UPDATE material_versions
SET word_count = 46,
    chunk_count = 2,
    top_terms = ARRAY['tente', 'consultar', 'revisão', 'espaçada', 'retoma', 'ideia', 'intervalos', 'crescentes']
WHERE content_hash = 'demo-v1';
