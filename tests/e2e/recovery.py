"""Somente no projeto Compose descartável, com um worker e seu banco exclusivo.

Executar com docker compose exec -T knowledge-worker python - < tests/e2e/recovery.py
O cenário cria IDs e arquivos próprios e não remove mensagens preexistentes da DLQ.
"""
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

import pika
import psycopg

from src.events import enqueue
from src.worker.jobs import COMMAND, claim, complete

storage = Path(os.environ["PRIVATE_STORAGE_DIR"])
data = b"# Teste\nReentrega em ambiente descartavel."


def wait_for(description, check, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        broker.sleep(0.2)
    raise AssertionError(f"Tempo esgotado: {description}")


def create_job(*, missing=False, reserve=False):
    mid, vid = uuid4(), uuid4()
    with db.transaction():
        db.execute("""
            INSERT INTO materials(id, owner_id, collection_id, current_version_id, name)
            VALUES (%s,%s,%s,%s,'Teste.md')
        """, (mid, uuid4(), uuid4(), vid))
        db.execute("""
            INSERT INTO material_versions(id, material_id, media_type, content_hash)
            VALUES (%s,%s,'text/markdown',%s)
        """, (vid, mid, hashlib.sha256(data).hexdigest()))
        if not missing:
            (storage / str(vid)).write_bytes(data)
        eid = enqueue(db, COMMAND, mid, vid, uuid4())
        envelope, = db.execute("SELECT payload FROM outbox_events WHERE id=%s", (eid,)).fetchone()
        lease = None
        if reserve:
            # Interromper deterministicamente entre a reserva e a confirmação do worker.
            lease, _, _, _ = claim(db, envelope)
            db.execute("UPDATE outbox_events SET published_at=now() WHERE id=%s", (eid,))
    return mid, vid, envelope, lease


def send(envelope):
    ch.basic_publish(
        exchange="knowledge.commands", routing_key=COMMAND, mandatory=True,
        body=json.dumps(envelope).encode(), properties=pika.BasicProperties(delivery_mode=2),
    )


def wait_message(queue, predicate, *, reject=False):
    def find():
        method, _, body = ch.basic_get(queue=queue, auto_ack=False)
        if not method:
            return None
        try:
            msg = json.loads(body)
        except ValueError:
            return None
        # Mensagens de outros cenários ficam sem ACK até o fechamento do canal.
        if isinstance(msg, dict) and predicate(msg):
            if reject:
                ch.basic_reject(method.delivery_tag, requeue=False)
            else:
                ch.basic_ack(method.delivery_tag)
            return msg
        return None
    return wait_for(f"mensagem enviada a {queue}", find)


def fence():
    # Com consumidor único, a rejeição deste envelope inválido confirma que a
    # entrega anterior já foi processada. Não depender de uma espera fixa.
    marker = str(uuid4())
    send({"marker": marker})
    wait_message("knowledge.process.v1.dlq", lambda msg: msg.get("marker") == marker)


def snapshot(vid):
    return db.execute("""
        SELECT v.status, v.attempts, ARRAY(
            SELECT c.id FROM chunks c
            WHERE c.version_id=v.id OR (v.content_id IS NOT NULL AND c.content_id=v.content_id)
            ORDER BY c.id
        )
        FROM material_versions v WHERE v.id=%s
    """, (vid,)).fetchone()


def assert_retry_limit():
    mid, vid, _, _ = create_job(missing=True)
    failed = wait_message("knowledge.process.v1.dlq",
                          lambda msg: msg.get("payload", {}).get("versionId") == str(vid))
    assert snapshot(vid) == ("FAILED", 3, [])
    error, = db.execute("SELECT error_code FROM material_versions WHERE id=%s", (vid,)).fetchone()
    assert error == "PROCESSING_FAILED"
    attempts = db.execute("""
        SELECT e.id, EXTRACT(EPOCH FROM e.available_at-e.created_at)
        FROM outbox_events e JOIN consumed_events c ON e.id=c.event_id
        WHERE e.payload->'payload'->>'materialId'=%s AND e.type=%s
        ORDER BY e.created_at
    """, (str(mid), COMMAND)).fetchall()
    assert [delay for _, delay in attempts] == [0, 2, 4]
    assert str(attempts[-1][0]) == failed["eventId"]
    print("CT-05 OK: arquivo ausente, três tentativas, atrasos 2/4 s, FAILED e DLQ")


def assert_duplicate():
    mid, vid, envelope, _ = create_job()
    wait_for("conclusão lexical", lambda: snapshot(vid)[0] == "READY")
    before = snapshot(vid)
    assert before[1] == 1 and len(before[2]) == 1
    send(envelope)
    fence()
    assert snapshot(vid) == before
    assert db.execute("""
        SELECT count(*) FROM outbox_events
        WHERE payload->'payload'->>'materialId'=%s AND type='DocumentReady.v1'
    """, (str(mid),)).fetchone() == (1,)
    print("CT-04 OK: reenvio do mesmo envelope após o efeito preservou trecho e evento únicos")


def assert_lease_recovery():
    mid, vid, envelope, old_lease = create_job(reserve=True)
    # Deslocar os dois instantes em vez de aguardar o timeout de uma reserva.
    with db.transaction():
        db.execute("UPDATE outbox_events SET published_at=now()-interval '1 minute' WHERE id=%s",
                   (envelope["eventId"],))
        db.execute("UPDATE material_versions SET lease_until=now()-interval '1 second' WHERE id=%s",
                   (vid,))
    wait_for("retomada da reserva vencida", lambda: snapshot(vid)[0] == "READY")
    before = snapshot(vid)
    assert before[1] == 2 and len(before[2]) == 1
    with db.transaction():
        assert complete(db, envelope, old_lease, 1, None, "PROCESSING_FAILED")
    assert snapshot(vid) == before
    print("CT-04 OK: reserva vencida retomada, conclusão antiga sem efeito")

    # A projeção Study ainda é opcional. Rejeitar somente o evento deste cenário.
    event = wait_message("study.materials.v1", lambda msg: (
        msg.get("type") == "DocumentReady.v1" and
        msg.get("payload", {}).get("materialId") == str(mid)
    ), reject=True)
    rejected = wait_message("study.materials.v1.dlq",
                            lambda msg: msg.get("eventId") == event["eventId"])
    assert rejected == event
    print("T005-I6 OK: DocumentReady.v1 entregue à fila de Study e rejeitado para a DLQ correta")


def assert_delete():
    mid, vid, envelope, lease = create_job(reserve=True)
    assert snapshot(vid)[0] == "PROCESSING"
    db.execute("UPDATE materials SET status='DELETING' WHERE id=%s", (mid,))
    with db.transaction():
        assert complete(db, envelope, lease, 1, {"chunks": [({"section": "Teste"}, "tardio")],
                                                "missing": []}, None)
    wait_for("exclusão terminal", lambda: db.execute(
        "SELECT status FROM materials WHERE id=%s", (mid,)).fetchone() == ("DELETED",))
    send(envelope)
    fence()
    assert snapshot(vid) is None
    assert not (storage / str(vid)).exists()
    assert db.execute("SELECT count(*) FROM chunks WHERE version_id=%s", (vid,)).fetchone() == (0,)
    assert db.execute("""
        SELECT type FROM outbox_events WHERE payload->'payload'->>'materialId'=%s
        ORDER BY created_at
    """, (str(mid),)).fetchall() == [(COMMAND,), ("DocumentDeleted.v1",)]
    print("CT-09 OK: exclusão durante PROCESSING impediu confirmação tardia e recriação")


with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    with pika.BlockingConnection(pika.URLParameters(os.environ["RABBITMQ_URL"])) as broker:
        ch = broker.channel()
        ch.confirm_delivery()
        assert_retry_limit()
        assert_duplicate()
        assert_lease_recovery()
        assert_delete()
