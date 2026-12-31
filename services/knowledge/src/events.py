"""Envelopes v1 gravados na mesma transação do efeito de domínio."""
from datetime import datetime, timezone
from uuid import uuid4

from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb


def enqueue(conn, kind, material_id, version_id, correlation_id, *, delay=0, **extra):
    event_id = uuid4()
    with conn.cursor(row_factory=tuple_row) as cur:
        cur.execute(
            "UPDATE materials SET revision=revision+1 WHERE id=%s RETURNING revision",
            (material_id,),
        )
        revision, = cur.fetchone()
        envelope = {
            "eventId": str(event_id),
            "type": kind,
            "schemaVersion": 1,
            "occurredAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "correlationId": str(correlation_id),
            "aggregate": {"materialId": str(material_id), "revision": revision},
            "payload": {"materialId": str(material_id), "versionId": str(version_id),
                        **{key: str(value) for key, value in extra.items()}},
        }
        cur.execute(
            """INSERT INTO outbox_events(id, type, payload, available_at)
               VALUES(%s,%s,%s,now()+%s * interval '1 second')""",
            (event_id, kind, Jsonb(envelope), delay),
        )
    return event_id
