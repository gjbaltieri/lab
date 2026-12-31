"""Extração isolada. O processo filho só recebe os bytes do documento."""

import io
import json
import logging
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 50
MAX_CHUNKS = 3000
CHUNK_SIZE = 2000

WORD_RE = re.compile(r"[^\W_]+")
TERM_RE = re.compile(r"[^\W\d_]{3,}")
TOP_TERMS_LIMIT = 8

STOPWORDS = frozenset({
    # PT-BR
    "para", "com", "sem", "por", "perante", "ante", "após", "até", "contra", "desde",
    "entre", "sobre", "sob", "trás", "uma", "uns", "umas", "dos", "das", "nos", "nas",
    "pelos", "pelas", "pelo", "pela", "aos", "que", "quem", "qual", "quais", "cujo",
    "cuja", "como", "onde", "quando", "porque", "pois", "mas", "porém", "contudo",
    "todavia", "entretanto", "portanto", "logo", "assim", "então", "não", "sim", "nem",
    "também", "mais", "menos", "muito", "muita", "muitos", "muitas", "pouco", "pouca",
    "poucos", "poucas", "todo", "toda", "todos", "todas", "tudo", "nada", "algo",
    "alguém", "ninguém", "cada", "outro", "outra", "outros", "outras", "mesmo",
    "mesma", "mesmos", "mesmas", "próprio", "própria", "tal", "tais", "esse", "essa",
    "esses", "essas", "este", "esta", "estes", "estas", "isso", "isto", "aquele",
    "aquela", "aqueles", "aquelas", "aquilo", "seu", "sua", "seus", "suas", "meu",
    "minha", "meus", "minhas", "nosso", "nossa", "nossos", "nossas", "dele", "dela",
    "deles", "delas", "você", "vocês", "eles", "elas", "nós", "vós", "ser", "estar",
    "ter", "haver", "fazer", "vir", "ver", "dar", "poder", "dever", "saber", "querer",
    "foi", "foram", "era", "eram", "será", "serão", "seja", "sejam", "está", "estão",
    "estava", "estavam", "esteja", "tem", "têm", "tinha", "tinham", "teve", "tiveram",
    "tenha", "houve", "havia", "são", "sou", "somos", "for", "forem", "fosse", "fossem",
    "aqui", "ali", "agora", "hoje", "ontem", "amanhã", "sempre", "nunca", "jamais",
    "ainda", "apenas", "somente", "bem", "mal", "num", "numa", "nuns", "numas", "dum",
    "duma", "duns", "dumas", "disso", "disto", "daquilo", "nisso", "nisto", "naquilo",
    "desse", "dessa", "nesse", "nessa", "deste", "desta", "neste", "nesta",
    # EN
    "the", "and", "for", "are", "but", "not", "you", "all", "can", "had", "her",
    "was", "one", "our", "out", "has", "his", "how", "its", "may", "new", "now",
    "old", "see", "two", "way", "who", "did", "get", "let", "put", "say", "she",
    "too", "use", "with", "that", "this", "from", "they", "will", "have", "been",
    "more", "when", "some", "them", "than", "into", "only", "over", "such", "make",
    "like", "time", "just", "know", "take", "your", "good", "each", "most", "also",
    "very", "what", "were", "which", "their", "there", "these", "those", "would",
    "about", "could", "other", "after", "first", "being", "where", "while", "should",
    "through", "before", "between", "because", "during", "without", "within", "under",
    "above", "below", "against", "until", "since", "both", "few", "many", "much",
    "any", "every", "own", "same", "don",
})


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


def compute_stats(chunks):
    """Calcula contagem de palavras e os termos mais frequentes de forma determinística."""
    word_count = 0
    norm_counts: Counter[str] = Counter()
    surface_counts: dict[str, Counter[str]] = {}
    first_seen: dict[str, int] = {}
    for _, text in chunks:
        word_count += len(WORD_RE.findall(text))
        for token in TERM_RE.findall(text):
            if len(token) > 64:
                continue
            norm = token.casefold()
            if norm in STOPWORDS:
                continue
            norm_counts[norm] += 1
            if norm not in first_seen:
                first_seen[norm] = len(first_seen)
            surface_counts.setdefault(norm, Counter())[token] += 1

    ranked = sorted(norm_counts, key=lambda norm: (-norm_counts[norm], first_seen[norm]))[:TOP_TERMS_LIMIT]
    top_terms = [
        min(surface_counts[norm].items(), key=lambda item: (-item[1], item[0].casefold() != item[0], item[0]))[0]
        for norm in ranked
    ]
    return word_count, top_terms


def extract(data, kind):
    if not data or len(data) > MAX_BYTES:
        raise InvalidDocument("INVALID_DOCUMENT")
    missing, chunks, page_count = [], [], None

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
        page_count = len(reader.pages)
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
    word_count, top_terms = compute_stats(chunks)
    return {
        "chunks": chunks,
        "missing": missing,
        "pageCount": page_count,
        "wordCount": word_count,
        "chunkCount": len(chunks),
        "topTerms": top_terms,
    }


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
