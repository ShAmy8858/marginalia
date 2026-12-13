"""Records the store reads and writes. Plain dataclasses: no ORM objects leave the store."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from marginalia.embed.base import Vector

SessionStatus = Literal["processing", "ready", "failed"]
Outcome = Literal["answered", "refused"]
HandoffStatus = Literal["pending", "sent", "failed", "not_configured"]
PassageSource = Literal["handbook", "upload"]


@dataclass(frozen=True, slots=True)
class CorpusScope:
    pass


@dataclass(frozen=True, slots=True)
class UploadScope:
    session_id: UUID


SearchScope = CorpusScope | UploadScope


@dataclass(frozen=True, slots=True)
class Hit:
    passage_id: UUID
    title: str
    heading_path: tuple[str, ...]
    url: str | None
    page: int | None
    text: str
    score: float


@dataclass(frozen=True, slots=True)
class PassageView:
    passage_id: UUID
    source: PassageSource
    title: str
    heading_path: tuple[str, ...]
    url: str | None
    page: int | None
    licence: str | None
    text: str
    before: str
    after: str


@dataclass(frozen=True, slots=True)
class DocumentRow:
    id: UUID
    source: str
    path: str
    title: str
    url: str
    section: str
    licence: str
    body: str


@dataclass(frozen=True, slots=True)
class ChunkRow:
    id: UUID
    document_id: UUID
    ordinal: int
    heading_path: tuple[str, ...]
    anchor: str | None
    text: str
    char_start: int
    char_end: int
    token_count: int
    content_hash: str
    embedding: Vector


@dataclass(frozen=True, slots=True)
class KnownChunk:
    """An embedded chunk already in the store, so an unchanged chunk is not embedded again."""

    id: UUID
    document_id: UUID
    embedding: Vector


@dataclass(frozen=True, slots=True)
class CorpusRun:
    id: UUID
    source: str
    ref: str
    sections: tuple[str, ...]
    embedding_model: str
    documents: int
    chunks: int
    embedded: int
    reused: int
    started_at: datetime
    finished_at: datetime


@dataclass(slots=True)
class SessionRecord:
    id: UUID
    token_hash: str
    filename: str
    status: SessionStatus
    created_at: datetime
    expires_at: datetime
    page_count: int = 0
    pages_read: int = 0
    chunk_count: int = 0
    chunks_embedded: int = 0
    skipped_pages: int = 0
    error: str | None = None
    body: str = ""


@dataclass(frozen=True, slots=True)
class SessionChunkRow:
    id: UUID
    session_id: UUID
    ordinal: int
    page: int | None
    heading_path: tuple[str, ...]
    text: str
    char_start: int
    char_end: int
    token_count: int
    embedding: Vector


@dataclass(frozen=True, slots=True)
class QuestionRecord:
    id: UUID
    text: str
    standalone: str
    outcome: Outcome
    reason: str | None
    top_score: float | None
    retrieved: list[dict[str, Any]]
    kept: int
    dropped: int
    model: str | None
    latency_ms: int
    created_at: datetime


@dataclass(slots=True)
class HandoffRecord:
    id: UUID
    question_id: UUID
    email: str
    name: str | None
    note: str | None
    idempotency_key: str
    status: HandoffStatus
    created_at: datetime
    attempts: int = 0
    last_error: str | None = None
    sent_at: datetime | None = None
    next_attempt_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: list[T]
    next_cursor: str | None = None
