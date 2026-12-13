"""One contract, two stores. Runs against the memory store always, and against Postgres with
pgvector when TEST_DATABASE_URL is set (CI sets it; see the README for running it locally)."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text

from marginalia.embed.hash_embedder import HashEmbedder
from marginalia.ingest.handbook import SOURCE, folder_pages
from marginalia.ingest.pipeline import ingest_documents
from marginalia.store.base import Store
from marginalia.store.memory import MemoryStore
from marginalia.store.types import (
    CorpusScope,
    HandoffRecord,
    QuestionRecord,
    SessionChunkRow,
    SessionRecord,
    UploadScope,
)
from tests.conftest import HANDBOOK_FIXTURE, Clock

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(params=["memory", "postgres"])
async def empty_store(request: pytest.FixtureRequest) -> AsyncIterator[Store]:
    if request.param == "memory":
        yield MemoryStore()
        return
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    from marginalia.core.config import normalize_database_url
    from marginalia.store.models import Base
    from marginalia.store.postgres import PostgresStore, create_engine

    engine = create_engine(normalize_database_url(TEST_DATABASE_URL) or TEST_DATABASE_URL)
    async with engine.begin() as connection:
        await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    store = PostgresStore(engine)
    try:
        yield store
    finally:
        await store.close()


@pytest.fixture
async def corpus(empty_store: Store) -> Store:
    await ingest_documents(
        empty_store,
        HashEmbedder(),
        folder_pages(HANDBOOK_FIXTURE),
        source=SOURCE,
        ref="fixture",
        sections=["finance", "people-group", "total-rewards"],
    )
    return empty_store


async def test_corpus_counts_and_run(corpus: Store) -> None:
    documents, passages = await corpus.corpus_counts()
    assert documents == 4
    assert passages > 20
    run = await corpus.latest_corpus_run()
    assert run is not None
    assert run.ref == "fixture"
    assert run.sections == ("finance", "people-group", "total-rewards")


async def test_vector_search_ranks_by_cosine(corpus: Store, clock: Clock) -> None:
    vector = HashEmbedder().embed_query("therapy sessions per year Modern Health")
    hits = await corpus.vector_search(vector, 5, CorpusScope(), clock())
    assert len(hits) == 5
    assert hits[0].title == "Modern Health"
    scores = [hit.score for hit in hits]
    assert scores == sorted(scores, reverse=True)
    assert all(-1.0 <= score <= 1.0 for score in scores)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("International SOS phone number", "Travel Safety and Security"),
        ("onboarding buddy coffee chat", "GitLab Onboarding Buddies"),
        ("what is therapy? (and coaching!) & OR | ! <-> :*", "Modern Health"),
        ("O'Brien's therapy C:\\temp\\x 'coaching' E'\\x' $$ ;--", "Modern Health"),
    ],
)
async def test_text_search_matches_words(
    corpus: Store, clock: Clock, query: str, expected: str
) -> None:
    hits = await corpus.text_search(query, 5, CorpusScope(), clock())
    assert hits, "operators in the question must not break the query"
    assert expected in [hit.title for hit in hits[:3]]


async def test_text_search_prefers_rare_words(corpus: Store, clock: Clock) -> None:
    # "team members" is on most pages; "buddy" is on one. The rare word must decide the order.
    hits = await corpus.text_search("team members buddy", 3, CorpusScope(), clock())
    assert hits[0].title == "GitLab Onboarding Buddies"


async def test_text_search_with_no_words_returns_nothing(corpus: Store, clock: Clock) -> None:
    assert await corpus.text_search("?? !! ::", 5, CorpusScope(), clock()) == []


async def test_reingest_with_changes_keeps_unchanged_chunk_ids(empty_store: Store) -> None:
    pages = folder_pages(HANDBOOK_FIXTURE)
    await ingest_documents(
        empty_store, HashEmbedder(), pages, source=SOURCE, ref="a", sections=["x"]
    )
    before = await empty_store.known_chunks(SOURCE)
    report = await ingest_documents(
        empty_store, HashEmbedder(), pages, source=SOURCE, ref="b", sections=["x"]
    )
    after = await empty_store.known_chunks(SOURCE)
    assert report.embedded == 0
    assert {k: v.id for k, v in before.items()} == {k: v.id for k, v in after.items()}


async def test_passage_has_context_from_its_page(corpus: Store, clock: Clock) -> None:
    vector = HashEmbedder().embed_query("International SOS emergency assistance program")
    [hit] = await corpus.vector_search(vector, 1, CorpusScope(), clock())
    view = await corpus.passage(hit.passage_id, None, clock())
    assert view is not None
    assert view.text == hit.text
    assert view.source == "handbook"
    assert view.licence == "CC BY-SA 4.0"
    assert view.url and view.url.startswith("https://handbook.gitlab.com/")
    assert view.before or view.after
    assert len(view.before) <= 800 and len(view.after) <= 800


def _session(clock: Clock, ttl: timedelta = timedelta(hours=1)) -> SessionRecord:
    return SessionRecord(
        id=uuid4(),
        token_hash=uuid4().hex,
        filename="policy.pdf",
        status="processing",
        created_at=clock(),
        expires_at=clock() + ttl,
    )


def _session_chunk(session: SessionRecord, ordinal: int, body: str, words: str) -> SessionChunkRow:
    start = body.index(words)
    return SessionChunkRow(
        id=uuid4(),
        session_id=session.id,
        ordinal=ordinal,
        page=ordinal + 1,
        heading_path=("policy.pdf", f"Page {ordinal + 1}"),
        text=words,
        char_start=start,
        char_end=start + len(words),
        token_count=len(words.split()),
        embedding=HashEmbedder().embed_passages([words])[0],
    )


async def test_upload_sessions_are_scoped_and_expire(corpus: Store, clock: Clock) -> None:
    body = "Remote work is allowed three days a week.\n\nLaptops are replaced every four years."
    session = _session(clock)
    await corpus.create_session(session)
    session.status, session.body, session.chunk_count = "ready", body, 2
    await corpus.save_session(session)
    await corpus.write_session_chunks(
        session.id,
        [
            _session_chunk(session, 0, body, "Remote work is allowed three days a week."),
            _session_chunk(session, 1, body, "Laptops are replaced every four years."),
        ],
    )
    other = _session(clock)
    await corpus.create_session(other)

    stored = await corpus.session_by_token(session.token_hash, clock())
    assert stored is not None and stored.status == "ready" and stored.chunk_count == 2

    vector = HashEmbedder().embed_query("remote work days")
    scoped = await corpus.vector_search(vector, 5, UploadScope(session.id), clock())
    assert scoped[0].text == "Remote work is allowed three days a week."
    assert all(hit.page is not None and hit.url is None for hit in scoped)
    assert await corpus.vector_search(vector, 5, UploadScope(other.id), clock()) == []
    words = await corpus.text_search("laptops replaced", 5, UploadScope(session.id), clock())
    assert words[0].text == "Laptops are replaced every four years."
    in_corpus = await corpus.vector_search(vector, 50, CorpusScope(), clock())
    assert all("Remote work is allowed" not in hit.text for hit in in_corpus)

    view = await corpus.passage(scoped[0].passage_id, session.id, clock())
    assert view is not None and view.source == "upload" and view.page == 1
    assert view.after.strip().startswith("Laptops")
    assert await corpus.passage(scoped[0].passage_id, other.id, clock()) is None
    assert await corpus.passage(scoped[0].passage_id, None, clock()) is None

    assert await corpus.next_session_expiry() == session.expires_at
    clock.advance(hours=1, seconds=1)
    assert await corpus.session_by_token(session.token_hash, clock()) is None
    assert await corpus.vector_search(vector, 5, UploadScope(session.id), clock()) == []
    assert await corpus.passage(scoped[0].passage_id, session.id, clock()) is None
    assert await corpus.purge_expired_sessions(clock()) == 2
    assert await corpus.next_session_expiry() is None


async def test_deleting_a_session_removes_its_chunks(corpus: Store, clock: Clock) -> None:
    body = "Only line."
    session = _session(clock)
    await corpus.create_session(session)
    await corpus.write_session_chunks(session.id, [_session_chunk(session, 0, body, body)])
    await corpus.delete_session(session.id)
    vector = HashEmbedder().embed_query("only line")
    assert await corpus.vector_search(vector, 5, UploadScope(session.id), clock()) == []
    assert await corpus.session_by_token(session.token_hash, clock()) is None


def _question(clock: Clock, outcome: str = "refused", **overrides: Any) -> QuestionRecord:
    values: dict[str, Any] = {
        "id": uuid4(),
        "text": "Can I expense a standing desk?",
        "standalone": "Can I expense a standing desk?",
        "outcome": outcome,
        "reason": "low_confidence" if outcome == "refused" else None,
        "top_score": 0.4,
        "retrieved": [{"passageId": str(uuid4()), "title": "Expenses", "headingPath": ["E"]}],
        "kept": 0,
        "dropped": 0,
        "model": None,
        "latency_ms": 80,
        "created_at": clock(),
    }
    values.update(overrides)
    return QuestionRecord(**values)


async def test_unanswered_pages_newest_first(empty_store: Store, clock: Clock) -> None:
    ids = []
    for _ in range(5):
        record = _question(clock)
        await empty_store.record_question(record)
        ids.append(record.id)
        clock.advance(minutes=1)
    await empty_store.record_question(_question(clock, "answered"))

    first = await empty_store.unanswered(None, 2)
    assert [q.id for q in first.items] == ids[::-1][:2]
    assert first.next_cursor
    second = await empty_store.unanswered(first.next_cursor, 2)
    third = await empty_store.unanswered(second.next_cursor, 2)
    assert [q.id for q in second.items + third.items] == ids[::-1][2:]
    assert third.next_cursor is None
    stored = await empty_store.question(ids[0])
    assert stored is not None and stored.retrieved[0]["title"] == "Expenses"


async def test_handoffs_are_idempotent_and_retry(empty_store: Store, clock: Clock) -> None:
    question = _question(clock)
    await empty_store.record_question(question)
    record = HandoffRecord(
        id=uuid4(),
        question_id=question.id,
        email="a@b.co",
        name=None,
        note=None,
        idempotency_key="key-00000001",
        status="pending",
        created_at=clock(),
    )
    stored, created = await empty_store.create_handoff(record)
    assert created
    again, created_again = await empty_store.create_handoff(_copy_handoff(record))
    assert not created_again
    assert again.id == stored.id

    due_at = clock() + timedelta(minutes=2)
    await empty_store.update_handoff(
        stored.id,
        status="pending",
        attempts=1,
        last_error="503",
        sent_at=None,
        next_attempt_at=due_at,
    )
    assert await empty_store.due_handoffs(clock(), 10) == []
    clock.advance(minutes=3)
    [due] = await empty_store.due_handoffs(clock(), 10)
    assert due.id == stored.id and due.attempts == 1

    page = await empty_store.handoffs(None, 10)
    assert [h.id for h in page.items] == [stored.id]


def _copy_handoff(record: HandoffRecord) -> HandoffRecord:
    return HandoffRecord(
        id=uuid4(),
        question_id=record.question_id,
        email=record.email,
        name=record.name,
        note=record.note,
        idempotency_key=record.idempotency_key,
        status=record.status,
        created_at=record.created_at,
    )


async def test_old_records_are_purged(empty_store: Store, clock: Clock) -> None:
    old = _question(clock)
    await empty_store.record_question(old)
    clock.advance(days=100)
    recent = _question(clock)
    await empty_store.record_question(recent)
    deleted = await empty_store.purge_old_records(clock() - timedelta(days=90))
    assert deleted >= 1
    assert await empty_store.question(old.id) is None
    assert await empty_store.question(recent.id) is not None
