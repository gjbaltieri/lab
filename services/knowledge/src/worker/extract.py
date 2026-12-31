"""Extração isolada. O processo filho só recebe os bytes do documento."""

import io
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 50
MAX_CHUNKS = 3000
CHUNK_SIZE = 2000


class InvalidDocument(ValueError):
    pass


def markdown_sections(text):
    title, lines, fence = "Início", [], None
    for line in text.splitlines():
        if fence:
            if line.strip().startswith(fence):
                fence = None
        elif match := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
            fence = match[1]
        elif match := re.match(r"^ {0,3}#{1,6}\s+(.+)", line):
            yield title, "\n".join(lines)
            title = match[1].strip().rstrip("#").strip()[:500] or "Seção"
            lines = []
        lines.append(line)
    yield title, "\n".join(lines)


def segments(text):
    text = text.replace("\x00", " ").strip()
    pos = 0
    while pos < len(text):
        end = pos + CHUNK_SIZE
        if end < len(text):
            boundary = text.rfind(" ", pos + CHUNK_SIZE // 2, end)
            if boundary > pos:
                end = boundary
        piece = text[pos:end].strip()
        if piece:
            yield piece
        pos = end


def extract(data, kind):
    if not data or len(data) > MAX_BYTES:
        raise InvalidDocument("INVALID_DOCUMENT")
    missing, chunks = [], []

    def add(location, text):
        for part in segments(text):
            if len(chunks) >= MAX_CHUNKS:
                raise InvalidDocument("INVALID_DOCUMENT")
            chunks.append((location, part))

    if kind == "PDF":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise InvalidDocument("INVALID_DOCUMENT")
        if len(reader.pages) > MAX_PAGES:
            raise InvalidDocument("PAGE_LIMIT_EXCEEDED")
        for page_no, page in enumerate(reader.pages, 1):
            count = len(chunks)
            add({"page": page_no}, page.extract_text() or "")
            if len(chunks) == count:
                missing.append(page_no)
    elif kind == "MARKDOWN":
        if b"\0" in data:
            raise InvalidDocument("INVALID_DOCUMENT")
        for section, text in markdown_sections(data.decode("utf-8-sig")):
            add({"section": section}, text)
    else:
        raise InvalidDocument("INVALID_DOCUMENT")
    if not chunks:
        raise InvalidDocument("NO_EXTRACTABLE_TEXT")
    return {"chunks": chunks, "missing": missing}


def isolated_extract(data, kind):
    # Herdar caminhos e locale sem expor credenciais de banco, broker ou serviços.
    allowed = ("PATH", "PYTHONPATH", "LANG", "LC_ALL", "SYSTEMROOT")
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [sys.executable, "-m", "src.worker.extract", kind],
        input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=12, check=True, env=env, cwd=Path(__file__).resolve().parents[2],
    )
    parsed = json.loads(result.stdout)
    if "error" in parsed:
        raise InvalidDocument(parsed["error"])
    return parsed


def limit_resources():
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (8, 9))
    resource.setrlimit(resource.RLIMIT_AS, (384 << 20, 384 << 20))


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    limit_resources()
    try:
        result = extract(sys.stdin.buffer.read(MAX_BYTES + 1), sys.argv[1])
    except InvalidDocument as exc:
        result = {"error": str(exc)}
    except Exception:
        result = {"error": "INVALID_DOCUMENT"}
    print(json.dumps(result, ensure_ascii=False))
