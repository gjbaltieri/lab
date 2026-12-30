from contextlib import asynccontextmanager
import hmac
import os
import uuid
from typing import Any, Literal

import httpx
import pika
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from src.api.routes import mount_materials, unavailable

from src.db import (
    InMemoryKnowledgeStore,
    InMemorySourceRecord,
    KnowledgeStore,
    PgKnowledgeStore,
    SourceStatus,
)


class SourcePayload(BaseModel):
    materialId: uuid.UUID
    versionId: uuid.UUID
    chunkId: uuid.UUID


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

    if resp.status_code == 429 or resp.status_code >= 500:
        exc = unavailable()
        if resp.status_code == 429:
            exc = HTTPException(429, detail={
                "code": "QUOTA_EXCEEDED", "message": "Aguarde antes de tentar novamente.",
                "correlationId": str(uuid.uuid4()), "retryable": True,
            })
        if resp.headers.get("Retry-After"):
            exc.headers = {"Retry-After": resp.headers["Retry-After"]}
        raise exc
    try:
        payload = resp.json()
    except ValueError:
        raise unavailable() from None
    if resp.status_code == 200:
        return payload
    if resp.status_code in (400, 401, 403, 404) and isinstance(payload, dict):
        raise HTTPException(status_code=resp.status_code, detail=payload)
    raise unavailable()


def create_knowledge_app(
    store: KnowledgeStore | None = None,
    internal_service_token: str | None = None,
    broker_health_fn: Any | None = None,
) -> FastAPI:
    token = internal_service_token or os.environ.get("INTERNAL_SERVICE_TOKEN", "")
    db_url = os.environ.get("DATABASE_URL", "")
    mq_url = os.environ.get("RABBITMQ_URL", "")

    pg_store: PgKnowledgeStore | None = None
    if store is None:
        if not db_url:
            raise RuntimeError("DATABASE_URL é obrigatório")
        pg_store = PgKnowledgeStore(db_url)
        resolved_store: KnowledgeStore = pg_store
    else:
        resolved_store = store
    resolved_broker_check = broker_health_fn or (lambda: check_rabbitmq_health(mq_url))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if pg_store is not None:
            pg_store.apply_migrations()
        yield

    app = FastAPI(title="GapLab Knowledge API", version="1.0.0", lifespan=lifespan)
    study_url = os.environ.get("STUDY_INTERNAL_URL", "http://study-api:3001/study/v1")

    def authorize(session, collection_id, action, activity, interaction_id):
        if not token or not study_url:
            raise unavailable()
        return authorize_collection_via_study(
            study_url, token, session, collection_id, action, activity, interaction_id,
        )

    mount_materials(app, getattr(resolved_store, "database_url", ""), authorize)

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
