"""Somente em broker descartável vazio, antes de iniciar o Study e os consumidores."""
import json
import os
from uuid import uuid4

import pika
import psycopg

from src.db import PgKnowledgeStore
from src.events import enqueue
from src.worker.main import assert_topology, publish

url = os.environ["DATABASE_URL"]
PgKnowledgeStore(url).apply_migrations()
queue = "study.materials.v1"
route = dict(queue=queue, exchange="knowledge.events", routing_key="DocumentReady.v1")

with psycopg.connect(url, autocommit=True) as db, pika.BlockingConnection(
    pika.URLParameters(os.environ["RABBITMQ_URL"])
) as broker:
    probe = broker.channel()
    try:
        probe.queue_declare(queue=queue, passive=True)
    except pika.exceptions.ChannelClosedByBroker as error:
        assert error.reply_code == 404
    else:
        raise AssertionError("Exige broker novo sem fila de Study")

    ch = broker.channel()
    assert_topology(ch)
    ch.confirm_delivery()
    # Sonda isolada na transação externa. Rollback inclusive das revisões de teste.
    with db.transaction(force_rollback=True):
        mid, cid, vid = uuid4(), uuid4(), uuid4()
        db.execute("INSERT INTO materials(id, owner_id, collection_id) VALUES(%s,%s,%s)",
                   (mid, uuid4(), cid))
        ready = enqueue(db, "DocumentReady.v1", mid, vid, uuid4(), collectionId=cid)
        publish(db, ch)
        assert json.loads(ch.basic_get(queue, auto_ack=True)[2])["eventId"] == str(ready)
        print("B1 OK: entrega confirmada antes de iniciar Study")

        ch.queue_unbind(**route)
        pending = enqueue(db, "DocumentReady.v1", mid, uuid4(), uuid4(), collectionId=cid)
        # now() é constante na transação. Forçar o retorno antes do comando.
        db.execute("UPDATE outbox_events SET available_at=now()-interval '1 second' WHERE id=%s", (pending,))
        command = enqueue(db, "ProcessDocument.v1", mid, uuid4(), uuid4())
        publish(db, ch)
        assert db.execute("SELECT published_at IS NULL AND available_at > now() FROM outbox_events WHERE id=%s",
                          (pending,)).fetchone() == (True,)
        assert json.loads(ch.basic_get("knowledge.process.v1", auto_ack=True)[2])["eventId"] == str(command)
        # Antecipar o vencimento sem alterar o relógio do broker.
        db.execute("UPDATE outbox_events SET available_at=now() WHERE id=%s", (pending,))
        publish(db, ch)
        assert json.loads(ch.basic_get(queue, auto_ack=True)[2])["eventId"] == str(pending)
        assert db.execute("SELECT published_at IS NOT NULL FROM outbox_events WHERE id=%s",
                          (pending,)).fetchone() == (True,)
        print("B1 OK: retorno não bloqueou comando, worker restaurou ligação e preservou eventId")
