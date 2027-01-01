"""Processamento transacional por versão. Nenhuma trava de banco durante a extração."""

import hashlib
import json
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

import psycopg

from src.events import enqueue
from src.worker.extract import MAX_BYTES, InvalidDocument, isolated_extract

COMMAND = "ProcessDocument.v1"
MAX_ATTEMPTS = 3
TERMINAL = ("DELETING", "DELETED")


def parse_command(body):
    if len(body) > 4096:
        return None
    try:
        msg = json.loads(body)
        if set(msg) != {"eventId", "type", "schemaVersion", "occurredAt",
                        "correlationId", "aggregate", "payload"}:
            return None
        if msg["type"] != COMMAND or type(msg["schemaVersion"]) is not int or msg["schemaVersion"] != 1:
            return None
        aggregate, payload = msg["aggregate"], msg["payload"]
        if set(aggregate) != {"materialId", "revision"} or set(payload) != {"materialId", "versionId"}:
            return None
        if type(aggregate["revision"]) is not int or aggregate["revision"] < 1:
            return None
        if aggregate["materialId"] != payload["materialId"]:
            return None
        for key in (payload["materialId"], payload["versionId"], msg["eventId"], msg["correlationId"]):
            if not isinstance(key, str) or str(UUID(key)) != key.lower():
                return None
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z", msg["occurredAt"]):
            return None
        datetime.fromisoformat(msg["occurredAt"][:-1])
        return msg
    except (ValueError, TypeError, KeyError, RecursionError):
        return None


def mark_consumed(conn, msg):
    conn.execute("INSERT INTO consumed_events(event_id) VALUES (%s) ON CONFLICT DO NOTHING",
                 (msg["eventId"],))


def claim(conn, msg):
    mid, vid = msg["payload"]["materialId"], msg["payload"]["versionId"]
    # A fila não é fonte de autoridade. Aceitar apenas o comando registrado na origem.
    row = conn.execute("SELECT payload FROM outbox_events WHERE id=%s AND available_at <= now()",
                       (msg["eventId"],)).fetchone()
    if not row or row[0] != msg:
        return False
    material = conn.execute("SELECT status FROM materials WHERE id=%s FOR UPDATE", (mid,)).fetchone()
    if not material:
        return False
    if conn.execute("SELECT 1 FROM consumed_events WHERE event_id=%s", (msg["eventId"],)).fetchone():
        return True
    if material[0] in TERMINAL:
        mark_consumed(conn, msg)
        return True
    run_id = uuid4()
    job = conn.execute("""
        UPDATE material_versions SET status='PROCESSING', attempts=attempts+1,
            run_id=%s, lease_until=now()+interval '30 seconds'
        WHERE id=%s AND material_id=%s AND (
            status='PENDING' OR (status='PROCESSING' AND lease_until <= now()))
        RETURNING media_type, content_hash, attempts
    """, (run_id, vid, mid)).fetchone()
    if not job:
        # Duplicata em trânsito. A reconciliação cuidará de uma reserva abandonada.
        return True
    conn.execute("UPDATE materials SET status='PROCESSING' WHERE id=%s AND current_version_id=%s",
                 (mid, vid))
    return run_id, *job


def complete(conn, msg, run_id, attempts, result, error):
    mid, vid = msg["payload"]["materialId"], msg["payload"]["versionId"]
    material = conn.execute("SELECT status, collection_id FROM materials WHERE id=%s FOR UPDATE",
                            (mid,)).fetchone()
    if not material or material[0] in TERMINAL:
        mark_consumed(conn, msg)
        return True
    if not conn.execute("""
        SELECT 1 FROM material_versions WHERE id=%s AND material_id=%s AND run_id=%s
        AND status='PROCESSING' AND lease_until > clock_timestamp() FOR UPDATE
    """, (vid, mid, run_id)).fetchone():
        return True

    transient = error == "PROCESSING_FAILED"
    extra = {}
    content_id = None
    if transient and attempts < MAX_ATTEMPTS:
        status, kind = "PENDING", COMMAND
        extra["delay"] = 2 ** attempts
    elif error:
        status, kind = "FAILED", "DocumentFailed.v1"
        extra["errorCode"] = error
    else:
        status, kind = "READY", "DocumentReady.v1"
        extra["collectionId"] = str(material[1])
        owner_id, media_type, content_hash = conn.execute("""
            SELECT m.owner_id, v.media_type, v.content_hash
            FROM materials m JOIN material_versions v ON v.material_id=m.id
            WHERE m.id=%s AND v.id=%s
        """, (mid, vid)).fetchone()
        new_cid = uuid4()
        conn.execute("""
            INSERT INTO material_contents(
                id, owner_id, content_hash, media_type, storage_key,
                pages_without_text, page_count, word_count, chunk_count, top_terms
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (owner_id, content_hash, media_type) DO NOTHING
        """, (
            new_cid,
            owner_id,
            content_hash,
            media_type,
            str(vid),
            result["missing"],
            result.get("pageCount"),
            result.get("wordCount", 0),
            result.get("chunkCount", len(result["chunks"])),
            result.get("topTerms", []),
        ))
        content_row = conn.execute("""
            SELECT id, storage_key FROM material_contents
            WHERE owner_id=%s AND content_hash=%s AND media_type=%s
            FOR UPDATE
        """, (owner_id, content_hash, media_type)).fetchone()
        content_id, storage_key = content_row[0], content_row[1]
        if content_id == new_cid:
            with conn.cursor() as cur:
                cur.executemany("""
                    INSERT INTO chunks(id, version_id, content_id, chunk_index, page_or_section, content)
                    VALUES (%s, NULL, %s, %s, %s, %s)
                """, [(uuid4(), content_id, idx, str(next(iter(loc.values()))), content)
                      for idx, (loc, content) in enumerate(result["chunks"])])
        elif storage_key is None:
            conn.execute("UPDATE material_contents SET storage_key=%s WHERE id=%s", (str(vid), content_id))
    conn.execute("""
        UPDATE material_versions SET status=%s, pages_without_text=%s,
            error_code=%s, page_count=%s, word_count=%s, chunk_count=%s, top_terms=%s,
            content_id=%s, run_id=NULL, lease_until=NULL WHERE id=%s
    """, (
        status,
        result["missing"] if result else [],
        extra.get("errorCode"),
        result.get("pageCount") if result else None,
        result.get("wordCount", 0) if result else 0,
        result.get("chunkCount", len(result["chunks"])) if result else 0,
        result.get("topTerms", []) if result else [],
        content_id,
        vid,
    ))
    conn.execute("UPDATE materials SET status=%s WHERE id=%s AND current_version_id=%s",
                 (status, mid, vid))
    enqueue(conn, kind, mid, vid, msg["correlationId"], **extra)
    mark_consumed(conn, msg)
    return not (transient and status == "FAILED")


def process(conn, storage, msg):
    with conn.transaction():
        job = claim(conn, msg)
    if isinstance(job, bool):
        return job
    run_id, media, digest, attempts = job
    result, error = None, None
    try:
        if attempts > MAX_ATTEMPTS:
            raise InvalidDocument("PROCESSING_FAILED")
        with (storage / msg["payload"]["versionId"]).open("rb") as original:
            data = original.read(MAX_BYTES + 1)
        if hashlib.sha256(data).hexdigest() != digest:
            raise InvalidDocument("INVALID_DOCUMENT")
        result = isolated_extract(data, "PDF" if media == "application/pdf" else "MARKDOWN")
    except InvalidDocument as exc:
        error = str(exc)
    except (OSError, subprocess.SubprocessError, ValueError):
        error = "PROCESSING_FAILED"
    with conn.transaction():
        return complete(conn, msg, run_id, attempts, result, error)


class _LegacyReconcileError(Exception):
    pass


def _reconcile_legacy_version(
    conn,
    storage: Path,
    vid,
    media_type: str,
    content_hash: str,
    content_id=None,
    storage_key: str | None = None,
) -> None:
    file_path = storage / (storage_key or str(vid))
    if not file_path.is_file():
        raise _LegacyReconcileError("MISSING_FILE")
    with file_path.open("rb") as original:
        data = original.read(MAX_BYTES + 1)
    if hashlib.sha256(data).hexdigest() != content_hash:
        raise _LegacyReconcileError("HASH_MISMATCH")
    kind = "PDF" if media_type == "application/pdf" else "MARKDOWN"
    try:
        result = isolated_extract(data, kind)
    except (InvalidDocument, OSError, subprocess.SubprocessError, ValueError) as exc:
        raise _LegacyReconcileError("EXTRACTION_FAILED") from exc
    with conn.transaction():
        if content_id is None:
            ver = conn.execute(
                "SELECT status FROM material_versions WHERE id=%s FOR UPDATE",
                (vid,),
            ).fetchone()
            if not ver or ver[0] != "READY":
                return
            cur_content_id = None
            existing = conn.execute(
                "SELECT id, page_or_section, content, chunk_index FROM chunks WHERE version_id=%s FOR UPDATE",
                (vid,),
            ).fetchall()
        else:
            ver = conn.execute(
                "SELECT status, content_id FROM material_versions WHERE id=%s FOR UPDATE",
                (vid,),
            ).fetchone()
            if not ver or ver[0] != "READY":
                return
            cur_content_id = ver[1] if len(ver) > 1 else content_id
            existing = conn.execute(
                """
                SELECT id, page_or_section, content, chunk_index
                FROM chunks
                WHERE (
                    (EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=%s) AND version_id=%s)
                    OR (NOT EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id=%s) AND content_id=%s)
                )
                FOR UPDATE
                """,
                (vid, vid, vid, cur_content_id),
            ).fetchall()
        if not existing or all(row[3] is not None for row in existing):
            return
        if len(existing) != len(result["chunks"]):
            raise _LegacyReconcileError("CHUNK_COUNT_MISMATCH")
        existing_map: dict[tuple[str, str], UUID] = {}
        for cid, page_or_section, content, _ in existing:
            key = (page_or_section, content)
            if key in existing_map:
                raise _LegacyReconcileError("AMBIGUOUS_DUPLICATE_CHUNKS")
            existing_map[key] = cid
        seen_extracted: set[tuple[str, str]] = set()
        updates = []
        for idx, (loc, content) in enumerate(result["chunks"]):
            key = (str(next(iter(loc.values()))), content)
            if key in seen_extracted or key not in existing_map:
                raise _LegacyReconcileError("AMBIGUOUS_OR_MISMATCHED_CHUNKS")
            seen_extracted.add(key)
            updates.append((idx, existing_map[key]))
        with conn.cursor() as cur:
            cur.executemany(
                "UPDATE chunks SET chunk_index=%s WHERE id=%s",
                updates,
            )
        if cur_content_id is not None:
            conn.execute(
                """
                UPDATE material_contents
                SET page_count=%s, word_count=%s, chunk_count=%s, top_terms=%s
                WHERE id=%s
                """,
                (
                    result.get("pageCount"),
                    result.get("wordCount", 0),
                    result.get("chunkCount", len(updates)),
                    result.get("topTerms", []),
                    cur_content_id,
                ),
            )
            conn.execute(
                """
                UPDATE material_versions
                SET page_count=%s, word_count=%s, chunk_count=%s, top_terms=%s
                WHERE content_id=%s OR id=%s
                """,
                (
                    result.get("pageCount"),
                    result.get("wordCount", 0),
                    result.get("chunkCount", len(updates)),
                    result.get("topTerms", []),
                    cur_content_id,
                    vid,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE material_versions
                SET page_count=%s, word_count=%s, chunk_count=%s, top_terms=%s
                WHERE id=%s
                """,
                (
                    result.get("pageCount"),
                    result.get("wordCount", 0),
                    result.get("chunkCount", len(updates)),
                    result.get("topTerms", []),
                    vid,
                ),
            )


def reconcile(conn, storage: Path):
    files_to_unlink: list[Path] = []
    with conn.transaction():
        deleting = conn.execute("""
            SELECT id, owner_id, current_version_id FROM materials WHERE status='DELETING'
            ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED
        """).fetchone()
        if deleting:
            mid, owner_id, vid = deleting
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(owner_id),))
            versions = conn.execute("""
                SELECT v.id, v.content_id, mc.storage_key
                FROM material_versions v
                LEFT JOIN material_contents mc ON mc.id = v.content_id
                WHERE v.material_id=%s
            """, (mid,)).fetchall()
            content_ids = {row[1] for row in versions if row[1] is not None}
            legacy_version_ids = [row[0] for row in versions if row[1] is None]
            redundant_version_ids = [
                row[0]
                for row in versions
                if len(row) >= 3
                and row[1] is not None
                and row[2] is not None
                and row[2] != str(row[0])
            ]

            # Remove apenas os vínculos lógicos da origem e revoga o acesso imediatamente.
            conn.execute("DELETE FROM material_versions WHERE material_id=%s", (mid,))
            conn.execute("UPDATE materials SET status='DELETED', name=NULL, original_name=NULL WHERE id=%s", (mid,))
            conn.execute("""
                UPDATE organization_idempotency
                SET response_body='{}'::jsonb
                WHERE owner_id=%s AND (source_material_id=%s OR target_material_id=%s)
            """, (owner_id, mid, mid))
            enqueue(conn, "DocumentDeleted.v1", str(mid), str(vid), str(uuid4()))

            for cid in content_ids:
                still_referenced = conn.execute(
                    "SELECT 1 FROM material_versions WHERE content_id=%s LIMIT 1",
                    (cid,),
                ).fetchone()
                if not still_referenced:
                    mc = conn.execute(
                        "DELETE FROM material_contents WHERE id=%s RETURNING storage_key",
                        (cid,),
                    ).fetchone()
                    if mc and mc[0]:
                        path = storage / mc[0]
                        if path not in files_to_unlink:
                            files_to_unlink.append(path)

            for legacy_vid in [*legacy_version_ids, *redundant_version_ids]:
                still_used = conn.execute(
                    "SELECT 1 FROM material_contents WHERE storage_key=%s LIMIT 1",
                    (str(legacy_vid),),
                ).fetchone()
                if not still_used:
                    path = storage / str(legacy_vid)
                    if path not in files_to_unlink:
                        files_to_unlink.append(path)
    for path in files_to_unlink:
        path.unlink(missing_ok=True)

    legacy_rows = conn.execute("""
        SELECT v.id, v.media_type, v.content_hash, v.content_id, COALESCE(mc.storage_key, v.id::text) AS storage_key
        FROM material_versions v
        JOIN materials m ON m.id = v.material_id
        LEFT JOIN material_contents mc ON mc.id = v.content_id
        WHERE v.status = 'READY'
          AND m.status NOT IN ('DELETING', 'DELETED')
          AND (v.reconcile_retry_at IS NULL OR v.reconcile_retry_at <= NOW())
          AND EXISTS (
              SELECT 1 FROM chunks c
              WHERE (
                  (EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id = v.id) AND c.version_id = v.id)
                  OR (NOT EXISTS (SELECT 1 FROM chunks cl WHERE cl.version_id = v.id) AND v.content_id IS NOT NULL AND c.content_id = v.content_id)
              )
                AND c.chunk_index IS NULL
          )
        ORDER BY v.reconcile_attempts ASC, v.created_at ASC
        LIMIT 5
    """).fetchall()
    for row in legacy_rows:
        if len(row) == 3:
            vid, media_type, content_hash = row
            content_id, storage_key = None, str(vid)
        else:
            vid, media_type, content_hash, content_id, storage_key = row
        if content_hash == "demo-v1" and not (storage / (storage_key or str(vid))).is_file():
            continue
        try:
            _reconcile_legacy_version(
                conn, storage, vid, media_type, content_hash,
                content_id=content_id, storage_key=storage_key,
            )
        except (_LegacyReconcileError, OSError, subprocess.SubprocessError, ValueError):
            conn.execute(
                """
                UPDATE material_versions
                SET reconcile_attempts = reconcile_attempts + 1,
                    reconcile_retry_at = NOW() + make_interval(
                        secs => LEAST(3600, 30 * POWER(2, LEAST(reconcile_attempts, 7))::int)
                    )
                WHERE id = %s
                """,
                (vid,),
            )

    # Uma entrega pode ter sido confirmada por outra instância enquanto a reserva
    # estava válida. Após timeout republicar o mesmo identificador, sem novo efeito.
    conn.execute("""
        UPDATE outbox_events e SET published_at=NULL
        FROM material_versions v JOIN materials m ON m.id=v.material_id
        WHERE v.status='PROCESSING' AND v.lease_until<=now()
          AND m.status NOT IN ('DELETING','DELETED')
          AND e.type='ProcessDocument.v1' AND e.published_at < v.lease_until
          AND e.payload->'payload'->>'versionId'=v.id::text
          AND NOT EXISTS (SELECT 1 FROM consumed_events c WHERE c.event_id=e.id)
    """)


def sweep_files(conn, storage: Path):
    cutoff = time.time() - 3600
    for path in storage.iterdir():
        try:
            if not path.is_file() or path.is_symlink() or path.suffix not in ("", ".tmp"):
                continue
            key = path.stem
            if str(UUID(key)) != key:
                continue
            with conn.transaction():
                owner_row = conn.execute(
                    """
                    SELECT m.owner_id
                    FROM material_versions v
                    JOIN materials m ON m.id = v.material_id
                    WHERE v.id = %s
                    UNION ALL
                    SELECT mc.owner_id
                    FROM material_contents mc
                    WHERE mc.storage_key = %s
                    LIMIT 1
                    """,
                    (key, key),
                ).fetchone()
                if owner_row and owner_row[0] is not None:
                    conn.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (str(owner_row[0]),),
                    )
                row = conn.execute(
                    """
                    WITH locked_v AS (
                        SELECT v.id, v.status, v.content_id, v.content_hash
                        FROM material_versions v
                        WHERE v.id = %s
                        FOR UPDATE
                    )
                    SELECT
                        lv.status,
                        lv.content_id,
                        (SELECT mc.storage_key FROM material_contents mc WHERE mc.id = lv.content_id) AS mc_storage_key,
                        EXISTS (SELECT 1 FROM material_contents mc WHERE mc.storage_key = %s) AS in_contents,
                        (lv.content_id IS NOT NULL AND EXISTS (
                            SELECT 1 FROM material_contents mc WHERE mc.id = lv.content_id
                        )) AS mc_exists,
                        lv.content_hash
                    FROM (SELECT 1) AS _probe
                    LEFT JOIN locked_v lv ON TRUE
                    """,
                    (key, key),
                ).fetchone()
                if row is None:
                    v_status, v_content_id, mc_storage_key, in_contents, mc_exists, v_content_hash = (
                        None, None, None, False, False, None
                    )
                elif len(row) == 1:
                    if row[0]:
                        continue
                    v_status, v_content_id, mc_storage_key, in_contents, mc_exists, v_content_hash = (
                        None, None, None, False, False, None
                    )
                elif len(row) == 5:
                    v_status, v_content_id, mc_storage_key, in_contents, mc_exists = row
                    v_content_hash = None
                else:
                    v_status, v_content_id, mc_storage_key, in_contents, mc_exists, v_content_hash = row
                if in_contents:
                    continue
                if (
                    v_status == "FAILED"
                    or (
                        v_status == "READY"
                        and v_content_id is not None
                        and mc_exists
                        and (mc_storage_key is not None or v_content_hash == "demo-v1")
                        and mc_storage_key != key
                    )
                    or (v_status is None and path.stat().st_mtime < cutoff)
                ):
                    path.unlink(missing_ok=True)
        except (FileNotFoundError, ValueError):
            continue
