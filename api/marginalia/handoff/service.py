"""Handoffs: when the documents fail a reader, their question and what was retrieved go to a
person. The question text comes from the stored record, never from the request."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from marginalia.handoff.email import Email, EmailError, EmailSender
from marginalia.store.base import Store
from marginalia.store.types import HandoffRecord, QuestionRecord

log = logging.getLogger(__name__)

EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,253}\.[A-Za-z]{2,63}$")
REASONS = {
    "low_confidence": "No passage was close enough to the question.",
    "model_declined": "The passages retrieved did not contain the answer.",
    "no_supported_sentences": "The model's answer could not be tied to any passage.",
    "model_unavailable": "The answering model was unavailable.",
}


class QuestionNotFound(Exception):
    pass


def backoff(attempts: int) -> timedelta:
    return timedelta(minutes=min(60, 2 ** max(0, attempts - 1)))


def handoff_email(question: QuestionRecord, handoff: HandoffRecord, desk_url: str) -> str:
    lines = [
        "A reader asked Marginalia a question the handbook could not answer.",
        "",
        f"Question: {question.text}",
    ]
    if question.standalone != question.text:
        lines.append(f"Searched as: {question.standalone}")
    lines += [
        f"Outcome: {question.outcome}"
        + (f" ({REASONS.get(question.reason or '', question.reason)})" if question.reason else ""),
        f"Best similarity: {question.top_score:.2f}" if question.top_score is not None else "",
        "",
        "From:",
        f"  {handoff.name or 'Name not given'} <{handoff.email}>",
    ]
    if handoff.note:
        lines += ["", "Their note:", f"  {handoff.note}"]
    lines += ["", "What Marginalia retrieved:"]
    for index, hit in enumerate(question.retrieved, start=1):
        heading = " › ".join(hit.get("headingPath") or [])
        lines.append(f"  {index}. {heading}")
        if hit.get("url"):
            lines.append(f"     {hit['url']}")
    lines += ["", f"All handoffs and unanswered questions: {desk_url}", ""]
    return "\n".join(lines)


class HandoffService:
    def __init__(
        self,
        store: Store,
        sender: EmailSender | None,
        *,
        to: str | None,
        desk_url: str,
        max_attempts: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._store = store
        self._sender = sender if (sender is not None and to) else None
        self._to = to
        self._desk_url = desk_url
        self._max_attempts = max_attempts
        self._clock = clock

    async def create(
        self,
        *,
        question_id: UUID,
        email: str,
        name: str | None,
        note: str | None,
        idempotency_key: str,
    ) -> HandoffRecord:
        question = await self._store.question(question_id)
        if question is None:
            raise QuestionNotFound
        record = HandoffRecord(
            id=uuid4(),
            question_id=question_id,
            email=email,
            name=name,
            note=note,
            idempotency_key=idempotency_key,
            status="pending" if self._sender else "not_configured",
            created_at=self._clock(),
        )
        record, created = await self._store.create_handoff(record)
        if created and self._sender is not None:
            await self._attempt(record, question)
        return record

    async def retry_due(self, limit: int = 20) -> int:
        if self._sender is None:
            return 0
        sent = 0
        for record in await self._store.due_handoffs(self._clock(), limit):
            question = await self._store.question(record.question_id)
            if question is not None and await self._attempt(record, question):
                sent += 1
        return sent

    async def _attempt(self, record: HandoffRecord, question: QuestionRecord) -> bool:
        assert self._sender is not None and self._to is not None
        record.attempts += 1
        email = Email(
            to=self._to,
            subject=f"Marginalia handoff: {question.text[:70]}",
            text=handoff_email(question, record, self._desk_url),
            reply_to=record.email,
        )
        try:
            await self._sender.send(email)
        except EmailError as error:
            final = not error.retryable or record.attempts >= self._max_attempts
            record.status = "failed" if final else "pending"
            record.last_error = str(error)[:300]
            record.next_attempt_at = None if final else self._clock() + backoff(record.attempts)
            log.warning("handoff_send_failed", extra={"handoff": str(record.id), "final": final})
        else:
            record.status, record.sent_at, record.last_error = "sent", self._clock(), None
            record.next_attempt_at = None
        await self._store.update_handoff(
            record.id,
            status=record.status,
            attempts=record.attempts,
            last_error=record.last_error,
            sent_at=record.sent_at,
            next_attempt_at=record.next_attempt_at,
        )
        return record.status == "sent"
