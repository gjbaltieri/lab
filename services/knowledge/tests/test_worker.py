import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

from src.worker.extract import CHUNK_SIZE, InvalidDocument, extract
from src.worker.jobs import COMMAND, complete, parse_command, sweep_files
from src.worker.main import publish


def command():
    mid = str(uuid4())
    return {
        "eventId": str(uuid4()), "type": COMMAND, "schemaVersion": 1,
        "occurredAt": "2026-12-30T00:00:00Z", "correlationId": str(uuid4()),
        "aggregate": {"materialId": mid, "revision": 1},
        "payload": {"materialId": mid, "versionId": str(uuid4())},
    }


class ExtractionTests(unittest.TestCase):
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
