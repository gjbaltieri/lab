import json
import os
import time
import pika

from src.api.app import PgKnowledgeStore


def assert_topology(channel: pika.adapters.blocking_connection.BlockingChannel) -> None:
    channel.exchange_declare(exchange="knowledge.commands", exchange_type="direct", durable=True)
    channel.exchange_declare(exchange="knowledge.events", exchange_type="direct", durable=True)

    channel.queue_declare(queue="knowledge.process.v1.dlq", durable=True)
    channel.queue_declare(
        queue="knowledge.process.v1",
        durable=True,
        arguments={
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": "knowledge.process.v1.dlq",
        },
    )
    channel.queue_bind(queue="knowledge.process.v1", exchange="knowledge.commands", routing_key="ProcessDocument.v1")


def ensure_schema_ready(store: PgKnowledgeStore) -> None:
    store.apply_migrations()
    if not store.check_health():
        raise RuntimeError("Esquema do Knowledge DB incompleto após migração")


def main() -> None:
    database_url = os.environ.get("DATABASE_URL", "")
    rabbitmq_url = os.environ.get("RABBITMQ_URL", "")
    if not database_url or not rabbitmq_url:
        raise RuntimeError("DATABASE_URL e RABBITMQ_URL são obrigatórios")

    store = PgKnowledgeStore(database_url)

    while True:
        try:
            ensure_schema_ready(store)
            conn = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
            ch = conn.channel()
            assert_topology(ch)
            print(json.dumps({"level": "info", "service": "knowledge-worker", "msg": "topology_ready"}), flush=True)
            conn.close()
            time.sleep(30)
        except Exception as exc:
            print(json.dumps({"level": "warn", "service": "knowledge-worker", "msg": "retrying", "error": str(exc)}), flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
