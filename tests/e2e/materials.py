"""Executar dentro de knowledge-api, somente em Compose descartável."""
import io
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

ORIGIN = os.environ["PUBLIC_ORIGIN"]
STUDY = "/study/v1"
ROOT = "/knowledge/v1/collections/"
MD = "text/markdown"
PDF = "application/pdf"


def client(demo=False):
    http = httpx.Client(base_url="http://gateway", headers={"Origin": ORIGIN}, timeout=10)
    path = "/demo-sessions" if demo else "/auth/register"
    body = {} if demo else {"email": f"{uuid4()}@example.invalid", "password": str(uuid4())}
    assert http.post(STUDY + path, json=body).status_code == 201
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
    assert response.status_code == 202, (response.status_code, response.text[:180])
    path = response.headers["Location"]
    for _ in range(75):
        state = user.get(path)
        assert state.status_code == 200 and "set-cookie" not in state.headers
        item = state.json()
        if item["status"] in ("READY", "FAILED"):
            assert item["status"] == expected, item["status"]
            return item
        time.sleep(.4)
    raise AssertionError("Tempo de processamento excedido")


def search(query):
    response = user.post(base + "/search", json={"query": query, "mode": "HYBRID"})
    assert response.status_code == 200 and response.json()["modeUsed"] == "LEXICAL"
    return response.json()["results"]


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

# T-007.2: Renomear, duplicar (com isolamento pós-exclusão do original), mover e cotas reais
col_a_res = user.post(STUDY + "/collections", json={"name": "Org A"})
assert col_a_res.status_code == 201
col_a_id = col_a_res.json().get("collectionId") or col_a_res.json()["id"]
col_b_res = user.post(STUDY + "/collections", json={"name": "Org B"})
assert col_b_res.status_code == 201
col_b_id = col_b_res.json().get("collectionId") or col_b_res.json()["id"]
org_base = f"{ROOT}{col_a_id}"
org_b_base = f"{ROOT}{col_b_id}"

def upload_to(base_url, name, content, ctype=MD):
    r = user.post(base_url + "/materials", files={"file": (name, content, ctype)})
    assert r.status_code == 202
    data = r.json()
    for _ in range(40):
        st = user.get(f"{base_url}/materials/{data['materialId']}/versions/{data['versionId']}").json()
        if st["status"] == "READY":
            return st
        time.sleep(.2)
    raise AssertionError("Processamento T-007.2 não concluiu")

m_v1 = upload_to(org_base, "guia-org.md", b"# Titulo\n\nTexto inicial sobre fotossintese.")
m_v2 = upload_to(org_base, "guia-org.md", b"# Titulo v2\n\nTexto atualizado sobre fotossintese celular.")
lib_before = user.get(f"{org_base}/library").json()["items"]
assert any(x["materialId"] == m_v2["materialId"] and x["versionNumber"] == 2 for x in lib_before)

ren = user.post(f"{org_base}/materials/{m_v2['materialId']}/rename", json={"name": "Guia Renomeado.md"})
assert ren.status_code == 200
assert ren.json()["name"] == "Guia Renomeado.md" and ren.json()["originalName"] == "guia-org.md"
lib_a = user.get(f"{org_base}/library").json()["items"]
assert any(x["materialId"] == m_v2["materialId"] and x["name"] == "Guia Renomeado.md" and x["originalName"] == "guia-org.md" for x in lib_a)

# Duplicar para a mesma coleção (auto-desambiguação) e para col_b
dup_same = user.post(f"{org_base}/materials/{m_v2['materialId']}/duplicate", json={"targetCollectionId": col_a_id})
assert dup_same.status_code == 201 and dup_same.json()["name"].startswith("Cópia de ")
assert dup_same.json()["originalName"] == "guia-org.md" and dup_same.json()["versionNumber"] == 2

dup_b = user.post(f"{org_base}/materials/{m_v2['materialId']}/duplicate", json={"targetCollectionId": col_b_id, "name": "Copia B.md"})
assert dup_b.status_code == 201 and dup_b.json()["name"] == "Copia B.md" and dup_b.json()["originalName"] == "guia-org.md"

# Excluir o original após duplicar e confirmar que a cópia permanece íntegra e acessível
assert user.delete(f"{org_base}/materials/{m_v2['materialId']}").status_code == 202
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    for _ in range(40):
        if db.execute("SELECT status FROM materials WHERE id=%s", (m_v2["materialId"],)).fetchone() == ("DELETED",):
            break
        time.sleep(.25)
    else:
        raise AssertionError("Exclusão do original após duplicar não reconciliada")
assert user.get(f"{org_b_base}/materials/{dup_b.json()['materialId']}/versions/{dup_b.json()['versionId']}/file").status_code == 200
dup_hits = user.post(f"{org_b_base}/search", json={"query": "fotossintese", "mode": "LEXICAL"}).json()["results"]
assert any(h["source"]["materialId"] == dup_b.json()["materialId"] for h in dup_hits)

# Mover dup_same de col_a para col_b
mov = user.post(f"{org_base}/materials/{dup_same.json()['materialId']}/move", json={"targetCollectionId": col_b_id})
assert mov.status_code == 200 and mov.json()["originalName"] == "guia-org.md"
assert not any(x["materialId"] == dup_same.json()["materialId"] for x in user.get(f"{org_base}/library").json()["items"])
assert any(x["materialId"] == dup_same.json()["materialId"] for x in user.get(f"{org_b_base}/library").json()["items"])
print("T-007.2 OK: rename, duplicate com isolamento pós-exclusão, move e originalName")

assert user.delete(STUDY + "/session").status_code == 204
assert user.get(materials).status_code == 401
print("CT-02/06 OK: PDF misto, vazio, corrompido, referência por página e fallback lexical")
