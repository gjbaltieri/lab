"""Operações públicas de Knowledge v1."""
import os
import re
import unicodedata
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from src.api.materials import (
    IdempotencyConflict,
    InvalidRequest,
    Materials,
    Missing,
    NotReady,
    Quota,
    VersionConflict,
)


ROOT = "/knowledge/v1/collections/{collection_id}"
VERSION = ROOT + "/materials/{material_id}/versions/{version_id}"
MAX_FILE = 5 * 1024 * 1024
MAX_BODY = MAX_FILE + 64 * 1024
SESSION = "gaplab_session"
DEMO_OWNER_ID = UUID("00000000-0000-4000-8000-000000000099")


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=500, pattern=r"^[^\x00]+$")
    mode: Literal["LEXICAL", "HYBRID"]


class RenameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    expectedVersionId: UUID | None = None
    expectedName: str | None = Field(default=None, min_length=1, max_length=255)


class MoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    targetCollectionId: UUID
    expectedVersionId: UUID | None = None
    expectedName: str | None = Field(default=None, min_length=1, max_length=255)


class DuplicateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    targetCollectionId: UUID
    name: str | None = Field(default=None, min_length=1, max_length=255)
    expectedVersionId: UUID | None = None
    expectedName: str | None = Field(default=None, min_length=1, max_length=255)


def problem(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {
        "code": code, "message": message, "correlationId": str(uuid4()),
        "retryable": status in (429, 503) or code == "NOT_READY",
    })


def unavailable():
    return problem(503, "UNAVAILABLE", "Serviço temporariamente indisponível.")


def validate_material_name(raw_name: str) -> str:
    name = unicodedata.normalize("NFC", raw_name.strip())
    if not name or len(name) > 255 or name in (".", "..") or re.search(r"[/\\\x00-\x1f\x7f]", name):
        raise problem(400, "INVALID_REQUEST", "Nome de material inválido.")
    return name


def extract_idempotency_key(request: Request) -> str | None:
    if "idempotency-key" not in request.headers:
        return None
    key = request.headers.get("idempotency-key", "")
    if not key or len(key) > 128 or re.search(r"[\x00-\x1f\x7f]", key):
        raise problem(400, "INVALID_REQUEST", "Cabeçalho Idempotency-Key inválido.")
    return key


def validate_file(filename: str, media_type: str, data: bytes) -> str:
    name = unicodedata.normalize("NFC", filename.strip())
    if not name or len(name) > 255 or re.search(r"[/\\\x00-\x1f\x7f]", name):
        raise problem(422, "INVALID_FILE", "Nome de arquivo inválido.")
    if len(data) > MAX_FILE:
        raise problem(413, "TOO_LARGE", "O limite é de 5 MiB por arquivo.")
    if name.lower().endswith(".pdf") and media_type == "application/pdf":
        valid = data.startswith(b"%PDF-")
    elif name.lower().endswith((".md", ".markdown")) and media_type == "text/markdown":
        try:
            valid = (bool(data.decode("utf-8-sig").strip()) and not data.startswith(b"%PDF-")
                     and not re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", data))
        except UnicodeDecodeError:
            valid = False
    else:
        raise problem(415, "UNSUPPORTED_MEDIA", "Envie um PDF ou Markdown com o tipo correspondente.")
    if not valid:
        raise problem(422, "INVALID_FILE", "Envie um PDF válido ou um Markdown não vazio em UTF-8.")
    return name


async def uploaded_file(request: Request) -> tuple[str, str, bytes]:
    if request.headers.get("content-type", "").split(";")[0].lower() != "multipart/form-data":
        raise problem(415, "UNSUPPORTED_MEDIA", "Envie o arquivo em multipart/form-data.")

    class TooLarge(MultiPartException):
        pass

    async def bounded_stream():
        size = 0
        async for part in request.stream():
            size += len(part)
            if size > MAX_BODY:
                raise TooLarge("Limite de upload excedido")
            yield part

    try:
        parser = MultiPartParser(request.headers, bounded_stream(), max_files=1, max_fields=0)
        form = await parser.parse()
        try:
            file = form.get("file")
            if not isinstance(file, UploadFile):
                raise problem(400, "INVALID_REQUEST", "Informe apenas o campo file.")
            data = await file.read(MAX_FILE + 1)
            media_type = (file.content_type or "").split(";")[0].lower()
            return validate_file(file.filename or "", media_type, data), media_type, data
        finally:
            await form.close()
    except TooLarge:
        raise problem(413, "TOO_LARGE", "O limite é de 5 MiB por arquivo.") from None
    except (MultiPartException, ValueError, KeyError):
        raise problem(400, "INVALID_REQUEST", "Envie um único arquivo no campo file.") from None


def mount_materials(app: FastAPI, database_url: str, authorize: Callable) -> None:
    origin = os.environ.get("PUBLIC_ORIGIN", "http://localhost:8080")
    secure = origin.startswith("https://") or os.environ.get("COOKIE_SECURE") == "true"
    directory = Path(os.environ.get("PRIVATE_STORAGE_DIR", "/var/lib/gaplab/storage"))

    @app.exception_handler(Missing)
    @app.exception_handler(NotReady)
    @app.exception_handler(VersionConflict)
    @app.exception_handler(IdempotencyConflict)
    @app.exception_handler(InvalidRequest)
    @app.exception_handler(Quota)
    @app.exception_handler(RequestValidationError)
    @app.exception_handler(HTTPException)
    @app.exception_handler(psycopg.Error)
    @app.exception_handler(OSError)
    async def handle_error(request: Request, exc: Exception) -> JSONResponse:
        if isinstance(exc, Missing):
            exc = problem(404, "NOT_FOUND", "Material ou referência indisponível.")
        elif isinstance(exc, NotReady):
            exc = problem(409, "NOT_READY", "Versão ainda não está pronta.")
        elif isinstance(exc, VersionConflict):
            exc = problem(409, "VERSION_CONFLICT", str(exc) or "Conflito de versão ou nome na coleção.")
        elif isinstance(exc, IdempotencyConflict):
            exc = problem(409, "IDEMPOTENCY_CONFLICT", str(exc) or "Chave de idempotência reutilizada com parâmetros diferentes.")
        elif isinstance(exc, InvalidRequest):
            exc = problem(400, "INVALID_REQUEST", str(exc) or "Parâmetros inválidos.")
        elif isinstance(exc, Quota):
            exc = problem(429, "QUOTA_EXCEEDED", str(exc))
        elif isinstance(exc, RequestValidationError):
            exc = problem(400, "INVALID_REQUEST", "Parâmetros inválidos.")
        elif not isinstance(exc, HTTPException):
            exc = unavailable()
        headers = {"Cache-Control": "no-store"}
        if exc.status_code in (429, 503):
            headers["Retry-After"] = (exc.headers or {}).get("Retry-After", "3")
        return JSONResponse(exc.detail, exc.status_code, headers=headers)

    @app.middleware("http")
    async def require_origin(request: Request, call_next):
        if request.url.path.startswith("/knowledge/v1/collections/") and request.method in ("POST", "DELETE"):
            if not origin or origin == "null" or request.headers.getlist("origin") != [origin]:
                return await handle_error(request, problem(403, "FORBIDDEN", "Origem não permitida."))
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def access(request: Request, collection: UUID, action: str, activity: str, interaction: UUID):
        session = request.cookies.get(SESSION, "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session):
            raise problem(401, "UNAUTHENTICATED", "Sessão ausente ou inválida.")
        try:
            grant = authorize(session, str(collection), action, activity, str(interaction))
            owner = UUID(grant["ownerId"])
            expires = datetime.fromisoformat(grant["expiresAt"].replace("Z", "+00:00"))
            if expires.tzinfo is None:
                raise unavailable()
        except (AttributeError, KeyError, ValueError, TypeError):
            raise unavailable() from None
        if expires <= datetime.now(timezone.utc):
            raise problem(401, "SESSION_EXPIRED", "Sessão expirada.")
        return Materials(database_url, directory, collection, owner), expires

    def _set_session_cookie(response: Response, request: Request, expires: datetime) -> Response:
        ttl = max(0, int((expires - datetime.now(timezone.utc)).total_seconds()))
        response.set_cookie(SESSION, request.cookies[SESSION], max_age=ttl, expires=expires.astimezone(timezone.utc),
                            path="/", httponly=True, secure=secure, samesite="lax")
        return response

    def user_response(request: Request, payload, expires: datetime, *, status=200, headers=None):
        response = JSONResponse(payload, status_code=status, headers=headers)
        return _set_session_cookie(response, request, expires)

    @app.get(ROOT + "/materials")
    def list_materials(collection_id: UUID, request: Request):
        repo, expires = access(request, collection_id, "READ", "USER", uuid4())
        return user_response(request, repo.current(), expires)

    @app.get(ROOT + "/library")
    def get_collection_library(collection_id: UUID, request: Request):
        repo, expires = access(request, collection_id, "READ", "USER", uuid4())
        return user_response(request, {"items": repo.library()}, expires)

    @app.get(ROOT + "/materials/metadata")
    def list_collection_metadata(collection_id: UUID, request: Request):
        repo, expires = access(request, collection_id, "READ", "USER", uuid4())
        return user_response(request, {"items": repo.list_metadata()}, expires)

    @app.post(ROOT + "/materials")
    async def upload(collection_id: UUID, request: Request):
        interaction = uuid4()
        initial, _ = await run_in_threadpool(access, request, collection_id, "UPLOAD", "BACKGROUND", interaction)
        document = await uploaded_file(request)
        repo, expires = await run_in_threadpool(access, request, collection_id, "UPLOAD", "USER", interaction)
        if repo.owner_id != initial.owner_id:
            raise Missing
        status, payload = await run_in_threadpool(repo.accept, *document, interaction)
        headers = {}
        if status == 202:
            headers["Location"] = VERSION.format(collection_id=collection_id, material_id=payload["materialId"],
                                                  version_id=payload["versionId"])
        return user_response(request, payload, expires, status=status, headers=headers)

    @app.get(VERSION)
    def status(collection_id: UUID, material_id: UUID, version_id: UUID, request: Request):
        repo, _ = access(request, collection_id, "READ", "BACKGROUND", uuid4())
        return repo.status(material_id, version_id)

    @app.post(ROOT + "/search")
    def search(collection_id: UUID, payload: Search, request: Request):
        repo, expires = access(request, collection_id, "READ", "USER", uuid4())
        return user_response(request, {"modeUsed": "LEXICAL", "results": repo.search(payload.query)}, expires)

    @app.get(VERSION + "/file")
    def get_version_file(
        collection_id: UUID,
        material_id: UUID,
        version_id: UUID,
        request: Request,
        disposition: Literal["inline", "attachment"] = "inline",
    ):
        interaction = uuid4()
        repo, _ = access(request, collection_id, "READ", "BACKGROUND", interaction)
        repo.version_file(material_id, version_id, read_content=False)
        confirmed, expires = access(request, collection_id, "READ", "USER", interaction)
        if confirmed.owner_id != repo.owner_id:
            raise Missing
        name, media_type, data = confirmed.version_file(material_id, version_id, read_content=True)
        content_type = "application/pdf" if media_type == "application/pdf" else "text/markdown; charset=utf-8"
        safe_ascii = re.sub(r'[^A-Za-z0-9._ -]', '_', name).strip() or "material"
        encoded_utf8 = urllib.parse.quote(name, safe="")
        headers = {
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Disposition": f'{disposition}; filename="{safe_ascii}"; filename*=UTF-8\'\'{encoded_utf8}',
        }
        if disposition == "inline":
            headers["Content-Security-Policy"] = "sandbox"
        return _set_session_cookie(Response(content=data, media_type=content_type, headers=headers), request, expires)

    @app.get(VERSION + "/chunks")
    def list_version_chunks(
        collection_id: UUID,
        material_id: UUID,
        version_id: UUID,
        request: Request,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=20, ge=1, le=50),
    ):
        interaction = uuid4()
        repo, _ = access(request, collection_id, "READ", "BACKGROUND", interaction)
        repo.version_chunks(material_id, version_id, offset, limit)
        confirmed, expires = access(request, collection_id, "READ", "USER", interaction)
        if confirmed.owner_id != repo.owner_id:
            raise Missing
        return user_response(request, confirmed.version_chunks(material_id, version_id, offset, limit), expires)

    @app.get(VERSION + "/chunks/{chunk_id}")
    def get_chunk(collection_id: UUID, material_id: UUID, version_id: UUID, chunk_id: UUID, request: Request):
        interaction = uuid4()
        repo, _ = access(request, collection_id, "READ", "BACKGROUND", interaction)
        repo.chunk(material_id, version_id, chunk_id)
        confirmed, expires = access(request, collection_id, "READ", "USER", interaction)
        if confirmed.owner_id != repo.owner_id:
            raise Missing
        # Revalidar o vínculo após a confirmação para excluir remoções concorrentes.
        return user_response(request, confirmed.chunk(material_id, version_id, chunk_id), expires)

    @app.get(VERSION + "/chunks/{chunk_id}/context")
    def get_chunk_context(
        collection_id: UUID,
        material_id: UUID,
        version_id: UUID,
        chunk_id: UUID,
        request: Request,
        before: int = Query(default=1, ge=0, le=3),
        after: int = Query(default=1, ge=0, le=3),
    ):
        interaction = uuid4()
        repo, _ = access(request, collection_id, "READ", "BACKGROUND", interaction)
        repo.chunk_context(material_id, version_id, chunk_id, before, after)
        confirmed, expires = access(request, collection_id, "READ", "USER", interaction)
        if confirmed.owner_id != repo.owner_id:
            raise Missing
        return user_response(
            request, confirmed.chunk_context(material_id, version_id, chunk_id, before, after), expires
        )

    @app.delete(ROOT + "/materials/{material_id}")
    def delete(collection_id: UUID, material_id: UUID, request: Request):
        interaction = uuid4()
        repo, _ = access(request, collection_id, "DELETE", "BACKGROUND", interaction)

        def confirm() -> datetime:
            confirmed, expires = access(request, collection_id, "DELETE", "USER", interaction)
            if confirmed.owner_id != repo.owner_id:
                raise Missing
            return expires

        expires = repo.delete(material_id, confirm)
        return user_response(request, {"materialId": str(material_id), "status": "DELETING"},
                             expires, status=202)

    @app.post(ROOT + "/materials/{material_id}/rename")
    def rename_material(collection_id: UUID, material_id: UUID, payload: RenameRequest, request: Request):
        new_name = validate_material_name(payload.name)
        idem_key = extract_idempotency_key(request)
        interaction = uuid4()
        repo, _ = access(request, collection_id, "UPLOAD", "BACKGROUND", interaction)
        if repo.owner_id == DEMO_OWNER_ID:
            raise problem(403, "FORBIDDEN", "Coleção pública não permite alterações.")

        def confirm() -> datetime:
            confirmed, expires = access(request, collection_id, "UPLOAD", "USER", interaction)
            if confirmed.owner_id != repo.owner_id:
                raise Missing
            return expires

        item, expires = repo.rename(
            material_id,
            new_name,
            confirm,
            expected_version_id=payload.expectedVersionId,
            expected_name=payload.expectedName,
            idempotency_key=idem_key,
        )
        return user_response(request, item, expires, status=200)

    @app.post(ROOT + "/materials/{material_id}/move")
    def move_material(collection_id: UUID, material_id: UUID, payload: MoveRequest, request: Request):
        if payload.targetCollectionId == collection_id:
            raise problem(400, "INVALID_REQUEST", "A coleção de destino deve ser diferente da coleção de origem.")
        idem_key = extract_idempotency_key(request)
        interaction = uuid4()
        repo, _ = access(request, collection_id, "UPLOAD", "BACKGROUND", interaction)
        dst_bg, _ = access(request, payload.targetCollectionId, "UPLOAD", "BACKGROUND", interaction)
        if repo.owner_id != dst_bg.owner_id or repo.owner_id == DEMO_OWNER_ID:
            raise problem(403, "FORBIDDEN", "Movimentação permitida apenas entre coleções privadas do mesmo usuário.")

        def confirm() -> datetime:
            src_user, expires = access(request, collection_id, "UPLOAD", "USER", interaction)
            dst_user, dst_expires = access(request, payload.targetCollectionId, "UPLOAD", "USER", interaction)
            if src_user.owner_id != repo.owner_id or dst_user.owner_id != repo.owner_id:
                raise problem(403, "FORBIDDEN", "Movimentação permitida apenas entre coleções privadas do mesmo usuário.")
            return min(expires, dst_expires)

        item, expires = repo.move(
            material_id,
            payload.targetCollectionId,
            confirm,
            expected_version_id=payload.expectedVersionId,
            expected_name=payload.expectedName,
            idempotency_key=idem_key,
        )
        return user_response(request, item, expires, status=200)

    @app.post(ROOT + "/materials/{material_id}/duplicate")
    def duplicate_material(collection_id: UUID, material_id: UUID, payload: DuplicateRequest, request: Request):
        if payload.targetCollectionId == collection_id:
            raise problem(400, "INVALID_REQUEST", "A coleção de destino deve ser diferente da coleção de origem.")
        custom_name = validate_material_name(payload.name) if payload.name is not None else None
        idem_key = extract_idempotency_key(request)
        interaction = uuid4()
        repo, _ = access(request, collection_id, "READ", "BACKGROUND", interaction)
        dst_bg, _ = access(request, payload.targetCollectionId, "UPLOAD", "BACKGROUND", interaction)
        if repo.owner_id == DEMO_OWNER_ID or dst_bg.owner_id != repo.owner_id or dst_bg.owner_id == DEMO_OWNER_ID:
            raise problem(403, "FORBIDDEN", "Não é permitido duplicar materiais entre coleções de proprietários diferentes.")

        def confirm() -> datetime:
            dst_user, expires = access(request, payload.targetCollectionId, "UPLOAD", "USER", interaction)
            if dst_user.owner_id != repo.owner_id or dst_user.owner_id == DEMO_OWNER_ID:
                raise problem(403, "FORBIDDEN", "Não é permitido duplicar materiais entre coleções de proprietários diferentes.")
            return expires

        item, expires = repo.duplicate(
            material_id,
            payload.targetCollectionId,
            custom_name,
            confirm,
            expected_version_id=payload.expectedVersionId,
            expected_name=payload.expectedName,
            idempotency_key=idem_key,
        )
        return user_response(request, item, expires, status=201)
