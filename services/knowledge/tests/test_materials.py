import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.app import create_knowledge_app
from src.api.materials import Materials, Missing, Quota, hit
from src.api.routes import MAX_FILE, validate_file
from src.db import InMemoryKnowledgeStore


class UploadValidationTests(unittest.TestCase):
    def test_accepts_markdown_and_leaves_pdf_extraction_to_worker(self):
        self.assertEqual(validate_file("a.MD", "text/markdown", b"# Texto"), "a.MD")
        self.assertEqual(validate_file("a.pdf", "application/pdf", b"%PDF-1.7"), "a.pdf")

    def test_invalid_data_name_mime_and_limit(self):
        for name, media, data, status in (
            ("a.md", "text/markdown", b" ", 422),
            ("a.md", "text/markdown", b"\xff", 422),
            ("a.md", "text/markdown", b"%PDF-test", 422),
            ("../a.md", "text/markdown", b"abc", 422),
            ("a.pdf", "application/pdf", b"abc", 422),
            ("a.pdf", "text/markdown", b"abc", 415),
            ("a.md", "text/markdown", b"x" * (MAX_FILE + 1), 413),
        ):
            with self.subTest(name=name, media=media, size=len(data)), self.assertRaises(HTTPException) as error:
                validate_file(name, media, data)
            self.assertEqual(error.exception.status_code, status)

    def test_numeric_markdown_section_is_not_a_pdf_page(self):
        row = dict(material_id=uuid.uuid4(), id=uuid.uuid4(), chunk_id=uuid.uuid4(),
                   media_type="text/markdown", page_or_section="2", content="Texto")
        self.assertEqual(hit(row)["location"], {"section": "2"})
        self.assertEqual(hit(dict(row, media_type="application/pdf"))["location"], {"page": 2})


class PublicApiTests(unittest.TestCase):
    def setUp(self):
        self.origin = "https://example.invalid"
        with patch.dict(os.environ, PUBLIC_ORIGIN=self.origin):
            app = create_knowledge_app(InMemoryKnowledgeStore(), internal_service_token="synthetic")
        self.client = TestClient(app, base_url=self.origin)
        self.client.cookies.set("gaplab_session", "opaque")
        self.prefix = f"/knowledge/v1/collections/{uuid.uuid4()}"
        self.material = f"{self.prefix}/materials/{uuid.uuid4()}"
        self.version = f"{self.material}/versions/{uuid.uuid4()}"
        self.chunk = f"{self.version}/chunks/{uuid.uuid4()}"
        self.headers = {"Origin": self.origin}
        self.query = {"query": "energia", "mode": "HYBRID"}
        self.http = patch("src.api.app.httpx.post").start()
        self.addCleanup(patch.stopall)
        self.grant = httpx.Response(200, json={
            "expiresAt": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            "ownerId": str(uuid.uuid4()),
        })
        self.http.return_value = self.grant

    def test_origin_checked_before_delegation(self):
        for headers in ({}, {"Origin": "null"}, {"Origin": "https://elsewhere.invalid"}):
            self.assertEqual(self.client.delete(self.material, headers=headers).status_code, 403)
            self.assertEqual(self.client.post(self.prefix + "/search", headers=headers, json=self.query).status_code, 403)
            self.assertEqual(self.client.post(self.prefix + "/materials", headers=headers).status_code, 403)
        self.http.assert_not_called()

    def test_delegation_header_does_not_replace_cookie(self):
        self.client.cookies.clear()
        res = self.client.get(self.version, headers={"X-Delegated-Session": "forged"})
        self.assertEqual(res.status_code, 401)
        self.http.assert_not_called()

    def test_unavailable_study_returns_safe_retry_and_no_data(self):
        for upstream, wait in ((503, "17"), (429, "17"), (502, None)):
            with self.subTest(status=upstream), patch.object(Materials, "current") as current:
                self.http.return_value = httpx.Response(
                    upstream, text="internal information", headers={"Retry-After": wait} if wait else {},
                )
                res = self.client.get(self.prefix + "/materials")
                self.assertEqual(res.status_code, 429 if upstream == 429 else 503)
                self.assertEqual(res.headers["retry-after"], wait or "3")
                self.assertTrue(res.json()["retryable"])
                self.assertNotIn("internal information", res.text)
                current.assert_not_called()

    def test_unauthorized_upload_refused_before_parsing(self):
        self.http.return_value = httpx.Response(403, json={"code": "FORBIDDEN"})
        with patch.object(Materials, "accept") as accept:
            res = self.client.post(self.prefix + "/materials", headers=self.headers)
            self.assertEqual(res.status_code, 403)
            self.assertEqual(self.http.call_args.kwargs["json"]["action"], "UPLOAD")
            accept.assert_not_called()

    def test_search_rejects_client_identity_and_returns_lexical_fallback(self):
        url = self.prefix + "/search"
        spoof = self.client.post(url, json=dict(self.query, ownerId=str(uuid.uuid4())), headers=self.headers)
        self.assertEqual(spoof.status_code, 400)
        self.http.assert_not_called()
        with patch.object(Materials, "search", return_value=[]):
            res = self.client.post(url, json=self.query, headers={**self.headers, "X-Delegated-Session": "fake"})
        self.assertEqual(res.json(), {"modeUsed": "LEXICAL", "results": []})
        self.assertEqual(self.http.call_args.kwargs["headers"]["X-Delegated-Session"], "opaque")
        self.assertEqual(self.http.call_args.kwargs["json"]["activity"], "USER")
        self.assertEqual(res.headers["cache-control"], "no-store")
        for value in ("HttpOnly", "SameSite=lax", "Secure", "Max-Age=", "Path=/"):
            self.assertIn(value, res.headers["set-cookie"])

    def test_poll_and_invalid_chunk_never_renew(self):
        with patch.object(Materials, "status", return_value={"status": "PENDING"}):
            res = self.client.get(self.version)
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("set-cookie", res.headers)
        with patch.object(Materials, "chunk", side_effect=Missing):
            self.assertEqual(self.client.get(self.chunk).status_code, 404)
        self.assertEqual([c.kwargs["json"]["activity"] for c in self.http.call_args_list],
                         ["BACKGROUND", "BACKGROUND"])

    def test_revocation_during_authorization_hides_chunk(self):
        self.http.side_effect = [self.grant, httpx.Response(401, json={"code": "SESSION_EXPIRED"})]
        with patch.object(Materials, "chunk", return_value={"text": "privado"}):
            res = self.client.get(self.chunk)
        self.assertEqual(res.status_code, 401)
        self.assertNotIn("privado", res.text)
        pre, confirmation = [c.kwargs["json"] for c in self.http.call_args_list]
        self.assertEqual(pre["interactionId"], confirmation["interactionId"])
        self.assertEqual((pre["activity"], confirmation["activity"]), ("BACKGROUND", "USER"))

    def test_upload_location_and_quota(self):
        with patch("src.api.routes.uploaded_file", return_value=("a.md", "text/markdown", b"ok")):
            ids = {"materialId": str(uuid.uuid4()), "versionId": str(uuid.uuid4())}
            with patch.object(Materials, "accept", side_effect=[(202, ids), (200, ids), Quota("Aguarde.")]):
                url = self.prefix + "/materials"
                created = self.client.post(url, headers=self.headers)
                self.assertEqual(created.status_code, 202)
                self.assertEqual(created.headers["location"], f"{url}/{ids['materialId']}/versions/{ids['versionId']}")
                self.assertEqual(self.client.post(url, headers=self.headers).status_code, 200)
                self.assertEqual(self.client.post(url, headers=self.headers).status_code, 429)
