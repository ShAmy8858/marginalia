"""The one interface both stores implement: Postgres in production, memory in tests and local
runs. Everything that touches data goes through it."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from marginalia.embed.base import Vector
from marginalia.store.types import (
    ChunkRow,
    CorpusRun,
    DocumentRow,
    HandoffRecord,
    HandoffStatus,
    Hit,
    KnownChunk,
    Page,
    PassageView,
    QuestionRecord,
    SearchScope,
    SessionChunkRow,
    SessionRecord,
)

CONTEXT_CHARS = 700


class Store(Protocol):
    kind: str

    async def ping(self) -> bool: ...
    async def close(self) -> None: ...

    # Corpus
    async def known_chunks(self, source: str) -> dict[str, KnownChunk]: ...
    async def write_document(self, document: DocumentRow, chunks: Sequence[ChunkRow]) -> None: ...
    async def prune_documents(self, source: str, keep_paths: Collection[str]) -> int: ...
    async def record_corpus_run(self, run: CorpusRun) -> None: ...
    async def latest_corpus_run(self) -> CorpusRun | None: ...
    async def corpus_counts(self) -> tuple[int, int]: ...

    # Search
    async def vector_search(
        self, vector: Vector, limit: int, scope: SearchScope, now: datetime
    ) -> list[Hit]: ...
    async def text_search(
        self, query: str, limit: int, scope: SearchScope, now: datetime
    ) -> list[Hit]: ...
    async def passage(
        self, passage_id: UUID, session_id: UUID | None, now: datetime
    ) -> PassageView | None: ...

    # Upload sessions
    async def create_session(self, record: SessionRecord) -> None: ...
    async def save_session(self, record: SessionRecord) -> None: ...
    async def session_by_token(self, token_hash: str, now: datetime) -> SessionRecord | None: ...
    async def write_session_chunks(
        self, session_id: UUID, chunks: Sequence[SessionChunkRow]
    ) -> None: ...
    async def delete_session(self, session_id: UUID) -> None: ...
    async def purge_expired_sessions(self, now: datetime) -> int: ...
    async def next_session_expiry(self) -> datetime | None: ...

    # Questions and handoffs
    async def record_question(self, record: QuestionRecord) -> None: ...
    async def question(self, question_id: UUID) -> QuestionRecord | None: ...
    async def unanswered(self, cursor: str | None, limit: int) -> Page[QuestionRecord]: ...
    async def create_handoff(self, record: HandoffRecord) -> tuple[HandoffRecord, bool]: ...
    async def update_handoff(
        self,
        handoff_id: UUID,
        *,
        status: HandoffStatus,
        attempts: int,
        last_error: str | None,
        sent_at: datetime | None,
        next_attempt_at: datetime | None,
    ) -> None: ...
    async def handoffs(self, cursor: str | None, limit: int) -> Page[HandoffRecord]: ...
    async def due_handoffs(self, now: datetime, limit: int) -> list[HandoffRecord]: ...
    async def purge_old_records(self, before: datetime) -> int: ...


def context_window(body: str, start: int, end: int, chars: int = CONTEXT_CHARS) -> tuple[str, str]:
    """Text before and after a passage, cut at a paragraph or word boundary so the drawer
    never opens mid-word."""
    lower = max(0, start - chars)
    if lower > 0:
        paragraph = body.find("\n\n", lower, start)
        if paragraph != -1:
            lower = paragraph + 2
        else:
            space = body.find(" ", lower, start)
            lower = space + 1 if space != -1 else start
    upper = min(len(body), end + chars)
    if upper < len(body):
        paragraph = body.rfind("\n\n", end, upper)
        if paragraph != -1:
            upper = paragraph
        else:
            space = body.rfind(" ", end, upper)
            upper = space if space != -1 else end
    return body[lower:start], body[end:upper]


def section_url(url: str | None, anchor: str | None) -> str | None:
    if not url:
        return None
    return f"{url}#{anchor}" if anchor else url


def encode_cursor(created_at: datetime, row_id: UUID) -> str:
    raw = f"{created_at.isoformat()}|{row_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
    """Malformed cursors read as 'from the start' rather than an error."""
    if not cursor:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        stamp, row_id = base64.urlsafe_b64decode(padded).decode().split("|", 1)
        return datetime.fromisoformat(stamp), UUID(row_id)
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
