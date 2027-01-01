"""Executar dentro de knowledge-api, somente em Compose descartável."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import io
import os
from pathlib import Path
import threading
import time
import urllib.parse
from uuid import UUID, uuid4

import httpx
import psycopg
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from src.db import MIGRATIONS, PgKnowledgeStore
from src.worker.extract import extract
from src.worker.jobs import sweep_files

ORIGIN = os.environ["PUBLIC_ORIGIN"]
STUDY = "/study/v1"
ROOT = "/knowledge/v1/collections/"
MD = "text/markdown"
PDF = "application/pdf"
CD1F184_005_SQL = """
ALTER TABLE materials
    ADD COLUMN IF NOT EXISTS original_name text;

UPDATE materials
SET original_name = name
WHERE original_name IS NULL
  AND name IS NOT NULL;
"""


def _sanitize_error_body(res):
    try:
        data = res.json()
    except ValueError:
        return f"<non-json bytes={len(res.content)}>"
    if isinstance(data, dict):
        safe = {
            k: data[k]
            for k in ("code", "message", "correlationId", "retryable", "status", "errorCode")
            if k in data
        }
        return safe or {"keys": sorted(data.keys())}
    return f"<json {type(data).__name__}>"


def _retry_after_seconds(res, default=0.25):
    raw = res.headers.get("retry-after")
    if not raw:
        return default
    try:
        return min(max(float(raw), 0.05), 5.0)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delay = (dt - datetime.now(timezone.utc)).total_seconds()
        return min(max(delay, 0.05), 5.0)
    except (TypeError, ValueError):
        return default


def post_upload(http_client, url, file, *, max_transient=3):
    for attempt in range(max_transient + 1):
        res = http_client.post(url, files={"file": file})
        if res.status_code == 202:
            return res
        body = _sanitize_error_body(res)
        code = body.get("code") if isinstance(body, dict) else None
        is_nginx_busy = (
            res.status_code == 429
            and isinstance(body, dict)
            and body.get("retryable") is True
            and body.get("message") == "Aguarde antes de repetir."
        )
        is_transient = res.status_code == 503 or is_nginx_busy or (
            res.status_code == 429 and code != "QUOTA_EXCEEDED" and "retry-after" in res.headers
        )
        if is_transient and attempt < max_transient:
            time.sleep(_retry_after_seconds(res))
            continue
        raise AssertionError(f"Upload inesperado em {url}: HTTP {res.status_code} {body}")
    raise AssertionError(f"Upload excedeu retentativas transitórias em {url}")


def poll_version(http_client, path, expected="READY", *, max_polls=75, interval=0.2, check_no_cookie=True):
    transient_retries = 0
    last_transient = None
    for _ in range(max_polls):
        state = http_client.get(path)
        if state.status_code in (429, 503):
            last_transient = (state.status_code, _sanitize_error_body(state))
            transient_retries += 1
            if transient_retries > 5:
                raise AssertionError(f"Erro transitório persistente ao consultar {path}: HTTP {last_transient[0]} {last_transient[1]}")
            time.sleep(_retry_after_seconds(state))
            continue
        assert state.status_code == 200, (
            f"Erro inesperado ao consultar {path}: HTTP {state.status_code} {_sanitize_error_body(state)}"
        )
        if check_no_cookie:
            assert "set-cookie" not in state.headers
        item = state.json()
        assert isinstance(item, dict) and "status" in item, (
            f"Resposta 200 sem status em {path}: keys={sorted(item.keys()) if isinstance(item, dict) else type(item).__name__}"
        )
        if item["status"] in ("READY", "FAILED"):
            assert item["status"] == expected, (item["status"], _sanitize_error_body(state))
            return item
        time.sleep(interval)
    raise AssertionError(f"Tempo de processamento excedido em {path}; último transitório={last_transient}")


def client(demo=False):
    http = httpx.Client(base_url="http://gateway", headers={"Origin": ORIGIN}, timeout=10)
    path = "/demo-sessions" if demo else "/auth/register"
    body = {} if demo else {"email": f"{uuid4()}@example.invalid", "password": str(uuid4())}
    res = http.post(STUDY + path, json=body)
    assert res.status_code == 201, (res.status_code, _sanitize_error_body(res))
    return http


def pdf(text):
    writer = PdfWriter()
    if text:
        page = writer.add_blank_page(400, 400)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 15 Tf 10 100 Td (Fotossintese vegetal) Tj ET")
        page[NameObject("/Contents")] = stream
    writer.add_blank_page(400, 400)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def upload(file):
    return user.post(materials, files={"file": file})


def finish(response, expected="READY"):
    assert response.status_code == 202, (response.status_code, _sanitize_error_body(response))
    return poll_version(user, response.headers["Location"], expected=expected, max_polls=75, interval=0.4)


def search(query):
    response = user.post(base + "/search", json={"query": query, "mode": "HYBRID"})
    assert response.status_code == 200, (response.status_code, _sanitize_error_body(response))
    body = response.json()
    assert body["modeUsed"] == "LEXICAL"
    return body["results"]


user, other, demo = client(), client(), client(True)
base = ROOT + user.post(STUDY + "/collections", json={"name": "Ciências"}).json()["collectionId"]
materials = base + "/materials"
public = ROOT + demo.get(STUDY + "/collections").json()[0]["collectionId"]
sample = ("aula.md", "# Óptica\nRefração luminosa".encode(), MD)
anonymous = httpx.post("http://gateway" + materials, headers={"Origin": ORIGIN}, files={"file": sample})
assert anonymous.status_code == 401 and "set-cookie" not in anonymous.headers
query = {"query": "revisão", "mode": "LEXICAL"}
response = demo.post(public + "/search", json=query)
assert response.json()["results"] and "Max-Age=" in response.headers["set-cookie"]
assert demo.post(public + "/materials", files={"file": sample}).status_code == 403
assert user.post(materials, files={"file": sample}, headers={"Origin": "null"}).status_code == 403
assert upload(("teste.bin", b"a", "application/octet-stream")).status_code == 415
assert upload(("grande.md", b"x" * (5 * 1024 * 1024 + 1), MD)).status_code == 413
with ThreadPoolExecutor(2) as pool:
    responses = sorted(pool.map(upload, [sample, sample]), key=lambda r: r.status_code)
assert [r.status_code for r in responses] == [200, 202], [r.status_code for r in responses]
assert all("Max-Age=" in r.headers["set-cookie"] for r in responses)
assert responses[0].json()["versionId"] == responses[1].json()["versionId"]
first = finish(responses[1])
hit = search("refração")[0]
assert hit["location"] == {"section": "Óptica"}
path = responses[1].headers["Location"] + "/chunks/" + hit["source"]["chunkId"]
assert user.get(path).json() == hit
internal = f"http://localhost:8000/knowledge/v1/internal/collections/{base.split('/')[-1]}/sources/validate"
service = {"Authorization": "Bearer " + os.environ["INTERNAL_SERVICE_TOKEN"]}
assert httpx.post(internal, json=hit["source"], headers=service).status_code == 204
target = materials + "/" + first["materialId"]
own_other = ROOT + user.post(STUDY + "/collections", json={"name": "História"}).json()["collectionId"]
assert not user.get(own_other + "/materials").json()
assert not user.post(own_other + "/search", json={"query": "refração", "mode": "LEXICAL"}).json()["results"]
for url in (path, responses[1].headers["Location"]):
    assert user.get(url.replace(base, own_other)).status_code == 404
wrong_collection = user.delete(target.replace(base, own_other))
assert wrong_collection.status_code == 404 and "set-cookie" not in wrong_collection.headers
for intruder in [other, demo]:
    for response in [intruder.get(materials), intruder.get(path), intruder.get(responses[1].headers["Location"]),
                     intruder.post(base + "/search", json=query), intruder.delete(target),
                     intruder.post(materials, files={"file": sample})]:
        assert response.status_code in (403, 404), response.status_code
        assert "Refração" not in response.text
print("CT-01/03/08/15 OK: isolamento entre usuários e coleções, demo, concorrência e fonte Markdown")
second = finish(upload(("aula.md", b"# Luz\nPrismas", MD)))
assert first["materialId"] == second["materialId"] and first["versionId"] != second["versionId"]
replay = upload(sample)
assert replay.status_code == 200 and replay.json()["versionId"] == first["versionId"]
assert [m["versionId"] for m in user.get(materials).json()] == [second["versionId"]]
assert not search("refração") and search("prismas") and user.get(path).status_code == 200
deleted = user.delete(target)
assert deleted.status_code == 202 and "Max-Age=" in deleted.headers["set-cookie"]
assert httpx.post(internal, json=hit["source"], headers=service).status_code == 404
assert user.get(path).status_code == 404 and not search("prismas")
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    for _ in range(40):
        if db.execute("SELECT status FROM materials WHERE id=%s", (first["materialId"],)).fetchone() == ("DELETED",):
            break
        time.sleep(.25)
    else:
        raise AssertionError("Exclusão não reconciliada")
    assert db.execute("SELECT name FROM materials WHERE id=%s", (first["materialId"],)).fetchone() == (None,)
    for item in (first, second):
        assert not (Path(os.environ["PRIVATE_STORAGE_DIR"]) / item["versionId"]).exists()
        assert not db.execute("SELECT 1 FROM chunks WHERE version_id=%s", (item["versionId"],)).fetchone()
assert user.delete(target).status_code == 404
print("CT-09 OK: bloqueio e expurgo das duas versões")
mixed = finish(upload(("plantas.pdf", pdf(True), PDF)))
assert mixed["coverage"] == "PARTIAL" and mixed["pagesWithoutText"] == [2]
assert search("vegetal")[0]["location"] == {"page": 1}
for body, expected in [(pdf(False), "NO_EXTRACTABLE_TEXT"), (b"%PDF-1.4\ncorrompido", "INVALID_DOCUMENT")]:
    assert finish(upload(("erro.pdf", body, PDF)), "FAILED")["errorCode"] == expected

# T-007.2: Renomear, duplicar (com isolamento pós-exclusão, conteúdo compartilhado, idempotência e conflitos), mover e cotas reais
col_a_res = user.post(STUDY + "/collections", json={"name": "Org A"})
assert col_a_res.status_code == 201
col_a_id = col_a_res.json().get("collectionId") or col_a_res.json()["id"]
col_b_res = user.post(STUDY + "/collections", json={"name": "Org B"})
assert col_b_res.status_code == 201
col_b_id = col_b_res.json().get("collectionId") or col_b_res.json()["id"]
col_c_res = user.post(STUDY + "/collections", json={"name": "Org C"})
assert col_c_res.status_code == 201
col_c_id = col_c_res.json().get("collectionId") or col_c_res.json()["id"]
org_base = f"{ROOT}{col_a_id}"
org_b_base = f"{ROOT}{col_b_id}"
org_c_base = f"{ROOT}{col_c_id}"

def upload_to(base_url, name, content, ctype=MD, expected="READY", http_client=None):
    cli = http_client or user
    r = post_upload(cli, base_url + "/materials", (name, content, ctype))
    data = r.json()
    return poll_version(
        cli,
        f"{base_url}/materials/{data['materialId']}/versions/{data['versionId']}",
        expected=expected,
        max_polls=50,
        interval=0.2,
        check_no_cookie=False,
    )

m_v1 = upload_to(org_base, "guia-org.md", b"# Titulo\n\nTexto inicial sobre fotossintese.")
m_v2 = upload_to(org_base, "guia-org.md", b"# Titulo v2\n\nTexto atualizado sobre fotossintese celular.")
lib_before = user.get(f"{org_base}/library").json()["items"]
assert any(x["materialId"] == m_v2["materialId"] and x["versionNumber"] == 2 for x in lib_before)

# B4: /library preserva LibraryItem fechado sem originalName; /materials/metadata expõe originalName
assert all("originalName" not in x for x in lib_before)
meta_before = user.get(f"{org_base}/materials/metadata").json()["items"]
assert any(x["materialId"] == m_v2["materialId"] and x["originalName"] == "guia-org.md" for x in meta_before)

# I1: extensão deve ser preservada no rename
bad_ren = user.post(f"{org_base}/materials/{m_v2['materialId']}/rename", json={"name": "Guia.pdf"})
assert bad_ren.status_code == 400 and bad_ren.json()["code"] == "INVALID_REQUEST"
ren = user.post(f"{org_base}/materials/{m_v2['materialId']}/rename", json={"name": "Guia Renomeado.md"})
assert ren.status_code == 200
assert ren.json()["name"] == "Guia Renomeado.md" and "originalName" not in ren.json()
lib_a = user.get(f"{org_base}/library").json()["items"]
assert any(x["materialId"] == m_v2["materialId"] and x["name"] == "Guia Renomeado.md" and "originalName" not in x for x in lib_a)
meta_a = user.get(f"{org_base}/materials/metadata").json()["items"]
assert any(x["materialId"] == m_v2["materialId"] and x["originalName"] == "guia-org.md" for x in meta_a)

# B3: expectedVersionId desatualizado retorna 409 VERSION_CONFLICT
assert user.post(
    f"{org_base}/materials/{m_v2['materialId']}/rename",
    json={"name": "Desatualizado.md", "expectedVersionId": m_v1["versionId"]},
).json()["code"] == "VERSION_CONFLICT"
assert user.post(
    f"{org_base}/materials/{m_v2['materialId']}/duplicate",
    json={"targetCollectionId": col_b_id, "expectedVersionId": m_v1["versionId"]},
).json()["code"] == "VERSION_CONFLICT"

# B2: v1 READY + v2 FAILED -> duplicate retorna 409 NOT_READY
failed_v1 = upload_to(org_base, "quebrado.pdf", pdf(True), PDF, "READY")
failed_v2 = upload_to(org_base, "quebrado.pdf", b"%PDF-1.4\ncorrompido", PDF, "FAILED")
assert failed_v1["materialId"] == failed_v2["materialId"]
dup_not_ready = user.post(f"{org_base}/materials/{failed_v2['materialId']}/duplicate", json={"targetCollectionId": col_b_id})
assert dup_not_ready.status_code == 409 and dup_not_ready.json()["code"] == "NOT_READY"
assert user.delete(f"{org_base}/materials/{failed_v2['materialId']}").status_code == 202

# B3: duplicar para a mesma coleção é rejeitado (400 INVALID_REQUEST)
dup_same = user.post(f"{org_base}/materials/{m_v2['materialId']}/duplicate", json={"targetCollectionId": col_a_id})
assert dup_same.status_code == 400 and dup_same.json()["code"] == "INVALID_REQUEST"

# B2: duplicar v1/v2 READY para outra coleção gera versionNumber == 1 compartilhando content_id, chunks e arquivo único
dup_b = user.post(f"{org_base}/materials/{m_v2['materialId']}/duplicate", json={"targetCollectionId": col_b_id, "name": "Copia B.md"})
assert dup_b.status_code == 201
dup_b_data = dup_b.json()
assert dup_b_data["name"] == "Copia B.md" and dup_b_data["versionNumber"] == 1 and "originalName" not in dup_b_data
meta_b = user.get(f"{org_b_base}/materials/metadata").json()["items"]
assert any(x["materialId"] == dup_b_data["materialId"] and x["originalName"] == "guia-org.md" for x in meta_b)

storage_dir = Path(os.environ["PRIVATE_STORAGE_DIR"])
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    src_ver = db.execute("SELECT content_id FROM material_versions WHERE id=%s", (m_v2["versionId"],)).fetchone()
    dup_ver = db.execute("SELECT content_id FROM material_versions WHERE id=%s", (dup_b_data["versionId"],)).fetchone()
    assert src_ver and dup_ver and src_ver[0] is not None and src_ver[0] == dup_ver[0]
    shared_content_id = src_ver[0]
    mc_row = db.execute("SELECT storage_key FROM material_contents WHERE id=%s", (shared_content_id,)).fetchone()
    assert mc_row and mc_row[0]
    shared_storage_key = mc_row[0]
    assert (storage_dir / shared_storage_key).is_file()
    assert not (storage_dir / dup_b_data["versionId"]).exists()
    chunks_count = db.execute("SELECT count(*) FROM chunks WHERE content_id=%s", (shared_content_id,)).fetchone()[0]
    assert chunks_count >= 1
    assert db.execute("SELECT count(*) FROM chunks WHERE version_id=%s", (dup_b_data["versionId"],)).fetchone()[0] == 0

# B2 (Ordem 1): excluir o original após duplicar mantém cópia, content_id, chunks e arquivo íntegros
assert user.delete(f"{org_base}/materials/{m_v2['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    for _ in range(40):
        if db.execute("SELECT status FROM materials WHERE id=%s", (m_v2["materialId"],)).fetchone() == ("DELETED",):
            break
        time.sleep(.25)
    else:
        raise AssertionError("Exclusão do original após duplicar não reconciliada")
    assert db.execute("SELECT 1 FROM material_contents WHERE id=%s", (shared_content_id,)).fetchone()
    assert db.execute("SELECT count(*) FROM chunks WHERE content_id=%s", (shared_content_id,)).fetchone()[0] == chunks_count
assert (storage_dir / shared_storage_key).is_file()
assert user.get(f"{org_b_base}/materials/{dup_b_data['materialId']}/versions/{dup_b_data['versionId']}/file").status_code == 200
dup_hits = user.post(f"{org_b_base}/search", json={"query": "fotossintese", "mode": "LEXICAL"}).json()["results"]
assert any(h["source"]["materialId"] == dup_b_data["materialId"] for h in dup_hits)

# B2 (Ordem 2): excluir a última cópia após original remove material_contents, chunks e arquivo físico
assert user.delete(f"{org_b_base}/materials/{dup_b_data['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    for _ in range(40):
        if db.execute("SELECT status FROM materials WHERE id=%s", (dup_b_data["materialId"],)).fetchone() == ("DELETED",):
            break
        time.sleep(.25)
    else:
        raise AssertionError("Exclusão da cópia não reconciliada")
    assert not db.execute("SELECT 1 FROM material_contents WHERE id=%s", (shared_content_id,)).fetchone()
    assert db.execute("SELECT count(*) FROM chunks WHERE content_id=%s", (shared_content_id,)).fetchone()[0] == 0
assert not (storage_dir / shared_storage_key).exists()

# B2 (Ordem inversa): excluir cópia antes do original preserva original e conteúdo; excluir original limpa tudo
orig2 = upload_to(org_base, "ordem-inversa.md", b"# Ordem\n\nConteudo para exclusao inversa.")
dup2 = user.post(f"{org_base}/materials/{orig2['materialId']}/duplicate", json={"targetCollectionId": col_b_id}).json()
assert user.delete(f"{org_b_base}/materials/{dup2['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    for _ in range(40):
        if db.execute("SELECT status FROM materials WHERE id=%s", (dup2["materialId"],)).fetchone() == ("DELETED",):
            break
        time.sleep(.25)
    else:
        raise AssertionError("Exclusão da cópia (ordem inversa) não reconciliada")
    cid2 = db.execute("SELECT content_id FROM material_versions WHERE id=%s", (orig2["versionId"],)).fetchone()[0]
    sk2 = db.execute("SELECT storage_key FROM material_contents WHERE id=%s", (cid2,)).fetchone()[0]
    assert db.execute("SELECT count(*) FROM chunks WHERE content_id=%s", (cid2,)).fetchone()[0] >= 1
assert (storage_dir / sk2).is_file()
assert user.delete(f"{org_base}/materials/{orig2['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    for _ in range(40):
        if db.execute("SELECT status FROM materials WHERE id=%s", (orig2["materialId"],)).fetchone() == ("DELETED",):
            break
        time.sleep(.25)
    else:
        raise AssertionError("Exclusão do original (ordem inversa) não reconciliada")
    assert not db.execute("SELECT 1 FROM material_contents WHERE id=%s", (cid2,)).fetchone()
    assert db.execute("SELECT count(*) FROM chunks WHERE content_id=%s", (cid2,)).fetchone()[0] == 0
assert not (storage_dir / sk2).exists()

# B3: Idempotência concorrente, conflito de chave, colisão de conteúdo em duplicate e move
orig3 = upload_to(org_base, "concorrente.md", b"# Concorrencia\n\nTexto unico para idempotencia e colisao.")
idem_key = f"dup-{uuid4()}"
def call_dup(headers, payload=None):
    return user.post(
        f"{org_base}/materials/{orig3['materialId']}/duplicate",
        json=payload or {"targetCollectionId": col_b_id},
        headers=headers,
    )
with ThreadPoolExecutor(2) as pool:
    conc_same = list(pool.map(lambda _: call_dup({"Idempotency-Key": idem_key}), [0, 1]))
assert [r.status_code for r in conc_same] == [201, 201], [r.status_code for r in conc_same]
assert conc_same[0].json()["materialId"] == conc_same[1].json()["materialId"]
assert len([x for x in user.get(f"{org_b_base}/library").json()["items"] if x["materialId"] == conc_same[0].json()["materialId"]]) == 1

# Mesma Idempotency-Key com payload diferente -> 409 IDEMPOTENCY_CONFLICT
idem_conflict = call_dup({"Idempotency-Key": idem_key}, {"targetCollectionId": col_b_id, "name": "Outro.md"})
assert idem_conflict.status_code == 409 and idem_conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"

# Duas chaves concorrentes / colisão de conteúdo no destino -> 409 VERSION_CONFLICT
with ThreadPoolExecutor(2) as pool:
    conc_diff = list(pool.map(lambda i: user.post(
        f"{org_base}/materials/{orig3['materialId']}/duplicate",
        json={"targetCollectionId": col_c_id},
        headers={"Idempotency-Key": f"diff-{i}-{uuid4()}"},
    ), [0, 1]))
assert sorted(r.status_code for r in conc_diff) == [201, 409]
assert [r.json()["code"] for r in conc_diff if r.status_code == 409] == ["VERSION_CONFLICT"]

# Move com colisão de hash no destino -> 409 VERSION_CONFLICT
mov_conflict = user.post(f"{org_base}/materials/{orig3['materialId']}/move", json={"targetCollectionId": col_b_id})
assert mov_conflict.status_code == 409 and mov_conflict.json()["code"] == "VERSION_CONFLICT"

# Move válido para coleção sem colisão (após excluir a cópia de col_c)
copy_c_id = next(r.json()["materialId"] for r in conc_diff if r.status_code == 201)
assert user.delete(f"{org_c_base}/materials/{copy_c_id}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    for _ in range(40):
        if db.execute("SELECT status FROM materials WHERE id=%s", (copy_c_id,)).fetchone() == ("DELETED",):
            break
        time.sleep(.25)
mov = user.post(f"{org_base}/materials/{orig3['materialId']}/move", json={"targetCollectionId": col_c_id})
assert mov.status_code == 200 and "originalName" not in mov.json()
assert not any(x["materialId"] == orig3["materialId"] for x in user.get(f"{org_base}/library").json()["items"])
assert any(x["materialId"] == orig3["materialId"] for x in user.get(f"{org_c_base}/library").json()["items"])

# B2: Cota de 49/50 (sucesso) e 50/50 (429 QUOTA_EXCEEDED) com origem multiversão
q_user = client()
q_cols = [q_user.post(STUDY + "/collections", json={"name": f"Q{i}"}) for i in range(3)]
assert all(r.status_code == 201 for r in q_cols), [(r.status_code, _sanitize_error_body(r)) for r in q_cols]
q_cols = [r.json()["collectionId"] for r in q_cols]
q_src_id = None
for v in range(49):
    up = post_upload(q_user, f"{ROOT}{q_cols[0]}/materials", ("cota.md", f"# V{v}\nTexto {v}".encode(), MD))
    d = up.json()
    q_src_id = d["materialId"]
    poll_version(
        q_user,
        f"{ROOT}{q_cols[0]}/materials/{d['materialId']}/versions/{d['versionId']}",
        expected="READY",
        max_polls=50,
        interval=0.1,
    )
dup_50 = q_user.post(f"{ROOT}{q_cols[0]}/materials/{q_src_id}/duplicate", json={"targetCollectionId": q_cols[1]})
assert dup_50.status_code == 201, (dup_50.status_code, _sanitize_error_body(dup_50))
q_over = q_user.post(f"{ROOT}{q_cols[0]}/materials/{q_src_id}/duplicate", json={"targetCollectionId": q_cols[2]})
assert q_over.status_code == 429 and q_over.json()["code"] == "QUOTA_EXCEEDED", (
    q_over.status_code,
    _sanitize_error_body(q_over),
)


def _create_collection(http_client, name):
    res = http_client.post(STUDY + "/collections", json={"name": name})
    assert res.status_code == 201, (res.status_code, _sanitize_error_body(res))
    body = res.json()
    return body.get("collectionId") or body["id"]


def _wait_deleted(db, material_id, label):
    for _ in range(40):
        if db.execute("SELECT status FROM materials WHERE id=%s", (material_id,)).fetchone() == ("DELETED",):
            return
        time.sleep(0.25)
    raise AssertionError(f"Exclusão não reconciliada ({label})")


def _assert_no_private_leak(res, *secrets):
    try:
        body = res.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        for field in ("name", "stats", "topTerms", "versionNumber", "originalName"):
            assert field not in body, f"Campo privado exposto na resposta: {field}"
    for secret in secrets:
        assert secret not in res.text, "Conteúdo ou nome privado exposto na resposta"


def _assert_idempotency_scrubbed(db, owner_id, idem_key, *secrets):
    rows = db.execute(
        "SELECT response_body::text FROM organization_idempotency WHERE owner_id=%s AND idempotency_key=%s",
        (owner_id, idem_key),
    ).fetchall()
    for (raw_body,) in rows:
        for marker in ("topTerms", "stats", *secrets):
            assert marker not in raw_body, f"Cache idempotente manteve dado privado: {marker}"


# B1/B3: Privacidade na idempotência (rename, move e duplicate) durante DELETING, após DELETED e conflito de payload
idem_user = client()
ic_a_id = _create_collection(idem_user, "Idem A")
ic_b_id = _create_collection(idem_user, "Idem B")
ic_c_id = _create_collection(idem_user, "Idem C")
ic_a = f"{ROOT}{ic_a_id}"
ic_b = f"{ROOT}{ic_b_id}"
ic_c = f"{ROOT}{ic_c_id}"

# 1) Rename com Idempotency-Key
m_ren = upload_to(ic_a, "sigilo-ren.md", b"# Sigilo\nConteudo sigilorenamealfa reservado.", http_client=idem_user)
k_ren = f"ren-{uuid4()}"
ren_payload = {"name": "sigilo-renomeado.md", "expectedVersionId": m_ren["versionId"], "expectedName": "sigilo-ren.md"}
ren_ok = idem_user.post(f"{ic_a}/materials/{m_ren['materialId']}/rename", json=ren_payload, headers={"Idempotency-Key": k_ren})
assert ren_ok.status_code == 200 and ren_ok.json()["name"] == "sigilo-renomeado.md", (
    ren_ok.status_code,
    _sanitize_error_body(ren_ok),
)
ren_div = idem_user.post(
    f"{ic_a}/materials/{m_ren['materialId']}/rename",
    json={"name": "outro-nome.md"},
    headers={"Idempotency-Key": k_ren},
)
assert ren_div.status_code == 409 and ren_div.json()["code"] == "IDEMPOTENCY_CONFLICT"

with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    idem_owner_id = db.execute("SELECT owner_id FROM materials WHERE id=%s", (m_ren["materialId"],)).fetchone()[0]
    del_ren = idem_user.delete(f"{ic_a}/materials/{m_ren['materialId']}")
    assert del_ren.status_code == 202
    # Imediatamente após DELETE 202 (DELETING / antes da reconciliação se ainda em curso)
    ren_deleting = idem_user.post(
        f"{ic_a}/materials/{m_ren['materialId']}/rename", json=ren_payload, headers={"Idempotency-Key": k_ren}
    )
    assert ren_deleting.status_code == 404 and ren_deleting.json()["code"] == "NOT_FOUND"
    _assert_no_private_leak(ren_deleting, "sigilo-renomeado.md", "sigilorenamealfa")
    _wait_deleted(db, m_ren["materialId"], "B1/B3 rename")
    # Após reconciliação (DELETED)
    ren_deleted = idem_user.post(
        f"{ic_a}/materials/{m_ren['materialId']}/rename", json=ren_payload, headers={"Idempotency-Key": k_ren}
    )
    assert ren_deleted.status_code == 404 and ren_deleted.json()["code"] == "NOT_FOUND"
    _assert_no_private_leak(ren_deleted, "sigilo-renomeado.md", "sigilorenamealfa")
    ren_deleted_div = idem_user.post(
        f"{ic_a}/materials/{m_ren['materialId']}/rename",
        json={"name": "outro-nome.md"},
        headers={"Idempotency-Key": k_ren},
    )
    assert ren_deleted_div.status_code in (404, 409)
    _assert_no_private_leak(ren_deleted_div, "sigilo-renomeado.md", "sigilorenamealfa")
    assert db.execute("SELECT status, name, original_name FROM materials WHERE id=%s", (m_ren["materialId"],)).fetchone() == (
        "DELETED",
        None,
        None,
    )
    assert not idem_user.get(f"{ic_a}/library").json()["items"]
    _assert_idempotency_scrubbed(db, idem_owner_id, k_ren, "sigilo-renomeado.md")

# 2) Move com Idempotency-Key
m_mov = upload_to(ic_a, "sigilo-mov.md", b"# Sigilo Move\nConteudo sigilomovebeta reservado.", http_client=idem_user)
k_mov = f"mov-{uuid4()}"
mov_payload = {"targetCollectionId": ic_b_id, "expectedVersionId": m_mov["versionId"], "expectedName": "sigilo-mov.md"}
mov_ok = idem_user.post(f"{ic_a}/materials/{m_mov['materialId']}/move", json=mov_payload, headers={"Idempotency-Key": k_mov})
assert mov_ok.status_code == 200, (mov_ok.status_code, _sanitize_error_body(mov_ok))
mov_div = idem_user.post(
    f"{ic_a}/materials/{m_mov['materialId']}/move",
    json={"targetCollectionId": ic_c_id},
    headers={"Idempotency-Key": k_mov},
)
assert mov_div.status_code == 409 and mov_div.json()["code"] == "IDEMPOTENCY_CONFLICT"

with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    assert idem_user.delete(f"{ic_b}/materials/{m_mov['materialId']}").status_code == 202
    mov_deleting = idem_user.post(
        f"{ic_a}/materials/{m_mov['materialId']}/move", json=mov_payload, headers={"Idempotency-Key": k_mov}
    )
    assert mov_deleting.status_code == 404 and mov_deleting.json()["code"] == "NOT_FOUND"
    _assert_no_private_leak(mov_deleting, "sigilo-mov.md", "sigilomovebeta")
    _wait_deleted(db, m_mov["materialId"], "B1/B3 move")
    mov_deleted = idem_user.post(
        f"{ic_a}/materials/{m_mov['materialId']}/move", json=mov_payload, headers={"Idempotency-Key": k_mov}
    )
    assert mov_deleted.status_code == 404 and mov_deleted.json()["code"] == "NOT_FOUND"
    _assert_no_private_leak(mov_deleted, "sigilo-mov.md", "sigilomovebeta")
    mov_deleted_div = idem_user.post(
        f"{ic_a}/materials/{m_mov['materialId']}/move",
        json={"targetCollectionId": ic_c_id},
        headers={"Idempotency-Key": k_mov},
    )
    assert mov_deleted_div.status_code in (404, 409)
    _assert_no_private_leak(mov_deleted_div, "sigilo-mov.md", "sigilomovebeta")
    assert db.execute("SELECT status, name, original_name FROM materials WHERE id=%s", (m_mov["materialId"],)).fetchone() == (
        "DELETED",
        None,
        None,
    )
    assert not idem_user.get(f"{ic_a}/library").json()["items"]
    assert not idem_user.get(f"{ic_b}/library").json()["items"]
    _assert_idempotency_scrubbed(db, idem_owner_id, k_mov, "sigilo-mov.md")

# 3) Duplicate com Idempotency-Key (exclusão da cópia e exclusão da origem)
m_dup = upload_to(ic_a, "sigilo-dup.md", b"# Sigilo Dup\nConteudo sigilodupgama reservado.", http_client=idem_user)
k_dup = f"dup-{uuid4()}"
dup_payload = {"targetCollectionId": ic_b_id, "name": "sigilo-dup-copia.md", "expectedVersionId": m_dup["versionId"]}
dup_ok = idem_user.post(f"{ic_a}/materials/{m_dup['materialId']}/duplicate", json=dup_payload, headers={"Idempotency-Key": k_dup})
assert dup_ok.status_code == 201, (dup_ok.status_code, _sanitize_error_body(dup_ok))
dup_copy_id = dup_ok.json()["materialId"]
dup_div = idem_user.post(
    f"{ic_a}/materials/{m_dup['materialId']}/duplicate",
    json={"targetCollectionId": ic_b_id, "name": "sigilo-dup-outra.md"},
    headers={"Idempotency-Key": k_dup},
)
assert dup_div.status_code == 409 and dup_div.json()["code"] == "IDEMPOTENCY_CONFLICT"

with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    # Excluir a cópia e repetir chave: sem vazamento e sem recriação na coleção de destino
    assert idem_user.delete(f"{ic_b}/materials/{dup_copy_id}").status_code == 202
    dup_copy_deleting = idem_user.post(
        f"{ic_a}/materials/{m_dup['materialId']}/duplicate", json=dup_payload, headers={"Idempotency-Key": k_dup}
    )
    assert dup_copy_deleting.status_code in (404, 409)
    _assert_no_private_leak(dup_copy_deleting, "sigilo-dup-copia.md", "sigilodupgama")
    _wait_deleted(db, dup_copy_id, "B1/B3 duplicate copy")
    dup_copy_deleted = idem_user.post(
        f"{ic_a}/materials/{m_dup['materialId']}/duplicate", json=dup_payload, headers={"Idempotency-Key": k_dup}
    )
    assert dup_copy_deleted.status_code in (404, 409)
    _assert_no_private_leak(dup_copy_deleted, "sigilo-dup-copia.md", "sigilodupgama")
    assert not idem_user.get(f"{ic_b}/library").json()["items"]

    # Excluir a própria origem e repetir chave durante DELETING e após DELETED -> 404 estrito
    k_dup_src = f"dupsrc-{uuid4()}"
    dup_src_payload = {"targetCollectionId": ic_c_id, "name": "sigilo-dup-c.md"}
    dup_c_ok = idem_user.post(
        f"{ic_a}/materials/{m_dup['materialId']}/duplicate",
        json=dup_src_payload,
        headers={"Idempotency-Key": k_dup_src},
    )
    assert dup_c_ok.status_code == 201
    dup_c_id = dup_c_ok.json()["materialId"]
    assert idem_user.delete(f"{ic_a}/materials/{m_dup['materialId']}").status_code == 202
    dup_src_deleting = idem_user.post(
        f"{ic_a}/materials/{m_dup['materialId']}/duplicate", json=dup_src_payload, headers={"Idempotency-Key": k_dup_src}
    )
    assert dup_src_deleting.status_code == 404 and dup_src_deleting.json()["code"] == "NOT_FOUND"
    _assert_no_private_leak(dup_src_deleting, "sigilo-dup-c.md", "sigilodupgama")
    _wait_deleted(db, m_dup["materialId"], "B1/B3 duplicate source")
    dup_src_deleted = idem_user.post(
        f"{ic_a}/materials/{m_dup['materialId']}/duplicate", json=dup_src_payload, headers={"Idempotency-Key": k_dup_src}
    )
    assert dup_src_deleted.status_code == 404 and dup_src_deleted.json()["code"] == "NOT_FOUND"
    _assert_no_private_leak(dup_src_deleted, "sigilo-dup-c.md", "sigilodupgama")
    assert len(idem_user.get(f"{ic_c}/library").json()["items"]) == 1
    _assert_idempotency_scrubbed(db, idem_owner_id, k_dup_src, "sigilo-dup-c.md")
    assert idem_user.delete(f"{ic_c}/materials/{dup_c_id}").status_code == 202
    _wait_deleted(db, dup_c_id, "B1/B3 duplicate cleanup")


# B2/B3: Barreira real no PostgreSQL entre sweep_files e promoção de legado com chunk_index IS NULL
def _contains_vid(params, vid_str, vid_uuid):
    if params is None:
        return False
    if isinstance(params, (list, tuple, set)):
        return any(_contains_vid(item, vid_str, vid_uuid) for item in params)
    if isinstance(params, dict):
        return any(_contains_vid(val, vid_str, vid_uuid) for val in params.values())
    return params == vid_str or params == vid_uuid


class _BarrierCursor:
    def __init__(self, cur, hook):
        self._cur = cur
        self._hook = hook

    def __enter__(self):
        self._cur.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        return self._cur.__exit__(exc_type, exc, tb)

    def execute(self, sql, params=None):
        self._hook(sql, params)
        return self._cur.execute(sql, params)

    def executemany(self, sql, params_seq):
        return self._cur.executemany(sql, params_seq)

    def __getattr__(self, name):
        return getattr(self._cur, name)


class _BarrierConn:
    def __init__(self, conn, vid_uuid, start_barrier, dup_done):
        self._conn = conn
        self._vid_uuid = vid_uuid
        self._vid_str = str(vid_uuid)
        self._start_barrier = start_barrier
        self._dup_done = dup_done
        self._lock = threading.Lock()
        self.hits = 0
        self.synced = False

    def _on_query(self, sql, params):
        if _contains_vid(params, self._vid_str, self._vid_uuid):
            with self._lock:
                self.hits += 1
                hit_no = self.hits
                first_sync = not self.synced and hit_no == 1
                if first_sync:
                    self.synced = True
            if first_sync:
                self._start_barrier.wait()
            elif hit_no == 2:
                # Aguarda de forma limitada a duplicação concorrente para não travar caso sweep_files detenha lock no BD.
                self._dup_done.wait(timeout=0.35)

    def execute(self, sql, params=None):
        self._on_query(sql, params)
        return self._conn.execute(sql, params)

    def cursor(self, **kwargs):
        return _BarrierCursor(self._conn.cursor(**kwargs), self._on_query)

    def transaction(self, *args, **kwargs):
        return self._conn.transaction(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._conn, name)


leg_user = client()
leg_col_a_id = _create_collection(leg_user, "Legado A")
leg_col_b_id = _create_collection(leg_user, "Legado B")
leg_col_a = f"{ROOT}{leg_col_a_id}"
leg_col_b = f"{ROOT}{leg_col_b_id}"

seed_mat = upload_to(leg_col_a, "seed-owner.md", b"# Seed\nDescoberta de owner.", http_client=leg_user)
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    leg_owner_id = db.execute("SELECT owner_id FROM materials WHERE id=%s", (seed_mat["materialId"],)).fetchone()[0]
assert leg_user.delete(f"{leg_col_a}/materials/{seed_mat['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    _wait_deleted(db, seed_mat["materialId"], "seed owner")

legacy_bytes = b"# Legado\n\nConteudo legado exclusivo para concorrencia e reparo."
legacy_hash = hashlib.sha256(legacy_bytes).hexdigest()
legacy_extracted = extract(legacy_bytes, "MARKDOWN")
legacy_mid = uuid4()
legacy_vid = uuid4()
(storage_dir / str(legacy_vid)).write_bytes(legacy_bytes)

with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    with db.transaction():
        db.execute(
            """
            INSERT INTO materials(id, collection_id, owner_id, status, name, original_name, current_version_id)
            VALUES (%s, %s, %s, 'READY', 'legado.md', 'legado.md', %s)
            """,
            (legacy_mid, UUID(leg_col_a_id), leg_owner_id, legacy_vid),
        )
        db.execute(
            """
            INSERT INTO material_versions(
                id, material_id, content_id, content_hash, status, media_type,
                version_number, word_count, chunk_count, top_terms, reconcile_retry_at
            )
            VALUES (%s, %s, NULL, %s, 'READY', 'text/markdown', 1, %s, %s, %s, now() + interval '10 minutes')
            """,
            (
                legacy_vid,
                legacy_mid,
                legacy_hash,
                legacy_extracted["wordCount"],
                legacy_extracted["chunkCount"],
                legacy_extracted["topTerms"],
            ),
        )
        for loc, chunk_text in legacy_extracted["chunks"]:
            db.execute(
                """
                INSERT INTO chunks(id, version_id, content_id, chunk_index, page_or_section, content)
                VALUES (%s, %s, NULL, NULL, %s, %s)
                """,
                (uuid4(), legacy_vid, str(next(iter(loc.values()))), chunk_text),
            )

start_barrier = threading.Barrier(2, timeout=10)
dup_done = threading.Event()
sweep_errors = []
dup_results = []


def _run_sweep_with_barrier():
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as sweep_db:
        proxy = _BarrierConn(sweep_db, legacy_vid, start_barrier, dup_done)
        try:
            sweep_files(proxy, storage_dir)
        except BaseException as exc:
            sweep_errors.append(exc)
        finally:
            if not proxy.synced:
                start_barrier.abort()


def _run_duplicate_with_barrier():
    try:
        start_barrier.wait()
        res = leg_user.post(
            f"{leg_col_a}/materials/{legacy_mid}/duplicate",
            json={"targetCollectionId": leg_col_b_id, "name": "legado-copia.md"},
        )
        dup_results.append(res)
    except BaseException as exc:
        dup_results.append(exc)
    finally:
        dup_done.set()


t_sweep = threading.Thread(target=_run_sweep_with_barrier, daemon=True)
t_dup = threading.Thread(target=_run_duplicate_with_barrier, daemon=True)
t_sweep.start()
t_dup.start()
t_sweep.join(timeout=15)
t_dup.join(timeout=15)
assert not sweep_errors, f"Erro em sweep_files concorrente: {sweep_errors!r}"
assert len(dup_results) == 1 and not isinstance(dup_results[0], BaseException), f"Erro em duplicate concorrente: {dup_results!r}"
leg_dup_res = dup_results[0]
assert leg_dup_res.status_code == 201, (leg_dup_res.status_code, _sanitize_error_body(leg_dup_res))
leg_copy = leg_dup_res.json()

assert (storage_dir / str(legacy_vid)).is_file(), "Arquivo legado foi removido indevidamente por sweep_files"
orig_dl = leg_user.get(f"{leg_col_a}/materials/{legacy_mid}/versions/{legacy_vid}/file?disposition=attachment")
assert orig_dl.status_code == 200 and orig_dl.content == legacy_bytes, orig_dl.status_code
copy_dl = leg_user.get(f"{leg_col_b}/materials/{leg_copy['materialId']}/versions/{leg_copy['versionId']}/file?disposition=attachment")
assert copy_dl.status_code == 200 and copy_dl.content == legacy_bytes, copy_dl.status_code

orig_hits = leg_user.post(f"{leg_col_a}/search", json={"query": "exclusivo", "mode": "LEXICAL"})
assert orig_hits.status_code == 200 and any(h["source"]["materialId"] == str(legacy_mid) for h in orig_hits.json()["results"])
copy_hits = leg_user.post(f"{leg_col_b}/search", json={"query": "exclusivo", "mode": "LEXICAL"})
assert copy_hits.status_code == 200 and any(h["source"]["materialId"] == leg_copy["materialId"] for h in copy_hits.json()["results"])

# Worker deve reparar chunk_index IS NULL mesmo após a promoção do legado para material_contents
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    promoted_cid = db.execute("SELECT content_id FROM material_versions WHERE id=%s", (legacy_vid,)).fetchone()[0]
    assert promoted_cid is not None
    db.execute("UPDATE material_versions SET reconcile_retry_at=NULL WHERE id=%s", (legacy_vid,))
    for _ in range(60):
        null_idx = db.execute(
            "SELECT count(*) FROM chunks WHERE content_id=%s AND chunk_index IS NULL",
            (promoted_cid,),
        ).fetchone()[0]
        if null_idx == 0:
            break
        time.sleep(0.25)
    else:
        raise AssertionError("Worker não reparou chunk_index IS NULL após promoção do legado")
    repaired_idx = db.execute(
        "SELECT chunk_index FROM chunks WHERE content_id=%s ORDER BY chunk_index",
        (promoted_cid,),
    ).fetchall()
    assert [r[0] for r in repaired_idx] == list(range(len(legacy_extracted["chunks"])))
    sweep_files(db, storage_dir)
    assert (storage_dir / str(legacy_vid)).is_file()

assert leg_user.get(f"{leg_col_a}/materials/{legacy_mid}/versions/{legacy_vid}/chunks").status_code == 200
assert leg_user.get(f"{leg_col_b}/materials/{leg_copy['materialId']}/versions/{leg_copy['versionId']}/chunks").status_code == 200

assert leg_user.delete(f"{leg_col_a}/materials/{legacy_mid}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    _wait_deleted(db, legacy_mid, "legado original")
    assert db.execute("SELECT 1 FROM material_contents WHERE id=%s", (promoted_cid,)).fetchone()
assert (storage_dir / str(legacy_vid)).is_file()
assert leg_user.get(f"{leg_col_b}/materials/{leg_copy['materialId']}/versions/{leg_copy['versionId']}/file").content == legacy_bytes

assert leg_user.delete(f"{leg_col_b}/materials/{leg_copy['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    _wait_deleted(db, leg_copy["materialId"], "legado cópia")
    assert not db.execute("SELECT 1 FROM material_contents WHERE id=%s", (promoted_cid,)).fetchone()
    assert db.execute("SELECT count(*) FROM chunks WHERE content_id=%s", (promoted_cid,)).fetchone()[0] == 0
assert not (storage_dir / str(legacy_vid)).exists()


# B2/B3: Cota de 10 materiais ativos no mesmo proprietário -> 11º retorna 429 QUOTA_EXCEEDED
q10_user = client()
q10_col_a_id = _create_collection(q10_user, "Cota10 A")
q10_col_b_id = _create_collection(q10_user, "Cota10 B")
q10_col_a = f"{ROOT}{q10_col_a_id}"
q10_col_b = f"{ROOT}{q10_col_b_id}"
q10_mats = [
    upload_to(q10_col_a, f"ativo-{idx}.md", f"# Ativo {idx}\nConteudo ativo {idx}.".encode(), http_client=q10_user)
    for idx in range(10)
]
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    q10_owner_id = db.execute("SELECT owner_id FROM materials WHERE id=%s", (q10_mats[0]["materialId"],)).fetchone()[0]
    assert db.execute(
        "SELECT count(*) FROM materials WHERE owner_id=%s AND status NOT IN ('DELETED','FAILED')",
        (q10_owner_id,),
    ).fetchone()[0] == 10

q11_up = q10_user.post(
    f"{q10_col_b}/materials",
    files={"file": ("onze.md", b"# Onze\nExcede cota de dez.", MD)},
)
assert q11_up.status_code == 429 and q11_up.json()["code"] == "QUOTA_EXCEEDED", (
    q11_up.status_code,
    _sanitize_error_body(q11_up),
)
assert int(q11_up.headers["Retry-After"]) > 0 and "set-cookie" not in q11_up.headers

q11_dup = q10_user.post(
    f"{q10_col_a}/materials/{q10_mats[0]['materialId']}/duplicate",
    json={"targetCollectionId": q10_col_b_id},
)
assert q11_dup.status_code == 429 and q11_dup.json()["code"] == "QUOTA_EXCEEDED", (
    q11_dup.status_code,
    _sanitize_error_body(q11_dup),
)
assert int(q11_dup.headers["Retry-After"]) > 0 and "set-cookie" not in q11_dup.headers
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    assert db.execute(
        "SELECT count(*) FROM materials WHERE owner_id=%s AND status NOT IN ('DELETED','FAILED')",
        (q10_owner_id,),
    ).fetchone()[0] == 10


# Migração incremental: 001..004 -> 005 de cd1f184 -> PgKnowledgeStore.apply_migrations() aplicando 006
mig_006_path = MIGRATIONS / "006_content_identity_and_idempotency.sql"
assert mig_006_path.is_file(), f"Migração ausente: {mig_006_path}"
tmp_schema = f"test_mig_{uuid4().hex[:12]}"
parsed_db = urllib.parse.urlsplit(os.environ["DATABASE_URL"])
query_items = urllib.parse.parse_qsl(parsed_db.query, keep_blank_values=True)
query_items.append(("options", f"-csearch_path={tmp_schema},public"))
tmp_db_url = urllib.parse.urlunsplit(parsed_db._replace(query=urllib.parse.urlencode(query_items)))

with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as admin_db:
    admin_db.execute(f"CREATE SCHEMA {tmp_schema}")

try:
    pre_mid = uuid4()
    pre_vid = uuid4()
    pre_cid = uuid4()
    pre_owner = uuid4()
    pre_col = uuid4()
    pre_hash = hashlib.sha256(b"# Pre006\nTexto preservado.").hexdigest()

    with psycopg.connect(tmp_db_url) as mig_conn:
        assert mig_conn.execute("SELECT current_schema()").fetchone()[0] == tmp_schema
        mig_conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                id text PRIMARY KEY,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )
        for fname in (
            "001_init.sql",
            "002_materials.sql",
            "003_reading_ux.sql",
            "004_reconcile_isolation.sql",
        ):
            mig_conn.execute((MIGRATIONS / fname).read_text(encoding="utf-8"))
            mig_conn.execute("INSERT INTO schema_migrations(id) VALUES (%s)", (fname,))
        mig_conn.execute(CD1F184_005_SQL)
        mig_conn.execute("INSERT INTO schema_migrations(id) VALUES (%s)", ("005_material_organization.sql",))

        mig_conn.execute(
            """
            INSERT INTO materials(id, collection_id, owner_id, status, name, original_name, current_version_id)
            VALUES (%s, %s, %s, 'READY', 'Pre006.md', 'Pre006.md', %s)
            """,
            (pre_mid, pre_col, pre_owner, pre_vid),
        )
        mig_conn.execute(
            """
            INSERT INTO material_versions(
                id, material_id, content_hash, status, media_type, version_number, word_count, chunk_count
            )
            VALUES (%s, %s, %s, 'READY', 'text/markdown', 1, 3, 1)
            """,
            (pre_vid, pre_mid, pre_hash),
        )
        mig_conn.execute(
            """
            INSERT INTO chunks(id, version_id, chunk_index, page_or_section, content)
            VALUES (%s, %s, 0, 'Pre006', 'Texto preservado na migracao 006.')
            """,
            (pre_cid, pre_vid),
        )

    tmp_store = PgKnowledgeStore(tmp_db_url)
    tmp_store.apply_migrations()
    tmp_store.apply_migrations()

    with psycopg.connect(tmp_db_url, autocommit=True) as check_conn:
        applied_ids = {row[0] for row in check_conn.execute("SELECT id FROM schema_migrations").fetchall()}
        assert "006_content_identity_and_idempotency.sql" in applied_ids
        tables = {
            row[0]
            for row in check_conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema=%s",
                (tmp_schema,),
            ).fetchall()
        }
        assert {"material_contents", "organization_idempotency"}.issubset(tables), tables
        ver_cols = {
            row[0]
            for row in check_conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name='material_versions'",
                (tmp_schema,),
            ).fetchall()
        }
        chunk_cols = {
            row[0]
            for row in check_conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name='chunks'",
                (tmp_schema,),
            ).fetchall()
        }
        assert "content_id" in ver_cols and "content_id" in chunk_cols
        assert check_conn.execute(
            "SELECT name, original_name, status FROM materials WHERE id=%s",
            (pre_mid,),
        ).fetchone() == ("Pre006.md", "Pre006.md", "READY")
        assert check_conn.execute(
            "SELECT content FROM chunks WHERE id=%s",
            (pre_cid,),
        ).fetchone() == ("Texto preservado na migracao 006.",)
        assert check_conn.execute(
            "SELECT name FROM materials WHERE name='Como estudar.md'",
        ).fetchone() == ("Como estudar.md",)
finally:
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as admin_db:
        admin_db.execute(f"DROP SCHEMA IF EXISTS {tmp_schema} CASCADE")

print("T-007.2 OK: B1/B3 privacidade, B2/B3 barreira + reparo, cotas 10/50 e migração incremental 005->006 validados")

# T-007.2: Cenário A (legado) -> B (upload mesmo conteúdo) -> C (duplicate A->C)
abc_user = client()
abc_col_a_id = _create_collection(abc_user, "ABC Legado A")
abc_col_b_id = _create_collection(abc_user, "ABC Upload B")
abc_col_c_id = _create_collection(abc_user, "ABC Duplicate C")
abc_col_a = f"{ROOT}{abc_col_a_id}"
abc_col_b = f"{ROOT}{abc_col_b_id}"
abc_col_c = f"{ROOT}{abc_col_c_id}"

abc_seed = upload_to(abc_col_a, "seed-abc.md", b"# Seed\nDescoberta de owner ABC.", http_client=abc_user)
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    abc_owner_id = db.execute("SELECT owner_id FROM materials WHERE id=%s", (abc_seed["materialId"],)).fetchone()[0]
assert abc_user.delete(f"{abc_col_a}/materials/{abc_seed['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    _wait_deleted(db, abc_seed["materialId"], "ABC seed owner")

abc_suffix = "".join(chr(97 + (b % 26)) for b in uuid4().bytes[:8])
abc_token = f"singularcadeia{abc_suffix}"
abc_bytes = f"# Cadeia ABC\n\nConteudo {abc_token} para validar legado A, upload B e duplicacao C.".encode("utf-8")
abc_hash = hashlib.sha256(abc_bytes).hexdigest()
abc_extracted = extract(abc_bytes, "MARKDOWN")
assert len(abc_extracted["chunks"]) == 1

mat_a_id = uuid4()
ver_a_id = uuid4()
chunk_a_id = uuid4()
(storage_dir / str(ver_a_id)).write_bytes(abc_bytes)

with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    with db.transaction():
        db.execute(
            """
            INSERT INTO materials(id, collection_id, owner_id, status, name, original_name, current_version_id)
            VALUES (%s, %s, %s, 'READY', 'legado-abc.md', 'legado-abc.md', %s)
            """,
            (mat_a_id, UUID(abc_col_a_id), abc_owner_id, ver_a_id),
        )
        db.execute(
            """
            INSERT INTO material_versions(
                id, material_id, content_id, content_hash, status, media_type,
                version_number, word_count, chunk_count, top_terms
            )
            VALUES (%s, %s, NULL, %s, 'READY', 'text/markdown', 1, %s, %s, %s)
            """,
            (
                ver_a_id,
                mat_a_id,
                abc_hash,
                abc_extracted["wordCount"],
                abc_extracted["chunkCount"],
                abc_extracted["topTerms"],
            ),
        )
        loc_a, text_a = abc_extracted["chunks"][0]
        db.execute(
            """
            INSERT INTO chunks(id, version_id, content_id, chunk_index, page_or_section, content)
            VALUES (%s, %s, NULL, 0, %s, %s)
            """,
            (chunk_a_id, ver_a_id, str(next(iter(loc_a.values()))), text_a),
        )

chunk_a_path = f"{abc_col_a}/materials/{mat_a_id}/versions/{ver_a_id}/chunks/{chunk_a_id}"
chunk_a_before = abc_user.get(chunk_a_path)
assert chunk_a_before.status_code == 200, (chunk_a_before.status_code, _sanitize_error_body(chunk_a_before))
assert chunk_a_before.json()["source"]["chunkId"] == str(chunk_a_id)

hits_a_before = abc_user.post(f"{abc_col_a}/search", json={"query": abc_token, "mode": "LEXICAL"})
assert hits_a_before.status_code == 200, (hits_a_before.status_code, _sanitize_error_body(hits_a_before))
results_a_before = hits_a_before.json()["results"]
assert len(results_a_before) == 1 and results_a_before[0]["source"]["chunkId"] == str(chunk_a_id)

# 2) Enviar o mesmo conteúdo para a coleção B via POST /materials + poll_version
mat_b = upload_to(abc_col_b, "legado-abc.md", abc_bytes, http_client=abc_user)
assert mat_b["materialId"] != str(mat_a_id)
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    mc_b_rows = db.execute(
        "SELECT id, storage_key FROM material_contents WHERE owner_id=%s AND content_hash=%s AND media_type=%s",
        (abc_owner_id, abc_hash, MD),
    ).fetchall()
    assert len(mc_b_rows) == 1, mc_b_rows

# 3) Duplicar o material legado de A -> C
dup_ac_res = abc_user.post(
    f"{abc_col_a}/materials/{mat_a_id}/duplicate",
    json={"targetCollectionId": abc_col_c_id, "name": "legado-abc-c.md"},
)
assert dup_ac_res.status_code == 201, (dup_ac_res.status_code, _sanitize_error_body(dup_ac_res))
mat_c = dup_ac_res.json()

# 4) Comprovar preservação de chunk_A, validateSource 204, busca sem duplicação nas 3 coleções e compartilhamento físico
chunk_a_after = abc_user.get(chunk_a_path)
assert chunk_a_after.status_code == 200, (chunk_a_after.status_code, _sanitize_error_body(chunk_a_after))
assert chunk_a_after.json()["source"] == {
    "materialId": str(mat_a_id),
    "versionId": str(ver_a_id),
    "chunkId": str(chunk_a_id),
}
validate_a_url = f"http://localhost:8000/knowledge/v1/internal/collections/{abc_col_a_id}/sources/validate"
validate_a_res = httpx.post(validate_a_url, json=chunk_a_after.json()["source"], headers=service)
assert validate_a_res.status_code == 204, validate_a_res.status_code

hits_a_res = abc_user.post(f"{abc_col_a}/search", json={"query": abc_token, "mode": "LEXICAL"})
assert hits_a_res.status_code == 200, (hits_a_res.status_code, _sanitize_error_body(hits_a_res))
hits_a = hits_a_res.json()["results"]
assert len(hits_a) == len(abc_extracted["chunks"]) == 1, hits_a
assert hits_a[0]["source"] == {
    "materialId": str(mat_a_id),
    "versionId": str(ver_a_id),
    "chunkId": str(chunk_a_id),
}

hits_b_res = abc_user.post(f"{abc_col_b}/search", json={"query": abc_token, "mode": "LEXICAL"})
assert hits_b_res.status_code == 200, (hits_b_res.status_code, _sanitize_error_body(hits_b_res))
hits_b = hits_b_res.json()["results"]
assert len(hits_b) == 1 and hits_b[0]["source"]["materialId"] == mat_b["materialId"], hits_b

hits_c_res = abc_user.post(f"{abc_col_c}/search", json={"query": abc_token, "mode": "LEXICAL"})
assert hits_c_res.status_code == 200, (hits_c_res.status_code, _sanitize_error_body(hits_c_res))
hits_c = hits_c_res.json()["results"]
assert len(hits_c) == 1 and hits_c[0]["source"]["materialId"] == mat_c["materialId"], hits_c

chunk_c_id = hits_c[0]["source"]["chunkId"]
chunk_c_path = f"{abc_col_c}/materials/{mat_c['materialId']}/versions/{mat_c['versionId']}/chunks/{chunk_c_id}"
chunk_c_res = abc_user.get(chunk_c_path)
assert chunk_c_res.status_code == 200, (chunk_c_res.status_code, _sanitize_error_body(chunk_c_res))
assert chunk_c_res.json()["source"]["chunkId"] == chunk_c_id

assert not (storage_dir / mat_c["versionId"]).exists()
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    mc_rows = db.execute(
        "SELECT id, storage_key FROM material_contents WHERE owner_id=%s AND content_hash=%s AND media_type=%s",
        (abc_owner_id, abc_hash, MD),
    ).fetchall()
    assert len(mc_rows) == 1, mc_rows
    abc_content_id, abc_storage_key = mc_rows[0]
    assert abc_storage_key and (storage_dir / abc_storage_key).is_file()
    assert db.execute("SELECT count(*) FROM chunks WHERE version_id=%s", (UUID(mat_c["versionId"]),)).fetchone()[0] == 0
    assert db.execute("SELECT content_id FROM material_versions WHERE id=%s", (UUID(mat_c["versionId"]),)).fetchone() == (abc_content_id,)
    assert db.execute("SELECT content_id FROM material_versions WHERE id=%s", (UUID(mat_b["versionId"]),)).fetchone() == (abc_content_id,)

# Exclusão de A: B e C mantêm busca, download 200 e arquivo físico preservado
assert abc_user.delete(f"{abc_col_a}/materials/{mat_a_id}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    _wait_deleted(db, mat_a_id, "ABC A")
    assert db.execute("SELECT 1 FROM material_contents WHERE id=%s", (abc_content_id,)).fetchone()
assert (storage_dir / abc_storage_key).is_file()
assert abc_user.post(f"{abc_col_b}/search", json={"query": abc_token, "mode": "LEXICAL"}).json()["results"]
assert abc_user.post(f"{abc_col_c}/search", json={"query": abc_token, "mode": "LEXICAL"}).json()["results"]
dl_b_after_a = abc_user.get(f"{abc_col_b}/materials/{mat_b['materialId']}/versions/{mat_b['versionId']}/file")
assert dl_b_after_a.status_code == 200 and dl_b_after_a.content == abc_bytes
dl_c_after_a = abc_user.get(f"{abc_col_c}/materials/{mat_c['materialId']}/versions/{mat_c['versionId']}/file")
assert dl_c_after_a.status_code == 200 and dl_c_after_a.content == abc_bytes

# Exclusão de B: C mantém busca, chunk 200, download 200 e arquivo físico preservado
assert abc_user.delete(f"{abc_col_b}/materials/{mat_b['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    _wait_deleted(db, mat_b["materialId"], "ABC B")
    assert db.execute("SELECT 1 FROM material_contents WHERE id=%s", (abc_content_id,)).fetchone()
assert (storage_dir / abc_storage_key).is_file()
hits_c_after_b = abc_user.post(f"{abc_col_c}/search", json={"query": abc_token, "mode": "LEXICAL"})
assert hits_c_after_b.status_code == 200 and len(hits_c_after_b.json()["results"]) == 1
chunk_c_after_b = abc_user.get(chunk_c_path)
assert chunk_c_after_b.status_code == 200 and chunk_c_after_b.json()["source"]["chunkId"] == chunk_c_id
dl_c_after_b = abc_user.get(f"{abc_col_c}/materials/{mat_c['materialId']}/versions/{mat_c['versionId']}/file")
assert dl_c_after_b.status_code == 200 and dl_c_after_b.content == abc_bytes

# Exclusão de C (último vínculo): material_contents, chunks e arquivo físico expurgados completamente
assert abc_user.delete(f"{abc_col_c}/materials/{mat_c['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    _wait_deleted(db, mat_c["materialId"], "ABC C")
    assert not db.execute("SELECT 1 FROM material_contents WHERE id=%s", (abc_content_id,)).fetchone()
    assert db.execute("SELECT count(*) FROM chunks WHERE content_id=%s", (abc_content_id,)).fetchone()[0] == 0
    assert db.execute(
        "SELECT count(*) FROM chunks WHERE version_id IN (%s, %s, %s)",
        (ver_a_id, UUID(mat_b["versionId"]), UUID(mat_c["versionId"])),
    ).fetchone()[0] == 0
assert not (storage_dir / abc_storage_key).exists()
assert not (storage_dir / mat_c["versionId"]).exists()
assert abc_user.delete(STUDY + "/session").status_code == 204
print("T-007.2 OK: cenário A (legado) -> B (upload) -> C (duplicate) validado")

assert user.delete(STUDY + "/session").status_code == 204
assert user.get(materials).status_code == 401
print("CT-02/06 OK: PDF misto, vazio, corrompido, referência por página e fallback lexical")
