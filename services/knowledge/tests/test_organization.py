import hashlib
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import psycopg

from src.api.app import create_knowledge_app
from src.api.materials import Materials, library_item
from src.db import InMemoryKnowledgeStore
from src.worker.jobs import reconcile


class _FakeCursor:
    def __init__(self, executemany_calls: list):
        self._executemany_calls = executemany_calls

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, _sql: str, _params=()):
        return None

    def fetchone(self):
        return (1,)

    def executemany(self, sql: str, rows: list):
        self._executemany_calls.append((sql, list(rows)))


class _FakeConn:
    """Conexão fake em memória para testar transações, locks e organização de materiais."""

    def __init__(self, state: dict):
        self.state = state
        self.locks: list[str] = []
        self.executemany_calls: list[tuple[str, list]] = []
        self.fail_on_chunk_insert = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, _exc, _tb):
        return False

    def cursor(self, **_kwargs):
        return _FakeCursor(self.executemany_calls)

    def execute(self, sql: str, params=()):
        norm = " ".join(sql.split())
        res = MagicMock()

        if norm.startswith("SELECT pg_advisory_xact_lock"):
            self.locks.append(str(params[0]))
            return res

        if "INSERT INTO materials(" in norm:
            if "original_name)" in norm and "status, name, original_name" in norm:
                mid, cid, oid, name, orig = params
                self.state["materials"][mid] = {
                    "id": mid,
                    "collection_id": cid,
                    "owner_id": oid,
                    "status": "READY",
                    "name": name,
                    "original_name": orig,
                    "current_version_id": None,
                }
            else:
                mid, cid, oid, name, orig = params
                self.state["materials"][mid] = {
                    "id": mid,
                    "collection_id": cid,
                    "owner_id": oid,
                    "status": "PENDING",
                    "name": name,
                    "original_name": orig,
                    "current_version_id": None,
                }
            return res

        if "INSERT INTO material_versions(" in norm:
            if "'READY'" in norm:
                (
                    vid, mid, chash, media_type, emb_status, pages_no_text,
                    ver_num, page_count, word_count, chunk_count, top_terms
                ) = params
                self.state["versions"][vid] = {
                    "id": vid,
                    "material_id": mid,
                    "content_hash": chash,
                    "status": "READY",
                    "media_type": media_type,
                    "embedding_status": emb_status,
                    "pages_without_text": list(pages_no_text),
                    "version_number": ver_num,
                    "page_count": page_count,
                    "word_count": word_count,
                    "chunk_count": chunk_count,
                    "top_terms": list(top_terms),
                    "created_at": datetime.now(timezone.utc),
                    "error_code": None,
                }
            else:
                vid, mid, chash, media_type, ver_num = params
                self.state["versions"][vid] = {
                    "id": vid,
                    "material_id": mid,
                    "content_hash": chash,
                    "status": "PENDING",
                    "media_type": media_type,
                    "embedding_status": "NOT_REQUESTED",
                    "pages_without_text": [],
                    "version_number": ver_num,
                    "page_count": None,
                    "word_count": 0,
                    "chunk_count": 0,
                    "top_terms": [],
                    "created_at": datetime.now(timezone.utc),
                    "error_code": None,
                }
            return res

        if "SELECT pg_advisory_xact_lock" not in norm and "INSERT INTO outbox_events" in norm:
            return res

        if "UPDATE materials SET status='PENDING',current_version_id=%s WHERE id=%s" in norm:
            vid, mid = params
            self.state["materials"][mid]["status"] = "PENDING"
            self.state["materials"][mid]["current_version_id"] = vid
            return res

        if "UPDATE materials SET name=%s WHERE id=%s" in norm:
            new_name, mid = params
            self.state["materials"][mid]["name"] = new_name
            return res

        if "UPDATE materials SET collection_id=%s WHERE id=%s" in norm:
            target_cid, mid = params
            self.state["materials"][mid]["collection_id"] = target_cid
            return res

        if "UPDATE materials SET current_version_id=%s WHERE id=%s" in norm:
            vid, mid = params
            self.state["materials"][mid]["current_version_id"] = vid
            return res

        if "SELECT id, status FROM materials WHERE collection_id=%s AND owner_id=%s AND name=%s AND status <> 'DELETED'" in norm:
            cid, oid, name = params
            found = next(
                (
                    {"id": m["id"], "status": m["status"]}
                    for m in self.state["materials"].values()
                    if m["collection_id"] == cid and m["owner_id"] == oid
                    and m["name"] == name and m["status"] != "DELETED"
                ),
                None,
            )
            res.fetchone.return_value = found
            return res

        if "SELECT count(*) FILTER (WHERE status<>'FAILED') AS active" in norm:
            oid = params[0]
            mats = [m for m in self.state["materials"].values() if m["owner_id"] == oid and m["status"] != "DELETED"]
            vers = [
                v for v in self.state["versions"].values()
                if v["status"] != "FAILED"
                and self.state["materials"][v["material_id"]]["owner_id"] == oid
                and self.state["materials"][v["material_id"]]["status"] != "DELETED"
            ]
            res.fetchone.return_value = {
                "active": sum(1 for m in mats if m["status"] != "FAILED"),
                "busy": any(m["status"] in ("PENDING", "PROCESSING") for m in mats),
                "versions": len(vers),
            }
            return res

        if "SELECT COALESCE(MAX(version_number), 0) + 1 AS next_ver FROM material_versions" in norm:
            mid = params[0]
            nums = [v["version_number"] or 0 for v in self.state["versions"].values() if v["material_id"] == mid]
            res.fetchone.return_value = {"next_ver": (max(nums) if nums else 0) + 1}
            return res

        if "SELECT 1 FROM materials WHERE collection_id=%s AND owner_id=%s AND id=%s AND status NOT IN ('DELETING','DELETED')" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = {"1": 1} if ok else None
            return res

        if "SELECT id FROM materials WHERE collection_id=%s AND owner_id=%s AND id=%s AND status NOT IN ('DELETING','DELETED')" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = {"id": mid} if ok else None
            return res

        if "SELECT status FROM materials WHERE collection_id=%s AND owner_id=%s AND id=%s AND status NOT IN ('DELETING','DELETED')" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = {"status": m["status"]} if ok else None
            return res

        if "SELECT id, name, status FROM materials WHERE collection_id=%s AND owner_id=%s AND id=%s" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = {"id": mid, "name": m["name"], "status": m["status"]} if ok else None
            return res

        if "SELECT id, name, original_name, current_version_id FROM materials" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = dict(m) if ok else None
            return res

        if "SELECT 1 FROM materials WHERE collection_id=%s AND id<>%s AND name=%s" in norm:
            cid, mid, name = params
            dup = any(
                m["collection_id"] == cid and m["id"] != mid and m["name"] == name
                and m["status"] not in ("DELETING", "DELETED")
                for m in self.state["materials"].values()
            )
            res.fetchone.return_value = {"1": 1} if dup else None
            return res

        if "SELECT 1 FROM materials WHERE collection_id=%s AND name=%s AND status NOT IN ('DELETING','DELETED')" in norm:
            cid, name = params
            dup = any(
                m["collection_id"] == cid and m["name"] == name and m["status"] not in ("DELETING", "DELETED")
                for m in self.state["materials"].values()
            )
            res.fetchone.return_value = {"1": 1} if dup else None
            return res

        if "SELECT name FROM materials WHERE collection_id=%s AND status NOT IN ('DELETING','DELETED')" in norm:
            cid = params[0]
            rows = [
                {"name": m["name"]}
                for m in self.state["materials"].values()
                if m["collection_id"] == cid and m["status"] not in ("DELETING", "DELETED")
            ]
            res.fetchall.return_value = rows
            return res

        if "SELECT count(*) AS active FROM materials WHERE collection_id=%s AND owner_id=%s" in norm:
            cid, oid = params
            cnt = sum(
                1 for m in self.state["materials"].values()
                if m["collection_id"] == cid and m["owner_id"] == oid
                and m["status"] not in ("DELETING", "DELETED", "FAILED")
            )
            res.fetchone.return_value = {"active": cnt}
            return res

        if "SELECT 1 FROM material_versions WHERE material_id=%s AND status IN ('PENDING','PROCESSING')" in norm:
            mid = params[0]
            busy = any(
                v["material_id"] == mid and v["status"] in ("PENDING", "PROCESSING")
                for v in self.state["versions"].values()
            )
            res.fetchone.return_value = {"1": 1} if busy else None
            return res

        if "SELECT 1 FROM material_versions WHERE material_id=%s AND status='READY'" in norm:
            mid = params[0]
            ready = any(v["material_id"] == mid and v["status"] == "READY" for v in self.state["versions"].values())
            res.fetchone.return_value = {"1": 1} if ready else None
            return res

        if "FROM material_versions WHERE material_id=%s AND status='READY'" in norm:
            mid = params[0]
            vers = [
                dict(v) for v in self.state["versions"].values()
                if v["material_id"] == mid and v["status"] == "READY"
            ]
            vers.sort(key=lambda v: (v["version_number"] or 0, v["created_at"], str(v["id"])))
            res.fetchall.return_value = vers[:50]
            return res

        if "SELECT page_or_section, content, chunk_index FROM chunks WHERE version_id=%s" in norm:
            if self.fail_on_chunk_insert or self.state.get("fail_on_chunk_read"):
                raise psycopg.OperationalError("Falha simulada ao copiar trechos")
            vid = params[0]
            chunks = [
                dict(c) for c in self.state["chunks"]
                if c["version_id"] == vid
            ]
            chunks.sort(key=lambda c: (c["chunk_index"] if c["chunk_index"] is not None else 999999, str(c["id"])))
            res.fetchall.return_value = chunks
            return res

        if "SELECT m.name, m.original_name, v.*" in norm:
            if "AND m.id=%s AND v.id=m.current_version_id" in norm:
                cid, oid, mid = params
                m = self.state["materials"].get(mid)
                if not m or m["collection_id"] != cid or m["owner_id"] != oid or m["status"] in ("DELETING", "DELETED"):
                    res.fetchone.return_value = None
                    return res
                v = self.state["versions"].get(m["current_version_id"])
                if not v or v["status"] in ("DELETING", "DELETED"):
                    res.fetchone.return_value = None
                    return res
                res.fetchone.return_value = {"name": m["name"], "original_name": m["original_name"], **v}
                return res
            if "AND v.id=%s" in norm and "content_hash" not in norm:
                cid, oid, vid = params
                v = self.state["versions"].get(vid)
                m = self.state["materials"].get(v["material_id"]) if v else None
                if not m or m["collection_id"] != cid or m["owner_id"] != oid:
                    res.fetchone.return_value = None
                else:
                    res.fetchone.return_value = {"name": m["name"], "original_name": m["original_name"], **v}
                return res
            if "v.content_hash=%s" in norm:
                cid, oid, chash = params
                found = None
                for v in self.state["versions"].values():
                    m = self.state["materials"][v["material_id"]]
                    if m["collection_id"] == cid and m["owner_id"] == oid and v["content_hash"] == chash and m["status"] not in ("DELETING", "DELETED"):
                        found = {"name": m["name"], "original_name": m["original_name"], **v}
                        break
                res.fetchone.return_value = found
                return res

        raise AssertionError(f"SQL não tratado no FakeConn: {norm}")


class MaterialOrganizationTests(unittest.TestCase):
    def setUp(self):
        self.owner_id = uuid.UUID("11111111-1111-4111-8111-111111111111")
        self.other_owner_id = uuid.UUID("22222222-2222-4222-8222-222222222222")
        self.demo_owner_id = uuid.UUID("00000000-0000-4000-8000-000000000099")
        self.col_a = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.col_b = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
        self.col_demo = uuid.UUID("00000000-0000-4000-8000-000000000001")
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = Path(self.tmp.name)
        self.state = {"materials": {}, "versions": {}, "chunks": []}
        self.connections: list[_FakeConn] = []
        self.auth_calls: list[tuple] = []

        self.env = patch.dict("os.environ", {
            "PRIVATE_STORAGE_DIR": str(self.storage),
            "PUBLIC_ORIGIN": "http://localhost:8080",
        })
        self.env.start()

        app = create_knowledge_app(store=InMemoryKnowledgeStore(), internal_service_token="svc-tok")
        self.client = TestClient(app)
        self.client.cookies.set("gaplab_session", "sess-token-123")
        self.headers = {"Origin": "http://localhost:8080"}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _connect_factory(self):
        def _connect(_self):
            conn = _FakeConn(self.state)
            self.connections.append(conn)
            return conn
        return _connect

    def _seed_material(
        self,
        *,
        collection_id: uuid.UUID | None = None,
        owner_id: uuid.UUID | None = None,
        name: str = "Resumo.md",
        original_name: str | None = None,
        status: str = "READY",
        versions_count: int = 1,
        write_files: bool = True,
    ) -> tuple[uuid.UUID, list[uuid.UUID]]:
        cid = collection_id or self.col_a
        oid = owner_id or self.owner_id
        mid = uuid.uuid4()
        ver_ids = []
        for idx in range(1, versions_count + 1):
            vid = uuid.uuid4()
            ver_ids.append(vid)
            raw = f"# Secao {idx}\nConteudo da versao {idx} de {name}".encode("utf-8")
            chash = hashlib.sha256(raw).hexdigest()
            if write_files:
                (self.storage / str(vid)).write_bytes(raw)
            self.state["versions"][vid] = {
                "id": vid,
                "material_id": mid,
                "content_hash": chash,
                "status": "READY" if status == "READY" else status,
                "media_type": "text/markdown",
                "embedding_status": "NOT_REQUESTED",
                "pages_without_text": [],
                "version_number": idx,
                "page_count": None,
                "word_count": 7,
                "chunk_count": 2,
                "top_terms": ["Conteudo", "versao"],
                "created_at": datetime.now(timezone.utc),
                "error_code": None,
            }
            self.state["chunks"].extend([
                {"id": uuid.uuid4(), "version_id": vid, "page_or_section": f"Secao {idx}", "content": f"Parte A v{idx}", "chunk_index": 0},
                {"id": uuid.uuid4(), "version_id": vid, "page_or_section": f"Fim {idx}", "content": f"Parte B v{idx}", "chunk_index": 1},
            ])
        self.state["materials"][mid] = {
            "id": mid,
            "collection_id": cid,
            "owner_id": oid,
            "status": status,
            "name": name,
            "original_name": original_name or name,
            "current_version_id": ver_ids[-1],
        }
        return mid, ver_ids

    def _mock_authorize(self, grants: dict[str, uuid.UUID]):
        exp = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")

        def _auth(_study_url, _token, _session, collection_id, action, activity, interaction_id):
            self.auth_calls.append((collection_id, action, activity, interaction_id))
            oid = grants.get(str(collection_id), self.owner_id)
            return {"ownerId": str(oid), "expiresAt": exp}

        return _auth

    def test_migration_005_and_reconcile_scrub_and_accept_original_name(self):
        sql = (Path(__file__).resolve().parents[1] / "migrations" / "005_material_organization.sql").read_text(encoding="utf-8")
        self.assertIn("ADD COLUMN IF NOT EXISTS original_name text", sql)
        self.assertIn("WHERE original_name IS NULL", sql)

        repo = Materials("postgresql://unused", self.storage, self.col_a, self.owner_id)
        with patch.object(Materials, "connect", self._connect_factory()):
            status, created = repo.accept("Aula 01.md", "text/markdown", b"# Ola\nConteudo", uuid.uuid4())
        self.assertEqual(status, 202)
        self.assertNotIn("originalName", created)  # Material schema permanece inalterado
        mid = uuid.UUID(created["materialId"])
        self.assertEqual(self.state["materials"][mid]["original_name"], "Aula 01.md")

        # Simula processamento concluído e renomeação + upload de nova versão: original_name deve ser preservado
        self.state["materials"][mid]["status"] = "READY"
        self.state["versions"][uuid.UUID(created["versionId"])]["status"] = "READY"
        self.state["materials"][mid]["name"] = "Aula 01 - Revisada.md"
        with patch.object(Materials, "connect", self._connect_factory()):
            status2, _ = repo.accept("Aula 01 - Revisada.md", "text/markdown", b"# Ola\nConteudo v2", uuid.uuid4())
        self.assertEqual(status2, 202)
        self.assertEqual(self.state["materials"][mid]["original_name"], "Aula 01.md")

        # Verifica reconcile() limpando name e original_name ao marcar DELETED
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (1,)
        conn.execute.side_effect = [
            MagicMock(fetchone=lambda: (mid, uuid.uuid4())),
            MagicMock(__iter__=lambda _s: iter([])),
            None,
            None,
            MagicMock(fetchall=lambda: []),
            None,
        ]
        reconcile(conn, self.storage)
        delete_updates = [
            c.args[0] for c in conn.execute.call_args_list
            if "UPDATE materials SET status='DELETED'" in c.args[0]
        ]
        self.assertEqual(len(delete_updates), 1)
        self.assertIn("original_name=NULL", delete_updates[0])

    def test_rename_preserves_original_name_and_versions(self):
        mid, ver_ids = self._seed_material(name="Original.md", original_name="Original.md", versions_count=2)
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({str(self.col_a): self.owner_id})),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            res = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/rename",
                json={"name": "  Novo Nome.md  "},
                headers=self.headers,
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["name"], "Novo Nome.md")
        self.assertEqual(body["originalName"], "Original.md")
        self.assertEqual(body["versionNumber"], 2)
        self.assertEqual(self.state["materials"][mid]["original_name"], "Original.md")
        self.assertEqual(len([v for v in self.state["versions"].values() if v["material_id"] == mid]), 2)
        self.assertIn("gaplab_session", res.headers.get("set-cookie", ""))

    def test_rename_rejects_invalid_and_conflicting_names_and_missing_never_confirms_user(self):
        mid, _ = self._seed_material(name="A.md")
        self._seed_material(name="B.md")
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({str(self.col_a): self.owner_id})),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            for bad in ("", "   ", ".", "..", "a/b", "a\\b", "bad\nname", "x" * 256):
                r = self.client.post(
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/rename",
                    json={"name": bad},
                    headers=self.headers,
                )
                self.assertEqual(r.status_code, 400, f"Esperado 400 para {bad!r}")
                self.assertEqual(r.json()["code"], "INVALID_REQUEST")

            dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/rename",
                json={"name": "B.md"},
                headers=self.headers,
            )
            self.assertEqual(dup.status_code, 409)
            self.assertEqual(dup.json()["code"], "CONFLICT")

            self.auth_calls.clear()
            missing = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{uuid.uuid4()}/rename",
                json={"name": "C.md"},
                headers=self.headers,
            )
            self.assertEqual(missing.status_code, 404)
            self.assertEqual([c[2] for c in self.auth_calls], ["BACKGROUND"])

    def test_move_preserves_versions_uses_ordered_locks_and_enforces_quota_and_isolation(self):
        # col_b > col_a, então mover de col_b -> col_a testa ordenação min/max dos locks!
        mid, _ = self._seed_material(collection_id=self.col_b, name="Movido.md", original_name="Orig.md", versions_count=2)
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            res = self.client.post(
                f"/knowledge/v1/collections/{self.col_b}/materials/{mid}/move",
                json={"targetCollectionId": str(self.col_a)},
                headers=self.headers,
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["name"], "Movido.md")
        self.assertEqual(body["originalName"], "Orig.md")
        self.assertEqual(body["versionNumber"], 2)
        self.assertEqual(self.state["materials"][mid]["collection_id"], self.col_a)
        lock_conn = next(c for c in self.connections if c.locks)
        self.assertEqual(lock_conn.locks, [str(self.owner_id)])

        # Mesma coleção -> 400
        with patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({})):
            same = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/move",
                json={"targetCollectionId": str(self.col_a)},
                headers=self.headers,
            )
        self.assertEqual(same.status_code, 400)

        # Cross-user -> 403
        with patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
            str(self.col_a): self.owner_id,
            str(self.col_b): self.other_owner_id,
        })):
            cross = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/move",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
        self.assertEqual(cross.status_code, 403)

        # Demo -> 403
        with patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
            str(self.col_demo): self.demo_owner_id,
            str(self.col_b): self.owner_id,
        })):
            demo_res = self.client.post(
                f"/knowledge/v1/collections/{self.col_demo}/materials/{mid}/move",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
        self.assertEqual(demo_res.status_code, 403)

        # Processando -> 409 NOT_READY
        proc_mid, _ = self._seed_material(collection_id=self.col_b, name="EmProgresso.md", status="PROCESSING")
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            not_ready = self.client.post(
                f"/knowledge/v1/collections/{self.col_b}/materials/{proc_mid}/move",
                json={"targetCollectionId": str(self.col_a)},
                headers=self.headers,
            )
        self.assertEqual(not_ready.status_code, 409)
        self.assertEqual(not_ready.json()["code"], "NOT_READY")

        # Quota 10 ativos em col_a -> 429 QUOTA_EXCEEDED
        for i in range(9):  # Já existe 1 (Movido.md) em col_a
            self._seed_material(collection_id=self.col_a, name=f"Q{i}.md")
        ready_b, _ = self._seed_material(collection_id=self.col_b, name="Extra.md")
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            quota_res = self.client.post(
                f"/knowledge/v1/collections/{self.col_b}/materials/{ready_b}/move",
                json={"targetCollectionId": str(self.col_a)},
                headers=self.headers,
            )
        self.assertEqual(quota_res.status_code, 429)
        self.assertEqual(quota_res.json()["code"], "QUOTA_EXCEEDED")

    def test_duplicate_copies_versions_chunks_and_files_independently_and_rolls_back_on_error(self):
        mid, src_ver_ids = self._seed_material(
            collection_id=self.col_a,
            name="Base.md",
            original_name="OriginalBase.md",
            versions_count=2,
        )
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            res = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual(body["name"], "Cópia de Base.md")
        self.assertEqual(body["originalName"], "OriginalBase.md")
        self.assertEqual(body["versionNumber"], 2)

        new_mid = uuid.UUID(body["materialId"])
        self.assertNotEqual(new_mid, mid)
        new_vers = [v for v in self.state["versions"].values() if v["material_id"] == new_mid]
        self.assertEqual(len(new_vers), 2)

        # Verifica chunks copiados em ordem (chunk_index 0, 1)
        chunk_inserts = [
            rows for conn in self.connections for sql, rows in conn.executemany_calls
            if "INSERT INTO chunks" in sql
        ]
        self.assertEqual(len(chunk_inserts), 2)
        self.assertEqual([r[4] for r in chunk_inserts[0]], [0, 1])

        # Auto-desambiguação na mesma coleção de destino
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            res2 = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
            self.assertEqual(res2.status_code, 201)
            self.assertEqual(res2.json()["name"], "Cópia 2 de Base.md")

            # Nome explícito colidindo -> 409 CONFLICT
            conflict_res = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b), "name": "Cópia de Base.md"},
                headers=self.headers,
            )
            self.assertEqual(conflict_res.status_code, 409)

        # Arquivos físicos independentes: apagar arquivos do original não afeta a cópia
        for svid in src_ver_ids:
            (self.storage / str(svid)).unlink()
        for nver in new_vers:
            self.assertTrue((self.storage / str(nver["id"])).is_file())
            self.assertEqual(conflict_res.json()["code"], "CONFLICT")

        # Rollback cleanup: falha durante cópia deve remover arquivos já gravados da nova cópia
        mid3, src3_vers = self._seed_material(collection_id=self.col_a, name="ParaRollback.md", versions_count=1)
        before_files = set(p.name for p in self.storage.iterdir())
        self.state["fail_on_chunk_read"] = True
        try:
            with (
                patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                    str(self.col_a): self.owner_id,
                    str(self.col_b): self.owner_id,
                })),
                patch.object(Materials, "connect", self._connect_factory()),
            ):
                fail_res = self.client.post(
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid3}/duplicate",
                    json={"targetCollectionId": str(self.col_b)},
                    headers=self.headers,
                )
        finally:
            self.state["fail_on_chunk_read"] = False
        self.assertEqual(fail_res.status_code, 503)
        after_files = set(p.name for p in self.storage.iterdir())
        self.assertEqual(before_files, after_files)

        # Cross-user e demo -> 403
        with patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
            str(self.col_demo): self.demo_owner_id,
            str(self.col_b): self.owner_id,
        })):
            demo_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_demo}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
        self.assertEqual(demo_dup.status_code, 403)

        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.other_owner_id,
                str(self.col_b): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            # Seed um material pertencente ao other_owner_id em col_a para passar da checagem inicial
            other_mid, _ = self._seed_material(collection_id=self.col_a, owner_id=self.other_owner_id, name="Outro.md")
            cross_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{other_mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
        self.assertEqual(cross_dup.status_code, 403)

        # Quota 10 em col_b -> 429 QUOTA_EXCEEDED
        current_b = sum(1 for m in self.state["materials"].values() if m["collection_id"] == self.col_b)
        for i in range(10 - current_b):
            self._seed_material(collection_id=self.col_b, name=f"Cheio{i}.md")
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            quota_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid3}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
        self.assertEqual(quota_dup.status_code, 429)
        self.assertEqual(quota_dup.json()["code"], "QUOTA_EXCEEDED")


if __name__ == "__main__":
    unittest.main()
