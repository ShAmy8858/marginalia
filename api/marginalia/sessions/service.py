"""Bring your own document: one PDF per session, readable only with the session's token,
gone after the session's time to live."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from marginalia.embed.base import Embedder
from marginalia.ingest.chunker import chunk_document
from marginalia.ingest.pdf import PdfProblem, extract_pages, looks_like_pdf, pdf_document
from marginalia.sessions.expiry import ExpiryScheduler
from marginalia.store.base import Store
from marginalia.store.types import SessionChunkRow, SessionRecord

log = logging.getLogger(__name__)

# Small batches so a question asked meanwhile waits a second, not the whole file.
UPLOAD_EMBED_BATCH = 16
MAX_FILENAME = 120


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def safe_filename(name: str | None) -> str:
    base = (name or "document.pdf").replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r"[^\w.\- ()]+", "_", base).strip(" ._") or "document.pdf"
    if not base.lower().endswith(".pdf"):
        base += ".pdf"
    return base[-MAX_FILENAME:]


@dataclass(frozen=True, slots=True)
class UploadLimits:
    ttl: timedelta
    max_pages: int
    max_chunks: int
    parse_seconds: float


class SessionService:
    def __init__(
        self,
        store: Store,
        embedder: Embedder,
        limits: UploadLimits,
        expiry: ExpiryScheduler,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        inline: bool = False,
    ) -> None:
        self._store = store
        self._embedder = embedder
        # Serverless hosts freeze the process once the response is sent, so the file is read
        # before the upload request answers instead of in a background task.
        self._inline = inline
        self._limits = limits
        self._expiry = expiry
        self._clock = clock
        self._work = asyncio.Semaphore(1)
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self, filename: str | None, data: bytes) -> tuple[SessionRecord, str]:
        if not looks_like_pdf(data[:1024]):
            raise PdfProblem("not_pdf", "This file is not a PDF.")
        token = secrets.token_urlsafe(32)
        now = self._clock()
        record = SessionRecord(
            id=uuid4(),
            token_hash=hash_token(token),
            filename=safe_filename(filename),
            status="processing",
            created_at=now,
            expires_at=now + self._limits.ttl,
        )
        await self._store.create_session(record)
        self._expiry.schedule(record.expires_at)
        if self._inline:
            await self._process(record, data)
            return record, token
        task = asyncio.create_task(self._process(record, data))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return record, token

    async def wait_idle(self) -> None:
        """For tests: wait until every upload in flight has finished processing."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks))

    async def current(self, token: str) -> SessionRecord | None:
        return await self._store.session_by_token(hash_token(token), self._clock())

    async def delete(self, token: str) -> bool:
        record = await self.current(token)
        if record is None:
            return False
        await self._store.delete_session(record.id)
        return True

    async def _alive(self, session_id: UUID, token_hash: str) -> bool:
        current = await self._store.session_by_token(token_hash, self._clock())
        return current is not None and current.id == session_id

    async def _process(self, record: SessionRecord, data: bytes) -> None:
        async with self._work:
            try:
                await self._read_and_embed(record, data)
            except PdfProblem as problem:
                record.status, record.error = "failed", problem.message
                await self._store.save_session(record)
            except Exception:
                log.exception("upload_failed", extra={"session": str(record.id)})
                record.status = "failed"
                record.error = "Something went wrong while reading this file. Try again."
                await self._store.save_session(record)

    async def _read_and_embed(self, record: SessionRecord, data: bytes) -> None:
        pdf = await asyncio.wait_for(
            asyncio.to_thread(extract_pages, data, self._limits.max_pages),
            timeout=self._limits.parse_seconds,
        )
        doc = pdf_document(record.filename, pdf)
        drafts = chunk_document(doc)
        last_page = pdf.page_count
        if len(drafts) > self._limits.max_chunks:
            drafts = drafts[: self._limits.max_chunks]
            last_page = drafts[-1].page or last_page
        record.page_count = pdf.page_count
        record.pages_read = min(last_page, len(pdf.pages))
        record.skipped_pages = pdf.page_count - record.pages_read
        record.chunk_count = len(drafts)
        record.body = doc.body
        await self._store.save_session(record)

        rows: list[SessionChunkRow] = []
        for start in range(0, len(drafts), UPLOAD_EMBED_BATCH):
            batch = drafts[start : start + UPLOAD_EMBED_BATCH]
            vectors = await asyncio.to_thread(
                self._embedder.embed_passages, [draft.embedding_text() for draft in batch]
            )
            rows.extend(
                SessionChunkRow(
                    id=uuid4(),
                    session_id=record.id,
                    ordinal=draft.ordinal,
                    page=draft.page,
                    heading_path=draft.heading_path,
                    text=draft.text,
                    char_start=draft.char_start,
                    char_end=draft.char_end,
                    token_count=draft.token_count,
                    embedding=vector,
                )
                for draft, vector in zip(batch, vectors, strict=True)
            )
            record.chunks_embedded = len(rows)
            await self._store.save_session(record)

        if not await self._alive(record.id, record.token_hash):
            return  # deleted or expired while it was being read
        await self._store.write_session_chunks(record.id, rows)
        record.status = "ready"
        await self._store.save_session(record)
