"""HTTP routes. Thin: parse, check limits and tokens, call a service, shape the response."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Header, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse

from marginalia.answer.service import AskRequest, Event, Turn
from marginalia.api.deps import (
    address_kind,
    bearer_token,
    get_services,
    limit,
    limit_ask,
    proxy_hops,
    require_admin,
    require_maintenance,
)
from marginalia.api.schemas import (
    AskIn,
    ClientIpOut,
    CorpusOut,
    HandoffIn,
    HandoffItemOut,
    HandoffOut,
    HandoffPage,
    NearestOut,
    PassageOut,
    ProxyHopOut,
    PurgeOut,
    SessionCreated,
    SessionOut,
    UnansweredOut,
    UnansweredPage,
)
from marginalia.core.config import size_label
from marginalia.core.errors import AppError
from marginalia.handoff.service import QuestionNotFound
from marginalia.ingest.handbook import ATTRIBUTION, CORPUS_NAME, CORPUS_URL, LICENCE, LICENCE_URL
from marginalia.ingest.pdf import PdfProblem
from marginalia.store.types import CorpusScope, SearchScope, SessionRecord, UploadScope

log = logging.getLogger(__name__)

router = APIRouter()
v1 = APIRouter(prefix="/v1")
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9_-]{8,128}$")


def _now() -> datetime:
    return datetime.now(UTC)


# Health -------------------------------------------------------------------------------------


@router.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", include_in_schema=False)
async def readyz(request: Request, response: Response) -> dict[str, Any]:
    services = get_services(request)
    try:
        await services.store.ping()
        documents, passages = await services.store.corpus_counts()
    except Exception:
        log.exception("readiness_check_failed")
        response.status_code = 503
        return {"status": "unavailable", "database": False}
    return {
        "status": "ok",
        "database": True,
        "store": services.store.kind,
        "documents": documents,
        "passages": passages,
        "model": services.ask.model_name,
    }


# Corpus -------------------------------------------------------------------------------------


@v1.get("/corpus")
async def corpus(request: Request) -> CorpusOut:
    services = get_services(request)
    run = await services.store.latest_corpus_run()
    documents, passages = await services.store.corpus_counts()
    return CorpusOut(
        name=CORPUS_NAME,
        url=CORPUS_URL,
        licence=LICENCE,
        licence_url=LICENCE_URL,
        attribution=ATTRIBUTION,
        sections=list(run.sections) if run else [],
        documents=documents,
        passages=passages,
        ref=run.ref if run else None,
        ingested_at=run.finished_at if run else None,
        model=services.ask.model_name,
    )


# Asking -------------------------------------------------------------------------------------


def _sse(name: str, data: dict[str, Any]) -> bytes:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


async def _stream(events: AsyncIterator[Event]) -> AsyncIterator[bytes]:
    try:
        async for event in events:
            yield _sse(event.name, event.data)
    except Exception:
        log.exception("ask_stream_failed")
        yield _sse(
            "error",
            {"code": "internal_error", "message": "Something went wrong on our side. Try again."},
        )


async def _upload_session(request: Request) -> SessionRecord:
    token = bearer_token(request)
    session = await get_services(request).sessions.current(token) if token else None
    if session is None:
        raise AppError(
            404,
            "session_not_found",
            "Your file has expired or was deleted. Upload it again to ask about it.",
        )
    return session


@v1.post("/ask")
async def ask(body: AskIn, request: Request) -> StreamingResponse:
    services = get_services(request)
    await limit_ask(request, model_calls=2 if body.history else 1)
    scope: SearchScope = CorpusScope()
    if body.scope == "upload":
        session = await _upload_session(request)
        if session.status != "ready":
            message = (
                session.error or "This file could not be read."
                if session.status == "failed"
                else "Your file is still being read. Ask again when it is ready."
            )
            raise AppError(409, "session_not_ready", message)
        scope = UploadScope(session.id)
    events = services.ask.ask(
        AskRequest(
            question=body.question,
            scope=scope,
            history=[Turn(turn.question, turn.answer) for turn in body.history],
        )
    )
    return StreamingResponse(
        _stream(events),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@v1.get("/passages/{passage_id}")
async def passage(passage_id: UUID, request: Request) -> PassageOut:
    services = get_services(request)
    settings = services.settings
    await limit(
        request, "read:min", settings.read_per_minute, 60, "Too many requests. Wait a moment."
    )
    token = bearer_token(request)
    session = await services.sessions.current(token) if token else None
    view = await services.store.passage(passage_id, session.id if session else None, _now())
    if view is None:
        raise AppError(404, "passage_not_found", "That passage is not available.")
    return PassageOut(
        id=view.passage_id,
        source=view.source,
        title=view.title,
        heading_path=list(view.heading_path),
        url=view.url,
        page=view.page,
        licence=view.licence,
        text=view.text,
        before=view.before,
        after=view.after,
    )


# Uploads ------------------------------------------------------------------------------------


def _session_out(record: SessionRecord) -> dict[str, Any]:
    return {
        "session_id": record.id,
        "filename": record.filename,
        "status": record.status,
        "page_count": record.page_count,
        "pages_read": record.pages_read,
        "skipped_pages": record.skipped_pages,
        "chunk_count": record.chunk_count,
        "chunks_embedded": record.chunks_embedded,
        "error": record.error,
        "expires_at": record.expires_at,
    }


@v1.post("/sessions", status_code=202)
async def upload(request: Request, file: UploadFile = File(...)) -> SessionCreated:
    services = get_services(request)
    settings = services.settings
    await limit(
        request,
        "upload:hour",
        settings.upload_per_hour,
        3600,
        f"You can upload {settings.upload_per_hour} files an hour on this demo. Try again later.",
    )
    data = await file.read(settings.upload_max_bytes + 1)
    if len(data) > settings.upload_max_bytes:
        raise AppError(
            413,
            "payload_too_large",
            f"The file is larger than {size_label(settings.upload_max_bytes)}.",
        )
    if not data:
        raise AppError(422, "empty_file", "The file is empty.")
    try:
        record, token = await services.sessions.start(file.filename, data)
    except PdfProblem as problem:
        raise AppError(415, problem.code, problem.message) from problem
    return SessionCreated(token=token, **_session_out(record))


@v1.get("/sessions/current")
async def current_session(request: Request) -> SessionOut:
    return SessionOut(**_session_out(await _upload_session(request)))


@v1.delete("/sessions/current", status_code=204)
async def delete_session(request: Request) -> Response:
    token = bearer_token(request)
    if not token or not await get_services(request).sessions.delete(token):
        raise AppError(404, "session_not_found", "There is no file to delete.")
    return Response(status_code=204)


# Handoffs -----------------------------------------------------------------------------------


@v1.post("/handoffs", status_code=201)
async def create_handoff(
    body: HandoffIn,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> HandoffOut:
    services = get_services(request)
    settings = services.settings
    await limit(
        request,
        "handoff:hour",
        settings.handoff_per_hour,
        3600,
        "You have sent several questions to a person this hour. Try again later.",
    )
    if body.website:
        # A bot filled the hidden field. Answer as if it worked; store nothing.
        return HandoffOut(id=uuid4(), status="pending")
    if idempotency_key is not None and not _IDEMPOTENCY_KEY.match(idempotency_key):
        raise AppError(
            400, "bad_idempotency_key", "Idempotency-Key must be 8 to 128 letters, digits, - or _."
        )
    fingerprint = hashlib.sha256(f"{body.question_id}:{body.email.lower()}".encode()).hexdigest()
    key = idempotency_key or f"auto-{fingerprint[:40]}"
    try:
        record = await services.handoffs.create(
            question_id=body.question_id,
            email=body.email,
            name=body.name,
            note=body.note,
            idempotency_key=key,
        )
    except QuestionNotFound as missing:
        raise AppError(
            404, "question_not_found", "That question is no longer on record. Ask it again."
        ) from missing
    return HandoffOut(id=record.id, status=record.status)


# Desk (admin) -------------------------------------------------------------------------------


@v1.get("/desk/unanswered", dependencies=[Depends(require_admin)])
async def unanswered(
    request: Request,
    cursor: str | None = Query(default=None, max_length=200),
    limit_: int = Query(default=25, ge=1, le=50, alias="limit"),
) -> UnansweredPage:
    page = await get_services(request).store.unanswered(cursor, limit_)
    return UnansweredPage(
        items=[
            UnansweredOut(
                id=q.id,
                question=q.text,
                looked_for=q.standalone,
                reason=q.reason,
                top_score=q.top_score,
                nearest=[
                    NearestOut(
                        passage_id=str(hit.get("passageId", "")),
                        title=str(hit.get("title", "")),
                        heading_path=[str(part) for part in hit.get("headingPath") or []],
                        url=hit.get("url"),
                    )
                    for hit in q.retrieved[:3]
                ],
                created_at=q.created_at,
            )
            for q in page.items
        ],
        next_cursor=page.next_cursor,
    )


@v1.get("/desk/handoffs", dependencies=[Depends(require_admin)])
async def handoffs(
    request: Request,
    cursor: str | None = Query(default=None, max_length=200),
    limit_: int = Query(default=25, ge=1, le=50, alias="limit"),
) -> HandoffPage:
    page = await get_services(request).store.handoffs(cursor, limit_)
    return HandoffPage(
        items=[
            HandoffItemOut(
                id=h.id,
                question_id=h.question_id,
                email=h.email,
                name=h.name,
                note=h.note,
                status=h.status,
                attempts=h.attempts,
                created_at=h.created_at,
                sent_at=h.sent_at,
            )
            for h in page.items
        ],
        next_cursor=page.next_cursor,
    )


@v1.get("/desk/client-ip", dependencies=[Depends(require_admin)])
async def client_ip_report(request: Request) -> ClientIpOut:
    """How many proxies sit in front of the API, to set TRUSTED_PROXY_HOPS. No addresses."""
    hops, suggested = proxy_hops(request)
    return ClientIpOut(
        peer_kind=address_kind(request.client.host) if request.client else "invalid",
        forwarded_for=[ProxyHopOut(from_right=hop.from_right, kind=hop.kind) for hop in hops],
        suggested_trusted_proxy_hops=suggested,
        trusted_proxy_hops=get_services(request).settings.trusted_proxy_hops,
    )


# Maintenance --------------------------------------------------------------------------------


@v1.post("/maintenance/purge", dependencies=[Depends(require_maintenance)])
async def purge(request: Request) -> PurgeOut:
    services = get_services(request)
    sessions_deleted = await services.expiry.purge()
    handoffs_sent = await services.handoffs.retry_due()
    cutoff = _now() - timedelta(days=services.settings.retention_days)
    records_deleted = await services.store.purge_old_records(cutoff)
    return PurgeOut(
        sessions_deleted=sessions_deleted,
        handoffs_sent=handoffs_sent,
        records_deleted=records_deleted,
    )


router.include_router(v1)
