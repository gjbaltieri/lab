import hmac
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
import pika
import psycopg
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

SourceStatus = Literal["READY", "PENDING", "PROCESSING", "FAILED", "DELETING", "DELETED"]


class SourcePayload(BaseModel):
    materialId: uuid.UUID
    versionId: uuid.UUID
    chunkId: uuid.UUID


class KnowledgeStore(Protocol):
    def check_health(self) -> bool: ...
    def validate_source(self, collection_id: str, material_id: str, version_id: str, chunk_id: str) -> Literal["READY", "NOT_READY", "NOT_FOUND"]: ...


@dataclass
class InMemorySourceRecord:
    collection_id: str
    material_id: str
    version_id: str
    chunk_id: str
    material_status: SourceStatus
    version_status: SourceStatus


class InMemoryKnowledgeStore:
    def __init__(self) -> None:
        self.records: list[InMemorySourceRecord] = []

    def check_health(self) -> bool:
        return True

    def validate_source(
        self, collection_id: str, material_id: str, version_id: str, chunk_id: str
    ) -> Literal["READY", "NOT_READY", "NOT_FOUND"]:
        for rec in self.records:
            if (
                rec.collection_id == collection_id
                and rec.material_id == material_id
                and rec.version_id == version_id
                and rec.chunk_id == chunk_id
            ):
                if rec.material_status in ("DELETING", "DELETED") or rec.version_status in ("DELETING", "DELETED"):
                    return "NOT_FOUND"
                if rec.material_status == "READY" and rec.version_status == "READY":
                    return "READY"
                return "NOT_READY"
        return "NOT_FOUND"


MIGRATION_FILE = Path(__file__).resolve().parents[2] / "migrations" / "001_init.sql"
REQUIRED_TABLES = ["materials", "material_versions", "chunks", "outbox_events"]


class PgKnowledgeStore:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def apply_migrations(self) -> None:
        sql = MIGRATION_FILE.read_text(encoding="utf-8")
        with psycopg.connect(self.database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)

    def check_health(self) -> bool:
        with psycopg.connect(self.database_url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                if cur.fetchone() is None:
                    return False
                cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                if cur.fetchone() is None:
                    return False
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                      AND table_name = ANY(%s)
                    """,
                    (REQUIRED_TABLES,),
                )
                row = cur.fetchone()
                if not row or row[0] != len(REQUIRED_TABLES):
                    return False
        return True

    def validate_source(
        self, collection_id: str, material_id: str, version_id: str, chunk_id: str
    ) -> Literal["READY", "NOT_READY", "NOT_FOUND"]:
        with psycopg.connect(self.database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT m.status, mv.status
                    FROM materials m
                    JOIN material_versions mv ON mv.material_id = m.id
                    JOIN chunks c ON c.version_id = mv.id
                    WHERE m.collection_id = %s
                      AND m.id = %s
                      AND mv.id = %s
                      AND c.id = %s
                    """,
                    (collection_id, material_id, version_id, chunk_id),
                )
                row = cur.fetchone()
                if not row:
                    return "NOT_FOUND"
                mat_status, ver_status = row[0], row[1]
                if mat_status in ("DELETING", "DELETED") or ver_status in ("DELETING", "DELETED"):
                    return "NOT_FOUND"
                if mat_status == "READY" and ver_status == "READY":
                    return "READY"
                return "NOT_READY"


def check_rabbitmq_health(rabbitmq_url: str) -> bool:
    if not rabbitmq_url:
        return True
    params = pika.URLParameters(rabbitmq_url)
    conn = pika.BlockingConnection(params)
    try:
        ch = conn.channel()
        ch.exchange_declare(exchange="knowledge.commands", exchange_type="direct", durable=True)
        ch.exchange_declare(exchange="knowledge.events", exchange_type="direct", durable=True)
        return True
    finally:
        conn.close()


def authorize_collection_via_study(
    study_internal_url: str,
    internal_service_token: str,
    session_token: str,
    collection_id: str,
    action: Literal["READ", "UPLOAD", "DELETE"],
    activity: Literal["USER", "BACKGROUND"],
    interaction_id: str,
) -> dict[str, Any]:
    """Consulta Study API por canal interno autenticado com falha fechada (503)."""
    url = f"{study_internal_url}/internal/collections/{collection_id}/authorization"
    try:
        resp = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {internal_service_token}",
                "X-Delegated-Session": session_token,
            },
            json={
                "action": action,
                "activity": activity,
                "interactionId": interaction_id,
            },
            timeout=2.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "UNAVAILABLE",
                "message": "Serviço de autorização indisponível",
                "correlationId": str(uuid.uuid4()),
                "retryable": True,
            },
        ) from exc

    if resp.status_code == 200:
        return resp.json()
    raise HTTPException(status_code=resp.status_code, detail=resp.json())


def create_knowledge_app(
    store: KnowledgeStore | None = None,
    internal_service_token: str | None = None,
    broker_health_fn: Any | None = None,
) -> FastAPI:
    token = internal_service_token or os.environ.get("INTERNAL_SERVICE_TOKEN", "")
    db_url = os.environ.get("DATABASE_URL", "")
    mq_url = os.environ.get("RABBITMQ_URL", "")

    if store is None:
        if not db_url:
            raise RuntimeError("DATABASE_URL é obrigatório")
        pg_store = PgKnowledgeStore(db_url)
        pg_store.apply_migrations()
        resolved_store: KnowledgeStore = pg_store
    else:
        resolved_store = store
    resolved_broker_check = broker_health_fn or (lambda: check_rabbitmq_health(mq_url))

    app = FastAPI(title="GapLab Knowledge API", version="1.0.0")

    @app.get("/knowledge/v1/health")
    def health(request: Request) -> JSONResponse:
        correlation_id = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        try:
            db_ok = resolved_store.check_health()
            mq_ok = resolved_broker_check()
        except Exception:
            db_ok = False
            mq_ok = False
        if not db_ok or not mq_ok:
            return JSONResponse(
                status_code=503,
                content={
                    "code": "UNAVAILABLE",
                    "message": "Dependência indisponível",
                    "correlationId": correlation_id,
                    "retryable": True,
                },
            )
        return JSONResponse(status_code=200, content={"status": "ok", "service": "knowledge"})

    @app.post("/knowledge/v1/internal/collections/{collection_id}/sources/validate", status_code=204)
    def validate_source(
        collection_id: uuid.UUID,
        payload: SourcePayload,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> Response:
        correlation_id = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        provided = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
        if not token or not provided or not hmac.compare_digest(provided, token):
            return JSONResponse(
                status_code=401,
                content={
                    "code": "UNAUTHENTICATED",
                    "message": "Credencial de serviço inválida",
                    "correlationId": correlation_id,
                    "retryable": False,
                },
            )

        status = resolved_store.validate_source(
            str(collection_id),
            str(payload.materialId),
            str(payload.versionId),
            str(payload.chunkId),
        )
        if status == "READY":
            return Response(status_code=204)
        if status == "NOT_READY":
            return JSONResponse(
                status_code=409,
                content={
                    "code": "NOT_READY",
                    "message": "Versão ainda não está pronta",
                    "correlationId": correlation_id,
                    "retryable": True,
                },
            )
        return JSONResponse(
            status_code=404,
            content={
                "code": "NOT_FOUND",
                "message": "Fonte indisponível ou não encontrada",
                "correlationId": correlation_id,
                "retryable": False,
            },
        )

    return app


if os.environ.get("DATABASE_URL"):
    app = create_knowledge_app()
