import json
import os
import time
import pika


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


def main() -> None:
    rabbitmq_url = os.environ.get("RABBITMQ_URL", "")
    if not rabbitmq_url:
        raise RuntimeError("RABBITMQ_URL é obrigatório")

    while True:
        try:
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
