"""CT-14 via gateway e PostgreSQL. Usar apenas no Compose de testes."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import psycopg


def create_collection():
    result = user.post("/study/v1/collections", json={"name": str(uuid4())})
    assert result.status_code == 201
    return "/knowledge/v1/collections/" + result.json()["collectionId"] + "/materials"


def upload(url, name, *, invalid=False):
    file = ((name + ".pdf", b"%PDF-1.4 invalid", "application/pdf") if invalid else
            (name + ".md", ("# Teste\n" + str(uuid4())).encode(), "text/markdown"))
    return user.post(url, files={"file": file})


def quota(response):
    assert response.status_code == 429, response.status_code
    assert response.json()["code"] == "QUOTA_EXCEEDED" and "set-cookie" not in response.headers
    assert int(response.headers["Retry-After"]) > 0


def wait_for(mid, status):
    for _ in range(200):
        if db.execute("SELECT status FROM materials WHERE id=%s", (mid,)).fetchone() == (status,):
            return
        time.sleep(.1)
    raise AssertionError(f"Estado {status} não alcançado")


def paused():
    # Worker parado. Duas coleções do mesmo usuário disputam a única vaga.
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda url: upload(url, "concorrente"), [primary, secondary]))
    assert sorted(r.status_code for r in replies) == [202, 429]
    quota(next(r for r in replies if r.status_code == 429))
    response = next(r for r in replies if r.status_code == 202)
    mid = response.json()["materialId"]
    assert db.execute("""SELECT count(*) FROM materials WHERE status='PENDING'
        AND owner_id=(SELECT owner_id FROM materials WHERE id=%s)""", (mid,)).fetchone() == (1,)
    path = response.headers["location"]
    chunk = path + "/chunks/" + str(uuid4())
    blocked = user.get(chunk)
    assert blocked.status_code == 409 and blocked.json()["code"] == "NOT_READY"
    target = path.split("/versions/")[0]
    for _ in range(2):
        deleted = user.delete(target)
        assert deleted.status_code == 202 and "Max-Age=" in deleted.headers["set-cookie"]
    assert user.get(path).status_code == user.get(chunk).status_code == 404
    assert db.execute("SELECT status FROM materials WHERE id=%s", (mid,)).fetchone() == ("DELETING",)
    print("CT-14/09 PostgreSQL: 2 envios simultâneos, 1 PENDING e 1 HTTP 429, trecho 409, DELETE 202/202, acesso 404")


def limits():
    def accept(name, invalid=False):
        response = upload(primary, name, invalid=invalid)
        assert response.status_code == 202, (response.status_code, response.text[:120])
        mid = response.json()["materialId"]
        wait_for(mid, "FAILED" if invalid else "READY")
        return mid

    removed = accept("removido")
    assert user.delete(primary + "/" + removed).status_code == 202
    wait_for(removed, "DELETED")
    failed = accept("falha", invalid=True)
    ids = [accept(str(i)) for i in range(10)]
    assert len(set(ids)) == 10
    owner, = db.execute("SELECT owner_id FROM materials WHERE id=%s", (failed,)).fetchone()
    states = dict(db.execute("SELECT status,count(*) FROM materials WHERE owner_id=%s GROUP BY status", (owner,)))
    assert states == {"DELETED": 1, "FAILED": 1, "READY": 10}, states
    quota(upload(secondary, "onze"))
    print("CT-14 PostgreSQL: 10 ativos + 1 FAILED + 1 DELETED, 11º ativo HTTP 429")
    for _ in range(40):
        assert accept("0") == ids[0]
    quota(upload(primary, "0"))
    versions = dict(db.execute("""SELECT v.status,count(*) FROM material_versions v
        JOIN materials m ON m.id=v.material_id WHERE m.owner_id=%s GROUP BY v.status""", (owner,)))
    assert versions == {"READY": 50, "FAILED": 1}, versions
    print("CT-14 PostgreSQL: 50 versões READY + 1 FAILED, 51ª versão válida HTTP 429")
    assert user.delete(primary + "/" + ids[-1]).status_code == 202
    wait_for(ids[-1], "DELETED")
    assert accept("0") == ids[0]
    print("CT-14 PostgreSQL: nova versão aceita após exclusão (HTTP 202 → READY)")


with httpx.Client(base_url="http://gateway", headers={"Origin": os.environ["PUBLIC_ORIGIN"]},
                  timeout=15) as user, psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    print("CT-14 em PostgreSQL", db.execute("SHOW server_version").fetchone()[0])
    assert user.post("/study/v1/auth/register", json={
        "email": f"{uuid4()}@example.invalid", "password": str(uuid4()),
    }).status_code == 201
    primary, secondary = create_collection(), create_collection()
    if os.environ.get("WORKER_STOPPED") == "1":
        paused()
    else:
        limits()
