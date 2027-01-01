import copy
import hashlib
import os
import tempfile
import threading
import unittest
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import psycopg

from src.api.app import create_knowledge_app
from src.api.materials import Materials, _resolve_copy_name, library_item
from src.db import InMemoryKnowledgeStore, PgKnowledgeStore
from src.worker.jobs import complete, process, reconcile, sweep_files


MATERIAL_V1_ALLOWED_KEYS = {
    "materialId",
    "versionId",
    "name",
    "status",
    "embeddingStatus",
    "coverage",
    "pagesWithoutText",
    "errorCode",
}
MATERIAL_V1_REQUIRED_KEYS = {
    "materialId",
    "versionId",
    "name",
    "status",
    "embeddingStatus",
    "coverage",
    "pagesWithoutText",
}
LIBRARY_ITEM_V1_REQUIRED_KEYS = MATERIAL_V1_REQUIRED_KEYS | {
    "versionNumber",
    "createdAt",
    "mediaType",
    "stats",
    "topTerms",
}
LIBRARY_ITEM_V1_ALLOWED_KEYS = LIBRARY_ITEM_V1_REQUIRED_KEYS | {"errorCode"}


class _FakeCursor:
    def __init__(self, executemany_calls: list, state_ref: dict | None = None):
        self._executemany_calls = executemany_calls
        self._state_ref = state_ref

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
        if self._state_ref is not None and "UPDATE chunks SET chunk_index=%s WHERE id=%s" in " ".join(sql.split()):
            for idx, cid in rows:
                for ch in self._state_ref["chunks"]:
                    if ch["id"] == cid:
                        ch["chunk_index"] = idx


class _FakeConn:
    """Conexão fake transacional em memória com locks por proprietário para testes."""

    def __init__(self, state: dict, owner_locks: dict[str, threading.RLock] | None = None, hook=None):
        self.state = state
        self._owner_locks = owner_locks if owner_locks is not None else {}
        self._hook = hook
        self._held_locks: list[threading.RLock] = []
        self._tx_depth = 0
        self._snapshot = None
        self.locks: list[str] = []
        self.executemany_calls: list[tuple[str, list]] = []
        self.fail_on_chunk_insert = False

    def __enter__(self):
        self._begin()
        return self

    def __exit__(self, exc_type, _exc, _tb):
        self._end(exc_type is not None)
        return False

    @contextmanager
    def transaction(self):
        nested = self._tx_depth > 0
        if not nested:
            self._begin()
        try:
            yield self
        except BaseException:
            if not nested:
                self._end(True)
            raise
        else:
            if not nested:
                self._end(False)

    def _begin(self):
        self._tx_depth += 1
        if self._tx_depth == 1:
            self._snapshot = copy.deepcopy(self.state)

    def _end(self, rollback: bool):
        try:
            if self._tx_depth == 1 and rollback and self._snapshot is not None:
                self.state.clear()
                self.state.update(self._snapshot)
        finally:
            self._tx_depth = max(0, self._tx_depth - 1)
            if self._tx_depth == 0:
                while self._held_locks:
                    self._held_locks.pop().release()
                self._snapshot = None

    def cursor(self, **_kwargs):
        return _FakeCursor(self.executemany_calls, self.state)

    def execute(self, sql: str, params=()):
        norm = " ".join(sql.split())
        if self._hook:
            self._hook(norm, params, self)
        res = MagicMock()
        self.state.setdefault("contents", {})
        self.state.setdefault("idempotency", {})
        self.state.setdefault("outbox", [])

        if norm.startswith("SELECT pg_advisory_xact_lock"):
            key = str(params[0])
            self.locks.append(key)
            lock = self._owner_locks.setdefault(key, threading.RLock())
            lock.acquire()
            self._held_locks.append(lock)
            return res

        if "SELECT request_hash, response_body, source_material_id, target_material_id FROM organization_idempotency" in norm:
            oid, op, key = params
            row = self.state["idempotency"].get((oid, op, key))
            res.fetchone.return_value = copy.deepcopy(row) if row else None
            return res

        if "INSERT INTO organization_idempotency(" in norm:
            oid, op, key, req_hash, status_code, body, src_mid, dst_mid = params
            self.state["idempotency"][(oid, op, key)] = {
                "request_hash": req_hash,
                "status_code": status_code,
                "response_body": copy.deepcopy(body.obj if hasattr(body, "obj") else body),
                "source_material_id": src_mid,
                "target_material_id": dst_mid,
            }
            return res

        if "UPDATE organization_idempotency SET response_body='{}'::jsonb" in norm and "WITH updated AS" not in norm:
            oid, mid1, mid2 = params
            for row in self.state["idempotency"].values():
                if row.get("source_material_id") in (mid1, mid2) or row.get("target_material_id") in (mid1, mid2):
                    row["response_body"] = {}
            return res

        if "WITH updated AS ( UPDATE materials SET status='DELETING' WHERE id=%s ) UPDATE organization_idempotency" in norm:
            mid, oid, m1, m2 = params
            self.state["materials"][mid]["status"] = "DELETING"
            for (row_oid, _op, _k), row in self.state["idempotency"].items():
                if row_oid == oid and (row.get("source_material_id") in (m1, m2) or row.get("target_material_id") in (m1, m2)):
                    row["response_body"] = {}
            return res

        if "SELECT 1 FROM materials WHERE id=%s AND owner_id=%s AND collection_id = ANY(%s) AND status NOT IN ('DELETING','DELETED')" in norm:
            mid, oid, cids = params
            m = self.state["materials"].get(mid)
            ok = m and m["owner_id"] == oid and m["collection_id"] in cids and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = {"1": 1} if ok else None
            return res

        if "SELECT m.owner_id FROM material_versions v JOIN materials m ON m.id = v.material_id WHERE v.id = %s UNION ALL SELECT mc.owner_id FROM material_contents mc WHERE mc.storage_key = %s LIMIT 1" in norm:
            k1, k2 = params
            found_oid = None
            try:
                vid_uuid = uuid.UUID(k1)
            except ValueError:
                vid_uuid = None
            if vid_uuid and vid_uuid in self.state["versions"]:
                v = self.state["versions"][vid_uuid]
                m = self.state["materials"].get(v["material_id"])
                if m:
                    found_oid = m["owner_id"]
            if found_oid is None:
                for mc in self.state["contents"].values():
                    if mc.get("storage_key") == k2:
                        found_oid = mc["owner_id"]
                        break
            res.fetchone.return_value = (found_oid,) if found_oid is not None else None
            return res

        if norm.startswith("WITH locked_v AS"):
            k1, k2 = params
            try:
                vid_uuid = uuid.UUID(k1)
            except ValueError:
                vid_uuid = None
            v = self.state["versions"].get(vid_uuid) if vid_uuid else None
            in_contents = any(mc.get("storage_key") == k2 for mc in self.state["contents"].values())
            if v:
                cid = v.get("content_id")
                mc = self.state["contents"].get(cid) if cid else None
                res.fetchone.return_value = (
                    v["status"],
                    cid,
                    mc.get("storage_key") if mc else None,
                    in_contents,
                    mc is not None,
                    v.get("content_hash"),
                )
            else:
                res.fetchone.return_value = (None, None, None, in_contents, False, None)
            return res

        if "SELECT id, owner_id, current_version_id FROM materials WHERE status='DELETING'" in norm:
            found = next(
                (
                    (m["id"], m["owner_id"], m["current_version_id"])
                    for m in self.state["materials"].values()
                    if m["status"] == "DELETING"
                ),
                None,
            )
            res.fetchone.return_value = found
            return res

        if "SELECT v.id, v.content_id, mc.storage_key FROM material_versions v" in norm:
            mid = params[0]
            rows = []
            for v in self.state["versions"].values():
                if v["material_id"] == mid:
                    cid = v.get("content_id")
                    mc = self.state["contents"].get(cid) if cid else None
                    rows.append((v["id"], cid, mc.get("storage_key") if mc else None))
            res.fetchall.return_value = rows
            return res

        if "DELETE FROM material_versions WHERE material_id=%s" in norm:
            mid = params[0]
            to_del = [vid for vid, v in self.state["versions"].items() if v["material_id"] == mid]
            for vid in to_del:
                self.state["versions"].pop(vid, None)
            self.state["chunks"] = [c for c in self.state["chunks"] if c.get("version_id") not in to_del]
            return res

        if "UPDATE materials SET status='DELETED', name=NULL, original_name=NULL WHERE id=%s" in norm:
            mid = params[0]
            self.state["materials"][mid]["status"] = "DELETED"
            self.state["materials"][mid]["name"] = None
            self.state["materials"][mid]["original_name"] = None
            return res

        if "SELECT 1 FROM material_contents WHERE storage_key=%s LIMIT 1" in norm:
            skey = params[0]
            ok = any(mc.get("storage_key") == skey for mc in self.state["contents"].values())
            res.fetchone.return_value = (1,) if ok else None
            return res

        if "SELECT 1 FROM material_versions WHERE content_id=%s LIMIT 1" in norm:
            cid = params[0]
            ok = any(v.get("content_id") == cid for v in self.state["versions"].values())
            res.fetchone.return_value = (1,) if ok else None
            return res

        if "DELETE FROM material_contents WHERE id=%s RETURNING storage_key" in norm:
            cid = params[0]
            mc = self.state["contents"].pop(cid, None)
            self.state["chunks"] = [c for c in self.state["chunks"] if c.get("content_id") != cid]
            res.fetchone.return_value = (mc.get("storage_key"),) if mc else None
            return res

        if "SELECT v.id, v.media_type, v.content_hash, v.content_id, COALESCE(mc.storage_key, v.id::text) AS storage_key FROM material_versions v" in norm:
            rows = []
            for v in self.state["versions"].values():
                m = self.state["materials"].get(v["material_id"])
                if not m or m["status"] in ("DELETING", "DELETED") or v["status"] != "READY":
                    continue
                cid = v.get("content_id")
                own_chunks = [c for c in self.state["chunks"] if c.get("version_id") == v["id"]]
                active_chunks = own_chunks if own_chunks else [
                    c for c in self.state["chunks"] if cid is not None and c.get("content_id") == cid
                ]
                has_null = any(c.get("chunk_index") is None for c in active_chunks)
                if has_null:
                    mc = self.state["contents"].get(cid) if cid else None
                    rows.append((v["id"], v["media_type"], v["content_hash"], cid, mc["storage_key"] if mc and mc.get("storage_key") else str(v["id"])))
            res.fetchall.return_value = rows[:5]
            return res

        if "SELECT status, content_id FROM material_versions WHERE id=%s FOR UPDATE" in norm:
            vid = params[0]
            v = self.state["versions"].get(vid)
            res.fetchone.return_value = (v["status"], v.get("content_id")) if v else None
            return res

        if "SELECT id, page_or_section, content, chunk_index FROM chunks WHERE (" in norm and "FOR UPDATE" in norm:
            vid, _vid2, _vid3, cid = params
            own_chunks = [c for c in self.state["chunks"] if c.get("version_id") == vid]
            selected = own_chunks if own_chunks else [
                c for c in self.state["chunks"] if c.get("content_id") == cid
            ]
            rows = [
                (c["id"], c["page_or_section"], c["content"], c.get("chunk_index"))
                for c in selected
            ]
            res.fetchall.return_value = rows
            return res

        if "UPDATE material_contents SET page_count=%s, word_count=%s, chunk_count=%s, top_terms=%s WHERE id=%s" in norm:
            pcount, wcount, ccount, tterms, cid = params
            if cid in self.state["contents"]:
                self.state["contents"][cid].update({
                    "page_count": pcount, "word_count": wcount, "chunk_count": ccount, "top_terms": list(tterms),
                })
            return res

        if "UPDATE material_versions SET page_count=%s, word_count=%s, chunk_count=%s, top_terms=%s WHERE content_id=%s OR id=%s" in norm:
            pcount, wcount, ccount, tterms, cid, vid = params
            for v in self.state["versions"].values():
                if v.get("content_id") == cid or v["id"] == vid:
                    v.update({
                        "page_count": pcount, "word_count": wcount, "chunk_count": ccount, "top_terms": list(tterms),
                    })
            return res

        if "UPDATE outbox_events e SET published_at=NULL" in norm:
            return res

        if "INSERT INTO material_contents(" in norm:
            cid, oid, chash, media_type, skey, pwt, pcount, wcount, ccount, tterms = params
            exists = any(
                c["owner_id"] == oid and c["content_hash"] == chash and c["media_type"] == media_type
                for c in self.state["contents"].values()
            )
            if not exists:
                self.state["contents"][cid] = {
                    "id": cid,
                    "owner_id": oid,
                    "content_hash": chash,
                    "media_type": media_type,
                    "storage_key": skey,
                    "pages_without_text": list(pwt),
                    "page_count": pcount,
                    "word_count": wcount,
                    "chunk_count": ccount,
                    "top_terms": list(tterms),
                }
            return res

        if "SELECT id, storage_key FROM material_contents WHERE owner_id=%s AND content_hash=%s AND media_type=%s FOR UPDATE" in norm:
            oid, chash, media_type = params
            found = next(
                (
                    {"id": c["id"], "storage_key": c.get("storage_key")}
                    for c in self.state["contents"].values()
                    if c["owner_id"] == oid and c["content_hash"] == chash and c["media_type"] == media_type
                ),
                None,
            )
            res.fetchone.return_value = found
            return res

        if "UPDATE chunks SET content_id=%s, version_id=NULL WHERE version_id=%s AND content_id IS NULL" in norm:
            if self.fail_on_chunk_insert or self.state.get("fail_on_chunk_read"):
                raise psycopg.OperationalError("Falha simulada ao migrar trechos")
            cid, vid = params
            for ch in self.state["chunks"]:
                if ch.get("version_id") == vid and ch.get("content_id") is None:
                    ch["content_id"] = cid
                    ch["version_id"] = None
            return res

        if "DELETE FROM chunks WHERE version_id=%s AND content_id IS NULL" in norm:
            vid = params[0]
            self.state["chunks"] = [
                ch for ch in self.state["chunks"]
                if not (ch.get("version_id") == vid and ch.get("content_id") is None)
            ]
            return res

        if "UPDATE material_versions SET content_id=%s WHERE id=%s" in norm:
            cid, vid = params
            self.state["versions"][vid]["content_id"] = cid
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
                if self.state.get("fail_on_version_insert"):
                    raise psycopg.OperationalError("Falha simulada ao gravar versão duplicada")
                (
                    vid, mid, content_id, chash, media_type, emb_status, pages_no_text,
                    page_count, word_count, chunk_count, top_terms
                ) = params
                self.state["versions"][vid] = {
                    "id": vid,
                    "material_id": mid,
                    "content_id": content_id,
                    "content_hash": chash,
                    "status": "READY",
                    "media_type": media_type,
                    "embedding_status": emb_status,
                    "pages_without_text": list(pages_no_text),
                    "version_number": 1,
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
                    "content_id": None,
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

        if "SELECT status FROM materials WHERE collection_id=%s AND owner_id=%s AND id=%s AND status<>'DELETED' FOR UPDATE" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] != "DELETED"
            res.fetchone.return_value = {"status": m["status"]} if ok else None
            return res

        if "SELECT status FROM materials WHERE collection_id=%s AND owner_id=%s AND id=%s AND status NOT IN ('DELETING','DELETED')" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = {"status": m["status"]} if ok else None
            return res

        if "SELECT m.id AS material_id, COALESCE(m.original_name, m.name) AS original_name FROM materials m" in norm:
            cid, oid = params
            rows = []
            for m in self.state["materials"].values():
                if m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED"):
                    v = self.state["versions"].get(m["current_version_id"])
                    if v and v["status"] not in ("DELETING", "DELETED"):
                        rows.append((m["id"], m.get("original_name") or m["name"], v["created_at"]))
            rows.sort(key=lambda r: (r[2], str(r[0])), reverse=True)
            res.fetchall.return_value = [
                {"material_id": r[0], "original_name": r[1]} for r in rows
            ]
            return res

        if "SELECT v.media_type FROM materials m LEFT JOIN material_versions v" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            if not ok:
                res.fetchone.return_value = None
            else:
                v = self.state["versions"].get(m["current_version_id"])
                res.fetchone.return_value = {"media_type": v["media_type"] if v else None}
            return res

        if "SELECT m.id, m.name, m.current_version_id, v.media_type FROM materials m" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            if not ok:
                res.fetchone.return_value = None
            else:
                v = self.state["versions"].get(m["current_version_id"])
                res.fetchone.return_value = {
                    "id": mid,
                    "name": m["name"],
                    "current_version_id": m["current_version_id"],
                    "media_type": v["media_type"] if v else None,
                }
            return res

        if "SELECT id, name, status, current_version_id FROM materials WHERE collection_id=%s AND owner_id=%s AND id=%s" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = {
                "id": mid, "name": m["name"], "status": m["status"], "current_version_id": m["current_version_id"]
            } if ok else None
            return res

        if "SELECT 1 FROM material_versions src_v JOIN material_versions dst_v" in norm:
            src_mid, dst_cid = params
            src_hashes = {
                v["content_hash"] for v in self.state["versions"].values()
                if v["material_id"] == src_mid and v["status"] not in ("DELETING", "DELETED")
            }
            dup = any(
                v["content_hash"] in src_hashes
                and v["status"] not in ("DELETING", "DELETED")
                and self.state["materials"][v["material_id"]]["collection_id"] == dst_cid
                and self.state["materials"][v["material_id"]]["status"] not in ("DELETING", "DELETED")
                for v in self.state["versions"].values()
            )
            res.fetchone.return_value = {"1": 1} if dup else None
            return res

        if "SELECT m.id, m.status, v.status AS version_status, v.media_type FROM materials m" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            if not ok:
                res.fetchone.return_value = None
            else:
                v = self.state["versions"].get(m["current_version_id"])
                res.fetchone.return_value = {
                    "id": mid,
                    "status": m["status"],
                    "version_status": v["status"] if v else None,
                    "media_type": v["media_type"] if v else None,
                }
            return res

        if "SELECT m.id, m.name, m.original_name, m.status, m.current_version_id FROM materials m" in norm:
            cid, oid, mid = params
            m = self.state["materials"].get(mid)
            ok = m and m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED")
            res.fetchone.return_value = dict(m) if ok else None
            return res

        if "FROM material_versions WHERE id=%s AND material_id=%s FOR SHARE" in norm:
            vid, mid = params
            v = self.state["versions"].get(vid)
            res.fetchone.return_value = dict(v) if (v and v["material_id"] == mid) else None
            return res

        if "SELECT 1 FROM material_versions v JOIN materials m ON m.id = v.material_id WHERE m.collection_id = %s AND v.content_hash = %s" in norm:
            dst_cid, chash = params
            dup = any(
                v["content_hash"] == chash
                and v["status"] not in ("DELETING", "DELETED")
                and self.state["materials"][v["material_id"]]["collection_id"] == dst_cid
                and self.state["materials"][v["material_id"]]["status"] not in ("DELETING", "DELETED")
                for v in self.state["versions"].values()
            )
            res.fetchone.return_value = {"1": 1} if dup else None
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

        if "SELECT v.material_id, v.id, v.media_type, c.id AS chunk_id, c.page_or_section, c.content FROM materials m" in norm:
            query_text, cid, oid = params
            rows = []
            for m in self.state["materials"].values():
                if m["collection_id"] != cid or m["owner_id"] != oid or m["status"] != "READY":
                    continue
                v = self.state["versions"].get(m["current_version_id"])
                if not v or v["status"] != "READY":
                    continue
                own_chunks = [c for c in self.state["chunks"] if c.get("version_id") == v["id"]]
                active_chunks = own_chunks if own_chunks else [
                    c for c in self.state["chunks"]
                    if v.get("content_id") is not None and c.get("content_id") == v.get("content_id")
                ]
                for c in active_chunks:
                    if query_text.lower() in c["content"].lower():
                        rows.append({
                            "material_id": m["id"],
                            "id": v["id"],
                            "media_type": v["media_type"],
                            "chunk_id": c["id"],
                            "page_or_section": c["page_or_section"],
                            "content": c["content"],
                        })
            res.__iter__ = lambda _s: iter(rows[:20])
            return res

        if "SELECT v.material_id, v.id, v.status, v.media_type, c.id AS chunk_id, c.page_or_section, c.content FROM materials m" in norm:
            chunk_id, cid, oid, mid, vid = params
            m = self.state["materials"].get(mid)
            v = self.state["versions"].get(vid)
            if not m or not v or v["material_id"] != mid or m["collection_id"] != cid or m["owner_id"] != oid or m["status"] in ("DELETING", "DELETED") or v["status"] in ("DELETING", "DELETED"):
                res.fetchone.return_value = None
                return res
            matched = next(
                (
                    c for c in self.state["chunks"]
                    if c["id"] == chunk_id and (
                        (v.get("content_id") is not None and c.get("content_id") == v.get("content_id"))
                        or (c.get("content_id") is None and c.get("version_id") == v["id"])
                    )
                ),
                None,
            )
            res.fetchone.return_value = {
                "material_id": mid,
                "id": vid,
                "status": v["status"],
                "media_type": v["media_type"],
                "chunk_id": matched["id"] if matched else None,
                "page_or_section": matched["page_or_section"] if matched else None,
                "content": matched["content"] if matched else None,
            }
            return res

        if "SELECT v.id, v.material_id, v.status, v.media_type, v.content_id, EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AS has_own_chunks" in norm and "c.id AS chunk_id" in norm:
            chunk_id, cid, oid, mid, vid = params
            m = self.state["materials"].get(mid)
            v = self.state["versions"].get(vid)
            if not m or not v or v["material_id"] != mid or m["collection_id"] != cid or m["owner_id"] != oid or m["status"] in ("DELETING", "DELETED") or v["status"] in ("DELETING", "DELETED"):
                res.fetchone.return_value = None
                return res
            own_chunks = [c for c in self.state["chunks"] if c.get("version_id") == v["id"]]
            has_own = bool(own_chunks)
            active_chunks = own_chunks if has_own else [
                c for c in self.state["chunks"]
                if v.get("content_id") is not None and c.get("content_id") == v.get("content_id")
            ]
            has_unindexed = any(c.get("chunk_index") is None for c in active_chunks)
            matched = next(
                (
                    c for c in self.state["chunks"]
                    if c["id"] == chunk_id and (
                        (v.get("content_id") is not None and c.get("content_id") == v.get("content_id"))
                        or (c.get("content_id") is None and c.get("version_id") == v["id"])
                    )
                ),
                None,
            )
            res.fetchone.return_value = {
                "id": v["id"],
                "material_id": mid,
                "status": v["status"],
                "media_type": v["media_type"],
                "content_id": v.get("content_id"),
                "has_own_chunks": has_own,
                "has_unindexed": has_unindexed,
                "chunk_id": matched["id"] if matched else None,
                "chunk_version_id": matched.get("version_id") if matched else None,
                "chunk_index": matched.get("chunk_index") if matched else None,
                "page_or_section": matched["page_or_section"] if matched else None,
                "content": matched["content"] if matched else None,
            }
            return res

        if "AND chunk_index BETWEEN %s AND %s AND chunk_index <> %s ORDER BY chunk_index ASC" in norm:
            mid, vid, media_type, key_id, low, high, target_idx = params
            field = "content_id" if "WHERE content_id=%s" in norm else "version_id"
            rows = [
                {
                    "material_id": mid,
                    "id": vid,
                    "media_type": media_type,
                    "chunk_id": c["id"],
                    "chunk_index": c.get("chunk_index"),
                    "page_or_section": c["page_or_section"],
                    "content": c["content"],
                }
                for c in self.state["chunks"]
                if c.get(field) == key_id
                and c.get("chunk_index") is not None
                and low <= c.get("chunk_index") <= high
                and c.get("chunk_index") != target_idx
            ]
            rows.sort(key=lambda r: r["chunk_index"])
            res.fetchall.return_value = rows
            return res

        if "SELECT v.id, v.material_id, v.status, v.media_type, v.content_id, EXISTS (" in norm:
            cid, oid, mid, vid = params
            m = self.state["materials"].get(mid)
            v = self.state["versions"].get(vid)
            if not m or not v or v["material_id"] != mid or m["collection_id"] != cid or m["owner_id"] != oid or m["status"] in ("DELETING", "DELETED") or v["status"] in ("DELETING", "DELETED"):
                res.fetchone.return_value = None
                return res
            own_chunks = [c for c in self.state["chunks"] if c.get("version_id") == v["id"]]
            has_own = bool(own_chunks)
            active_chunks = own_chunks if has_own else [
                c for c in self.state["chunks"]
                if v.get("content_id") is not None and c.get("content_id") == v.get("content_id")
            ]
            has_unindexed = any(c.get("chunk_index") is None for c in active_chunks)
            res.fetchone.return_value = {
                "id": v["id"],
                "material_id": mid,
                "status": v["status"],
                "media_type": v["media_type"],
                "content_id": v.get("content_id"),
                "has_own_chunks": has_own,
                "has_unindexed": has_unindexed,
            }
            return res

        if "SELECT COUNT(*) AS total FROM chunks WHERE content_id=%s" in norm:
            cid = params[0]
            res.fetchone.return_value = {"total": sum(1 for c in self.state["chunks"] if c.get("content_id") == cid)}
            return res

        if "SELECT COUNT(*) AS total FROM chunks WHERE version_id=%s" in norm:
            vid = params[0]
            res.fetchone.return_value = {"total": sum(1 for c in self.state["chunks"] if c.get("version_id") == vid)}
            return res

        if "FROM chunks WHERE content_id=%s ORDER BY chunk_index ASC" in norm:
            mid, vid, media_type, cid, limit, offset = params
            rows = [
                {
                    "material_id": mid,
                    "id": vid,
                    "media_type": media_type,
                    "chunk_id": c["id"],
                    "page_or_section": c["page_or_section"],
                    "content": c["content"],
                    "_idx": c.get("chunk_index") or 0,
                }
                for c in self.state["chunks"]
                if c.get("content_id") == cid
            ]
            rows.sort(key=lambda r: r["_idx"])
            res.fetchall.return_value = rows[offset : offset + limit]
            return res

        if "FROM chunks WHERE version_id=%s ORDER BY chunk_index ASC" in norm:
            mid, vid, media_type, qvid, limit, offset = params
            rows = [
                {
                    "material_id": mid,
                    "id": vid,
                    "media_type": media_type,
                    "chunk_id": c["id"],
                    "page_or_section": c["page_or_section"],
                    "content": c["content"],
                    "_idx": c.get("chunk_index") or 0,
                }
                for c in self.state["chunks"]
                if c.get("version_id") == qvid
            ]
            rows.sort(key=lambda r: r["_idx"])
            res.fetchall.return_value = rows[offset : offset + limit]
            return res

        if "SELECT m.name, m.original_name, v.*" in norm:
            def _enrich(m, v):
                mc = self.state["contents"].get(v.get("content_id")) if v.get("content_id") else None
                return {
                    "name": m["name"],
                    "original_name": m["original_name"],
                    "storage_key": mc["storage_key"] if mc else None,
                    **v,
                }

            if "ORDER BY v.created_at DESC, v.id" in norm:
                cid, oid = params
                rows = []
                for m in self.state["materials"].values():
                    if m["collection_id"] == cid and m["owner_id"] == oid and m["status"] not in ("DELETING", "DELETED"):
                        v = self.state["versions"].get(m["current_version_id"])
                        if v and v["status"] not in ("DELETING", "DELETED"):
                            rows.append(_enrich(m, v))
                rows.sort(key=lambda r: (r["created_at"], str(r["id"])), reverse=True)
                res.__iter__ = lambda _s: iter(rows)
                return res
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
                res.fetchone.return_value = _enrich(m, v)
                return res
            if "AND m.id=%s AND v.id=%s" in norm:
                cid, oid, mid, vid = params
                m = self.state["materials"].get(mid)
                v = self.state["versions"].get(vid)
                if not m or not v or v["material_id"] != mid or m["collection_id"] != cid or m["owner_id"] != oid or m["status"] in ("DELETING", "DELETED") or v["status"] in ("DELETING", "DELETED"):
                    res.fetchone.return_value = None
                else:
                    res.fetchone.return_value = _enrich(m, v)
                return res
            if "AND v.id=%s" in norm and "content_hash" not in norm:
                cid, oid, vid = params
                v = self.state["versions"].get(vid)
                m = self.state["materials"].get(v["material_id"]) if v else None
                if not m or m["collection_id"] != cid or m["owner_id"] != oid:
                    res.fetchone.return_value = None
                else:
                    res.fetchone.return_value = _enrich(m, v)
                return res
            if "v.content_hash=%s" in norm:
                cid, oid, chash = params
                found = None
                for v in self.state["versions"].values():
                    m = self.state["materials"][v["material_id"]]
                    if m["collection_id"] == cid and m["owner_id"] == oid and v["content_hash"] == chash and m["status"] not in ("DELETING", "DELETED"):
                        found = _enrich(m, v)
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
        self.state = {"materials": {}, "versions": {}, "chunks": [], "contents": {}, "idempotency": {}}
        self.owner_locks: dict[str, threading.RLock] = {}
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

    def _connect_factory(self, hook=None):
        def _connect(_self):
            conn = _FakeConn(self.state, self.owner_locks, hook=hook)
            self.connections.append(conn)
            return conn
        return _connect

    def _assert_material_v1_schema(self, payload: dict):
        self.assertTrue(MATERIAL_V1_REQUIRED_KEYS.issubset(payload.keys()))
        self.assertTrue(set(payload.keys()).issubset(MATERIAL_V1_ALLOWED_KEYS))
        self.assertNotIn("originalName", payload)
        if payload["status"] == "FAILED":
            self.assertIn("errorCode", payload)
        else:
            self.assertNotIn("errorCode", payload)

    def _assert_library_item_v1_schema(self, payload: dict):
        self.assertTrue(LIBRARY_ITEM_V1_REQUIRED_KEYS.issubset(payload.keys()))
        self.assertTrue(set(payload.keys()).issubset(LIBRARY_ITEM_V1_ALLOWED_KEYS))
        self.assertNotIn("originalName", payload)
        self.assertIsInstance(payload["versionNumber"], int)
        self.assertGreaterEqual(payload["versionNumber"], 1)
        self.assertIn(payload["mediaType"], ("application/pdf", "text/markdown"))
        self.assertIsInstance(payload["stats"], dict)
        self.assertTrue({"wordCount", "chunkCount"}.issubset(payload["stats"].keys()))
        self.assertTrue(set(payload["stats"].keys()).issubset({"wordCount", "chunkCount", "pageCount"}))
        self.assertIsInstance(payload["topTerms"], list)
        if payload["status"] == "FAILED":
            self.assertIn("errorCode", payload)
        else:
            self.assertNotIn("errorCode", payload)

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
        legacy: bool = False,
        chunk_index_null: bool = False,
        raw_content: bytes | None = None,
    ) -> tuple[uuid.UUID, list[uuid.UUID]]:
        cid = collection_id or self.col_a
        oid = owner_id or self.owner_id
        mid = uuid.uuid4()
        ver_ids = []
        for idx in range(1, versions_count + 1):
            vid = uuid.uuid4()
            ver_ids.append(vid)
            raw = raw_content if (raw_content is not None and idx == versions_count) else f"# Secao {idx}\nConteudo da versao {idx} de {name}".encode("utf-8")
            chash = hashlib.sha256(raw).hexdigest()
            if write_files:
                (self.storage / str(vid)).write_bytes(raw)
            content_id = None
            if not legacy:
                content_id = uuid.uuid4()
                self.state["contents"][content_id] = {
                    "id": content_id,
                    "owner_id": oid,
                    "content_hash": chash,
                    "media_type": "text/markdown",
                    "storage_key": str(vid) if write_files else None,
                    "pages_without_text": [],
                    "page_count": None,
                    "word_count": 7,
                    "chunk_count": 2,
                    "top_terms": ["Conteudo", "versao"],
                }
            self.state["versions"][vid] = {
                "id": vid,
                "material_id": mid,
                "content_id": content_id,
                "content_hash": chash,
                "status": "READY" if status == "READY" else status,
                "media_type": "text/markdown",
                "embedding_status": "NOT_REQUESTED",
                "pages_without_text": [],
                "version_number": idx,
                "page_count": None,
                "word_count": 0 if chunk_index_null else 7,
                "chunk_count": 0 if chunk_index_null else 2,
                "top_terms": [] if chunk_index_null else ["Conteudo", "versao"],
                "created_at": datetime.now(timezone.utc),
                "error_code": None,
            }
            if legacy:
                self.state["chunks"].extend([
                    {"id": uuid.uuid4(), "version_id": vid, "content_id": None, "page_or_section": f"Secao {idx}", "content": f"Parte A v{idx}", "chunk_index": None if chunk_index_null else 0},
                    {"id": uuid.uuid4(), "version_id": vid, "content_id": None, "page_or_section": f"Fim {idx}", "content": f"Parte B v{idx}", "chunk_index": None if chunk_index_null else 1},
                ])
            else:
                self.state["chunks"].extend([
                    {"id": uuid.uuid4(), "version_id": None, "content_id": content_id, "page_or_section": f"Secao {idx}", "content": f"Parte A v{idx}", "chunk_index": None if chunk_index_null else 0},
                    {"id": uuid.uuid4(), "version_id": None, "content_id": content_id, "page_or_section": f"Fim {idx}", "content": f"Parte B v{idx}", "chunk_index": None if chunk_index_null else 1},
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

    def test_migrations_005_and_006_incremental_and_reconcile_scrub(self):
        migrations_dir = Path(__file__).resolve().parents[1] / "migrations"
        sql_005 = (migrations_dir / "005_material_organization.sql").read_text(encoding="utf-8")
        sql_006 = (migrations_dir / "006_content_identity_and_idempotency.sql").read_text(encoding="utf-8")

        # 005 restaurada para cd1f184 (somente original_name + backfill)
        self.assertIn("ADD COLUMN IF NOT EXISTS original_name text", sql_005)
        self.assertIn("WHERE original_name IS NULL", sql_005)
        self.assertNotIn("material_contents", sql_005)
        self.assertNotIn("organization_idempotency", sql_005)

        # 006 idempotente com material_contents, chunks.content_id, DROP NOT NULL e organization_idempotency
        self.assertIn("CREATE TABLE IF NOT EXISTS material_contents", sql_006)
        self.assertIn("ALTER TABLE chunks", sql_006)
        self.assertIn("ALTER COLUMN version_id DROP NOT NULL", sql_006)
        self.assertIn("CREATE TABLE IF NOT EXISTS organization_idempotency", sql_006)
        self.assertIn("ADD COLUMN IF NOT EXISTS source_material_id uuid", sql_006)
        self.assertIn("ADD COLUMN IF NOT EXISTS target_material_id uuid", sql_006)
        self.assertIn("UPDATE organization_idempotency", sql_006)
        self.assertIn("WHERE source_material_id IS NULL", sql_006)

        repo = Materials("postgresql://unused", self.storage, self.col_a, self.owner_id)
        with patch.object(Materials, "connect", self._connect_factory()):
            status, created = repo.accept("Aula 01.md", "text/markdown", b"# Ola\nConteudo", uuid.uuid4())
        self.assertEqual(status, 202)
        self._assert_material_v1_schema(created)
        mid = uuid.UUID(created["materialId"])
        self.assertEqual(self.state["materials"][mid]["original_name"], "Aula 01.md")

        self.state["materials"][mid]["status"] = "READY"
        self.state["versions"][uuid.UUID(created["versionId"])]["status"] = "READY"
        self.state["materials"][mid]["name"] = "Aula 01 - Revisada.md"
        with patch.object(Materials, "connect", self._connect_factory()):
            status2, _ = repo.accept("Aula 01 - Revisada.md", "text/markdown", b"# Ola\nConteudo v2", uuid.uuid4())
        self.assertEqual(status2, 202)
        self.assertEqual(self.state["materials"][mid]["original_name"], "Aula 01.md")

        # reconcile() limpa name, original_name e expurga organization_idempotency ao marcar DELETED
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (1,)
        conn.execute.side_effect = [
            MagicMock(fetchone=lambda: (mid, self.owner_id, uuid.uuid4())),  # SELECT materials DELETING
            None,  # pg_advisory_xact_lock
            MagicMock(fetchall=lambda: []),  # SELECT id, content_id FROM material_versions
            None,  # DELETE FROM material_versions
            None,  # UPDATE materials SET status='DELETED'
            None,  # UPDATE organization_idempotency SET response_body='{}'::jsonb
            MagicMock(fetchall=lambda: []),  # legacy_rows
            None,  # UPDATE outbox_events
        ]
        reconcile(conn, self.storage)
        delete_updates = [
            c.args[0] for c in conn.execute.call_args_list
            if "UPDATE materials SET status='DELETED'" in c.args[0]
        ]
        self.assertEqual(len(delete_updates), 1)
        self.assertIn("original_name=NULL", delete_updates[0])
        idem_purges = [
            c.args[0] for c in conn.execute.call_args_list
            if "UPDATE organization_idempotency" in c.args[0]
        ]
        self.assertEqual(len(idem_purges), 1)

    def test_v1_library_and_materials_closed_schemas_without_original_name(self):
        mid, _ = self._seed_material(name="Renomeado.md", original_name="Original.md", versions_count=2)
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({str(self.col_a): self.owner_id})),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            mats_res = self.client.get(f"/knowledge/v1/collections/{self.col_a}/materials")
            lib_res = self.client.get(f"/knowledge/v1/collections/{self.col_a}/library")
            meta_res = self.client.get(f"/knowledge/v1/collections/{self.col_a}/materials/metadata")
        self.assertEqual(mats_res.status_code, 200)
        self.assertEqual(len(mats_res.json()), 1)
        self._assert_material_v1_schema(mats_res.json()[0])

        self.assertEqual(lib_res.status_code, 200)
        self.assertEqual(len(lib_res.json()["items"]), 1)
        self._assert_library_item_v1_schema(lib_res.json()["items"][0])

        self.assertEqual(meta_res.status_code, 200)
        self.assertEqual(
            meta_res.json(),
            {"items": [{"materialId": str(mid), "originalName": "Original.md"}]},
        )

    def test_rename_preserves_original_name_and_versions_and_v1_library_item(self):
        mid, _ = self._seed_material(name="Original.md", original_name="Original.md", versions_count=2)
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({str(self.col_a): self.owner_id})),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            res = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/rename",
                json={"name": "  Novo Nome.md  "},
                headers=self.headers,
            )
            meta_res = self.client.get(
                f"/knowledge/v1/collections/{self.col_a}/materials/metadata",
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self._assert_library_item_v1_schema(body)
        self.assertEqual(body["name"], "Novo Nome.md")
        self.assertEqual(body["versionNumber"], 2)
        self.assertEqual(self.state["materials"][mid]["original_name"], "Original.md")
        self.assertEqual(len([v for v in self.state["versions"].values() if v["material_id"] == mid]), 2)
        self.assertIn("gaplab_session", res.headers.get("set-cookie", ""))

        self.assertEqual(meta_res.status_code, 200)
        self.assertEqual(
            meta_res.json(),
            {"items": [{"materialId": str(mid), "originalName": "Original.md"}]},
        )

    def test_rename_rejects_invalid_and_conflicting_names_and_missing_never_confirms_user(self):
        mid, _ = self._seed_material(name="A.md")
        self._seed_material(name="B.md")
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({str(self.col_a): self.owner_id})),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            for bad in ("", "   ", ".", "..", "a/b", "a\\b", "bad\nname", "x" * 256, "troca.pdf", "semextensao", ".md"):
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
            self.assertEqual(dup.json()["code"], "VERSION_CONFLICT")

            self.auth_calls.clear()
            missing = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{uuid.uuid4()}/rename",
                json={"name": "C.md"},
                headers=self.headers,
            )
            self.assertEqual(missing.status_code, 404)
            self.assertEqual([c[2] for c in self.auth_calls], ["BACKGROUND"])

    def test_move_preserves_versions_uses_owner_lock_and_enforces_quota_and_isolation(self):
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
        self._assert_library_item_v1_schema(body)
        self.assertEqual(body["name"], "Movido.md")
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

    def test_duplicate_copies_only_current_ready_as_v1_sharing_content_and_rolls_back_and_enforces_quotas(self):
        mid, src_ver_ids = self._seed_material(
            collection_id=self.col_a,
            name="Base.md",
            original_name="OriginalBase.md",
            versions_count=2,
        )
        col_c = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
        before_files = set(p.name for p in self.storage.iterdir())
        before_chunks_count = len(self.state["chunks"])

        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
                str(col_c): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            same_col = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_a)},
                headers=self.headers,
            )
            self.assertEqual(same_col.status_code, 400)
            self.assertEqual(same_col.json()["code"], "INVALID_REQUEST")

            bad_ext = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b), "name": "Outro.pdf"},
                headers=self.headers,
            )
            self.assertEqual(bad_ext.status_code, 400)
            self.assertEqual(bad_ext.json()["code"], "INVALID_REQUEST")

            res = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self._assert_library_item_v1_schema(body)
        self.assertEqual(body["name"], "Cópia de Base.md")
        self.assertEqual(body["versionNumber"], 1)

        new_mid = uuid.UUID(body["materialId"])
        self.assertNotEqual(new_mid, mid)
        new_vers = [v for v in self.state["versions"].values() if v["material_id"] == new_mid]
        self.assertEqual(len(new_vers), 1)
        self.assertEqual(new_vers[0]["content_hash"], self.state["versions"][src_ver_ids[-1]]["content_hash"])
        self.assertIsNotNone(new_vers[0]["content_id"])
        self.assertEqual(new_vers[0]["content_id"], self.state["versions"][src_ver_ids[-1]]["content_id"])
        self.assertEqual(set(p.name for p in self.storage.iterdir()), before_files)
        self.assertEqual(len(self.state["chunks"]), before_chunks_count)

        # Rollback completo em falha ao gravar vínculo de versão/conteúdo (incluindo legado e idempotência)
        legacy_mid, _ = self._seed_material(collection_id=self.col_a, name="RollbackLegado.md", legacy=True)
        mats_before = len(self.state["materials"])
        vers_before = len(self.state["versions"])
        contents_before = len(self.state["contents"])
        idem_before = len(self.state["idempotency"])
        self.state["fail_on_version_insert"] = True
        try:
            with (
                patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                    str(self.col_a): self.owner_id,
                    str(self.col_b): self.owner_id,
                })),
                patch.object(Materials, "connect", self._connect_factory()),
            ):
                rb_res = self.client.post(
                    f"/knowledge/v1/collections/{self.col_a}/materials/{legacy_mid}/duplicate",
                    json={"targetCollectionId": str(self.col_b)},
                    headers={**self.headers, "Idempotency-Key": "rb-key"},
                )
        finally:
            self.state["fail_on_version_insert"] = False
        self.assertEqual(rb_res.status_code, 503)
        self.assertEqual(len(self.state["materials"]), mats_before)
        self.assertEqual(len(self.state["versions"]), vers_before)
        self.assertEqual(len(self.state["contents"]), contents_before)
        self.assertEqual(len(self.state["idempotency"]), idem_before)

        # Colisão de content_hash no destino -> 409 VERSION_CONFLICT
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
                str(col_c): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            hash_conflict = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b), "name": "OutroNome.md"},
                headers=self.headers,
            )
            self.assertEqual(hash_conflict.status_code, 409)
            self.assertEqual(hash_conflict.json()["code"], "VERSION_CONFLICT")

        # Versão atual FAILED (mesmo com v1 READY) -> 409 NOT_READY
        failed_vid = uuid.uuid4()
        self.state["versions"][failed_vid] = {
            **self.state["versions"][src_ver_ids[0]],
            "id": failed_vid,
            "version_number": 3,
            "status": "FAILED",
            "content_id": None,
        }
        self.state["materials"][mid]["current_version_id"] = failed_vid
        self.state["materials"][mid]["status"] = "FAILED"
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(col_c): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            not_ready = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(col_c)},
                headers=self.headers,
            )
        self.assertEqual(not_ready.status_code, 409)
        self.assertEqual(not_ready.json()["code"], "NOT_READY")

        # Cross-user privado e demo -> 403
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

        other_mid, _ = self._seed_material(collection_id=self.col_a, owner_id=self.other_owner_id, name="PrivadoOutro.md")
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.other_owner_id,
                str(self.col_b): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            cross_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{other_mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
        self.assertEqual(cross_dup.status_code, 403)

        # Cota de 10 materiais ativos para o proprietário -> 429 QUOTA_EXCEEDED
        active_owner = sum(
            1 for m in self.state["materials"].values()
            if m["owner_id"] == self.owner_id and m["status"] not in ("DELETED", "FAILED")
        )
        for i in range(10 - active_owner):
            self._seed_material(collection_id=self.col_b, name=f"Cota{i}.md")
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(col_c): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            quota_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{legacy_mid}/duplicate",
                json={"targetCollectionId": str(col_c)},
                headers=self.headers,
            )
        self.assertEqual(quota_dup.status_code, 429)
        self.assertEqual(quota_dup.json()["code"], "QUOTA_EXCEEDED")

    def test_duplicate_quota_49_of_50_succeeds_and_50_of_50_fails(self):
        mid, _ = self._seed_material(collection_id=self.col_a, name="Multi.md", versions_count=2)
        # Mantém <= 10 materiais ativos (apenas 2 materiais) enquanto completa 49 versões
        self._seed_material(collection_id=self.col_a, name="Bulk.md", versions_count=47)
        self.assertEqual(len(self.state["versions"]), 49)

        col_c = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
                str(col_c): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            ok_res = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
            self.assertEqual(ok_res.status_code, 201)
            self.assertEqual(len(self.state["versions"]), 50)

            fail_res = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(col_c)},
                headers=self.headers,
            )
            self.assertEqual(fail_res.status_code, 429)
            self.assertEqual(fail_res.json()["code"], "QUOTA_EXCEEDED")

    def test_b1_b3_idempotency_privacy_on_rename_move_duplicate_across_deleting_and_deleted(self):
        mid_ren, _ = self._seed_material(collection_id=self.col_a, name="OrigRen.md")
        mid_mov, _ = self._seed_material(collection_id=self.col_a, name="OrigMov.md")
        mid_dup, _ = self._seed_material(collection_id=self.col_a, name="OrigDup.md")
        mid_dup_src, _ = self._seed_material(collection_id=self.col_a, name="OrigDupSrc.md")
        col_c = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")

        grants = {
            str(self.col_a): self.owner_id,
            str(self.col_b): self.owner_id,
            str(col_c): self.owner_id,
        }

        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize(grants)),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            # 1. Rename com Idempotency-Key -> 200 e replay antes de excluir -> 200
            r_ren = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_ren}/rename",
                json={"name": "SigiloRen.md"},
                headers={**self.headers, "Idempotency-Key": "k-ren"},
            )
            self.assertEqual(r_ren.status_code, 200)
            self.assertEqual(
                self.client.post(
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid_ren}/rename",
                    json={"name": "SigiloRen.md"},
                    headers={**self.headers, "Idempotency-Key": "k-ren"},
                ).status_code,
                200,
            )

            # 2. Move com Idempotency-Key -> 200 e replay antes de excluir -> 200
            r_mov = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_mov}/move",
                json={"targetCollectionId": str(self.col_b)},
                headers={**self.headers, "Idempotency-Key": "k-mov"},
            )
            self.assertEqual(r_mov.status_code, 200)
            self.assertEqual(
                self.client.post(
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid_mov}/move",
                    json={"targetCollectionId": str(self.col_b)},
                    headers={**self.headers, "Idempotency-Key": "k-mov"},
                ).status_code,
                200,
            )

            # 3. Duplicate com Idempotency-Key -> 201 e replay antes de excluir -> 201
            r_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_dup}/duplicate",
                json={"targetCollectionId": str(self.col_b), "name": "SigiloCopia.md"},
                headers={**self.headers, "Idempotency-Key": "k-dup"},
            )
            self.assertEqual(r_dup.status_code, 201)
            dup_copy_id = uuid.UUID(r_dup.json()["materialId"])
            self.assertEqual(
                self.client.post(
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid_dup}/duplicate",
                    json={"targetCollectionId": str(self.col_b), "name": "SigiloCopia.md"},
                    headers={**self.headers, "Idempotency-Key": "k-dup"},
                ).status_code,
                201,
            )

            r_dup_src = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_dup_src}/duplicate",
                json={"targetCollectionId": str(self.col_b), "name": "CopiaDaOrigemExcluida.md"},
                headers={**self.headers, "Idempotency-Key": "k-dup-src"},
            )
            self.assertEqual(r_dup_src.status_code, 201)

            # Excluir os materiais (DELETING): expurga response_body imediatamente!
            self.assertEqual(self.client.delete(f"/knowledge/v1/collections/{self.col_a}/materials/{mid_ren}", headers=self.headers).status_code, 202)
            self.assertEqual(self.client.delete(f"/knowledge/v1/collections/{self.col_b}/materials/{mid_mov}", headers=self.headers).status_code, 202)
            self.assertEqual(self.client.delete(f"/knowledge/v1/collections/{self.col_b}/materials/{dup_copy_id}", headers=self.headers).status_code, 202)
            self.assertEqual(self.client.delete(f"/knowledge/v1/collections/{self.col_a}/materials/{mid_dup_src}", headers=self.headers).status_code, 202)

            for key in ("k-ren", "k-mov", "k-dup", "k-dup-src"):
                op = {"k-ren": "rename", "k-mov": "move", "k-dup": "duplicate", "k-dup-src": "duplicate"}[key]
                self.assertEqual(self.state["idempotency"][(self.owner_id, op, key)]["response_body"], {})

            # Replay em DELETING -> 404 NOT_FOUND sem vazar nomes/stats/topTerms e sem recriar
            mats_snapshot = len(self.state["materials"])
            for url, payload, key, secret_name in (
                (f"/knowledge/v1/collections/{self.col_a}/materials/{mid_ren}/rename", {"name": "SigiloRen.md"}, "k-ren", "SigiloRen.md"),
                (f"/knowledge/v1/collections/{self.col_a}/materials/{mid_mov}/move", {"targetCollectionId": str(self.col_b)}, "k-mov", "OrigMov.md"),
                (f"/knowledge/v1/collections/{self.col_a}/materials/{mid_dup}/duplicate", {"targetCollectionId": str(self.col_b), "name": "SigiloCopia.md"}, "k-dup", "SigiloCopia.md"),
                (f"/knowledge/v1/collections/{self.col_a}/materials/{mid_dup_src}/duplicate", {"targetCollectionId": str(self.col_b), "name": "CopiaDaOrigemExcluida.md"}, "k-dup-src", "CopiaDaOrigemExcluida.md"),
            ):
                rep = self.client.post(url, json=payload, headers={**self.headers, "Idempotency-Key": key})
                self.assertEqual(rep.status_code, 404)
                self.assertEqual(rep.json()["code"], "NOT_FOUND")
                self.assertNotIn(secret_name, rep.text)
                self.assertNotIn("topTerms", rep.text)
                self.assertNotIn("stats", rep.text)
            self.assertEqual(len(self.state["materials"]), mats_snapshot)

            # Reconciliar todos até DELETED
            conn = _FakeConn(self.state, self.owner_locks)
            for _ in range(4):
                reconcile(conn, self.storage)

            # Replay após DELETED -> 404 NOT_FOUND sem vazar dados e sem recriar; payload divergente -> 409 IDEMPOTENCY_CONFLICT
            for url, payload, diff_payload, key, secret_name in (
                (
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid_ren}/rename",
                    {"name": "SigiloRen.md"},
                    {"name": "Outro.md"},
                    "k-ren",
                    "SigiloRen.md",
                ),
                (
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid_mov}/move",
                    {"targetCollectionId": str(self.col_b)},
                    {"targetCollectionId": str(col_c)},
                    "k-mov",
                    "OrigMov.md",
                ),
                (
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid_dup}/duplicate",
                    {"targetCollectionId": str(self.col_b), "name": "SigiloCopia.md"},
                    {"targetCollectionId": str(col_c), "name": "SigiloCopia.md"},
                    "k-dup",
                    "SigiloCopia.md",
                ),
                (
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid_dup_src}/duplicate",
                    {"targetCollectionId": str(self.col_b), "name": "CopiaDaOrigemExcluida.md"},
                    {"targetCollectionId": str(col_c), "name": "CopiaDaOrigemExcluida.md"},
                    "k-dup-src",
                    "CopiaDaOrigemExcluida.md",
                ),
            ):
                rep = self.client.post(url, json=payload, headers={**self.headers, "Idempotency-Key": key})
                self.assertEqual(rep.status_code, 404)
                self.assertNotIn(secret_name, rep.text)
                self.assertNotIn("topTerms", rep.text)
                conflict = self.client.post(url, json=diff_payload, headers={**self.headers, "Idempotency-Key": key})
                self.assertEqual(conflict.status_code, 409)
                self.assertEqual(conflict.json()["code"], "IDEMPOTENCY_CONFLICT")
            self.assertEqual(len(self.state["materials"]), mats_snapshot)

    def test_idempotency_revalidates_after_confirm_authorization_before_returning(self):
        mid, _ = self._seed_material(collection_id=self.col_a, name="RaceDel.md")
        grants = {str(self.col_a): self.owner_id, str(self.col_b): self.owner_id}

        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize(grants)),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            r1 = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/rename",
                json={"name": "RaceRen.md"},
                headers={**self.headers, "Idempotency-Key": "k-race"},
            )
            self.assertEqual(r1.status_code, 200)

        # Na segunda chamada, USER confirm é chamado antes de devolver cached, e durante confirm() o material é marcado DELETING
        def _auth_deletes_on_user(_study_url, _token, _session, collection_id, action, activity, interaction_id):
            self.auth_calls.append((collection_id, action, activity, interaction_id))
            if activity == "USER":
                self.state["materials"][mid]["status"] = "DELETING"
                self.state["idempotency"][(self.owner_id, "rename", "k-race")]["response_body"] = {}
            return {
                "ownerId": str(self.owner_id),
                "expiresAt": (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat().replace("+00:00", "Z"),
            }

        self.auth_calls.clear()
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=_auth_deletes_on_user),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            r2 = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/rename",
                json={"name": "RaceRen.md"},
                headers={**self.headers, "Idempotency-Key": "k-race"},
            )
        self.assertEqual([c[2] for c in self.auth_calls], ["BACKGROUND", "USER"])
        self.assertEqual(r2.status_code, 404)
        self.assertNotIn("RaceRen.md", r2.text)

    def test_idempotency_expected_state_and_move_hash_collision(self):
        mid, _ = self._seed_material(collection_id=self.col_a, name="Idemp.md", versions_count=1)
        col_c = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")

        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize({
                str(self.col_a): self.owner_id,
                str(self.col_b): self.owner_id,
                str(col_c): self.owner_id,
            })),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            stale_ver = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/rename",
                json={"name": "Novo.md", "expectedVersionId": str(uuid.uuid4())},
                headers=self.headers,
            )
            self.assertEqual(stale_ver.status_code, 409)
            self.assertEqual(stale_ver.json()["code"], "VERSION_CONFLICT")

            stale_name = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/rename",
                json={"name": "Novo.md", "expectedName": "Outro.md"},
                headers=self.headers,
            )
            self.assertEqual(stale_name.status_code, 409)
            self.assertEqual(stale_name.json()["code"], "VERSION_CONFLICT")

            r1 = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers={**self.headers, "Idempotency-Key": "dup-key-1"},
            )
            self.assertEqual(r1.status_code, 201)
            mats_after_1 = len(self.state["materials"])

            r2 = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(self.col_b)},
                headers={**self.headers, "Idempotency-Key": "dup-key-1"},
            )
            self.assertEqual(r2.status_code, 201)
            self.assertEqual(r2.json(), r1.json())
            self.assertEqual(len(self.state["materials"]), mats_after_1)

            r3 = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/duplicate",
                json={"targetCollectionId": str(col_c)},
                headers={**self.headers, "Idempotency-Key": "dup-key-1"},
            )
            self.assertEqual(r3.status_code, 409)
            self.assertEqual(r3.json()["code"], "IDEMPOTENCY_CONFLICT")

            move_conflict = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid}/move",
                json={"targetCollectionId": str(self.col_b)},
                headers=self.headers,
            )
            self.assertEqual(move_conflict.status_code, 409)
            self.assertEqual(move_conflict.json()["code"], "VERSION_CONFLICT")

    def test_resolve_copy_name_preserves_extension_on_truncation(self):
        long_name = ("a" * 252) + ".md"
        self.assertEqual(len(long_name), 255)
        copy1 = _resolve_copy_name(long_name, set())
        self.assertLessEqual(len(copy1), 255)
        self.assertTrue(copy1.startswith("Cópia de "))
        self.assertTrue(copy1.endswith(".md"))

        copy2 = _resolve_copy_name(long_name, {copy1})
        self.assertLessEqual(len(copy2), 255)
        self.assertTrue(copy2.startswith("Cópia 2 de "))
        self.assertTrue(copy2.endswith(".md"))

    def test_b2_b3_concurrency_sweep_files_vs_legacy_promotion_and_chunk_index_repair(self):
        raw = b"# Introducao\nTexto legado unico\n# Conclusao\nSegundo trecho unico"
        mid, [vid_orig] = self._seed_material(
            collection_id=self.col_a,
            name="Legado.md",
            legacy=True,
            chunk_index_null=True,
            raw_content=raw,
        )
        # Ajustar os chunks para bater com isolated_extract(raw, "MARKDOWN")
        self.state["chunks"] = [
            {"id": uuid.uuid4(), "version_id": vid_orig, "content_id": None, "page_or_section": "Conclusao", "content": "# Conclusao\nSegundo trecho unico", "chunk_index": None},
            {"id": uuid.uuid4(), "version_id": vid_orig, "content_id": None, "page_or_section": "Introducao", "content": "# Introducao\nTexto legado unico", "chunk_index": None},
        ]

        entered_sweep_lock = threading.Event()
        dup_attempted = threading.Event()
        dup_result: dict = {}

        def _sweep_hook(norm: str, _params, _conn):
            if norm.startswith("WITH locked_v AS"):
                entered_sweep_lock.set()
                dup_attempted.wait(timeout=2.0)

        sweep_conn = _FakeConn(self.state, self.owner_locks, hook=_sweep_hook)

        def _run_duplicate():
            self.assertTrue(entered_sweep_lock.wait(timeout=2.0))
            dup_attempted.set()
            repo = Materials("postgresql://unused", self.storage, self.col_a, self.owner_id)
            with patch.object(Materials, "connect", self._connect_factory()):
                item, _ = repo.duplicate(mid, self.col_b, None, lambda: datetime.now(timezone.utc) + timedelta(minutes=10))
            dup_result["item"] = item

        t = threading.Thread(target=_run_duplicate, daemon=True)
        t.start()
        sweep_files(sweep_conn, self.storage)
        t.join(timeout=5.0)
        self.assertIn("item", dup_result)
        copy_mid = uuid.UUID(dup_result["item"]["materialId"])
        copy_vid = uuid.UUID(dup_result["item"]["versionId"])

        # Arquivo permaneceu íntegro após sweep_files + duplicate concorrente!
        self.assertTrue((self.storage / str(vid_orig)).is_file())
        # Executar sweep_files novamente após promoção -> arquivo continua protegido
        sweep_files(_FakeConn(self.state, self.owner_locks), self.storage)
        self.assertTrue((self.storage / str(vid_orig)).is_file())

        # Download íntegro na origem e na cópia
        repo_a = Materials("postgresql://unused", self.storage, self.col_a, self.owner_id)
        repo_b = Materials("postgresql://unused", self.storage, self.col_b, self.owner_id)
        with patch.object(Materials, "connect", self._connect_factory()):
            self.assertEqual(repo_a.version_file(mid, vid_orig)[2], raw)
            self.assertEqual(repo_b.version_file(copy_mid, copy_vid)[2], raw)

        # Worker repara chunk_index NULL mesmo após promoção (version_id=NULL, content_id preenchido)!
        reconcile(_FakeConn(self.state, self.owner_locks), self.storage)
        self.assertTrue(all(ch["chunk_index"] is not None for ch in self.state["chunks"]))
        with patch.object(Materials, "connect", self._connect_factory()):
            chunks_page = repo_b.version_chunks(copy_mid, copy_vid, 0, 10)
            self.assertEqual(chunks_page["total"], 2)
            self.assertEqual([c["location"]["section"] for c in chunks_page["items"]], ["Introducao", "Conclusao"])
            hits = repo_b.search("Segundo trecho")
            self.assertEqual(len(hits), 1)

        # Excluir origem -> cópia continua com busca, download e arquivo intacto!
        with patch.object(Materials, "connect", self._connect_factory()):
            repo_a.delete(mid, lambda: datetime.now(timezone.utc) + timedelta(minutes=10))
        reconcile(_FakeConn(self.state, self.owner_locks), self.storage)
        sweep_files(_FakeConn(self.state, self.owner_locks), self.storage)
        self.assertTrue((self.storage / str(vid_orig)).is_file())
        with patch.object(Materials, "connect", self._connect_factory()):
            self.assertEqual(repo_b.version_file(copy_mid, copy_vid)[2], raw)
            self.assertEqual(len(repo_b.search("Segundo trecho")), 1)

        # Excluir último vínculo (cópia) -> arquivo removido!
        with patch.object(Materials, "connect", self._connect_factory()):
            repo_b.delete(copy_mid, lambda: datetime.now(timezone.utc) + timedelta(minutes=10))
        reconcile(_FakeConn(self.state, self.owner_locks), self.storage)
        self.assertFalse((self.storage / str(vid_orig)).is_file())

    def test_reconcile_and_sweep_files_preserve_shared_content_until_last_reference(self):
        cid = uuid.uuid4()
        vid_orig = uuid.uuid4()
        mid_orig = uuid.uuid4()
        (self.storage / str(vid_orig)).write_bytes(b"# Titulo\nTexto")

        # 1. Ainda existe outra versão referenciando content_id -> NÃO remove material_contents nem arquivo
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (1,)
        conn.execute.side_effect = [
            MagicMock(fetchone=lambda: (mid_orig, self.owner_id, vid_orig)),  # SELECT DELETING
            None,  # pg_advisory_xact_lock
            MagicMock(fetchall=lambda: [(vid_orig, cid)]),  # SELECT versions
            None,  # DELETE material_versions
            None,  # UPDATE materials DELETED
            None,  # UPDATE organization_idempotency
            MagicMock(fetchone=lambda: (1,)),  # still_referenced = True
            MagicMock(fetchall=lambda: []),  # legacy_rows
            None,  # outbox_events
        ]
        reconcile(conn, self.storage)
        self.assertTrue((self.storage / str(vid_orig)).is_file())

        # 2. Última referência removida -> remove material_contents e apaga arquivo após commit
        conn2 = MagicMock()
        conn2.cursor.return_value.__enter__.return_value.fetchone.return_value = (1,)
        conn2.execute.side_effect = [
            MagicMock(fetchone=lambda: (mid_orig, self.owner_id, vid_orig)),
            None,  # pg_advisory_xact_lock
            MagicMock(fetchall=lambda: [(vid_orig, cid)]),
            None,  # DELETE material_versions
            None,  # UPDATE materials DELETED
            None,  # UPDATE organization_idempotency
            MagicMock(fetchone=lambda: None),  # still_referenced = False
            MagicMock(fetchone=lambda: (str(vid_orig),)),  # DELETE material_contents RETURNING storage_key
            MagicMock(fetchall=lambda: []),  # legacy_rows
            None,  # outbox_events
        ]
        reconcile(conn2, self.storage)
        self.assertFalse((self.storage / str(vid_orig)).is_file())

        # 3. sweep_files preserva READY legado, PENDING, PROCESSING, mc.storage_key e só remove FAILED / redundante / órfão antigo
        legacy_vid = uuid.uuid4()
        pending_vid = uuid.uuid4()
        proc_vid = uuid.uuid4()
        protected_vid = uuid.uuid4()
        failed_vid = uuid.uuid4()
        redundant_vid = uuid.uuid4()
        missing_mc_vid = uuid.uuid4()

        for vid in (legacy_vid, pending_vid, proc_vid, protected_vid, failed_vid, redundant_vid, missing_mc_vid):
            (self.storage / str(vid)).write_bytes(b"dados")

        state = {
            "materials": {
                uuid.uuid4(): {"id": uuid.uuid4(), "owner_id": self.owner_id, "status": "READY"},
            },
            "contents": {
                cid: {"id": cid, "owner_id": self.owner_id, "storage_key": str(protected_vid)},
            },
            "versions": {},
            "chunks": [],
            "idempotency": {},
        }
        m_id = next(iter(state["materials"]))
        state["versions"][legacy_vid] = {"id": legacy_vid, "material_id": m_id, "status": "READY", "content_id": None}
        state["versions"][pending_vid] = {"id": pending_vid, "material_id": m_id, "status": "PENDING", "content_id": None}
        state["versions"][proc_vid] = {"id": proc_vid, "material_id": m_id, "status": "PROCESSING", "content_id": None}
        state["versions"][protected_vid] = {"id": protected_vid, "material_id": m_id, "status": "READY", "content_id": cid}
        state["versions"][failed_vid] = {"id": failed_vid, "material_id": m_id, "status": "FAILED", "content_id": None}
        state["versions"][redundant_vid] = {"id": redundant_vid, "material_id": m_id, "status": "READY", "content_id": cid}
        state["versions"][missing_mc_vid] = {"id": missing_mc_vid, "material_id": m_id, "status": "READY", "content_id": uuid.uuid4()}

        sweep_files(_FakeConn(state, self.owner_locks), self.storage)
        self.assertTrue((self.storage / str(legacy_vid)).is_file())
        self.assertTrue((self.storage / str(pending_vid)).is_file())
        self.assertTrue((self.storage / str(proc_vid)).is_file())
        self.assertTrue((self.storage / str(protected_vid)).is_file())
        self.assertTrue((self.storage / str(missing_mc_vid)).is_file())
        self.assertFalse((self.storage / str(failed_vid)).is_file())
        self.assertFalse((self.storage / str(redundant_vid)).is_file())

    def test_legacy_a_upload_b_duplicate_a_to_c_preserves_a_chunk_uuids_and_lifecycle(self):
        col_c = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
        raw = b"# Introducao\nTexto exclusivo legado\n# Conclusao\nSegundo bloco exclusivo"
        mid_a, [ver_a] = self._seed_material(
            collection_id=self.col_a,
            name="LegadoA.md",
            legacy=True,
            chunk_index_null=True,
            raw_content=raw,
        )
        chunk_a0, chunk_a1 = uuid.uuid4(), uuid.uuid4()
        self.state["chunks"] = [
            ch for ch in self.state["chunks"] if ch.get("version_id") != ver_a
        ] + [
            {"id": chunk_a0, "version_id": ver_a, "content_id": None, "page_or_section": "Introducao", "content": "# Introducao\nTexto exclusivo legado", "chunk_index": 0},
            {"id": chunk_a1, "version_id": ver_a, "content_id": None, "page_or_section": "Conclusao", "content": "# Conclusao\nSegundo bloco exclusivo", "chunk_index": 1},
        ]

        # B criado por upload com o mesmo conteúdo (gera material_contents e trechos compartilhados)
        mid_b, [ver_b] = self._seed_material(
            collection_id=self.col_b,
            name="UploadB.md",
            legacy=False,
            chunk_index_null=False,
            raw_content=raw,
        )
        mc_id = self.state["versions"][ver_b]["content_id"]
        chunk_b0, chunk_b1 = uuid.uuid4(), uuid.uuid4()
        self.state["chunks"] = [
            ch for ch in self.state["chunks"] if ch.get("content_id") != mc_id
        ] + [
            {"id": chunk_b0, "version_id": None, "content_id": mc_id, "page_or_section": "Introducao", "content": "# Introducao\nTexto exclusivo legado", "chunk_index": 0},
            {"id": chunk_b1, "version_id": None, "content_id": mc_id, "page_or_section": "Conclusao", "content": "# Conclusao\nSegundo bloco exclusivo", "chunk_index": 1},
        ]

        grants = {
            str(self.col_a): self.owner_id,
            str(self.col_b): self.owner_id,
            str(col_c): self.owner_id,
        }
        with (
            patch("src.api.app.authorize_collection_via_study", side_effect=self._mock_authorize(grants)),
            patch.object(Materials, "connect", self._connect_factory()),
        ):
            # Antes da duplicação: GET /chunks/{chunk_A0} -> 200
            r_pre = self.client.get(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/versions/{ver_a}/chunks/{chunk_a0}",
                headers=self.headers,
            )
            self.assertEqual(r_pre.status_code, 200)
            self.assertEqual(r_pre.json()["source"]["chunkId"], str(chunk_a0))

            # C = duplicate(A -> col_c)
            r_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/duplicate",
                json={"targetCollectionId": str(col_c), "name": "CopiaC.md"},
                headers=self.headers,
            )
            self.assertEqual(r_dup.status_code, 201)
            mid_c = uuid.UUID(r_dup.json()["materialId"])
            ver_c = uuid.UUID(r_dup.json()["versionId"])

            # A manteve seus trechos próprios intactos (version_id=ver_a, content_id=None) e vinculou content_id
            self.assertEqual(self.state["versions"][ver_a]["content_id"], mc_id)
            a_own_ids = [ch["id"] for ch in self.state["chunks"] if ch.get("version_id") == ver_a]
            self.assertEqual(a_own_ids, [chunk_a0, chunk_a1])

            # Depois da duplicação: GET /chunks/{chunk_A0} -> 200 e GET /chunks/{chunk_C0} -> 200
            r_post_a = self.client.get(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/versions/{ver_a}/chunks/{chunk_a0}",
                headers=self.headers,
            )
            self.assertEqual(r_post_a.status_code, 200)
            self.assertEqual(r_post_a.json()["source"]["chunkId"], str(chunk_a0))

            r_post_c = self.client.get(
                f"/knowledge/v1/collections/{col_c}/materials/{mid_c}/versions/{ver_c}/chunks/{chunk_b0}",
                headers=self.headers,
            )
            self.assertEqual(r_post_c.status_code, 200)
            self.assertEqual(r_post_c.json()["source"]["chunkId"], str(chunk_b0))

            # version_chunks e chunk_context preservam UUIDs originais de A e compartilham B->C sem duplicação
            repo_a = Materials("postgresql://unused", self.storage, self.col_a, self.owner_id)
            repo_b = Materials("postgresql://unused", self.storage, self.col_b, self.owner_id)
            repo_c = Materials("postgresql://unused", self.storage, col_c, self.owner_id)

            a_page = repo_a.version_chunks(mid_a, ver_a, 0, 10)
            self.assertEqual([item["source"]["chunkId"] for item in a_page["items"]], [str(chunk_a0), str(chunk_a1)])
            c_page = repo_c.version_chunks(mid_c, ver_c, 0, 10)
            self.assertEqual([item["source"]["chunkId"] for item in c_page["items"]], [str(chunk_b0), str(chunk_b1)])

            a_ctx = repo_a.chunk_context(mid_a, ver_a, chunk_a0, 1, 1)
            self.assertEqual(a_ctx["target"]["source"]["chunkId"], str(chunk_a0))
            self.assertEqual([h["source"]["chunkId"] for h in a_ctx["after"]], [str(chunk_a1)])

            # Busca nas três coleções sem hits duplicados em A
            hits_a = repo_a.search("Texto exclusivo legado")
            hits_b = repo_b.search("Texto exclusivo legado")
            hits_c = repo_c.search("Texto exclusivo legado")
            self.assertEqual(len(hits_a), 1)
            self.assertEqual(hits_a[0]["source"]["chunkId"], str(chunk_a0))
            self.assertEqual(len(hits_b), 1)
            self.assertEqual(hits_b[0]["source"]["chunkId"], str(chunk_b0))
            self.assertEqual(len(hits_c), 1)
            self.assertEqual(hits_c[0]["source"]["chunkId"], str(chunk_b0))

            # sweep_files nunca remove arquivo único se mc.storage_key for None (não demo-v1)
            saved_key = self.state["contents"][mc_id]["storage_key"]
            self.state["contents"][mc_id]["storage_key"] = None
            sweep_files(_FakeConn(self.state, self.owner_locks), self.storage)
            self.assertTrue((self.storage / str(ver_b)).is_file())
            self.state["contents"][mc_id]["storage_key"] = saved_key

            # Excluir A: remove trechos próprios e arquivo redundante ver_a, preservando B e C
            self.assertEqual(
                self.client.delete(f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}", headers=self.headers).status_code,
                202,
            )
            reconcile(_FakeConn(self.state, self.owner_locks), self.storage)
            self.assertFalse((self.storage / str(ver_a)).is_file())
            self.assertTrue((self.storage / str(ver_b)).is_file())
            self.assertEqual(repo_b.chunk(mid_b, ver_b, chunk_b0)["source"]["chunkId"], str(chunk_b0))
            self.assertEqual(repo_c.chunk(mid_c, ver_c, chunk_b0)["source"]["chunkId"], str(chunk_b0))

            # Excluir B: preserva material_contents, chunks compartilhados e arquivo ver_b para C
            self.assertEqual(
                self.client.delete(f"/knowledge/v1/collections/{self.col_b}/materials/{mid_b}", headers=self.headers).status_code,
                202,
            )
            reconcile(_FakeConn(self.state, self.owner_locks), self.storage)
            self.assertTrue((self.storage / str(ver_b)).is_file())
            self.assertIn(mc_id, self.state["contents"])
            self.assertEqual(repo_c.chunk(mid_c, ver_c, chunk_b0)["source"]["chunkId"], str(chunk_b0))
            self.assertEqual(len(repo_c.search("Texto exclusivo legado")), 1)

            # Excluir C (último vínculo): expurgo lógico e físico completo
            self.assertEqual(
                self.client.delete(f"/knowledge/v1/collections/{col_c}/materials/{mid_c}", headers=self.headers).status_code,
                202,
            )
            reconcile(_FakeConn(self.state, self.owner_locks), self.storage)
            self.assertFalse((self.storage / str(ver_b)).is_file())
            self.assertNotIn(mc_id, self.state["contents"])
            self.assertEqual(self.state["chunks"], [])


@unittest.skipUnless(
    os.environ.get("DATABASE_URL"),
    "DATABASE_URL não configurada para teste de regressão em PostgreSQL real",
)
class MaterialOrganizationPostgresRegressionTests(unittest.TestCase):
    def setUp(self):
        self.db_url = os.environ["DATABASE_URL"]
        self.store = PgKnowledgeStore(self.db_url)
        self.store.apply_migrations()
        self.owner_id = uuid.uuid4()
        self.col_a = uuid.uuid4()
        self.col_b = uuid.uuid4()
        self.col_c = uuid.uuid4()
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = Path(self.tmp.name)
        self.internal_token = "pg-test-internal-token"
        self.env = patch.dict("os.environ", {
            "PRIVATE_STORAGE_DIR": str(self.storage),
            "PUBLIC_ORIGIN": "http://localhost:8080",
        })
        self.env.start()
        app = create_knowledge_app(
            store=self.store,
            internal_service_token=self.internal_token,
            broker_health_fn=lambda: True,
        )
        self.client = TestClient(app)
        self.client.cookies.set("gaplab_session", "pg-sess-token")
        self.headers = {"Origin": "http://localhost:8080"}
        self.svc_headers = {"Authorization": f"Bearer {self.internal_token}"}

    def tearDown(self):
        try:
            with psycopg.connect(self.db_url) as conn:
                conn.execute("DELETE FROM materials WHERE owner_id=%s", (self.owner_id,))
                conn.execute("DELETE FROM material_contents WHERE owner_id=%s", (self.owner_id,))
                conn.execute("DELETE FROM organization_idempotency WHERE owner_id=%s", (self.owner_id,))
        finally:
            self.env.stop()
            self.tmp.cleanup()

    def _auth_owner(self, _study_url, _token, _session, _cid, _action, _activity, _iid):
        exp = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
        return {"ownerId": str(self.owner_id), "expiresAt": exp}

    def _seed_legacy_a(self, conn, raw: bytes, *, with_chunk_index: bool) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
        mid_a = uuid.uuid4()
        ver_a = uuid.uuid4()
        chunk_a0 = uuid.uuid4()
        chunk_a1 = uuid.uuid4()
        digest = hashlib.sha256(raw).hexdigest()
        (self.storage / str(ver_a)).write_bytes(raw)
        conn.execute(
            """
            INSERT INTO materials(id, collection_id, owner_id, status, name, original_name, current_version_id)
            VALUES (%s, %s, %s, 'READY', 'LegadoA.md', 'LegadoA.md', %s)
            """,
            (mid_a, self.col_a, self.owner_id, ver_a),
        )
        conn.execute(
            """
            INSERT INTO material_versions(
                id, material_id, content_id, content_hash, status, media_type, embedding_status,
                version_number, word_count, chunk_count, top_terms
            )
            VALUES (%s, %s, NULL, %s, 'READY', 'text/markdown', 'NOT_REQUESTED', 1, 8, 2, ARRAY['legado','segundo'])
            """,
            (ver_a, mid_a, digest),
        )
        conn.execute(
            """
            INSERT INTO chunks(id, version_id, content_id, chunk_index, page_or_section, content)
            VALUES
                (%s, %s, NULL, %s, 'Introducao', '# Introducao\nTexto exclusivo legado'),
                (%s, %s, NULL, %s, 'Conclusao', '# Conclusao\nSegundo bloco exclusivo')
            """,
            (chunk_a0, ver_a, 0 if with_chunk_index else None, chunk_a1, ver_a, 1 if with_chunk_index else None),
        )
        return mid_a, ver_a, chunk_a0, chunk_a1

    def test_pg_legacy_a_upload_b_duplicate_a_to_c_preserves_uuids_and_lifecycle(self):
        raw = b"# Introducao\nTexto exclusivo legado\n# Conclusao\nSegundo bloco exclusivo"
        with psycopg.connect(self.db_url) as conn:
            mid_a, ver_a, chunk_a0, chunk_a1 = self._seed_legacy_a(conn, raw, with_chunk_index=True)

        with patch("src.api.app.authorize_collection_via_study", side_effect=self._auth_owner):
            # 1. GET /chunks/{chunk_A} -> 200 antes da duplicação
            r_pre = self.client.get(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/versions/{ver_a}/chunks/{chunk_a0}",
                headers=self.headers,
            )
            self.assertEqual(r_pre.status_code, 200)
            self.assertEqual(r_pre.json()["source"]["chunkId"], str(chunk_a0))

            # 2. Upload de B com o mesmo conteúdo + processamento pelo worker
            r_up = self.client.post(
                f"/knowledge/v1/collections/{self.col_b}/materials",
                files={"file": ("UploadB.md", raw, "text/markdown")},
                headers=self.headers,
            )
            self.assertEqual(r_up.status_code, 202)
            mid_b = uuid.UUID(r_up.json()["materialId"])
            ver_b = uuid.UUID(r_up.json()["versionId"])

            with psycopg.connect(self.db_url) as conn:
                outbox_row = conn.execute(
                    "SELECT payload FROM outbox_events WHERE type='ProcessDocument.v1' AND payload->'payload'->>'versionId'=%s",
                    (str(ver_b),),
                ).fetchone()
                self.assertIsNotNone(outbox_row)
                self.assertTrue(process(conn, self.storage, outbox_row[0]))
                b_chunks = conn.execute(
                    """
                    SELECT c.id, v.content_id FROM chunks c
                    JOIN material_versions v ON v.content_id = c.content_id
                    WHERE v.id = %s
                    ORDER BY c.chunk_index ASC
                    """,
                    (ver_b,),
                ).fetchall()
                self.assertEqual(len(b_chunks), 2)
                chunk_b0, mc_id = b_chunks[0][0], b_chunks[0][1]

            # 3. Duplicar A -> C
            r_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/duplicate",
                json={"targetCollectionId": str(self.col_c), "name": "CopiaC.md"},
                headers=self.headers,
            )
            self.assertEqual(r_dup.status_code, 201)
            mid_c = uuid.UUID(r_dup.json()["materialId"])
            ver_c = uuid.UUID(r_dup.json()["versionId"])

            with psycopg.connect(self.db_url) as conn:
                a_ver_row = conn.execute(
                    "SELECT content_id FROM material_versions WHERE id=%s",
                    (ver_a,),
                ).fetchone()
                self.assertEqual(a_ver_row[0], mc_id)
                a_own = conn.execute(
                    "SELECT id, content_id FROM chunks WHERE version_id=%s ORDER BY chunk_index ASC",
                    (ver_a,),
                ).fetchall()
                self.assertEqual(a_own, [(chunk_a0, None), (chunk_a1, None)])
                c_own = conn.execute(
                    "SELECT id FROM chunks WHERE version_id=%s",
                    (ver_c,),
                ).fetchall()
                self.assertEqual(c_own, [])

            # 4. GET /chunks/{chunk_A} -> 200 depois da duplicação e GET /chunks/{chunk_C} -> 200
            r_post_a = self.client.get(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/versions/{ver_a}/chunks/{chunk_a0}",
                headers=self.headers,
            )
            self.assertEqual(r_post_a.status_code, 200)
            self.assertEqual(r_post_a.json()["source"]["chunkId"], str(chunk_a0))

            r_post_c = self.client.get(
                f"/knowledge/v1/collections/{self.col_c}/materials/{mid_c}/versions/{ver_c}/chunks/{chunk_b0}",
                headers=self.headers,
            )
            self.assertEqual(r_post_c.status_code, 200)
            self.assertEqual(r_post_c.json()["source"]["chunkId"], str(chunk_b0))

            # Listagem de chunks, context e validateSource para A, B e C
            r_list_a = self.client.get(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/versions/{ver_a}/chunks",
                headers=self.headers,
            )
            self.assertEqual(r_list_a.status_code, 200)
            self.assertEqual(
                [item["source"]["chunkId"] for item in r_list_a.json()["items"]],
                [str(chunk_a0), str(chunk_a1)],
            )

            r_ctx_a = self.client.get(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/versions/{ver_a}/chunks/{chunk_a0}/context",
                headers=self.headers,
            )
            self.assertEqual(r_ctx_a.status_code, 200)
            self.assertEqual(r_ctx_a.json()["target"]["source"]["chunkId"], str(chunk_a0))
            self.assertEqual([h["source"]["chunkId"] for h in r_ctx_a.json()["after"]], [str(chunk_a1)])

            for col, mid, vid, cid in (
                (self.col_a, mid_a, ver_a, chunk_a0),
                (self.col_b, mid_b, ver_b, chunk_b0),
                (self.col_c, mid_c, ver_c, chunk_b0),
            ):
                val = self.client.post(
                    f"/knowledge/v1/internal/collections/{col}/sources/validate",
                    headers=self.svc_headers,
                    json={"materialId": str(mid), "versionId": str(vid), "chunkId": str(cid)},
                )
                self.assertEqual(val.status_code, 204)

            # 5. Busca funcional nas três coleções sem duplicados em A
            for col, expected_cid in (
                (self.col_a, str(chunk_a0)),
                (self.col_b, str(chunk_b0)),
                (self.col_c, str(chunk_b0)),
            ):
                s = self.client.post(
                    f"/knowledge/v1/collections/{col}/search",
                    json={"query": "Texto exclusivo legado", "mode": "LEXICAL"},
                    headers=self.headers,
                )
                self.assertEqual(s.status_code, 200)
                hits = s.json()["results"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["source"]["chunkId"], expected_cid)

            # 6. Exclusão de A sem afetar B e C
            self.assertEqual(
                self.client.delete(
                    f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}",
                    headers=self.headers,
                ).status_code,
                202,
            )
            with psycopg.connect(self.db_url) as conn:
                reconcile(conn, self.storage)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks WHERE version_id=%s", (ver_a,)).fetchone()[0], 0)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks WHERE content_id=%s", (mc_id,)).fetchone()[0], 2)
            self.assertFalse((self.storage / str(ver_a)).is_file())
            self.assertTrue((self.storage / str(ver_b)).is_file())

            for col, mid, vid in ((self.col_b, mid_b, ver_b), (self.col_c, mid_c, ver_c)):
                self.assertEqual(
                    self.client.get(
                        f"/knowledge/v1/collections/{col}/materials/{mid}/versions/{vid}/chunks/{chunk_b0}",
                        headers=self.headers,
                    ).status_code,
                    200,
                )
                s = self.client.post(
                    f"/knowledge/v1/collections/{col}/search",
                    json={"query": "Segundo bloco exclusivo", "mode": "LEXICAL"},
                    headers=self.headers,
                )
                self.assertEqual(s.status_code, 200)
                self.assertEqual(len(s.json()["results"]), 1)

            # 7. Exclusão de B sem afetar C
            self.assertEqual(
                self.client.delete(
                    f"/knowledge/v1/collections/{self.col_b}/materials/{mid_b}",
                    headers=self.headers,
                ).status_code,
                202,
            )
            with psycopg.connect(self.db_url) as conn:
                reconcile(conn, self.storage)
                self.assertIsNotNone(conn.execute("SELECT 1 FROM material_contents WHERE id=%s", (mc_id,)).fetchone())
            self.assertTrue((self.storage / str(ver_b)).is_file())
            self.assertEqual(
                self.client.get(
                    f"/knowledge/v1/collections/{self.col_c}/materials/{mid_c}/versions/{ver_c}/chunks/{chunk_b0}",
                    headers=self.headers,
                ).status_code,
                200,
            )
            dl_c = self.client.get(
                f"/knowledge/v1/collections/{self.col_c}/materials/{mid_c}/versions/{ver_c}/file",
                headers=self.headers,
            )
            self.assertEqual(dl_c.status_code, 200)
            self.assertEqual(dl_c.content, raw)

            # 8. Exclusão de C -> expurgo físico e lógico completo
            self.assertEqual(
                self.client.delete(
                    f"/knowledge/v1/collections/{self.col_c}/materials/{mid_c}",
                    headers=self.headers,
                ).status_code,
                202,
            )
            with psycopg.connect(self.db_url) as conn:
                reconcile(conn, self.storage)
                self.assertIsNone(conn.execute("SELECT 1 FROM material_contents WHERE id=%s", (mc_id,)).fetchone())
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks WHERE content_id=%s", (mc_id,)).fetchone()[0], 0)
            self.assertFalse((self.storage / str(ver_b)).is_file())

    def test_pg_reconcile_repairs_legacy_chunk_index_after_b_and_c_preserving_uuids(self):
        raw = b"# Introducao\nTexto exclusivo legado\n# Conclusao\nSegundo bloco exclusivo"
        with psycopg.connect(self.db_url) as conn:
            mid_a, ver_a, chunk_a0, chunk_a1 = self._seed_legacy_a(conn, raw, with_chunk_index=False)

        with patch("src.api.app.authorize_collection_via_study", side_effect=self._auth_owner):
            r_up = self.client.post(
                f"/knowledge/v1/collections/{self.col_b}/materials",
                files={"file": ("UploadB.md", raw, "text/markdown")},
                headers=self.headers,
            )
            self.assertEqual(r_up.status_code, 202)
            ver_b = uuid.UUID(r_up.json()["versionId"])
            with psycopg.connect(self.db_url) as conn:
                outbox_row = conn.execute(
                    "SELECT payload FROM outbox_events WHERE type='ProcessDocument.v1' AND payload->'payload'->>'versionId'=%s",
                    (str(ver_b),),
                ).fetchone()
                self.assertTrue(process(conn, self.storage, outbox_row[0]))

            r_dup = self.client.post(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/duplicate",
                json={"targetCollectionId": str(self.col_c), "name": "CopiaC.md"},
                headers=self.headers,
            )
            self.assertEqual(r_dup.status_code, 201)

            with psycopg.connect(self.db_url) as conn:
                reconcile(conn, self.storage)
                repaired = conn.execute(
                    "SELECT id, chunk_index FROM chunks WHERE version_id=%s ORDER BY chunk_index ASC",
                    (ver_a,),
                ).fetchall()
                self.assertEqual(repaired, [(chunk_a0, 0), (chunk_a1, 1)])

            r_list_a = self.client.get(
                f"/knowledge/v1/collections/{self.col_a}/materials/{mid_a}/versions/{ver_a}/chunks",
                headers=self.headers,
            )
            self.assertEqual(r_list_a.status_code, 200)
            self.assertEqual(
                [item["source"]["chunkId"] for item in r_list_a.json()["items"]],
                [str(chunk_a0), str(chunk_a1)],
            )


if __name__ == "__main__":
    unittest.main()
