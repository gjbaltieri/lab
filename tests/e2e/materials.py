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

def upload_to(base_url, name, content, ctype=MD, expected="READY"):
    r = user.post(base_url + "/materials", files={"file": (name, content, ctype)})
    assert r.status_code == 202, (r.status_code, r.text[:180])
    data = r.json()
    for _ in range(50):
        st = user.get(f"{base_url}/materials/{data['materialId']}/versions/{data['versionId']}").json()
        if st["status"] in ("READY", "FAILED"):
            assert st["status"] == expected, st
            return st
        time.sleep(.2)
    raise AssertionError("Processamento T-007.2 não concluiu")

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
q_cols = [q_user.post(STUDY + "/collections", json={"name": f"Q{i}"}).json()["collectionId"] for i in range(3)]
q_src_id = None
for v in range(49):
    up = q_user.post(f"{ROOT}{q_cols[0]}/materials", files={"file": ("cota.md", f"# V{v}\nTexto {v}".encode(), MD)})
    assert up.status_code == 202
    d = up.json()
    q_src_id = d["materialId"]
    for _ in range(50):
        st = q_user.get(f"{ROOT}{q_cols[0]}/materials/{d['materialId']}/versions/{d['versionId']}").json()
        if st["status"] == "READY":
            break
        time.sleep(.1)
    else:
        raise AssertionError("Processamento cota não concluiu")
assert q_user.post(f"{ROOT}{q_cols[0]}/materials/{q_src_id}/duplicate", json={"targetCollectionId": q_cols[1]}).status_code == 201
q_over = q_user.post(f"{ROOT}{q_cols[0]}/materials/{q_src_id}/duplicate", json={"targetCollectionId": q_cols[2]})
assert q_over.status_code == 429 and q_over.json()["code"] == "QUOTA_EXCEEDED"
print("T-007.2 OK: B2, B3, B4 e I1 validados (rename, duplicate, move, idempotência, conflitos e cotas)")

assert user.delete(STUDY + "/session").status_code == 204
assert user.get(materials).status_code == 401
print("CT-02/06 OK: PDF misto, vazio, corrompido, referência por página e fallback lexical")
