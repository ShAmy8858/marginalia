from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest

from marginalia.handoff.email import EmailError, MemorySender
from marginalia.handoff.service import HandoffService, QuestionNotFound, backoff
from marginalia.store.memory import MemoryStore
from marginalia.store.types import QuestionRecord
from tests.conftest import Clock

TO = "people-team@marginalia.test"


async def _question(store: MemoryStore, clock: Clock) -> QuestionRecord:
    record = QuestionRecord(
        id=uuid4(),
        text="Can I carry over unused vacation days?",
        standalone="Can I carry over unused vacation days into next year?",
        outcome="refused",
        reason="low_confidence",
        top_score=0.41,
        retrieved=[
            {
                "passageId": str(uuid4()),
                "title": "Paid Time Off",
                "headingPath": ["Paid Time Off", "Carry over"],
                "url": "https://handbook.gitlab.com/handbook/people-policies/pto/",
                "page": None,
            }
        ],
        kept=0,
        dropped=0,
        model=None,
        latency_ms=120,
        created_at=clock(),
    )
    await store.record_question(record)
    return record


def _service(store: MemoryStore, clock: Clock, sender: MemorySender | None) -> HandoffService:
    return HandoffService(
        store, sender, to=TO, desk_url="https://marginalia.test/desk", max_attempts=3, clock=clock
    )


async def test_handoff_emails_the_stored_question_and_context(clock: Clock) -> None:
    store, sender = MemoryStore(), MemorySender()
    question = await _question(store, clock)
    record = await _service(store, clock, sender).create(
        question_id=question.id,
        email="sam@example.com",
        name="Sam",
        note="It is for my trip in March.",
        idempotency_key="key-00000001",
    )
    assert record.status == "sent"
    [email] = sender.sent
    assert email.to == TO
    assert email.reply_to == "sam@example.com"
    assert question.text in email.subject
    for expected in [
        question.text,
        question.standalone,
        "No passage was close enough",
        "0.41",
        "Sam <sam@example.com>",
        "It is for my trip in March.",
        "Paid Time Off › Carry over",
        "https://handbook.gitlab.com/handbook/people-policies/pto/",
        "https://marginalia.test/desk",
    ]:
        assert expected in email.text


async def test_same_key_sends_once(clock: Clock) -> None:
    store, sender = MemoryStore(), MemorySender()
    question = await _question(store, clock)
    service = _service(store, clock, sender)
    first = await service.create(
        question_id=question.id, email="a@b.co", name=None, note=None, idempotency_key="k" * 10
    )
    second = await service.create(
        question_id=question.id, email="a@b.co", name=None, note=None, idempotency_key="k" * 10
    )
    assert first.id == second.id
    assert len(sender.sent) == 1


async def test_unknown_question_is_refused(clock: Clock) -> None:
    with pytest.raises(QuestionNotFound):
        await _service(MemoryStore(), clock, MemorySender()).create(
            question_id=uuid4(), email="a@b.co", name=None, note=None, idempotency_key="k" * 10
        )


async def test_without_email_configured_the_handoff_waits_on_the_desk(clock: Clock) -> None:
    store = MemoryStore()
    question = await _question(store, clock)
    record = await _service(store, clock, None).create(
        question_id=question.id, email="a@b.co", name=None, note=None, idempotency_key="k" * 10
    )
    assert record.status == "not_configured"
    assert (await store.handoffs(None, 10)).items[0].id == record.id


async def test_temporary_failures_retry_with_backoff_then_send(clock: Clock) -> None:
    store, sender = MemoryStore(), MemorySender()
    sender.fail_next.append(EmailError("503 from provider", retryable=True))
    question = await _question(store, clock)
    service = _service(store, clock, sender)
    record = await service.create(
        question_id=question.id, email="a@b.co", name=None, note=None, idempotency_key="k" * 10
    )
    assert record.status == "pending"
    assert record.next_attempt_at == clock() + backoff(1)

    assert await service.retry_due() == 0, "not due yet"
    clock.advance(minutes=1, seconds=1)
    assert await service.retry_due() == 1
    [stored] = (await store.handoffs(None, 10)).items
    assert stored.status == "sent"
    assert stored.attempts == 2


async def test_permanent_failure_stops_retrying(clock: Clock) -> None:
    store, sender = MemoryStore(), MemorySender()
    sender.fail_next.append(EmailError("422 invalid recipient", retryable=False))
    question = await _question(store, clock)
    record = await _service(store, clock, sender).create(
        question_id=question.id, email="a@b.co", name=None, note=None, idempotency_key="k" * 10
    )
    assert record.status == "failed"
    assert record.next_attempt_at is None


async def test_gives_up_after_the_last_attempt(clock: Clock) -> None:
    store, sender = MemoryStore(), MemorySender()
    sender.fail_next.extend(EmailError("timeout", retryable=True) for _ in range(3))
    question = await _question(store, clock)
    service = _service(store, clock, sender)
    await service.create(
        question_id=question.id, email="a@b.co", name=None, note=None, idempotency_key="k" * 10
    )
    for _ in range(2):
        clock.advance(hours=2)
        await service.retry_due()
    [stored] = (await store.handoffs(None, 10)).items
    assert stored.status == "failed"
    assert stored.attempts == 3


def test_backoff_grows_and_caps() -> None:
    assert [backoff(n) for n in (1, 2, 3)] == [timedelta(minutes=m) for m in (1, 2, 4)]
    assert backoff(20) == timedelta(minutes=60)
