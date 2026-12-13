"""Request and response bodies. Every input is parsed here before it reaches a service."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from marginalia.handoff.service import EMAIL

MAX_QUESTION_CHARS = 500


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class TurnIn(Model):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    answer: str = Field(max_length=4000)


class AskIn(Model):
    question: str = Field(min_length=2, max_length=MAX_QUESTION_CHARS)
    scope: Literal["corpus", "upload"] = "corpus"
    history: list[TurnIn] = Field(default_factory=list[TurnIn], max_length=3)

    @field_validator("question")
    @classmethod
    def _has_words(cls, value: str) -> str:
        value = value.strip()
        if not any(character.isalnum() for character in value):
            raise ValueError("question has no words")
        return value


class HandoffIn(Model):
    question_id: UUID
    email: str = Field(min_length=3, max_length=254)
    name: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)
    # Hidden from people; bots fill it in.
    website: str | None = Field(default=None, max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip()
        if not EMAIL.match(value):
            raise ValueError("not an email address")
        return value

    @field_validator("name", "note")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return value or None


class HandoffOut(Model):
    id: UUID
    status: str


class SessionOut(Model):
    session_id: UUID
    filename: str
    status: Literal["processing", "ready", "failed"]
    page_count: int
    pages_read: int
    skipped_pages: int
    chunk_count: int
    chunks_embedded: int
    error: str | None
    expires_at: datetime


class SessionCreated(SessionOut):
    token: str


class PassageOut(Model):
    id: UUID
    source: Literal["handbook", "upload"]
    title: str
    heading_path: list[str]
    url: str | None
    page: int | None
    licence: str | None
    text: str
    before: str
    after: str


class CorpusOut(Model):
    name: str
    url: str
    licence: str
    licence_url: str
    attribution: str
    sections: list[str]
    documents: int
    passages: int
    ref: str | None
    ingested_at: datetime | None
    model: str | None


class NearestOut(Model):
    passage_id: str
    title: str
    heading_path: list[str]
    url: str | None


class UnansweredOut(Model):
    id: UUID
    question: str
    looked_for: str
    reason: str | None
    top_score: float | None
    nearest: list[NearestOut]
    created_at: datetime


class HandoffItemOut(Model):
    id: UUID
    question_id: UUID
    email: str
    name: str | None
    note: str | None
    status: str
    attempts: int
    created_at: datetime
    sent_at: datetime | None


class UnansweredPage(Model):
    items: list[UnansweredOut]
    next_cursor: str | None


class HandoffPage(Model):
    items: list[HandoffItemOut]
    next_cursor: str | None


class ProxyHopOut(Model):
    from_right: int
    kind: Literal["public", "internal", "invalid"]


class ClientIpOut(Model):
    peer_kind: Literal["public", "internal", "invalid"]
    forwarded_for: list[ProxyHopOut]
    suggested_trusted_proxy_hops: int
    trusted_proxy_hops: int


class PurgeOut(Model):
    sessions_deleted: int
    handoffs_sent: int
    records_deleted: int
