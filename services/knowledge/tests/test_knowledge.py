import os
import unittest
import uuid
from unittest.mock import MagicMock, patch

import httpx
import psycopg
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.app import (
    authorize_collection_via_study,
    create_knowledge_app,
)
from src.db import (
    InMemoryKnowledgeStore,
    InMemorySourceRecord,
    PgKnowledgeStore,
)
from src.worker.main import ensure_schema_ready

INTERNAL_TOKEN = "test-internal-token"


class KnowledgeFoundationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = InMemoryKnowledgeStore()
        self.collection_id = str(uuid.uuid4())
        self.material_id = str(uuid.uuid4())
        self.ready_version_id = str(uuid.uuid4())
        self.ready_chunk_id = str(uuid.uuid4())
        self.pending_version_id = str(uuid.uuid4())
        self.pending_chunk_id = str(uuid.uuid4())
        self.deleted_material_id = str(uuid.uuid4())
        self.deleted_version_id = str(uuid.uuid4())
        self.deleted_chunk_id = str(uuid.uuid4())

        self.store.records.extend(
            [
                InMemorySourceRecord(
                    collection_id=self.collection_id,
                    material_id=self.material_id,
                    version_id=self.ready_version_id,
                    chunk_id=self.ready_chunk_id,
                    material_status="READY",
                    version_status="READY",
                ),
                InMemorySourceRecord(
                    collection_id=self.collection_id,
                    material_id=self.material_id,
                    version_id=self.pending_version_id,
                    chunk_id=self.pending_chunk_id,
                    material_status="READY",
                    version_status="PROCESSING",
                ),
                InMemorySourceRecord(
                    collection_id=self.collection_id,
                    material_id=self.deleted_material_id,
                    version_id=self.deleted_version_id,
                    chunk_id=self.deleted_chunk_id,
                    material_status="DELETING",
                    version_status="READY",
                ),
            ]
        )

        app = create_knowledge_app(
            store=self.store,
            internal_service_token=INTERNAL_TOKEN,
            broker_health_fn=lambda: True,
        )
        self.client = TestClient(app)

    def test_health_ok(self) -> None:
        res = self.client.get("/knowledge/v1/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"status": "ok", "service": "knowledge"})

    def test_health_fails_closed_when_broker_down(self) -> None:
        app = create_knowledge_app(
            store=self.store,
            internal_service_token=INTERNAL_TOKEN,
            broker_health_fn=lambda: False,
        )
        res = TestClient(app).get("/knowledge/v1/health")
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json()["code"], "UNAVAILABLE")

    def test_health_returns_503_unavailable_when_store_schema_missing(self) -> None:
        class UnhealthyStore(InMemoryKnowledgeStore):
            def check_health(self) -> bool:
                return False

        app = create_knowledge_app(
            store=UnhealthyStore(),
            internal_service_token=INTERNAL_TOKEN,
            broker_health_fn=lambda: True,
        )
        res = TestClient(app).get("/knowledge/v1/health")
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json()["code"], "UNAVAILABLE")

    def test_pg_store_check_health_verifies_vector_and_tables(self) -> None:
        pg_store = PgKnowledgeStore("postgresql://user:pass@localhost:5432/db")

        def mock_connect_with_results(results: list[tuple[int, ...]]):
            cur = MagicMock()
            cur.fetchone.side_effect = results
            cur_cm = MagicMock()
            cur_cm.__enter__.return_value = cur
            conn = MagicMock()
            conn.cursor.return_value = cur_cm
            conn_cm = MagicMock()
            conn_cm.__enter__.return_value = conn
            return conn_cm

        # Tudo presente: SELECT 1 -> (1,), vector -> (1,), 7 tabelas -> (7,)
        with patch("src.db.psycopg.connect", return_value=mock_connect_with_results([(1,), (1,), (7,)])):
            self.assertTrue(pg_store.check_health())

        # Faltando uma tabela: (6,)
        with patch("src.db.psycopg.connect", return_value=mock_connect_with_results([(1,), (1,), (6,)])):
            self.assertFalse(pg_store.check_health())

        # Extensão vector ausente: None
        with patch("src.db.psycopg.connect", return_value=mock_connect_with_results([(1,), None])):
            self.assertFalse(pg_store.check_health())

    def test_startup_applies_migrations_and_fails_explicitly_on_error(self) -> None:
        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://user:pass@localhost:5432/db"}):
            with patch.object(
                PgKnowledgeStore, "apply_migrations", side_effect=RuntimeError("migration failed")
            ) as apply_mock:
                app = create_knowledge_app(internal_service_token=INTERNAL_TOKEN, broker_health_fn=lambda: True)
                apply_mock.assert_not_called()
                with self.assertRaises(RuntimeError):
                    with TestClient(app):
                        pass

    def test_worker_only_checks_readiness_without_applying_migrations(self) -> None:
        store = MagicMock(spec=PgKnowledgeStore)
        store.check_health.return_value = True
        ensure_schema_ready(store)
        store.check_health.assert_called_once()
        store.apply_migrations.assert_not_called()

        store.check_health.return_value = False
        with self.assertRaises(RuntimeError):
            ensure_schema_ready(store)

    def test_validate_source_requires_service_bearer(self) -> None:
        res = self.client.post(
            f"/knowledge/v1/internal/collections/{self.collection_id}/sources/validate",
            json={
                "materialId": self.material_id,
                "versionId": self.ready_version_id,
                "chunkId": self.ready_chunk_id,
            },
        )
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()["code"], "UNAUTHENTICATED")

    def test_validate_source_ready_not_ready_and_deleting(self) -> None:
        headers = {"Authorization": f"Bearer {INTERNAL_TOKEN}"}

        ok_res = self.client.post(
            f"/knowledge/v1/internal/collections/{self.collection_id}/sources/validate",
            headers=headers,
            json={
                "materialId": self.material_id,
                "versionId": self.ready_version_id,
                "chunkId": self.ready_chunk_id,
            },
        )
        self.assertEqual(ok_res.status_code, 204)
        self.assertEqual(ok_res.text, "")

        pending_res = self.client.post(
            f"/knowledge/v1/internal/collections/{self.collection_id}/sources/validate",
            headers=headers,
            json={
                "materialId": self.material_id,
                "versionId": self.pending_version_id,
                "chunkId": self.pending_chunk_id,
            },
        )
        self.assertEqual(pending_res.status_code, 409)

        deleted_res = self.client.post(
            f"/knowledge/v1/internal/collections/{self.collection_id}/sources/validate",
            headers=headers,
            json={
                "materialId": self.deleted_material_id,
                "versionId": self.deleted_version_id,
                "chunkId": self.deleted_chunk_id,
            },
        )
        self.assertEqual(deleted_res.status_code, 404)

    def test_authorize_collection_fails_closed_on_study_outage(self) -> None:
        with patch("src.api.app.httpx.post", side_effect=httpx.ConnectError("down")):
            with self.assertRaises(HTTPException) as ctx:
                authorize_collection_via_study(
                    "http://study-api:3001/study/v1",
                    INTERNAL_TOKEN,
                    "opaque-session",
                    self.collection_id,
                    "READ",
                    "BACKGROUND",
                    str(uuid.uuid4()),
                )
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ctx.exception.detail["code"], "UNAVAILABLE")

    def test_pg_store_validate_source_accepts_legacy_and_shared_content_chunks(self) -> None:
        pg_store = PgKnowledgeStore("postgresql://user:pass@localhost:5432/db")
        cur = MagicMock()
        cur.fetchone.side_effect = [("READY", "READY"), ("READY", "PROCESSING"), None]
        cur_cm = MagicMock()
        cur_cm.__enter__.return_value = cur
        conn = MagicMock()
        conn.cursor.return_value = cur_cm
        conn_cm = MagicMock()
        conn_cm.__enter__.return_value = conn

        with patch("src.db.psycopg.connect", return_value=conn_cm):
            self.assertEqual(
                pg_store.validate_source(self.collection_id, self.material_id, self.ready_version_id, self.ready_chunk_id),
                "READY",
            )
            self.assertEqual(
                pg_store.validate_source(self.collection_id, self.material_id, self.pending_version_id, self.pending_chunk_id),
                "NOT_READY",
            )
            self.assertEqual(
                pg_store.validate_source(self.collection_id, self.material_id, self.ready_version_id, str(uuid.uuid4())),
                "NOT_FOUND",
            )
        sql = " ".join(cur.execute.call_args_list[0].args[0].split())
        self.assertIn("(c.content_id = mv.content_id OR (c.content_id IS NULL AND c.version_id = mv.id))", sql)

    @unittest.skipUnless(
        os.environ.get("DATABASE_URL"),
        "DATABASE_URL não configurada para validação em PostgreSQL real",
    )
    def test_pg_store_validate_source_real_postgres_legacy_and_shared_chunks(self) -> None:
        db_url = os.environ["DATABASE_URL"]
        pg_store = PgKnowledgeStore(db_url)
        pg_store.apply_migrations()
        owner_id = uuid.uuid4()
        col_a, col_c = uuid.uuid4(), uuid.uuid4()
        mid_a, ver_a, chunk_a = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        mid_c, ver_c, chunk_c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        mc_id = uuid.uuid4()

        try:
            with psycopg.connect(db_url) as conn:
                conn.execute(
                    """
                    INSERT INTO material_contents(id, owner_id, content_hash, media_type, storage_key)
                    VALUES (%s, %s, %s, 'text/markdown', %s)
                    """,
                    (mc_id, owner_id, f"hash-{owner_id}", str(ver_c)),
                )
                conn.execute(
                    """
                    INSERT INTO materials(id, collection_id, owner_id, status, name, original_name, current_version_id)
                    VALUES (%s, %s, %s, 'READY', 'A.md', 'A.md', %s),
                           (%s, %s, %s, 'READY', 'C.md', 'A.md', %s)
                    """,
                    (mid_a, col_a, owner_id, ver_a, mid_c, col_c, owner_id, ver_c),
                )
                conn.execute(
                    """
                    INSERT INTO material_versions(id, material_id, content_id, content_hash, status, media_type)
                    VALUES (%s, %s, %s, %s, 'READY', 'text/markdown'),
                           (%s, %s, %s, %s, 'READY', 'text/markdown')
                    """,
                    (ver_a, mid_a, mc_id, f"hash-{owner_id}", ver_c, mid_c, mc_id, f"hash-{owner_id}"),
                )
                conn.execute(
                    """
                    INSERT INTO chunks(id, version_id, content_id, chunk_index, page_or_section, content)
                    VALUES (%s, %s, NULL, 0, 'SecA', 'Texto legado A'),
                           (%s, NULL, %s, 0, 'SecA', 'Texto compartilhado C')
                    """,
                    (chunk_a, ver_a, chunk_c, mc_id),
                )

            self.assertEqual(pg_store.validate_source(str(col_a), str(mid_a), str(ver_a), str(chunk_a)), "READY")
            self.assertEqual(pg_store.validate_source(str(col_c), str(mid_c), str(ver_c), str(chunk_c)), "READY")
            self.assertEqual(pg_store.validate_source(str(col_c), str(mid_c), str(ver_c), str(chunk_a)), "NOT_FOUND")
        finally:
            with psycopg.connect(db_url) as conn:
                conn.execute("DELETE FROM materials WHERE owner_id=%s", (owner_id,))
                conn.execute("DELETE FROM material_contents WHERE owner_id=%s", (owner_id,))


if __name__ == "__main__":
    unittest.main()
