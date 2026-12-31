import json
import os
import time
from pathlib import Path

import pika
import psycopg

from src.db import PgKnowledgeStore
from src.worker.jobs import COMMAND, parse_command, process, reconcile, sweep_files

STUDY_EVENTS = (
    "DocumentReady.v1",
    "DocumentFailed.v1",
    "EmbeddingStatusChanged.v1",
    "DocumentDeleted.v1",
)


def assert_topology(channel: pika.adapters.blocking_connection.BlockingChannel) -> None:
    # O primeiro publish deve poder ocorrer mesmo antes do healthcheck de Study.
    for exchange, queue, keys in (
        ("knowledge.commands", "knowledge.process.v1", (COMMAND,)),
        ("knowledge.events", "study.materials.v1", STUDY_EVENTS),
    ):
        channel.exchange_declare(exchange=exchange, exchange_type="direct", durable=True)
        channel.queue_declare(queue=f"{queue}.dlq", durable=True)
        channel.queue_declare(
            queue=queue,
            durable=True,
            arguments={
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": f"{queue}.dlq",
            },
        )
        for key in keys:
            channel.queue_bind(queue=queue, exchange=exchange, routing_key=key)


def ensure_schema_ready(store: PgKnowledgeStore) -> None:
    if not store.check_health():
        raise RuntimeError("Esquema do Knowledge DB ainda não está pronto")


def log(msg, level="info", **fields):
    print(json.dumps({"service": "knowledge-worker", "level": level, "msg": msg, **fields}), flush=True)


def publish(db, ch):
    repair_routes = False
    with db.transaction():
        rows = db.execute("""
            SELECT id, type, payload FROM outbox_events
            WHERE published_at IS NULL AND available_at <= now()
            ORDER BY available_at, id LIMIT 10 FOR UPDATE SKIP LOCKED
        """).fetchall()
        for event_id, kind, envelope in rows:
            try:
                ch.basic_publish(
                    exchange="knowledge.commands" if kind == COMMAND else "knowledge.events",
                    routing_key=kind, mandatory=True,
                    body=json.dumps(envelope).encode(),
                    properties=pika.BasicProperties(
                        delivery_mode=2, content_type="application/json", message_id=str(event_id)),
                )
            except (pika.exceptions.UnroutableError, pika.exceptions.NackError) as exc:
                # Só adiar a linha afetada, mantendo o eventId e liberando a fila
                # para consumo. Uma falha de conexão ainda desfaz a transação.
                db.execute("""
                    UPDATE outbox_events SET available_at=now()+interval '5 seconds'
                    WHERE id=%s
                """, (event_id,))
                log("publish_deferred", "warn", eventId=str(event_id), error=type(exc).__name__)
                if isinstance(exc, pika.exceptions.UnroutableError):
                    repair_routes = True
                continue
            db.execute("UPDATE outbox_events SET published_at=now() WHERE id=%s", (event_id,))
    if repair_routes:
        assert_topology(ch)


def run(db, broker, storage):
    ch = broker.channel()
    assert_topology(ch)
    ch.confirm_delivery()
    log("topology_ready")
    next_sweep = 0
    while True:
        reconcile(db, storage)
        if time.monotonic() >= next_sweep:
            sweep_files(db, storage)
            next_sweep = time.monotonic() + 60
        publish(db, ch)
        method, _, body = ch.basic_get(queue="knowledge.process.v1", auto_ack=False)
        if not method:
            broker.sleep(0.5)
            continue
        msg = parse_command(body)
        if not msg or method.routing_key != COMMAND:
            log("invalid_command", "warn")
            ch.basic_reject(method.delivery_tag, requeue=False)
            continue
        if process(db, storage, msg):
            ch.basic_ack(method.delivery_tag)
            log("command_ack", correlationId=msg["correlationId"], redelivered=method.redelivered)
        else:
            ch.basic_reject(method.delivery_tag, requeue=False)
            log("command_rejected", "warn", correlationId=msg["correlationId"])


def main() -> None:
    database_url = os.environ.get("DATABASE_URL", "")
    rabbitmq_url = os.environ.get("RABBITMQ_URL", "")
    if not database_url or not rabbitmq_url:
        raise RuntimeError("DATABASE_URL e RABBITMQ_URL são obrigatórios")

    store = PgKnowledgeStore(database_url)
    storage = Path(os.environ["PRIVATE_STORAGE_DIR"])
    params = pika.URLParameters(rabbitmq_url)
    params.blocked_connection_timeout = 15

    while True:
        try:
            ensure_schema_ready(store)
            with psycopg.connect(database_url, autocommit=True) as db:
                with pika.BlockingConnection(params) as broker:
                    run(db, broker, storage)
        except Exception as exc:
            log("retrying", "warn", error=type(exc).__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
