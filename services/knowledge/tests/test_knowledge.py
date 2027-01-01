import unittest
import uuid
from unittest.mock import MagicMock, patch

import httpx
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


if __name__ == "__main__":
    unittest.main()
