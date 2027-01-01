from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import psycopg

SourceStatus = Literal["READY", "PENDING", "PROCESSING", "FAILED", "DELETING", "DELETED"]

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
REQUIRED_TABLES = [
    "materials",
    "material_versions",
    "material_contents",
    "chunks",
    "outbox_events",
    "consumed_events",
    "organization_idempotency",
]
MIGRATIONS_LOCK_ID = 748291


class KnowledgeStore(Protocol):
    def check_health(self) -> bool: ...
    def validate_source(
        self, collection_id: str, material_id: str, version_id: str, chunk_id: str
    ) -> Literal["READY", "NOT_READY", "NOT_FOUND"]: ...


@dataclass
class InMemorySourceRecord:
    collection_id: str
    material_id: str
    version_id: str
    chunk_id: str
    material_status: SourceStatus
    version_status: SourceStatus


class InMemoryKnowledgeStore:
    def __init__(self) -> None:
        self.records: list[InMemorySourceRecord] = []

    def check_health(self) -> bool:
        return True

    def validate_source(
        self, collection_id: str, material_id: str, version_id: str, chunk_id: str
    ) -> Literal["READY", "NOT_READY", "NOT_FOUND"]:
        for rec in self.records:
            if (
                rec.collection_id == collection_id
                and rec.material_id == material_id
                and rec.version_id == version_id
                and rec.chunk_id == chunk_id
            ):
                if rec.material_status in ("DELETING", "DELETED") or rec.version_status in ("DELETING", "DELETED"):
                    return "NOT_FOUND"
                if rec.version_status == "READY":
                    return "READY"
                return "NOT_READY"
        return "NOT_FOUND"


class PgKnowledgeStore:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def apply_migrations(self) -> None:
        with psycopg.connect(self.database_url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATIONS_LOCK_ID,))
                cur.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                    id text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now()
                )""")
                # O SQL 001 é idempotente também em volumes criados antes do controle.
                for path in sorted(MIGRATIONS.glob("*.sql")):
                    cur.execute("SELECT 1 FROM schema_migrations WHERE id=%s", (path.name,))
                    if cur.fetchone() is None:
                        cur.execute(path.read_text(encoding="utf-8"))
                        cur.execute("INSERT INTO schema_migrations(id) VALUES (%s)", (path.name,))

    def check_health(self) -> bool:
        with psycopg.connect(self.database_url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                if cur.fetchone() is None:
                    return False
                cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                if cur.fetchone() is None:
                    return False
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                      AND table_name = ANY(%s)
                    """,
                    (REQUIRED_TABLES,),
                )
                row = cur.fetchone()
                if not row or row[0] != len(REQUIRED_TABLES):
                    return False
        return True

    def validate_source(
        self, collection_id: str, material_id: str, version_id: str, chunk_id: str
    ) -> Literal["READY", "NOT_READY", "NOT_FOUND"]:
        with psycopg.connect(self.database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT m.status, mv.status
                    FROM materials m
                    JOIN material_versions mv ON mv.material_id = m.id
                    JOIN chunks c ON (c.content_id = mv.content_id OR (c.content_id IS NULL AND c.version_id = mv.id))
                    WHERE m.collection_id = %s
                      AND m.id = %s
                      AND mv.id = %s
                      AND c.id = %s
                    """,
                    (collection_id, material_id, version_id, chunk_id),
                )
                row = cur.fetchone()
                if not row:
                    return "NOT_FOUND"
                mat_status, ver_status = row[0], row[1]
                if mat_status in ("DELETING", "DELETED") or ver_status in ("DELETING", "DELETED"):
                    return "NOT_FOUND"
                if ver_status == "READY":
                    return "READY"
                return "NOT_READY"
