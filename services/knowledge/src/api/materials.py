"""Persistência e leitura de materiais no escopo autorizado pelo Study."""
import hashlib
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from src.events import enqueue


class Missing(Exception):
    """Material inexistente, em exclusão ou fora do escopo."""


class Quota(Exception):
    pass


class NotReady(Exception):
    pass


class Conflict(Exception):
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
        "originalName": row.get("original_name") or row["name"],
        "versionNumber": row["version_number"] if row.get("version_number") is not None else 1,
        "createdAt": _utc_iso(row["created_at"]),
        "mediaType": row["media_type"],
        "stats": stats,
        "topTerms": list(row.get("top_terms") or []),
    }


_VISIBLE = """
    FROM materials m JOIN material_versions v ON v.material_id = m.id
    WHERE m.collection_id = %s AND m.owner_id = %s
      AND m.status NOT IN ('DELETING','DELETED')
      AND v.status NOT IN ('DELETING','DELETED')
"""
_VERSIONS = "SELECT m.name, m.original_name, v.* " + _VISIBLE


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
                conn.execute("UPDATE materials SET status='DELETING' WHERE id=%s", (material_id,))
            return expires

    def search(self, query: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("""
                SELECT v.material_id, v.id, v.media_type, c.id AS chunk_id, c.page_or_section, c.content
                FROM materials m JOIN material_versions v ON v.material_id=m.id AND v.id=m.current_version_id
                JOIN chunks c ON c.version_id=v.id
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
                LEFT JOIN chunks c ON c.version_id=v.id AND c.id=%s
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
            file_path = self.storage / str(version_id)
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
                SELECT v.id, v.material_id, v.status, v.media_type,
                       EXISTS (SELECT 1 FROM chunks c WHERE c.version_id=v.id AND c.chunk_index IS NULL) AS has_unindexed
                FROM materials m JOIN material_versions v ON v.material_id=m.id
                WHERE m.collection_id=%s AND m.owner_id=%s AND m.id=%s AND v.id=%s
                  AND m.status NOT IN ('DELETING','DELETED') AND v.status NOT IN ('DELETING','DELETED')
            """, (*self.scope, material_id, version_id)).fetchone()
            if not ver:
                raise Missing
            if ver["status"] != "READY" or ver["has_unindexed"]:
                raise NotReady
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
                SELECT v.id, v.material_id, v.status, v.media_type,
                       EXISTS (SELECT 1 FROM chunks c2 WHERE c2.version_id=v.id AND c2.chunk_index IS NULL) AS has_unindexed,
                       c.id AS chunk_id, c.chunk_index, c.page_or_section, c.content
                FROM materials m
                JOIN material_versions v ON v.material_id=m.id
                LEFT JOIN chunks c ON c.version_id=v.id AND c.id=%s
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

    def rename(
        self, material_id: uuid.UUID, new_name: str, confirm: Callable[[], datetime]
    ) -> tuple[dict, datetime]:
        with self.connect() as conn:
            found = conn.execute("""
                SELECT 1 FROM materials
                WHERE collection_id=%s AND owner_id=%s AND id=%s
                  AND status NOT IN ('DELETING','DELETED')
            """, (*self.scope, material_id)).fetchone()
            if not found:
                raise Missing
        expires = confirm()
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(self.owner_id),))
            mat = conn.execute("""
                SELECT id FROM materials
                WHERE collection_id=%s AND owner_id=%s AND id=%s
                  AND status NOT IN ('DELETING','DELETED')
                FOR UPDATE
            """, (*self.scope, material_id)).fetchone()
            if not mat:
                raise Missing
            dup = conn.execute("""
                SELECT 1 FROM materials
                WHERE collection_id=%s AND id<>%s AND name=%s
                  AND status NOT IN ('DELETING','DELETED')
                LIMIT 1
            """, (self.collection_id, material_id, new_name)).fetchone()
            if dup:
                raise Conflict("Já existe um material com esse nome na coleção.")
            conn.execute("UPDATE materials SET name=%s WHERE id=%s", (new_name, material_id))
            row = conn.execute(_VERSIONS + " AND m.id=%s AND v.id=m.current_version_id",
                               (*self.scope, material_id)).fetchone()
            return library_item(row), expires

    def move(
        self, material_id: uuid.UUID, target_collection_id: uuid.UUID, confirm: Callable[[], datetime]
    ) -> tuple[dict, datetime]:
        with self.connect() as conn:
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
            mat = conn.execute("""
                SELECT id, name, status FROM materials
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
                raise Conflict("Já existe um material com esse nome na coleção de destino.")
            conn.execute("UPDATE materials SET collection_id=%s WHERE id=%s",
                         (target_collection_id, material_id))
            row = conn.execute(_VERSIONS + " AND m.id=%s AND v.id=m.current_version_id",
                               (target_collection_id, self.owner_id, material_id)).fetchone()
            return library_item(row), expires

    def duplicate(
        self,
        material_id: uuid.UUID,
        target_collection_id: uuid.UUID,
        custom_name: str | None,
        confirm: Callable[[], datetime],
    ) -> tuple[dict, datetime]:
        with self.connect() as conn:
            mat = conn.execute("""
                SELECT id FROM materials
                WHERE collection_id=%s AND owner_id=%s AND id=%s
                  AND status NOT IN ('DELETING','DELETED')
            """, (*self.scope, material_id)).fetchone()
            if not mat:
                raise Missing
            has_ready = conn.execute("""
                SELECT 1 FROM material_versions
                WHERE material_id=%s AND status='READY'
                LIMIT 1
            """, (material_id,)).fetchone()
            if not has_ready:
                raise NotReady
        expires = confirm()
        copied_files: list[Path] = []
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(self.owner_id),))
            source = conn.execute("""
                SELECT id, name, original_name, current_version_id FROM materials
                WHERE collection_id=%s AND owner_id=%s AND id=%s
                  AND status NOT IN ('DELETING','DELETED')
                FOR SHARE
            """, (*self.scope, material_id)).fetchone()
            if not source:
                raise Missing
            ready_versions = conn.execute("""
                SELECT id, content_hash, media_type, embedding_status, pages_without_text,
                       version_number, page_count, word_count, chunk_count, top_terms
                FROM material_versions
                WHERE material_id=%s AND status='READY'
                ORDER BY version_number ASC NULLS LAST, created_at ASC, id ASC
                LIMIT 50
            """, (material_id,)).fetchall()
            if not ready_versions:
                raise NotReady
            counts = conn.execute("""
                SELECT count(*) FILTER (WHERE status<>'FAILED') AS active,
                       (SELECT count(*) FROM material_versions v JOIN materials m ON m.id=v.material_id
                        WHERE m.owner_id=%s AND m.status<>'DELETED' AND v.status<>'FAILED') AS versions
                FROM materials WHERE owner_id=%s AND status<>'DELETED'
            """, (self.owner_id, self.owner_id)).fetchone()
            if counts["active"] >= 10:
                raise Quota("Limite de dez materiais ativos. Exclua um material antes de continuar.")
            if counts["versions"] + len(ready_versions) > 50:
                raise Quota("Limite de cinquenta versões armazenadas. Exclua um material para continuar.")
            existing_rows = conn.execute("""
                SELECT name FROM materials
                WHERE collection_id=%s AND status NOT IN ('DELETING','DELETED')
            """, (target_collection_id,)).fetchall()
            existing_names = {r["name"] for r in existing_rows if r.get("name")}
            if custom_name is not None:
                if custom_name in existing_names:
                    raise Conflict("Já existe um material com esse nome na coleção de destino.")
                target_name = custom_name
            else:
                target_name = _resolve_copy_name(source["name"], existing_names)

            new_material_id = uuid.uuid4()
            original_name = source.get("original_name") or source["name"]
            try:
                conn.execute("""
                    INSERT INTO materials(id, collection_id, owner_id, status, name, original_name)
                    VALUES(%s, %s, %s, 'READY', %s, %s)
                """, (new_material_id, target_collection_id, self.owner_id, target_name, original_name))
                version_map: dict[uuid.UUID, uuid.UUID] = {}
                for ver in ready_versions:
                    src_ver_id = ver["id"]
                    new_ver_id = uuid.uuid4()
                    version_map[src_ver_id] = new_ver_id
                    src_file = self.storage / str(src_ver_id)
                    if src_file.is_file():
                        data = src_file.read_bytes()
                        if ver["content_hash"] != "demo-v1" and hashlib.sha256(data).hexdigest() != ver["content_hash"]:
                            raise OSError("Integridade do arquivo comprometida ao duplicar.")
                        store_file(self.storage, new_ver_id, data)
                        copied_files.append(self.storage / str(new_ver_id))
                    elif ver["content_hash"] != "demo-v1":
                        raise OSError("Arquivo original ausente no armazenamento.")
                    conn.execute("""
                        INSERT INTO material_versions(
                            id, material_id, content_hash, status, media_type, embedding_status,
                            pages_without_text, version_number, page_count, word_count, chunk_count, top_terms
                        )
                        VALUES(%s, %s, %s, 'READY', %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        new_ver_id,
                        new_material_id,
                        ver["content_hash"],
                        ver["media_type"],
                        ver["embedding_status"],
                        ver["pages_without_text"],
                        ver["version_number"],
                        ver.get("page_count"),
                        ver.get("word_count") or 0,
                        ver.get("chunk_count") or 0,
                        list(ver.get("top_terms") or []),
                    ))
                    src_chunks = conn.execute("""
                        SELECT page_or_section, content, chunk_index
                        FROM chunks
                        WHERE version_id=%s
                        ORDER BY chunk_index ASC NULLS LAST, id ASC
                    """, (src_ver_id,)).fetchall()
                    if src_chunks:
                        chunk_rows = [
                            (uuid.uuid4(), new_ver_id, c["page_or_section"], c["content"], c.get("chunk_index"))
                            for c in src_chunks
                        ]
                        with conn.cursor() as cur:
                            cur.executemany(
                                "INSERT INTO chunks(id, version_id, page_or_section, content, chunk_index) VALUES(%s, %s, %s, %s, %s)",
                                chunk_rows,
                            )
                new_current_ver = version_map.get(source["current_version_id"]) or version_map[ready_versions[-1]["id"]]
                conn.execute("UPDATE materials SET current_version_id=%s WHERE id=%s",
                             (new_current_ver, new_material_id))
                row = conn.execute(_VERSIONS + " AND m.id=%s AND v.id=m.current_version_id",
                                   (target_collection_id, self.owner_id, new_material_id)).fetchone()
                return library_item(row), expires
            except Exception:
                for path in copied_files:
                    path.unlink(missing_ok=True)
                raise


def _resolve_copy_name(source_name: str, existing_names: set[str]) -> str:
    prefix = "Cópia de "
    candidate = prefix + source_name[: 255 - len(prefix)]
    if candidate not in existing_names:
        return candidate
    idx = 2
    while True:
        prefix = f"Cópia {idx} de "
        candidate = prefix + source_name[: 255 - len(prefix)]
        if candidate not in existing_names:
            return candidate
        idx += 1
