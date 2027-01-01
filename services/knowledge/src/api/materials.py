"""Persistência e leitura de materiais no escopo autorizado pelo Study."""
import hashlib
import json
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.events import enqueue


class Missing(Exception):
    """Material inexistente, em exclusão ou fora do escopo."""


class Quota(Exception):
    pass


class NotReady(Exception):
    pass


class VersionConflict(Exception):
    pass


class IdempotencyConflict(Exception):
    pass


class InvalidRequest(Exception):
    pass


def store_file(directory: Path, version_id: uuid.UUID, data: bytes) -> None:
    """O worker reconcilia arquivos órfãos se o COMMIT falhar depois do rename."""
    directory.mkdir(mode=0o700, exist_ok=True, parents=True)
    target = directory / str(version_id)
    temporary = target.with_suffix(".tmp")
    with temporary.open("xb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    temporary.replace(target)
    if hasattr(os, "O_DIRECTORY"):
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def material(row: dict) -> dict:
    if not row:
        raise Missing
    gaps = row["pages_without_text"]
    return {
        "materialId": str(row["material_id"]),
        "versionId": str(row["id"]),
        "name": row["name"],
        "status": row["status"],
        "embeddingStatus": row["embedding_status"],
        "coverage": ("PARTIAL" if gaps else "FULL") if row["status"] == "READY" else "UNKNOWN",
        "pagesWithoutText": gaps,
        **({"errorCode": row["error_code"]} if row["status"] == "FAILED" else {}),
    }


def hit(row: dict) -> dict:
    label = row["page_or_section"]
    return {
        "source": {"materialId": str(row["material_id"]), "versionId": str(row["id"]),
                   "chunkId": str(row["chunk_id"])},
        "location": {"page": int(label)} if row["media_type"] == "application/pdf" else {"section": label},
        "text": row["content"],
    }


def _utc_iso(value) -> str:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return str(value)


def library_item(row: dict) -> dict:
    base = material(row)
    stats = {
        "wordCount": row.get("word_count") or 0,
        "chunkCount": row.get("chunk_count") or 0,
    }
    if row.get("page_count") is not None:
        stats["pageCount"] = row["page_count"]
    return {
        **base,
        "versionNumber": row["version_number"] if row.get("version_number") is not None else 1,
        "createdAt": _utc_iso(row["created_at"]),
        "mediaType": row["media_type"],
        "stats": stats,
        "topTerms": list(row.get("top_terms") or []),
    }


def validate_extension_for_media_type(name: str, media_type: str | None) -> None:
    if not media_type:
        return
    lower = name.lower()
    if media_type == "application/pdf":
        ok = lower.endswith(".pdf") and len(name) > 4
    elif media_type == "text/markdown":
        ok = (lower.endswith(".md") and len(name) > 3) or (lower.endswith(".markdown") and len(name) > 9)
    else:
        ok = False
    if not ok:
        raise InvalidRequest("O nome deve preservar a extensão real do arquivo (.pdf ou .md).")


def _request_hash(operation: str, payload: dict) -> str:
    canonical = json.dumps({"operation": operation, **payload}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


_VISIBLE = """
    FROM materials m
    JOIN material_versions v ON v.material_id = m.id
    LEFT JOIN material_contents mc ON mc.id = v.content_id
    WHERE m.collection_id = %s AND m.owner_id = %s
      AND m.status NOT IN ('DELETING','DELETED')
      AND v.status NOT IN ('DELETING','DELETED')
"""
_VERSIONS = "SELECT m.name, m.original_name, v.*, mc.storage_key " + _VISIBLE


@dataclass(frozen=True)
class Materials:
    database_url: str
    storage: Path
    collection_id: uuid.UUID
    owner_id: uuid.UUID

    @property
    def scope(self):
        return self.collection_id, self.owner_id

    def connect(self):
        return psycopg.connect(self.database_url, row_factory=dict_row, connect_timeout=3)

    def current(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(_VERSIONS + """
                AND v.id=m.current_version_id ORDER BY v.created_at DESC, v.id
            """, self.scope)
            return [material(row) for row in rows]

    def library(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(_VERSIONS + """
                AND v.id=m.current_version_id ORDER BY v.created_at DESC, v.id
            """, self.scope)
            return [library_item(row) for row in rows]

    def list_metadata(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("""
                SELECT m.id AS material_id, COALESCE(m.original_name, m.name) AS original_name
                FROM materials m
                JOIN material_versions v ON v.id=m.current_version_id AND v.material_id=m.id
                WHERE m.collection_id=%s AND m.owner_id=%s
                  AND m.status NOT IN ('DELETING','DELETED')
                  AND v.status NOT IN ('DELETING','DELETED')
                ORDER BY v.created_at DESC, v.id
            """, self.scope).fetchall()
            return [
                {"materialId": str(row["material_id"]), "originalName": row["original_name"]}
                for row in rows
            ]

    def status(self, material_id: uuid.UUID, version_id: uuid.UUID) -> dict:
        with self.connect() as conn:
            return material(conn.execute(
                _VERSIONS + " AND m.id=%s AND v.id=%s",
                (*self.scope, material_id, version_id),
            ).fetchone())

    def accept(self, name: str, media_type: str, data: bytes, correlation_id: uuid.UUID) -> tuple[int, dict]:
        digest = hashlib.sha256(data).hexdigest()
        with self.connect() as conn:
            # Serializar a reserva e a deduplicação entre todas as coleções do proprietário.
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(self.owner_id),))
            duplicate = conn.execute(_VERSIONS + " AND v.content_hash=%s FOR SHARE OF m",
                                     (*self.scope, digest)).fetchone()
            if duplicate:
                return 200, material(duplicate)
            existing = conn.execute("""
                SELECT id, status FROM materials WHERE collection_id=%s AND owner_id=%s
                    AND name=%s AND status <> 'DELETED' FOR UPDATE
            """, (*self.scope, name)).fetchone()
            counts = conn.execute("""
                SELECT count(*) FILTER (WHERE status<>'FAILED') AS active,
                       bool_or(status IN ('PENDING','PROCESSING')) AS busy,
                       (SELECT count(*) FROM material_versions v JOIN materials m ON m.id=v.material_id
                        WHERE m.owner_id=%s AND m.status<>'DELETED' AND v.status<>'FAILED') AS versions
                FROM materials WHERE owner_id=%s AND status<>'DELETED'
            """, (self.owner_id, self.owner_id)).fetchone()
            if counts["busy"] or (existing and existing["status"] == "DELETING"):
                raise Quota("Aguarde o processamento ou a exclusão em andamento.")
            if counts["active"] >= 10 and (not existing or existing["status"] == "FAILED"):
                raise Quota("Limite de dez materiais ativos. Exclua um material antes de continuar.")
            if counts["versions"] >= 50:
                raise Quota("Limite de cinquenta versões armazenadas. Exclua um material para continuar.")
            version_id = uuid.uuid4()
            if existing:
                material_id = existing["id"]
            else:
                material_id = uuid.uuid4()
                conn.execute("""
                    INSERT INTO materials(id,collection_id,owner_id,name,original_name) VALUES(%s,%s,%s,%s,%s)
                """, (material_id, *self.scope, name, name))
            store_file(self.storage, version_id, data)
            next_ver = conn.execute(
                "SELECT COALESCE(MAX(version_number), 0) + 1 AS next_ver FROM material_versions WHERE material_id=%s",
                (material_id,),
            ).fetchone()["next_ver"]
            conn.execute("""
                INSERT INTO material_versions(id,material_id,content_hash,media_type,version_number)
                VALUES (%s,%s,%s,%s,%s)
            """, (version_id, material_id, digest, media_type, next_ver))
            conn.execute("UPDATE materials SET status='PENDING',current_version_id=%s WHERE id=%s",
                         (version_id, material_id))
            enqueue(conn, "ProcessDocument.v1", material_id, version_id, correlation_id)
            row = conn.execute(_VERSIONS + " AND v.id=%s", (*self.scope, version_id)).fetchone()
            return 202, material(row)

    def delete(self, material_id: uuid.UUID, confirm: Callable[[], datetime]) -> datetime:
        with self.connect() as conn:
            # O vínculo permanece estável até a confirmação do Study e o commit.
            row = conn.execute("""
                SELECT status FROM materials
                WHERE collection_id=%s AND owner_id=%s AND id=%s AND status<>'DELETED'
                FOR UPDATE
            """, (*self.scope, material_id)).fetchone()
            if not row:
                raise Missing
            expires = confirm()
            if row["status"] != "DELETING":
                conn.execute("""
                    WITH updated AS (
                        UPDATE materials SET status='DELETING' WHERE id=%s
                    )
                    UPDATE organization_idempotency
                    SET response_body='{}'::jsonb
                    WHERE owner_id=%s AND (source_material_id=%s OR target_material_id=%s)
                """, (material_id, self.owner_id, material_id, material_id))
            return expires

    def search(self, query: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("""
                SELECT v.material_id, v.id, v.media_type, c.id AS chunk_id, c.page_or_section, c.content
                FROM materials m JOIN material_versions v ON v.material_id=m.id AND v.id=m.current_version_id
                JOIN chunks c ON (
                    (EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AND c.version_id=v.id)
                    OR (NOT EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AND c.content_id=v.content_id)
                )
                CROSS JOIN plainto_tsquery('portuguese',%s) q
                WHERE m.collection_id=%s AND m.owner_id=%s AND m.status='READY' AND v.status='READY'
                    AND c.fts @@ q
                ORDER BY ts_rank_cd(c.fts,q) DESC, c.id LIMIT 20
            """, (query, *self.scope))
            return [hit(row) for row in rows]

    def chunk(self, material_id: uuid.UUID, version_id: uuid.UUID, chunk_id: uuid.UUID) -> dict:
        with self.connect() as conn:
            row = conn.execute("""
                SELECT v.material_id, v.id, v.status, v.media_type, c.id AS chunk_id, c.page_or_section, c.content
                FROM materials m JOIN material_versions v ON v.material_id=m.id
                LEFT JOIN chunks c ON c.id=%s AND (c.content_id=v.content_id OR (c.content_id IS NULL AND c.version_id=v.id))
                WHERE m.collection_id=%s AND m.owner_id=%s AND m.id=%s AND v.id=%s
                  AND m.status NOT IN ('DELETING','DELETED') AND v.status NOT IN ('DELETING','DELETED')
            """, (chunk_id, *self.scope, material_id, version_id)).fetchone()
            if not row:
                raise Missing
            if row["status"] != "READY":
                raise NotReady
            if not row["chunk_id"]:
                raise Missing
            return hit(row)

    def version_file(self, material_id: uuid.UUID, version_id: uuid.UUID, *, read_content: bool = True) -> tuple[str, str, bytes]:
        with self.connect() as conn:
            row = conn.execute(
                _VERSIONS + " AND m.id=%s AND v.id=%s",
                (*self.scope, material_id, version_id),
            ).fetchone()
            if not row:
                raise Missing
            if row["status"] != "READY":
                raise NotReady
            storage_key = row.get("storage_key") or str(version_id)
            file_path = self.storage / storage_key
            if file_path.is_file():
                data = file_path.read_bytes()
                if row["content_hash"] != "demo-v1" and hashlib.sha256(data).hexdigest() != row["content_hash"]:
                    raise Missing
                return row["name"], row["media_type"], data if read_content else b""
            if row["media_type"] == "text/markdown" and row["content_hash"] == "demo-v1":
                chunks = conn.execute("""
                    SELECT page_or_section, content
                    FROM chunks
                    WHERE version_id=%s
                    ORDER BY chunk_index ASC NULLS LAST, page_or_section ASC
                """, (version_id,)).fetchall()
                if not chunks and row.get("content_id") is not None:
                    chunks = conn.execute("""
                        SELECT page_or_section, content
                        FROM chunks
                        WHERE content_id=%s
                        ORDER BY chunk_index ASC NULLS LAST, page_or_section ASC
                    """, (row["content_id"],)).fetchall()
                if not chunks:
                    raise Missing
                if not read_content:
                    return row["name"], row["media_type"], b""
                markdown = "\n\n".join(f"# {c['page_or_section']}\n\n{c['content']}" for c in chunks)
                return row["name"], row["media_type"], markdown.encode("utf-8")
            raise Missing

    def version_chunks(self, material_id: uuid.UUID, version_id: uuid.UUID, offset: int, limit: int) -> dict:
        with self.connect() as conn:
            ver = conn.execute("""
                SELECT v.id, v.material_id, v.status, v.media_type, v.content_id,
                       EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AS has_own_chunks,
                       EXISTS (
                           SELECT 1 FROM chunks c
                           WHERE (
                               (EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AND c.version_id=v.id)
                               OR (NOT EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AND c.content_id=v.content_id)
                           )
                             AND c.chunk_index IS NULL
                       ) AS has_unindexed
                FROM materials m JOIN material_versions v ON v.material_id=m.id
                WHERE m.collection_id=%s AND m.owner_id=%s AND m.id=%s AND v.id=%s
                  AND m.status NOT IN ('DELETING','DELETED') AND v.status NOT IN ('DELETING','DELETED')
            """, (*self.scope, material_id, version_id)).fetchone()
            if not ver:
                raise Missing
            if ver["status"] != "READY" or ver["has_unindexed"]:
                raise NotReady
            if not ver.get("has_own_chunks") and ver.get("content_id") is not None:
                total = conn.execute(
                    "SELECT COUNT(*) AS total FROM chunks WHERE content_id=%s",
                    (ver["content_id"],),
                ).fetchone()["total"]
                rows = conn.execute("""
                    SELECT %s::uuid AS material_id, %s::uuid AS id, %s::text AS media_type,
                           id AS chunk_id, page_or_section, content
                    FROM chunks
                    WHERE content_id=%s
                    ORDER BY chunk_index ASC
                    LIMIT %s OFFSET %s
                """, (material_id, version_id, ver["media_type"], ver["content_id"], limit, offset)).fetchall()
            else:
                total = conn.execute(
                    "SELECT COUNT(*) AS total FROM chunks WHERE version_id=%s",
                    (version_id,),
                ).fetchone()["total"]
                rows = conn.execute("""
                    SELECT %s::uuid AS material_id, %s::uuid AS id, %s::text AS media_type,
                           id AS chunk_id, page_or_section, content
                    FROM chunks
                    WHERE version_id=%s
                    ORDER BY chunk_index ASC
                    LIMIT %s OFFSET %s
                """, (material_id, version_id, ver["media_type"], version_id, limit, offset)).fetchall()
            items = [hit(row) for row in rows]
            return {
                "items": items,
                "total": total,
                "limit": limit,
                "offset": offset,
                "hasMore": offset + len(items) < total,
            }

    def chunk_context(
        self, material_id: uuid.UUID, version_id: uuid.UUID, chunk_id: uuid.UUID, before: int, after: int
    ) -> dict:
        with self.connect() as conn:
            row = conn.execute("""
                SELECT v.id, v.material_id, v.status, v.media_type, v.content_id,
                       EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AS has_own_chunks,
                       EXISTS (
                           SELECT 1 FROM chunks c2
                           WHERE (
                               (EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AND c2.version_id=v.id)
                               OR (NOT EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=v.id) AND c2.content_id=v.content_id)
                           )
                             AND c2.chunk_index IS NULL
                       ) AS has_unindexed,
                       c.id AS chunk_id, c.version_id AS chunk_version_id, c.chunk_index, c.page_or_section, c.content
                FROM materials m
                JOIN material_versions v ON v.material_id=m.id
                LEFT JOIN chunks c ON c.id=%s AND (c.content_id=v.content_id OR (c.content_id IS NULL AND c.version_id=v.id))
                WHERE m.collection_id=%s AND m.owner_id=%s AND m.id=%s AND v.id=%s
                  AND m.status NOT IN ('DELETING','DELETED') AND v.status NOT IN ('DELETING','DELETED')
            """, (chunk_id, *self.scope, material_id, version_id)).fetchone()
            if not row:
                raise Missing
            if row["status"] != "READY" or row["has_unindexed"]:
                raise NotReady
            if not row["chunk_id"]:
                raise Missing
            target_idx = row["chunk_index"]
            target_hit = hit(row)
            if row.get("chunk_version_id") is None and not row.get("has_own_chunks") and row.get("content_id") is not None:
                neighbors = conn.execute("""
                    SELECT %s::uuid AS material_id, %s::uuid AS id, %s::text AS media_type,
                           id AS chunk_id, chunk_index, page_or_section, content
                    FROM chunks
                    WHERE content_id=%s
                      AND chunk_index BETWEEN %s AND %s
                      AND chunk_index <> %s
                    ORDER BY chunk_index ASC
                """, (
                    material_id,
                    version_id,
                    row["media_type"],
                    row["content_id"],
                    max(0, target_idx - before),
                    target_idx + after,
                    target_idx,
                )).fetchall()
            else:
                neighbors = conn.execute("""
                    SELECT %s::uuid AS material_id, %s::uuid AS id, %s::text AS media_type,
                           id AS chunk_id, chunk_index, page_or_section, content
                    FROM chunks
                    WHERE version_id=%s
                      AND chunk_index BETWEEN %s AND %s
                      AND chunk_index <> %s
                    ORDER BY chunk_index ASC
                """, (
                    material_id,
                    version_id,
                    row["media_type"],
                    version_id,
                    max(0, target_idx - before),
                    target_idx + after,
                    target_idx,
                )).fetchall()
            before_hits = [hit(n) for n in neighbors if n["chunk_index"] < target_idx]
            after_hits = [hit(n) for n in neighbors if n["chunk_index"] > target_idx]
            return {"target": target_hit, "before": before_hits, "after": after_hits}

    def _lookup_idempotency(
        self,
        conn,
        operation: str,
        idempotency_key: str | None,
        req_hash: str,
        *,
        expected_source_collections: tuple[uuid.UUID, ...],
        expected_target_collections: tuple[uuid.UUID, ...],
    ) -> dict | None:
        if idempotency_key is None:
            return None
        row = conn.execute("""
            SELECT request_hash, response_body, source_material_id, target_material_id
            FROM organization_idempotency
            WHERE owner_id=%s AND operation=%s AND idempotency_key=%s
        """, (self.owner_id, operation, idempotency_key)).fetchone()
        if not row:
            return None
        if row["request_hash"] != req_hash:
            raise IdempotencyConflict("Chave de idempotência reutilizada com parâmetros diferentes.")
        body = row["response_body"]
        src_id = row.get("source_material_id")
        dst_id = row.get("target_material_id")
        if not body or not isinstance(body, dict) or not src_id or not dst_id:
            raise Missing
        if dst_id == src_id:
            active = conn.execute("""
                SELECT 1 FROM materials
                WHERE id=%s AND owner_id=%s AND collection_id = ANY(%s)
                  AND status NOT IN ('DELETING','DELETED')
                FOR SHARE
            """, (dst_id, self.owner_id, list(expected_target_collections))).fetchone()
            if not active:
                raise Missing
        else:
            src_active = conn.execute("""
                SELECT 1 FROM materials
                WHERE id=%s AND owner_id=%s AND collection_id = ANY(%s)
                  AND status NOT IN ('DELETING','DELETED')
                FOR SHARE
            """, (src_id, self.owner_id, list(expected_source_collections))).fetchone()
            if not src_active:
                raise Missing
            dst_active = conn.execute("""
                SELECT 1 FROM materials
                WHERE id=%s AND owner_id=%s AND collection_id = ANY(%s)
                  AND status NOT IN ('DELETING','DELETED')
                FOR SHARE
            """, (dst_id, self.owner_id, list(expected_target_collections))).fetchone()
            if not dst_active:
                raise Missing
        return body

    def _save_idempotency(
        self,
        conn,
        operation: str,
        idempotency_key: str | None,
        req_hash: str,
        status_code: int,
        response_body: dict,
        *,
        source_material_id: uuid.UUID,
        target_material_id: uuid.UUID,
    ) -> None:
        if idempotency_key is None:
            return
        conn.execute("""
            INSERT INTO organization_idempotency(
                owner_id, operation, idempotency_key, request_hash, status_code, response_body,
                source_material_id, target_material_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            self.owner_id,
            operation,
            idempotency_key,
            req_hash,
            status_code,
            Jsonb(response_body),
            source_material_id,
            target_material_id,
        ))

    def rename(
        self,
        material_id: uuid.UUID,
        new_name: str,
        confirm: Callable[[], datetime],
        *,
        expected_version_id: uuid.UUID | None = None,
        expected_name: str | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[dict, datetime]:
        req_hash = _request_hash(
            "rename",
            {
                "collectionId": str(self.collection_id),
                "materialId": str(material_id),
                "name": new_name,
                "expectedVersionId": str(expected_version_id) if expected_version_id else None,
                "expectedName": expected_name,
            },
        )
        with self.connect() as conn:
            cached = self._lookup_idempotency(
                conn,
                "rename",
                idempotency_key,
                req_hash,
                expected_source_collections=(self.collection_id,),
                expected_target_collections=(self.collection_id,),
            )
            if cached is None:
                found = conn.execute("""
                    SELECT v.media_type
                    FROM materials m
                    LEFT JOIN material_versions v ON v.id=m.current_version_id
                    WHERE m.collection_id=%s AND m.owner_id=%s AND m.id=%s
                      AND m.status NOT IN ('DELETING','DELETED')
                """, (*self.scope, material_id)).fetchone()
                if not found:
                    raise Missing
                validate_extension_for_media_type(new_name, found.get("media_type"))
        expires = confirm()
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(self.owner_id),))
            cached = self._lookup_idempotency(
                conn,
                "rename",
                idempotency_key,
                req_hash,
                expected_source_collections=(self.collection_id,),
                expected_target_collections=(self.collection_id,),
            )
            if cached is not None:
                return cached, expires
            mat = conn.execute("""
                SELECT m.id, m.name, m.current_version_id, v.media_type
                FROM materials m
                LEFT JOIN material_versions v ON v.id=m.current_version_id
                WHERE m.collection_id=%s AND m.owner_id=%s AND m.id=%s
                  AND m.status NOT IN ('DELETING','DELETED')
                FOR UPDATE OF m
            """, (*self.scope, material_id)).fetchone()
            if not mat:
                raise Missing
            _check_expected_state(mat, expected_version_id, expected_name)
            validate_extension_for_media_type(new_name, mat.get("media_type"))
            dup = conn.execute("""
                SELECT 1 FROM materials
                WHERE collection_id=%s AND id<>%s AND name=%s
                  AND status NOT IN ('DELETING','DELETED')
                LIMIT 1
            """, (self.collection_id, material_id, new_name)).fetchone()
            if dup:
                raise VersionConflict("Já existe um material com esse nome na coleção.")
            conn.execute("UPDATE materials SET name=%s WHERE id=%s", (new_name, material_id))
            row = conn.execute(_VERSIONS + " AND m.id=%s AND v.id=m.current_version_id",
                               (*self.scope, material_id)).fetchone()
            item = library_item(row)
            self._save_idempotency(
                conn,
                "rename",
                idempotency_key,
                req_hash,
                200,
                item,
                source_material_id=material_id,
                target_material_id=material_id,
            )
            return item, expires

    def move(
        self,
        material_id: uuid.UUID,
        target_collection_id: uuid.UUID,
        confirm: Callable[[], datetime],
        *,
        expected_version_id: uuid.UUID | None = None,
        expected_name: str | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[dict, datetime]:
        if target_collection_id == self.collection_id:
            raise InvalidRequest("A coleção de destino deve ser diferente da coleção de origem.")
        req_hash = _request_hash(
            "move",
            {
                "collectionId": str(self.collection_id),
                "materialId": str(material_id),
                "targetCollectionId": str(target_collection_id),
                "expectedVersionId": str(expected_version_id) if expected_version_id else None,
                "expectedName": expected_name,
            },
        )
        with self.connect() as conn:
            cached = self._lookup_idempotency(
                conn,
                "move",
                idempotency_key,
                req_hash,
                expected_source_collections=(self.collection_id,),
                expected_target_collections=(target_collection_id,),
            )
            if cached is None:
                mat = conn.execute("""
                    SELECT status FROM materials
                    WHERE collection_id=%s AND owner_id=%s AND id=%s
                      AND status NOT IN ('DELETING','DELETED')
                """, (*self.scope, material_id)).fetchone()
                if not mat:
                    raise Missing
                in_flight = conn.execute("""
                    SELECT 1 FROM material_versions
                    WHERE material_id=%s AND status IN ('PENDING','PROCESSING')
                    LIMIT 1
                """, (material_id,)).fetchone()
                if mat["status"] in ("PENDING", "PROCESSING") or in_flight:
                    raise NotReady
        expires = confirm()
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(self.owner_id),))
            cached = self._lookup_idempotency(
                conn,
                "move",
                idempotency_key,
                req_hash,
                expected_source_collections=(self.collection_id,),
                expected_target_collections=(target_collection_id,),
            )
            if cached is not None:
                return cached, expires
            mat = conn.execute("""
                SELECT id, name, status, current_version_id FROM materials
                WHERE collection_id=%s AND owner_id=%s AND id=%s
                  AND status NOT IN ('DELETING','DELETED')
                FOR UPDATE
            """, (*self.scope, material_id)).fetchone()
            if not mat:
                raise Missing
            in_flight = conn.execute("""
                SELECT 1 FROM material_versions
                WHERE material_id=%s AND status IN ('PENDING','PROCESSING')
                LIMIT 1
            """, (material_id,)).fetchone()
            if mat["status"] in ("PENDING", "PROCESSING") or in_flight:
                raise NotReady
            _check_expected_state(mat, expected_version_id, expected_name)
            target_active = conn.execute("""
                SELECT count(*) AS active FROM materials
                WHERE collection_id=%s AND owner_id=%s
                  AND status NOT IN ('DELETING','DELETED','FAILED')
            """, (target_collection_id, self.owner_id)).fetchone()["active"]
            if target_active >= 10:
                raise Quota("Limite de dez materiais ativos na coleção de destino.")
            dup = conn.execute("""
                SELECT 1 FROM materials
                WHERE collection_id=%s AND name=%s
                  AND status NOT IN ('DELETING','DELETED')
                LIMIT 1
            """, (target_collection_id, mat["name"])).fetchone()
            if dup:
                raise VersionConflict("Já existe um material com esse nome na coleção de destino.")
            hash_dup = conn.execute("""
                SELECT 1
                FROM material_versions src_v
                JOIN material_versions dst_v ON dst_v.content_hash = src_v.content_hash
                JOIN materials dst_m ON dst_m.id = dst_v.material_id
                WHERE src_v.material_id = %s
                  AND src_v.status NOT IN ('DELETING','DELETED')
                  AND dst_m.collection_id = %s
                  AND dst_m.status NOT IN ('DELETING','DELETED')
                  AND dst_v.status NOT IN ('DELETING','DELETED')
                LIMIT 1
            """, (material_id, target_collection_id)).fetchone()
            if hash_dup:
                raise VersionConflict("Já existe um material com o mesmo conteúdo na coleção de destino.")
            conn.execute("UPDATE materials SET collection_id=%s WHERE id=%s",
                         (target_collection_id, material_id))
            row = conn.execute(_VERSIONS + " AND m.id=%s AND v.id=m.current_version_id",
                               (target_collection_id, self.owner_id, material_id)).fetchone()
            item = library_item(row)
            self._save_idempotency(
                conn,
                "move",
                idempotency_key,
                req_hash,
                200,
                item,
                source_material_id=material_id,
                target_material_id=material_id,
            )
            return item, expires

    def duplicate(
        self,
        material_id: uuid.UUID,
        target_collection_id: uuid.UUID,
        custom_name: str | None,
        confirm: Callable[[], datetime],
        *,
        expected_version_id: uuid.UUID | None = None,
        expected_name: str | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[dict, datetime]:
        if target_collection_id == self.collection_id:
            raise InvalidRequest("A coleção de destino deve ser diferente da coleção de origem.")
        req_hash = _request_hash(
            "duplicate",
            {
                "collectionId": str(self.collection_id),
                "materialId": str(material_id),
                "targetCollectionId": str(target_collection_id),
                "name": custom_name,
                "expectedVersionId": str(expected_version_id) if expected_version_id else None,
                "expectedName": expected_name,
            },
        )
        with self.connect() as conn:
            cached = self._lookup_idempotency(
                conn,
                "duplicate",
                idempotency_key,
                req_hash,
                expected_source_collections=(self.collection_id,),
                expected_target_collections=(target_collection_id,),
            )
            if cached is None:
                mat = conn.execute("""
                    SELECT m.id, m.status, v.status AS version_status, v.media_type
                    FROM materials m
                    LEFT JOIN material_versions v ON v.id=m.current_version_id AND v.material_id=m.id
                    WHERE m.collection_id=%s AND m.owner_id=%s AND m.id=%s
                      AND m.status NOT IN ('DELETING','DELETED')
                """, (*self.scope, material_id)).fetchone()
                if not mat:
                    raise Missing
                if mat["status"] != "READY" or mat.get("version_status") != "READY":
                    raise NotReady
                if custom_name is not None:
                    validate_extension_for_media_type(custom_name, mat.get("media_type"))
        expires = confirm()
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(self.owner_id),))
            cached = self._lookup_idempotency(
                conn,
                "duplicate",
                idempotency_key,
                req_hash,
                expected_source_collections=(self.collection_id,),
                expected_target_collections=(target_collection_id,),
            )
            if cached is not None:
                return cached, expires
            source = conn.execute("""
                SELECT m.id, m.name, m.original_name, m.status, m.current_version_id
                FROM materials m
                WHERE m.collection_id=%s AND m.owner_id=%s AND m.id=%s
                  AND m.status NOT IN ('DELETING','DELETED')
                FOR SHARE
            """, (*self.scope, material_id)).fetchone()
            if not source:
                raise Missing
            cur_ver = None
            if source["current_version_id"] is not None:
                cur_ver = conn.execute("""
                    SELECT id, content_id, content_hash, status, media_type, embedding_status,
                           pages_without_text, page_count, word_count, chunk_count, top_terms
                    FROM material_versions
                    WHERE id=%s AND material_id=%s
                    FOR SHARE
                """, (source["current_version_id"], material_id)).fetchone()
            if source["status"] != "READY" or not cur_ver or cur_ver["status"] != "READY":
                raise NotReady
            _check_expected_state(source, expected_version_id, expected_name)
            if custom_name is not None:
                validate_extension_for_media_type(custom_name, cur_ver["media_type"])

            counts = conn.execute("""
                SELECT count(*) FILTER (WHERE status<>'FAILED') AS active,
                       (SELECT count(*) FROM material_versions v JOIN materials m ON m.id=v.material_id
                        WHERE m.owner_id=%s AND m.status<>'DELETED' AND v.status<>'FAILED') AS versions
                FROM materials WHERE owner_id=%s AND status<>'DELETED'
            """, (self.owner_id, self.owner_id)).fetchone()
            if counts["active"] >= 10:
                raise Quota("Limite de dez materiais ativos. Exclua um material antes de continuar.")
            if counts["versions"] >= 50:
                raise Quota("Limite de cinquenta versões armazenadas. Exclua um material para continuar.")

            hash_dup = conn.execute("""
                SELECT 1
                FROM material_versions v
                JOIN materials m ON m.id = v.material_id
                WHERE m.collection_id = %s
                  AND v.content_hash = %s
                  AND m.status NOT IN ('DELETING','DELETED')
                  AND v.status NOT IN ('DELETING','DELETED')
                LIMIT 1
            """, (target_collection_id, cur_ver["content_hash"])).fetchone()
            if hash_dup:
                raise VersionConflict("Já existe um material com o mesmo conteúdo na coleção de destino.")

            existing_rows = conn.execute("""
                SELECT name FROM materials
                WHERE collection_id=%s AND status NOT IN ('DELETING','DELETED')
            """, (target_collection_id,)).fetchall()
            existing_names = {r["name"] for r in existing_rows if r.get("name")}
            if custom_name is not None:
                if custom_name in existing_names:
                    raise VersionConflict("Já existe um material com esse nome na coleção de destino.")
                target_name = custom_name
            else:
                target_name = _resolve_copy_name(source["name"], existing_names)

            content_id = cur_ver.get("content_id")
            if content_id is None:
                src_ver_id = cur_ver["id"]
                src_file = self.storage / str(src_ver_id)
                storage_key: str | None = None
                if src_file.is_file():
                    data = src_file.read_bytes()
                    if cur_ver["content_hash"] != "demo-v1" and hashlib.sha256(data).hexdigest() != cur_ver["content_hash"]:
                        raise OSError("Integridade do arquivo comprometida ao duplicar.")
                    storage_key = str(src_ver_id)
                elif cur_ver["content_hash"] != "demo-v1":
                    raise OSError("Arquivo original ausente no armazenamento.")
                new_cid = uuid.uuid4()
                conn.execute("""
                    INSERT INTO material_contents(
                        id, owner_id, content_hash, media_type, storage_key,
                        pages_without_text, page_count, word_count, chunk_count, top_terms
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (owner_id, content_hash, media_type) DO NOTHING
                """, (
                    new_cid,
                    self.owner_id,
                    cur_ver["content_hash"],
                    cur_ver["media_type"],
                    storage_key,
                    cur_ver["pages_without_text"],
                    cur_ver.get("page_count"),
                    cur_ver.get("word_count") or 0,
                    cur_ver.get("chunk_count") or 0,
                    list(cur_ver.get("top_terms") or []),
                ))
                mc_row = conn.execute("""
                    SELECT id, storage_key FROM material_contents
                    WHERE owner_id=%s AND content_hash=%s AND media_type=%s
                    FOR UPDATE
                """, (self.owner_id, cur_ver["content_hash"], cur_ver["media_type"])).fetchone()
                content_id = mc_row["id"]
                if content_id == new_cid:
                    conn.execute("""
                        UPDATE chunks SET content_id=%s, version_id=NULL
                        WHERE version_id=%s AND content_id IS NULL
                    """, (content_id, src_ver_id))
                elif mc_row.get("storage_key") is None and storage_key is not None:
                    conn.execute(
                        "UPDATE material_contents SET storage_key=%s WHERE id=%s",
                        (storage_key, content_id),
                    )
                conn.execute("UPDATE material_versions SET content_id=%s WHERE id=%s", (content_id, src_ver_id))

            new_material_id = uuid.uuid4()
            new_ver_id = uuid.uuid4()
            original_name = source.get("original_name") or source["name"]
            conn.execute("""
                INSERT INTO materials(id, collection_id, owner_id, status, name, original_name)
                VALUES(%s, %s, %s, 'READY', %s, %s)
            """, (new_material_id, target_collection_id, self.owner_id, target_name, original_name))
            conn.execute("""
                INSERT INTO material_versions(
                    id, material_id, content_id, content_hash, status, media_type, embedding_status,
                    pages_without_text, version_number, page_count, word_count, chunk_count, top_terms
                )
                VALUES(%s, %s, %s, %s, 'READY', %s, %s, %s, 1, %s, %s, %s, %s)
            """, (
                new_ver_id,
                new_material_id,
                content_id,
                cur_ver["content_hash"],
                cur_ver["media_type"],
                cur_ver["embedding_status"],
                cur_ver["pages_without_text"],
                cur_ver.get("page_count"),
                cur_ver.get("word_count") or 0,
                cur_ver.get("chunk_count") or 0,
                list(cur_ver.get("top_terms") or []),
            ))
            conn.execute("UPDATE materials SET current_version_id=%s WHERE id=%s",
                         (new_ver_id, new_material_id))
            row = conn.execute(_VERSIONS + " AND m.id=%s AND v.id=m.current_version_id",
                               (target_collection_id, self.owner_id, new_material_id)).fetchone()
            item = library_item(row)
            self._save_idempotency(
                conn,
                "duplicate",
                idempotency_key,
                req_hash,
                201,
                item,
                source_material_id=material_id,
                target_material_id=new_material_id,
            )
            return item, expires


def _check_expected_state(
    mat: dict, expected_version_id: uuid.UUID | None, expected_name: str | None
) -> None:
    if expected_version_id is not None and mat.get("current_version_id") != expected_version_id:
        raise VersionConflict("O material foi alterado por outra operação.")
    if expected_name is not None and mat.get("name") != expected_name:
        raise VersionConflict("O nome do material foi alterado por outra operação.")


def _split_name_extension(name: str) -> tuple[str, str]:
    lower = name.lower()
    for ext in (".markdown", ".pdf", ".md"):
        if lower.endswith(ext) and len(name) > len(ext):
            return name[:-len(ext)], name[-len(ext):]
    return name, ""


def _resolve_copy_name(source_name: str, existing_names: set[str]) -> str:
    stem, ext = _split_name_extension(source_name)
    prefix = "Cópia de "
    candidate = f"{prefix}{stem[: 255 - len(prefix) - len(ext)]}{ext}"
    if candidate not in existing_names:
        return candidate
    idx = 2
    while True:
        prefix = f"Cópia {idx} de "
        candidate = f"{prefix}{stem[: 255 - len(prefix) - len(ext)]}{ext}"
        if candidate not in existing_names:
            return candidate
        idx += 1
