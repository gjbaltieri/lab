import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pika

from src.worker.extract import CHUNK_SIZE, MAX_CHUNKS, InvalidDocument, extract, isolated_extract
from src.worker.jobs import COMMAND, complete, parse_command, sweep_files
from src.worker.main import assert_topology, publish


def command():
    mid = str(uuid4())
    return {
        "eventId": str(uuid4()), "type": COMMAND, "schemaVersion": 1,
        "occurredAt": "2026-12-30T00:00:00Z", "correlationId": str(uuid4()),
        "aggregate": {"materialId": mid, "revision": 1},
        "payload": {"materialId": mid, "versionId": str(uuid4())},
    }


class ExtractionTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "linux", "O worker com limites de recursos roda em Linux")
    def test_isolated_extract_outside_project_root(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                os.chdir(directory)
                result = isolated_extract("# Seção\nExemplo".encode(), "MARKDOWN")
                self.assertEqual(result["chunks"], [[{"section": "Seção"}, "# Seção\nExemplo"]])
                with self.assertRaisesRegex(InvalidDocument, "NO_EXTRACTABLE_TEXT"):
                    isolated_extract(b"  ", "MARKDOWN")
            finally:
                os.chdir(previous)

    @unittest.skipUnless(sys.platform == "linux", "Limites do contêiner Linux")
    def test_extractor_applies_cpu_and_memory_limits_in_child(self):
        script = """
import resource
from src.worker.extract import limit_resources
limit_resources()
assert resource.getrlimit(resource.RLIMIT_CPU) == (8, 9)
assert resource.getrlimit(resource.RLIMIT_AS) == (384 << 20, 384 << 20)
"""
        subprocess.run([sys.executable, "-c", script], timeout=12, check=True)

    @patch.dict(os.environ, {"PYTHONPATH": "example", "DATABASE_URL": "private",
                             "RABBITMQ_URL": "private", "INTERNAL_SERVICE_TOKEN": "private"})
    @patch("src.worker.extract.subprocess.run")
    def test_timeout_and_restricted_environment(self, run):
        run.side_effect = subprocess.TimeoutExpired("extract", 12)
        with self.assertRaises(subprocess.TimeoutExpired):
            isolated_extract(b"text", "MARKDOWN")
        options = run.call_args.kwargs
        self.assertEqual(options["timeout"], 12)
        self.assertEqual(options["env"]["PYTHONPATH"], "example")
        self.assertEqual(options["env"]["PYTHONUTF8"], "1")
        for key in ("DATABASE_URL", "RABBITMQ_URL", "INTERNAL_SERVICE_TOKEN"):
            self.assertNotIn(key, options["env"])

    def test_encrypted_pdf(self):
        from pypdf import PdfWriter

        writer = PdfWriter()
        writer.add_blank_page(width=80, height=80)
        writer.encrypt("test-only")
        stream = io.BytesIO()
        writer.write(stream)
        with self.assertRaisesRegex(InvalidDocument, "INVALID_DOCUMENT"):
            extract(stream.getvalue(), "PDF")

    def test_chunk_limit(self):
        data = b"# Heading\n" * MAX_CHUNKS
        self.assertEqual(len(extract(data, "MARKDOWN")["chunks"]), MAX_CHUNKS)
        with self.assertRaisesRegex(InvalidDocument, "INVALID_DOCUMENT"):
            extract(data + b"# Overflow", "MARKDOWN")

    def test_markdown_locations_and_size(self):
        md = "Texto inicial\n# Memória\n" + "atenção " * 600 + "\n## Síntese\nConclusões"
        result = extract(md.encode(), "MARKDOWN")
        chunks = result["chunks"]
        self.assertEqual(chunks[0][0], {"section": "Início"})
        self.assertEqual(chunks[1][0], {"section": "Memória"})
        self.assertEqual(chunks[-1][0], {"section": "Síntese"})
        self.assertTrue(all(0 < len(text) <= CHUNK_SIZE for loc, text in chunks))
        self.assertEqual(result["missing"], [])

    def test_markdown_rejects_binary_or_empty(self):
        for data in (b"\0", b"", b"  \n"):
            with self.assertRaises(InvalidDocument):
                extract(data, "MARKDOWN")

    def test_mixed_pdf_retains_original_page_numbers(self):
        with patch("pypdf.PdfReader") as reader:
            pages = [MagicMock() for _ in range(3)]
            for page, text in zip(pages, ["capa", "", "anexo"]):
                page.extract_text.return_value = text
            reader.return_value.is_encrypted = False
            reader.return_value.pages = pages
            result = extract(b"%PDF", "PDF")
            self.assertEqual(result["missing"], [2])
            self.assertEqual(result["chunks"], [({"page": 1}, "capa"), ({"page": 3}, "anexo")])

    def test_pdf_no_text_and_page_limit(self):
        from pypdf import PdfWriter

        for pages, expected in [(1, "NO_EXTRACTABLE_TEXT"), (51, "PAGE_LIMIT_EXCEEDED")]:
            writer = PdfWriter()
            for _ in range(pages):
                writer.add_blank_page(width=80, height=80)
            stream = io.BytesIO()
            writer.write(stream)
            with self.assertRaisesRegex(InvalidDocument, expected):
                extract(stream.getvalue(), "PDF")


class DeliveryTests(unittest.TestCase):
    def test_topology_does_not_depend_on_study(self):
        ch = MagicMock()
        assert_topology(ch)
        for queue in ("knowledge.process.v1", "study.materials.v1"):
            ch.queue_declare.assert_any_call(queue=f"{queue}.dlq", durable=True)
            ch.queue_declare.assert_any_call(queue=queue, durable=True, arguments={
                "x-dead-letter-exchange": "", "x-dead-letter-routing-key": f"{queue}.dlq",
            })
        ch.queue_bind.assert_any_call(queue="knowledge.process.v1", exchange="knowledge.commands",
                                      routing_key=COMMAND)
        for key in ("DocumentReady.v1", "DocumentFailed.v1", "DocumentDeleted.v1", "EmbeddingStatusChanged.v1"):
            ch.queue_bind.assert_any_call(queue="study.materials.v1", exchange="knowledge.events",
                                          routing_key=key)

    @patch("src.worker.main.log")
    def test_unconfirmed_event_does_not_block_next_command(self, log):
        for error in (pika.exceptions.UnroutableError([]), pika.exceptions.NackError([])):
            with self.subTest(error=type(error)):
                event, cmd = command(), command()
                event["type"] = "DocumentDeleted.v1"
                db, ch = MagicMock(), MagicMock()
                db.execute.return_value.fetchall.return_value = [
                    (msg["eventId"], msg["type"], msg) for msg in (event, cmd)
                ]
                ch.basic_publish.side_effect = [error, None]
                publish(db, ch)
                self.assertEqual(ch.basic_publish.call_count, 2)
                self.assertTrue(all(c.kwargs["mandatory"] for c in ch.basic_publish.call_args_list))
                _, deferred, sent = db.execute.call_args_list
                self.assertIn("SET available_at=", deferred.args[0])
                self.assertEqual(deferred.args[1], (event["eventId"],))
                self.assertIn("SET published_at=", sent.args[0])
                self.assertEqual(sent.args[1], (cmd["eventId"],))
                if isinstance(error, pika.exceptions.UnroutableError):
                    ch.queue_bind.assert_any_call(queue="study.materials.v1", exchange="knowledge.events",
                                                  routing_key=event["type"])

    def test_strict_envelope(self):
        msg = command()
        self.assertEqual(parse_command(json.dumps(msg)), msg)
        for invalid in [
            {**msg, "type": "DocumentDeleted.v1"},
            {**msg, "schemaVersion": True},
            {**msg, "correlationId": "invalid"},
            {**msg, "payload": command()["payload"]},
            {**msg, "payload": {**msg["payload"], "path": "/not-allowed"}},
        ]:
            self.assertIsNone(parse_command(json.dumps(invalid)))
        self.assertIsNone(parse_command(b"{"))

    def test_no_publication_marker_on_broker_failure(self):
        msg, db, ch = command(), MagicMock(), MagicMock()
        db.execute.return_value.fetchall.return_value = [(msg["eventId"], COMMAND, msg)]
        ch.basic_publish.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            publish(db, ch)
        self.assertEqual(db.execute.call_count, 1)
        self.assertTrue(ch.basic_publish.call_args.kwargs["mandatory"])
        self.assertEqual(ch.basic_publish.call_args.kwargs["properties"].delivery_mode, 2)

    @patch("src.worker.jobs.enqueue")
    def test_retry_delayed_then_terminal_dlq(self, enqueue):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = ("PROCESSING", uuid4())
        for attempts in (1, 2, 3):
            ack = complete(db, command(), uuid4(), attempts, None, "PROCESSING_FAILED")
            if attempts < 3:
                self.assertTrue(ack)
                self.assertEqual(enqueue.call_args.args[1], COMMAND)
                self.assertEqual(enqueue.call_args.kwargs["delay"], 2 ** attempts)
            else:
                self.assertFalse(ack)
                self.assertEqual(enqueue.call_args.args[1], "DocumentFailed.v1")

    @patch("src.worker.jobs.enqueue")
    def test_late_completion_cannot_index(self, enqueue):
        for status in ("DELETING", "DELETED", "PROCESSING"):
            db = MagicMock()
            db.execute.return_value.fetchone.side_effect = [(status, uuid4()), None]
            self.assertTrue(complete(db, command(), uuid4(), 1, None, None))
            db.cursor.assert_not_called()
            enqueue.assert_not_called()

    def test_only_old_orphan_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage, db = Path(tmp), MagicMock()
            db.execute.return_value.fetchone.return_value = None
            old = storage / f"{uuid4()}.tmp"
            recent = storage / str(uuid4())
            old.touch()
            recent.touch()
            os.utime(old, (time.time() - 4000,) * 2)
            sweep_files(db, storage)
            self.assertFalse(old.exists())
            self.assertTrue(recent.exists())
