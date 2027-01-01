-- T-007.2: Organização de materiais — nome original preservado em renomeações e duplicações.

ALTER TABLE materials
    ADD COLUMN IF NOT EXISTS original_name text;

UPDATE materials
SET original_name = name
WHERE original_name IS NULL
  AND name IS NOT NULL;
