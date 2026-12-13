"""Bring-your-own-document sessions: private to their token, gone after the time to live."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from marginalia.embed.hash_embedder import HashEmbedder
from marginalia.ingest.pdf import PdfProblem
from marginalia.retrieve.retriever import Retriever
from marginalia.sessions.expiry import ExpiryScheduler
from marginalia.sessions.service import SessionService, UploadLimits, hash_token, safe_filename
from marginalia.store.memory import MemoryStore
from marginalia.store.types import CorpusScope, UploadScope
from tests.conftest import HASH_MIN_SIMILARITY, POLICY_PDF_PAGES, Clock, make_pdf

TTL = timedelta(hours=1)


def _sessions(store: MemoryStore, clock: Clock, **limits: float) -> SessionService:
    values = {"max_pages": 300, "max_chunks": 400, "parse_seconds": 30} | limits
    return SessionService(
        store,
        HashEmbedder(),
        UploadLimits(
            ttl=TTL,
            max_pages=int(values["max_pages"]),
            max_chunks=int(values["max_chunks"]),
            parse_seconds=values["parse_seconds"],
        ),
        ExpiryScheduler(store, clock=clock),
        clock=clock,
    )


def _retriever(store: MemoryStore) -> Retriever:
    return Retriever(
        store, HashEmbedder(), candidates=20, keep=6, rrf_k=60, min_similarity=HASH_MIN_SIMILARITY
    )


async def test_upload_is_read_and_searchable_only_in_its_session(
    store: MemoryStore, clock: Clock
) -> None:
    sessions = _sessions(store, clock)
    record, token = await sessions.start("Remote policy.pdf", make_pdf(POLICY_PDF_PAGES))
    assert record.status == "processing"
    await sessions.wait_idle()

    current = await sessions.current(token)
    assert current is not None
    assert current.status == "ready"
    assert (current.page_count, current.pages_read, current.chunk_count) == (2, 2, 2)
    assert current.chunks_embedded == 2

    question = "How many days a week can employees work remotely?"
    in_upload = await _retriever(store).search(question, UploadScope(record.id), clock())
    assert in_upload.confident
    assert "three days each week" in in_upload.passages[0].text
    assert in_upload.passages[0].page == 1
    assert in_upload.passages[0].title == "Remote policy.pdf"

    in_corpus = await _retriever(store).search(question, CorpusScope(), clock())
    assert all("Northwind" not in hit.text for hit in in_corpus.passages)

    passage = await store.passage(in_upload.passages[0].passage_id, None, clock())
    assert passage is None, "an upload passage needs its session"
    passage = await store.passage(in_upload.passages[0].passage_id, record.id, clock())
    assert passage is not None and passage.source == "upload"


async def test_token_is_stored_only_as_a_hash(store: MemoryStore, clock: Clock) -> None:
    sessions = _sessions(store, clock)
    record, token = await sessions.start("a.pdf", make_pdf(POLICY_PDF_PAGES))
    await sessions.wait_idle()
    assert record.token_hash == hash_token(token) != token
    assert await sessions.current("not-the-token") is None


async def test_expired_session_is_invisible_then_deleted(store: MemoryStore, clock: Clock) -> None:
    sessions = _sessions(store, clock)
    record, token = await sessions.start("a.pdf", make_pdf(POLICY_PDF_PAGES))
    await sessions.wait_idle()

    clock.advance(minutes=59)
    assert await sessions.current(token) is not None

    clock.advance(minutes=2)
    # Past expiry, reads ignore the session even before anything deletes it.
    assert await sessions.current(token) is None
    question = "remote work days"
    retrieval = await _retriever(store).search(question, UploadScope(record.id), clock())
    assert retrieval.passages == []

    deleted = await store.purge_expired_sessions(clock())
    assert deleted == 1
    assert await store.next_session_expiry() is None
    assert record.id not in store._sessions  # pyright: ignore[reportPrivateUsage]
    assert record.id not in store._session_chunks  # pyright: ignore[reportPrivateUsage]


async def test_scheduler_deletes_at_expiry_without_being_asked(store: MemoryStore) -> None:
    clock = Clock()
    scheduler = ExpiryScheduler(store, clock=clock)
    sessions = SessionService(
        store,
        HashEmbedder(),
        UploadLimits(ttl=timedelta(seconds=0.05), max_pages=10, max_chunks=10, parse_seconds=5),
        scheduler,
        clock=clock,
    )
    import marginalia.sessions.expiry as expiry

    grace = expiry.GRACE_SECONDS
    expiry.GRACE_SECONDS = 0.0
    try:
        record, _ = await sessions.start("a.pdf", make_pdf(POLICY_PDF_PAGES))
        await sessions.wait_idle()
        clock.advance(seconds=1)
        for _ in range(100):
            if record.id not in store._sessions:  # pyright: ignore[reportPrivateUsage]
                break
            await asyncio.sleep(0.01)
        assert record.id not in store._sessions  # pyright: ignore[reportPrivateUsage]
    finally:
        expiry.GRACE_SECONDS = grace
        await scheduler.stop()


async def test_deleting_a_session_removes_it_now(store: MemoryStore, clock: Clock) -> None:
    sessions = _sessions(store, clock)
    record, token = await sessions.start("a.pdf", make_pdf(POLICY_PDF_PAGES))
    await sessions.wait_idle()
    assert await sessions.delete(token)
    assert await sessions.current(token) is None
    assert record.id not in store._session_chunks  # pyright: ignore[reportPrivateUsage]
    assert not await sessions.delete(token)


async def test_scanned_pdf_fails_with_a_reason(store: MemoryStore, clock: Clock) -> None:
    sessions = _sessions(store, clock)
    _, token = await sessions.start("scan.pdf", make_pdf([[], [], []]))
    await sessions.wait_idle()
    current = await sessions.current(token)
    assert current is not None
    assert current.status == "failed"
    assert current.error is not None and "scanned" in current.error


async def test_not_a_pdf_is_refused_before_a_session_exists(
    store: MemoryStore, clock: Clock
) -> None:
    with pytest.raises(PdfProblem):
        await _sessions(store, clock).start("x.pdf", b"<html>hello</html>")
    assert store._sessions == {}  # pyright: ignore[reportPrivateUsage]


async def test_long_files_are_cut_at_the_chunk_limit(store: MemoryStore, clock: Clock) -> None:
    pages = [[f"Page {n} says rule {n} applies to everyone at the company."] for n in range(30)]
    sessions = _sessions(store, clock, max_chunks=5)
    _, token = await sessions.start("long.pdf", make_pdf(pages))
    await sessions.wait_idle()
    current = await sessions.current(token)
    assert current is not None
    assert current.status == "ready"
    assert current.chunk_count == 5
    assert current.pages_read == 5
    assert current.skipped_pages == 25


@pytest.mark.parametrize(
    ("name", "safe"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd", "passwd.pdf"),
        ("C:\\Users\\me\\Q3 plan.PDF", "Q3 plan.PDF"),
        ("<script>.pdf", "script_.pdf"),
        (None, "document.pdf"),
        ("", "document.pdf"),
    ],
)
def test_filenames_are_made_safe(name: str | None, safe: str) -> None:
    assert safe_filename(name) == safe


async def test_serverless_reads_the_file_before_the_upload_answers(
    store: MemoryStore, clock: Clock
) -> None:
    expiry = ExpiryScheduler(store, clock=clock, timers=False)
    sessions = SessionService(
        store,
        HashEmbedder(),
        UploadLimits(ttl=TTL, max_pages=300, max_chunks=400, parse_seconds=30),
        expiry,
        clock=clock,
        inline=True,
    )
    record, token = await sessions.start("Remote policy.pdf", make_pdf(POLICY_PDF_PAGES))
    # No background task: the upload request returns with the file already read.
    assert record.status == "ready"
    assert record.chunks_embedded == 2
    current = await sessions.current(token)
    assert current is not None and current.status == "ready"
    # A frozen process would never fire a timer, so none is set.
    assert expiry._task is None  # pyright: ignore[reportPrivateUsage]
