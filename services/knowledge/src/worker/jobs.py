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
    if transient and attempts < MAX_ATTEMPTS:
        status, kind = "PENDING", COMMAND
        extra["delay"] = 2 ** attempts
    elif error:
        status, kind = "FAILED", "DocumentFailed.v1"
        extra["errorCode"] = error
    else:
        status, kind = "READY", "DocumentReady.v1"
        extra["collectionId"] = str(material[1])
        with conn.cursor() as cur:
            cur.executemany("""
                INSERT INTO chunks(id, version_id, page_or_section, content)
                VALUES (%s,%s,%s,%s)
            """, [(uuid4(), vid, str(next(iter(loc.values()))), content)
                  for loc, content in result["chunks"]])
    conn.execute("""
        UPDATE material_versions SET status=%s, pages_without_text=%s,
            error_code=%s, run_id=NULL, lease_until=NULL WHERE id=%s
    """, (status, result["missing"] if result else [], extra.get("errorCode"), vid))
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


def reconcile(conn, storage: Path):
    with conn.transaction():
        deleting = conn.execute("""
            SELECT id, current_version_id FROM materials WHERE status='DELETING'
            ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED
        """).fetchone()
        if deleting:
            mid, vid = deleting
            for (version,) in conn.execute("SELECT id FROM material_versions WHERE material_id=%s", (mid,)):
                (storage / str(version)).unlink(missing_ok=True)
            # O cascade apaga todos os trechos e seus índices na mesma transação.
            conn.execute("DELETE FROM material_versions WHERE material_id=%s", (mid,))
            conn.execute("UPDATE materials SET status='DELETED', name=NULL WHERE id=%s", (mid,))
            enqueue(conn, "DocumentDeleted.v1", str(mid), str(vid), str(uuid4()))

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
            if str(UUID(path.stem)) != path.stem:
                continue
            row = conn.execute("SELECT status FROM material_versions WHERE id=%s", (path.stem,)).fetchone()
            if (row and row[0] == "FAILED") or (not row and path.stat().st_mtime < cutoff):
                path.unlink(missing_ok=True)
        except (FileNotFoundError, ValueError):
            continue
