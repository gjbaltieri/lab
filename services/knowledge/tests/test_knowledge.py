import unittest
import uuid
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.app import (
    InMemoryKnowledgeStore,
    InMemorySourceRecord,
    authorize_collection_via_study,
    create_knowledge_app,
)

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


if __name__ == "__main__":
    unittest.main()
