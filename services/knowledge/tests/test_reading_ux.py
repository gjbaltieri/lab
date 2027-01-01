import hashlib
import os
import tempfile
import unittest
import uuid
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
from fastapi.testclient import TestClient

from src.api.app import create_knowledge_app
from src.api.materials import Materials, Missing, NotReady, library_item
from src.db import InMemoryKnowledgeStore
from src.worker.extract import extract
from src.worker.jobs import complete, reconcile


class ExtractStatsTests(unittest.TestCase):
    def test_markdown_stats_and_top_terms_pt_en_stopwords(self):
        md = (
            "# Revisão\n"
            "Memória e memória. A Memória ajuda na revisão.\n"
            "Para estudar the memory with active recall and retrieval practice.\n"
            "Memória revisão espaçada prática recuperação ativa estudo foco método.\n"
            "revisão espaçada prática recuperação ativa estudo foco método extra.\n"
        )
        result = extract(md.encode("utf-8"), "MARKDOWN")
        self.assertIsNone(result["pageCount"])
        self.assertEqual(result["chunkCount"], len(result["chunks"]))
        self.assertGreater(result["wordCount"], 20)
        self.assertLessEqual(len(result["topTerms"]), 8)
        # "memória" aparece 3x (2x minúscula/1x maiúscula ou vice-versa), "revisão" aparece 4x.
        self.assertIn("revisão", result["topTerms"])
        self.assertIn("memória", [t.casefold() for t in result["topTerms"]])
        # Stopwords e tokens < 3 caracteres não devem aparecer.
        for stop in ("the", "and", "with", "para", "na"):
            self.assertNotIn(stop, [t.casefold() for t in result["topTerms"]])

    def test_top_terms_preserves_most_frequent_surface_form(self):
        md = "# Título\nPython Python python FastAPI FastAPI fastapi"
        result = extract(md.encode("utf-8"), "MARKDOWN")
        self.assertEqual(result["topTerms"][:2], ["Python", "FastAPI"])

    def test_pdf_stats_includes_page_count(self):
        with patch("pypdf.PdfReader") as reader:
            pages = [MagicMock(), MagicMock()]
            pages[0].extract_text.return_value = "Primeira página"
            pages[1].extract_text.return_value = "Segunda página"
            reader.return_value.is_encrypted = False
            reader.return_value.pages = pages
            result = extract(b"%PDF", "PDF")
        self.assertEqual(result["pageCount"], 2)
        self.assertEqual(result["chunkCount"], 2)
        self.assertEqual(result["wordCount"], 4)


class WorkerReadingUxTests(unittest.TestCase):
    def test_complete_persists_chunk_index_and_version_stats(self):
        mid, vid = str(uuid.uuid4()), str(uuid.uuid4())
        msg = {
            "eventId": str(uuid.uuid4()),
            "correlationId": str(uuid.uuid4()),
            "payload": {"materialId": mid, "versionId": vid},
        }
        conn = MagicMock()
        new_cid_holder = {}

        def _exec(sql, params=()):
            if "SELECT status, collection_id FROM materials" in sql:
                return MagicMock(fetchone=lambda: ("PROCESSING", uuid.uuid4()))
            if "SELECT 1 FROM material_versions" in sql:
                return MagicMock(fetchone=lambda: (1,))
            if "SELECT m.owner_id, v.media_type, v.content_hash" in sql:
                return MagicMock(fetchone=lambda: (uuid.uuid4(), "text/markdown", "hash1"))
            if "INSERT INTO material_contents" in sql:
                new_cid_holder["cid"] = params[0]
                return None
            if "SELECT id, storage_key FROM material_contents" in sql:
                return MagicMock(fetchone=lambda: (new_cid_holder["cid"], vid))
            return None

        conn.execute.side_effect = _exec
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = (1,)
        result = {
            "chunks": [({"section": "A"}, "texto um"), ({"section": "B"}, "texto dois")],
            "missing": [],
            "pageCount": None,
            "wordCount": 4,
            "chunkCount": 2,
            "topTerms": ["texto", "dois"],
        }
        self.assertTrue(complete(conn, msg, uuid.uuid4(), 1, result, None))
        insert_sql, insert_rows = cur.executemany.call_args.args
        self.assertIn("chunk_index", insert_sql)
        self.assertEqual([row[2] for row in insert_rows], [0, 1])
        update_calls = [c.args for c in conn.execute.call_args_list if "UPDATE material_versions" in c.args[0]]
        self.assertEqual(len(update_calls), 1)
        self.assertEqual(update_calls[0][1][3:7], (None, 4, 2, ["texto", "dois"]))

    def test_reconcile_legacy_version_preserves_chunk_uuids_and_order(self):
        vid = uuid.uuid4()
        c0_id, c1_id, c2_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        content_bytes = b"Intro\n# Secao\nTexto 1\n# Fim\nTexto 2"
        digest = hashlib.sha256(content_bytes).hexdigest()

        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            (storage / str(vid)).write_bytes(content_bytes)
            demo_vid = uuid.uuid4()

            conn = MagicMock()
            conn.transaction.return_value = nullcontext()
            conn.execute.side_effect = [
                # deleting materials
                MagicMock(fetchone=lambda: None),
                # legacy READY versions (includes demo-v1 without file, which should be skipped)
                MagicMock(fetchall=lambda: [(demo_vid, "text/markdown", "demo-v1"), (vid, "text/markdown", digest)]),
                # SELECT status FROM material_versions FOR UPDATE
                MagicMock(fetchone=lambda: ("READY",)),
                # SELECT chunks FOR UPDATE (stored out of order, unique content)
                MagicMock(fetchall=lambda: [
                    (c1_id, "Secao", "Texto 1", None),
                    (c0_id, "Inicio", "Intro", None),
                    (c2_id, "Fim", "Texto 2", None),
                ]),
                # UPDATE material_versions
                None,
                # UPDATE outbox_events
                None,
            ]
            cur = conn.cursor.return_value.__enter__.return_value

            extracted = {
                "chunks": [
                    ({"section": "Inicio"}, "Intro"),
                    ({"section": "Secao"}, "Texto 1"),
                    ({"section": "Fim"}, "Texto 2"),
                ],
                "missing": [],
                "pageCount": None,
                "wordCount": 5,
                "chunkCount": 3,
                "topTerms": ["Texto", "Intro"],
            }
            with patch("src.worker.jobs.isolated_extract", return_value=extracted):
                reconcile(conn, storage)

            update_sql, updates = cur.executemany.call_args.args
            self.assertIn("UPDATE chunks SET chunk_index=%s WHERE id=%s", update_sql)
            self.assertEqual(updates, [(0, c0_id), (1, c1_id), (2, c2_id)])

    def test_reconcile_refuses_ambiguous_duplicate_chunks(self):
        vid = uuid.uuid4()
        c0_id, c1_id, c2_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        content_bytes = b"# Secao\nMesmo texto"
        digest = hashlib.sha256(content_bytes).hexdigest()

        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            (storage / str(vid)).write_bytes(content_bytes)

            conn = MagicMock()
            conn.transaction.return_value = nullcontext()
            conn.execute.side_effect = [
                MagicMock(fetchone=lambda: None),  # deleting materials
                MagicMock(fetchall=lambda: [(vid, "text/markdown", digest)]),
                MagicMock(fetchone=lambda: ("READY",)),
                MagicMock(fetchall=lambda: [
                    (c0_id, "Secao", "Mesmo texto", None),
                    (c1_id, "Outra", "Vizinho A", None),
                    (c2_id, "Secao", "Mesmo texto", None),
                ]),
                None,  # UPDATE material_versions SET reconcile_attempts = reconcile_attempts + 1 ...
                None,  # UPDATE outbox_events
            ]
            cur = conn.cursor.return_value.__enter__.return_value
            extracted = {
                "chunks": [
                    ({"section": "Secao"}, "Mesmo texto"),
                    ({"section": "Outra"}, "Vizinho A"),
                    ({"section": "Secao"}, "Mesmo texto"),
                ],
                "missing": [],
                "pageCount": None,
                "wordCount": 6,
                "chunkCount": 3,
                "topTerms": ["Mesmo", "texto"],
            }
            with patch("src.worker.jobs.isolated_extract", return_value=extracted):
                reconcile(conn, storage)

            cur.executemany.assert_not_called()
            backoff_calls = [
                c.args for c in conn.execute.call_args_list
                if "reconcile_attempts = reconcile_attempts + 1" in c.args[0]
            ]
            self.assertEqual(len(backoff_calls), 1)
            self.assertEqual(backoff_calls[0][1], (vid,))

    def test_reconcile_isolates_failures_so_seventh_version_progresses(self):
        v1 = uuid.uuid4()
        broken = [uuid.uuid4() for _ in range(5)]
        v7 = uuid.uuid4()
        v1_chunks = [(uuid.uuid4(), "Inicio", "Primeiro material")]
        v7_chunks = [(uuid.uuid4(), "Inicio", "Setimo material"), (uuid.uuid4(), "Fim", "Conclusao")]

        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            b1 = b"Primeiro material"
            b7 = b"Setimo material\n# Fim\nConclusao"
            (storage / str(v1)).write_bytes(b1)
            (storage / str(v7)).write_bytes(b7)
            h1 = hashlib.sha256(b1).hexdigest()
            h7 = hashlib.sha256(b7).hexdigest()

            versions = {
                v1: {"media": "text/markdown", "hash": h1, "attempts": 0, "retry_at": None,
                     "chunks": [[cid, sec, txt, None] for cid, sec, txt in v1_chunks]},
                **{
                    vid: {"media": "text/markdown", "hash": f"missing-{i}", "attempts": 0, "retry_at": None,
                          "chunks": [[uuid.uuid4(), "Inicio", f"Quebrado {i}", None]]}
                    for i, vid in enumerate(broken)
                },
                v7: {"media": "text/markdown", "hash": h7, "attempts": 0, "retry_at": None,
                     "chunks": [[cid, sec, txt, None] for cid, sec, txt in v7_chunks]},
            }
            order = [v1, *broken, v7]

            class FakeConn:
                def transaction(self):
                    return nullcontext()

                def cursor(self):
                    conn_self = self

                    class Cur:
                        def __enter__(self):
                            return self

                        def __exit__(self, *args):
                            return False

                        def executemany(self, sql, params):
                            if "UPDATE chunks SET chunk_index=%s WHERE id=%s" in sql:
                                for idx, cid in params:
                                    for v in versions.values():
                                        for row in v["chunks"]:
                                            if row[0] == cid:
                                                row[3] = idx

                    return Cur()

                def execute(self, sql, params=()):
                    if "FROM materials WHERE status='DELETING'" in sql:
                        return MagicMock(fetchone=lambda: None)
                    if "FROM material_versions v" in sql and "LIMIT 5" in sql:
                        eligible = [
                            vid for vid in order
                            if versions[vid]["retry_at"] is None
                            and any(c[3] is None for c in versions[vid]["chunks"])
                        ]
                        eligible.sort(key=lambda vid: (versions[vid]["attempts"], order.index(vid)))
                        rows = [(vid, versions[vid]["media"], versions[vid]["hash"]) for vid in eligible[:5]]
                        return MagicMock(fetchall=lambda: rows)
                    if "SELECT status FROM material_versions WHERE id=%s FOR UPDATE" in sql:
                        return MagicMock(fetchone=lambda: ("READY",))
                    if "SELECT id, page_or_section, content, chunk_index FROM chunks WHERE version_id=%s FOR UPDATE" in sql:
                        vid = params[0]
                        return MagicMock(fetchall=lambda: [tuple(c) for c in versions[vid]["chunks"]])
                    if "reconcile_attempts = reconcile_attempts + 1" in sql:
                        vid = params[0]
                        versions[vid]["attempts"] += 1
                        versions[vid]["retry_at"] = "deferred"
                        return MagicMock()
                    return MagicMock()

            def fake_extract(data, kind):
                if data == b1:
                    return {
                        "chunks": [({"section": "Inicio"}, "Primeiro material")],
                        "missing": [], "pageCount": None, "wordCount": 2, "chunkCount": 1, "topTerms": ["Primeiro"],
                    }
                return {
                    "chunks": [({"section": "Inicio"}, "Setimo material"), ({"section": "Fim"}, "Conclusao")],
                    "missing": [], "pageCount": None, "wordCount": 3, "chunkCount": 2, "topTerms": ["Setimo"],
                }

            conn = FakeConn()
            with patch("src.worker.jobs.isolated_extract", side_effect=fake_extract):
                # Ciclo 1: repara v1 e adia broken[0..3] (limite 5)
                reconcile(conn, storage)
                # Ciclo 2: repara v7 e adia broken[4]
                reconcile(conn, storage)

            self.assertEqual([c[3] for c in versions[v1]["chunks"]], [0])
            self.assertEqual(versions[v1]["chunks"][0][0], v1_chunks[0][0])
            self.assertEqual([c[3] for c in versions[v7]["chunks"]], [0, 1])
            self.assertEqual([c[0] for c in versions[v7]["chunks"]], [c[0] for c in v7_chunks])
            for vid in broken:
                self.assertEqual(versions[vid]["attempts"], 1)
                self.assertEqual(versions[vid]["retry_at"], "deferred")
                self.assertIsNone(versions[vid]["chunks"][0][3])


class LibraryAndReadingApiTests(unittest.TestCase):
    def setUp(self):
        self.origin = "https://example.invalid"
        with patch.dict(os.environ, PUBLIC_ORIGIN=self.origin):
            app = create_knowledge_app(InMemoryKnowledgeStore(), internal_service_token="synthetic")
        self.client = TestClient(app, base_url=self.origin)
        self.client.cookies.set("gaplab_session", "opaque")
        self.collection_id = uuid.uuid4()
        self.material_id = uuid.uuid4()
        self.version_id = uuid.uuid4()
        self.chunk_id = uuid.uuid4()
        self.owner_id = uuid.uuid4()
        self.prefix = f"/knowledge/v1/collections/{self.collection_id}"
        self.version_url = f"{self.prefix}/materials/{self.material_id}/versions/{self.version_id}"
        self.http = patch("src.api.app.httpx.post").start()
        self.addCleanup(patch.stopall)
        self.http.return_value = httpx.Response(200, json={
            "expiresAt": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            "ownerId": str(self.owner_id),
        })

    def test_library_item_omits_null_page_count_and_non_failed_error_code(self):
        now = datetime(2026, 12, 31, 12, 0, 0, tzinfo=timezone.utc)
        md_row = {
            "material_id": self.material_id,
            "id": self.version_id,
            "name": "Como estudar.md",
            "status": "READY",
            "embedding_status": "NOT_REQUESTED",
            "pages_without_text": [],
            "error_code": None,
            "version_number": 1,
            "created_at": now,
            "media_type": "text/markdown",
            "page_count": None,
            "word_count": 46,
            "chunk_count": 2,
            "top_terms": ["tente", "consultar"],
        }
        item = library_item(md_row)
        self.assertNotIn("pageCount", item["stats"])
        self.assertNotIn("errorCode", item)
        self.assertEqual(item["stats"], {"wordCount": 46, "chunkCount": 2})
        self.assertEqual(item["createdAt"], "2026-12-31T12:00:00Z")
        self.assertEqual(item["versionNumber"], 1)

        pdf_item = library_item({**md_row, "media_type": "application/pdf", "page_count": 4})
        self.assertEqual(pdf_item["stats"]["pageCount"], 4)

    def test_get_collection_library_single_query_and_user_renewal(self):
        now = datetime(2026, 12, 31, 12, 0, 0, tzinfo=timezone.utc)
        conn = MagicMock()
        conn.execute.return_value = [{
            "material_id": self.material_id,
            "id": self.version_id,
            "name": "Guia.md",
            "status": "READY",
            "embedding_status": "NOT_REQUESTED",
            "pages_without_text": [],
            "error_code": None,
            "version_number": 2,
            "created_at": now,
            "media_type": "text/markdown",
            "page_count": None,
            "word_count": 10,
            "chunk_count": 1,
            "top_terms": ["guia"],
        }]
        repo = Materials("postgresql://unused", Path("."), self.collection_id, self.owner_id)
        with patch.object(Materials, "connect", return_value=nullcontext(conn)):
            items = repo.library()
        self.assertEqual(conn.execute.call_count, 1)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["versionNumber"], 2)

        with patch.object(Materials, "library", return_value=items):
            res = self.client.get(self.prefix + "/library")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"items": items})
        self.assertIn("set-cookie", res.headers)

    def test_get_version_file_inline_attachment_and_headers(self):
        with patch.object(
            Materials,
            "version_file",
            return_value=('Relatório "Final".pdf', "application/pdf", b"%PDF-1.7"),
        ) as vf:
            res_inline = self.client.get(self.version_url + "/file?disposition=inline")
            self.assertEqual(res_inline.status_code, 200)
            self.assertEqual(res_inline.content, b"%PDF-1.7")
            self.assertEqual(res_inline.headers["content-type"], "application/pdf")
            self.assertEqual(res_inline.headers["x-content-type-options"], "nosniff")
            self.assertEqual(res_inline.headers["cache-control"], "no-store")
            self.assertEqual(res_inline.headers["content-security-policy"], "sandbox")
            self.assertTrue(res_inline.headers["content-disposition"].startswith("inline;"))
            self.assertIn("set-cookie", res_inline.headers)
            self.assertEqual(vf.call_count, 2)

            res_att = self.client.get(self.version_url + "/file?disposition=attachment")
            self.assertEqual(res_att.status_code, 200)
            self.assertNotIn("content-security-policy", res_att.headers)
            self.assertTrue(res_att.headers["content-disposition"].startswith("attachment;"))

    def test_get_version_file_demo_v1_synthesizes_markdown_and_missing_returns_404_without_user_renewal(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            repo = Materials("postgresql://unused", storage, self.collection_id, self.owner_id)
            conn = MagicMock()
            conn.execute.side_effect = [
                MagicMock(fetchone=lambda: {
                    "name": "Como estudar.md",
                    "media_type": "text/markdown",
                    "content_hash": "demo-v1",
                    "status": "READY",
                }),
                MagicMock(fetchall=lambda: [
                    {"page_or_section": "Memória e revisão", "content": "Texto 1"},
                    {"page_or_section": "Prática", "content": "Texto 2"},
                ]),
            ]
            with patch.object(Materials, "connect", return_value=nullcontext(conn)):
                name, media_type, data = repo.version_file(self.material_id, self.version_id)
            self.assertEqual(name, "Como estudar.md")
            self.assertEqual(media_type, "text/markdown")
            self.assertEqual(data.decode("utf-8"), "# Memória e revisão\n\nTexto 1\n\n# Prática\n\nTexto 2")

            # Arquivo comum ausente no disco -> 404 sem confirmação USER
            conn2 = MagicMock()
            conn2.execute.return_value = MagicMock(fetchone=lambda: {
                "name": "Perdido.pdf",
                "media_type": "application/pdf",
                "content_hash": "abc",
                "status": "READY",
            })
            with patch.object(Materials, "connect", return_value=nullcontext(conn2)):
                with self.assertRaises(Missing):
                    repo.version_file(self.material_id, self.version_id)

        with patch.object(Materials, "version_file", side_effect=NotReady):
            res = self.client.get(self.version_url + "/file")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["code"], "NOT_READY")
        self.assertNotIn("set-cookie", res.headers)
        self.assertEqual([c.kwargs["json"]["activity"] for c in self.http.call_args_list], ["BACKGROUND"])

    def test_list_version_chunks_pagination_and_not_ready(self):
        page = {
            "items": [{
                "source": {
                    "materialId": str(self.material_id),
                    "versionId": str(self.version_id),
                    "chunkId": str(self.chunk_id),
                },
                "location": {"section": "Intro"},
                "text": "Conteúdo",
            }],
            "total": 3,
            "limit": 1,
            "offset": 1,
            "hasMore": True,
        }
        with patch.object(Materials, "version_chunks", return_value=page):
            res = self.client.get(self.version_url + "/chunks?offset=1&limit=1")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), page)
        self.assertEqual([c.kwargs["json"]["activity"] for c in self.http.call_args_list], ["BACKGROUND", "USER"])

        self.http.reset_mock()
        self.assertEqual(self.client.get(self.version_url + "/chunks?limit=51").status_code, 400)
        self.http.assert_not_called()

        with patch.object(Materials, "version_chunks", side_effect=NotReady):
            res_nr = self.client.get(self.version_url + "/chunks")
        self.assertEqual(res_nr.status_code, 409)
        self.assertEqual([c.kwargs["json"]["activity"] for c in self.http.call_args_list], ["BACKGROUND"])

    def test_get_chunk_context_and_validation(self):
        ctx = {
            "target": {
                "source": {"materialId": str(self.material_id), "versionId": str(self.version_id), "chunkId": str(self.chunk_id)},
                "location": {"page": 2},
                "text": "Alvo",
            },
            "before": [],
            "after": [],
        }
        with patch.object(Materials, "chunk_context", return_value=ctx):
            res = self.client.get(f"{self.version_url}/chunks/{self.chunk_id}/context?before=2&after=1")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), ctx)
        self.assertEqual([c.kwargs["json"]["activity"] for c in self.http.call_args_list], ["BACKGROUND", "USER"])

        self.http.reset_mock()
        self.assertEqual(self.client.get(f"{self.version_url}/chunks/{self.chunk_id}/context?before=4").status_code, 400)
        self.http.assert_not_called()

    def test_get_version_file_refuses_corrupt_bytes_on_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            (storage / str(self.version_id)).write_bytes(b"corrupted bytes")
            repo = Materials("postgresql://unused", storage, self.collection_id, self.owner_id)
            conn = MagicMock()
            conn.execute.return_value = MagicMock(fetchone=lambda: {
                "name": "Original.pdf",
                "media_type": "application/pdf",
                "content_hash": hashlib.sha256(b"%PDF-1.7 original").hexdigest(),
                "status": "READY",
            })
            with patch.object(Materials, "connect", return_value=nullcontext(conn)):
                with self.assertRaises(Missing):
                    repo.version_file(self.material_id, self.version_id, read_content=False)
                with self.assertRaises(Missing):
                    repo.version_file(self.material_id, self.version_id, read_content=True)
