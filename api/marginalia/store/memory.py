"""The in-memory store: numpy cosine search and BM25 keyword search over the same records the
Postgres store keeps. Used by tests, and by local runs from a snapshot file."""

from __future__ import annotations

import asyncio
import gzip
import json
import math
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
import numpy.typing as npt

from marginalia.embed.base import DIMENSIONS, Vector
from marginalia.store.base import context_window, decode_cursor, encode_cursor, section_url
from marginalia.store.types import (
    ChunkRow,
    CorpusRun,
    CorpusScope,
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
from marginalia.text import content_terms

SNAPSHOT_META = "corpus.json.gz"
SNAPSHOT_VECTORS = "embeddings.npy"


class Bm25:
    """Okapi BM25 over pre-tokenised documents."""

    def __init__(self, documents: Sequence[Sequence[str]], k1: float = 1.2, b: float = 0.75):
        self._k1, self._b = k1, b
        self._tf = [Counter(doc) for doc in documents]
        self._lengths = [len(doc) for doc in documents]
        self._average = (sum(self._lengths) / len(documents)) if documents else 0.0
        self._postings: dict[str, list[int]] = defaultdict(list)
        for index, counts in enumerate(self._tf):
            for term in counts:
                self._postings[term].append(index)
        self._n = len(documents)

    def search(self, terms: Sequence[str], limit: int) -> list[tuple[int, float]]:
        scores: dict[int, float] = defaultdict(float)
        for term in set(terms):
            postings = self._postings.get(term)
            if not postings:
                continue
            idf = math.log(1 + (self._n - len(postings) + 0.5) / (len(postings) + 0.5))
            for index in postings:
                tf = self._tf[index][term]
                norm = 1 - self._b + self._b * self._lengths[index] / (self._average or 1.0)
                scores[index] += idf * tf * (self._k1 + 1) / (tf + self._k1 * norm)
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        return ranked[:limit]


def _search_terms(heading_path: Sequence[str], text: str) -> list[str]:
    # Headings count twice, as Postgres weights them above the body.
    heading = " ".join(heading_path)
    return content_terms(heading) * 2 + content_terms(text)


@dataclass(slots=True)
class _Index:
    ids: list[UUID]
    matrix: npt.NDArray[np.float32]
    bm25: Bm25


class MemoryStore:
    kind = "memory"

    def __init__(self) -> None:
        self._documents: dict[UUID, DocumentRow] = {}
        self._chunks: dict[UUID, ChunkRow] = {}
        self._runs: list[CorpusRun] = []
        self._sessions: dict[UUID, SessionRecord] = {}
        self._session_chunks: dict[UUID, list[SessionChunkRow]] = {}
        self._questions: dict[UUID, QuestionRecord] = {}
        self._handoffs: dict[UUID, HandoffRecord] = {}
        self._index: _Index | None = None
        self._lock = asyncio.Lock()

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        return None

    # Corpus ---------------------------------------------------------------------------------

    async def known_chunks(self, source: str) -> dict[str, KnownChunk]:
        return {
            chunk.content_hash: KnownChunk(chunk.id, chunk.document_id, chunk.embedding)
            for chunk in self._chunks.values()
            if self._documents[chunk.document_id].source == source
        }

    async def write_document(self, document: DocumentRow, chunks: Sequence[ChunkRow]) -> None:
        async with self._lock:
            for chunk_id in [c.id for c in self._chunks.values() if c.document_id == document.id]:
                del self._chunks[chunk_id]
            self._documents[document.id] = document
            for chunk in chunks:
                self._chunks[chunk.id] = chunk
            self._index = None

    async def prune_documents(self, source: str, keep_paths: Collection[str]) -> int:
        async with self._lock:
            gone = [
                doc.id
                for doc in self._documents.values()
                if doc.source == source and doc.path not in keep_paths
            ]
            for document_id in gone:
                del self._documents[document_id]
            for chunk_id in [c.id for c in self._chunks.values() if c.document_id in gone]:
                del self._chunks[chunk_id]
            self._index = None
            return len(gone)

    async def record_corpus_run(self, run: CorpusRun) -> None:
        self._runs.append(run)

    async def latest_corpus_run(self) -> CorpusRun | None:
        # Runs are appended as they finish. Comparing timestamps instead would be wrong on a
        # coarse clock (Windows ticks every ~15 ms), where two quick runs can tie.
        return self._runs[-1] if self._runs else None

    async def corpus_counts(self) -> tuple[int, int]:
        return len(self._documents), len(self._chunks)

    # Search ---------------------------------------------------------------------------------

    def _corpus_index(self) -> _Index:
        if self._index is None:
            chunks = list(self._chunks.values())
            matrix = (
                np.stack([chunk.embedding for chunk in chunks]).astype(np.float32)
                if chunks
                else np.zeros((0, DIMENSIONS), dtype=np.float32)
            )
            bm25 = Bm25([_search_terms(chunk.heading_path, chunk.text) for chunk in chunks])
            self._index = _Index([chunk.id for chunk in chunks], matrix, bm25)
        return self._index

    def _live_session_chunks(self, session_id: UUID, now: datetime) -> list[SessionChunkRow]:
        session = self._sessions.get(session_id)
        if session is None or session.expires_at <= now:
            return []
        return self._session_chunks.get(session_id, [])

    def _corpus_hit(self, chunk_id: UUID, score: float) -> Hit:
        chunk = self._chunks[chunk_id]
        document = self._documents[chunk.document_id]
        return Hit(
            passage_id=chunk.id,
            title=document.title,
            heading_path=chunk.heading_path,
            url=section_url(document.url, chunk.anchor),
            page=None,
            text=chunk.text,
            score=score,
        )

    def _session_hit(self, session: SessionRecord, chunk: SessionChunkRow, score: float) -> Hit:
        return Hit(
            passage_id=chunk.id,
            title=session.filename,
            heading_path=chunk.heading_path,
            url=None,
            page=chunk.page,
            text=chunk.text,
            score=score,
        )

    async def vector_search(
        self, vector: Vector, limit: int, scope: SearchScope, now: datetime
    ) -> list[Hit]:
        if isinstance(scope, CorpusScope):
            index = self._corpus_index()
            if not index.ids:
                return []
            scores = index.matrix @ vector
            order = np.argsort(-scores)[:limit]
            return [self._corpus_hit(index.ids[i], float(scores[i])) for i in order]
        rows = self._live_session_chunks(scope.session_id, now)
        if not rows:
            return []
        session = self._sessions[scope.session_id]
        matrix = np.stack([row.embedding for row in rows])
        scores = matrix @ vector
        order = np.argsort(-scores)[:limit]
        return [self._session_hit(session, rows[i], float(scores[i])) for i in order]

    async def text_search(
        self, query: str, limit: int, scope: SearchScope, now: datetime
    ) -> list[Hit]:
        terms = content_terms(query)
        if not terms:
            return []
        if isinstance(scope, CorpusScope):
            index = self._corpus_index()
            return [self._corpus_hit(index.ids[i], s) for i, s in index.bm25.search(terms, limit)]
        rows = self._live_session_chunks(scope.session_id, now)
        if not rows:
            return []
        session = self._sessions[scope.session_id]
        bm25 = Bm25([_search_terms(row.heading_path, row.text) for row in rows])
        return [self._session_hit(session, rows[i], s) for i, s in bm25.search(terms, limit)]

    async def passage(
        self, passage_id: UUID, session_id: UUID | None, now: datetime
    ) -> PassageView | None:
        chunk = self._chunks.get(passage_id)
        if chunk is not None:
            document = self._documents[chunk.document_id]
            before, after = context_window(document.body, chunk.char_start, chunk.char_end)
            return PassageView(
                passage_id=chunk.id,
                source="handbook",
                title=document.title,
                heading_path=chunk.heading_path,
                url=section_url(document.url, chunk.anchor),
                page=None,
                licence=document.licence,
                text=chunk.text,
                before=before,
                after=after,
            )
        if session_id is None:
            return None
        for row in self._live_session_chunks(session_id, now):
            if row.id == passage_id:
                session = self._sessions[session_id]
                before, after = context_window(session.body, row.char_start, row.char_end)
                return PassageView(
                    passage_id=row.id,
                    source="upload",
                    title=session.filename,
                    heading_path=row.heading_path,
                    url=None,
                    page=row.page,
                    licence=None,
                    text=row.text,
                    before=before,
                    after=after,
                )
        return None

    # Upload sessions ------------------------------------------------------------------------

    async def create_session(self, record: SessionRecord) -> None:
        self._sessions[record.id] = replace(record)

    async def save_session(self, record: SessionRecord) -> None:
        if record.id in self._sessions:
            self._sessions[record.id] = replace(record)

    async def session_by_token(self, token_hash: str, now: datetime) -> SessionRecord | None:
        for session in self._sessions.values():
            if session.token_hash == token_hash and session.expires_at > now:
                return replace(session)
        return None

    async def write_session_chunks(
        self, session_id: UUID, chunks: Sequence[SessionChunkRow]
    ) -> None:
        if session_id in self._sessions:
            self._session_chunks.setdefault(session_id, []).extend(chunks)

    async def delete_session(self, session_id: UUID) -> None:
        self._sessions.pop(session_id, None)
        self._session_chunks.pop(session_id, None)

    async def purge_expired_sessions(self, now: datetime) -> int:
        expired = [s.id for s in self._sessions.values() if s.expires_at <= now]
        for session_id in expired:
            await self.delete_session(session_id)
        return len(expired)

    async def next_session_expiry(self) -> datetime | None:
        return min((s.expires_at for s in self._sessions.values()), default=None)

    # Questions and handoffs -----------------------------------------------------------------

    async def record_question(self, record: QuestionRecord) -> None:
        self._questions[record.id] = record

    async def question(self, question_id: UUID) -> QuestionRecord | None:
        return self._questions.get(question_id)

    @staticmethod
    def _page[T](items: list[T], key: Any, cursor: str | None, limit: int) -> Page[T]:
        ordered = sorted(items, key=key, reverse=True)
        position = decode_cursor(cursor)
        if position is not None:
            ordered = [item for item in ordered if key(item) < position]
        page = ordered[:limit]
        more = len(ordered) > limit
        last = page[-1] if page else None
        next_cursor = encode_cursor(*key(last)) if more and last is not None else None
        return Page(page, next_cursor)

    async def unanswered(self, cursor: str | None, limit: int) -> Page[QuestionRecord]:
        refused = [q for q in self._questions.values() if q.outcome == "refused"]
        return self._page(refused, lambda q: (q.created_at, q.id), cursor, limit)

    async def create_handoff(self, record: HandoffRecord) -> tuple[HandoffRecord, bool]:
        for existing in self._handoffs.values():
            if existing.idempotency_key == record.idempotency_key:
                return replace(existing), False
        self._handoffs[record.id] = replace(record)
        return replace(record), True

    async def update_handoff(
        self,
        handoff_id: UUID,
        *,
        status: HandoffStatus,
        attempts: int,
        last_error: str | None,
        sent_at: datetime | None,
        next_attempt_at: datetime | None,
    ) -> None:
        handoff = self._handoffs.get(handoff_id)
        if handoff is None:
            return
        handoff.status = status
        handoff.attempts = attempts
        handoff.last_error = last_error
        handoff.sent_at = sent_at
        handoff.next_attempt_at = next_attempt_at

    async def handoffs(self, cursor: str | None, limit: int) -> Page[HandoffRecord]:
        items = [replace(h) for h in self._handoffs.values()]
        return self._page(items, lambda h: (h.created_at, h.id), cursor, limit)

    async def due_handoffs(self, now: datetime, limit: int) -> list[HandoffRecord]:
        due = [
            replace(h)
            for h in self._handoffs.values()
            if h.status == "pending" and (h.next_attempt_at is None or h.next_attempt_at <= now)
        ]
        return sorted(due, key=lambda h: h.created_at)[:limit]

    async def purge_old_records(self, before: datetime) -> int:
        old_handoffs = [h.id for h in self._handoffs.values() if h.created_at < before]
        for handoff_id in old_handoffs:
            del self._handoffs[handoff_id]
        referenced = {h.question_id for h in self._handoffs.values()}
        old_questions = [
            q.id
            for q in self._questions.values()
            if q.created_at < before and q.id not in referenced
        ]
        for question_id in old_questions:
            del self._questions[question_id]
        return len(old_handoffs) + len(old_questions)

    # Snapshot -------------------------------------------------------------------------------

    def save_snapshot(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        chunks = list(self._chunks.values())
        meta = {
            "documents": [asdict(doc) | {"id": str(doc.id)} for doc in self._documents.values()],
            "chunks": [
                {k: v for k, v in asdict(chunk).items() if k != "embedding"}
                | {"id": str(chunk.id), "document_id": str(chunk.document_id)}
                for chunk in chunks
            ],
            "runs": [
                asdict(run)
                | {
                    "id": str(run.id),
                    "started_at": run.started_at.isoformat(),
                    "finished_at": run.finished_at.isoformat(),
                }
                for run in self._runs
            ],
        }
        matrix = (
            np.stack([chunk.embedding for chunk in chunks])
            if chunks
            else np.zeros((0, DIMENSIONS), dtype=np.float32)
        )
        with gzip.open(directory / SNAPSHOT_META, "wt", encoding="utf-8") as file:
            json.dump(meta, file)
        np.save(directory / SNAPSHOT_VECTORS, matrix.astype(np.float32))

    @classmethod
    def load_snapshot(cls, directory: Path) -> MemoryStore:
        store = cls()
        meta_path = directory / SNAPSHOT_META
        if not meta_path.exists():
            return store
        with gzip.open(meta_path, "rt", encoding="utf-8") as file:
            meta = json.load(file)
        matrix = np.load(directory / SNAPSHOT_VECTORS)
        for doc in meta["documents"]:
            row = DocumentRow(**(doc | {"id": UUID(doc["id"])}))
            store._documents[row.id] = row
        for position, chunk in enumerate(meta["chunks"]):
            row = ChunkRow(
                **(
                    chunk
                    | {
                        "id": UUID(chunk["id"]),
                        "document_id": UUID(chunk["document_id"]),
                        "heading_path": tuple(chunk["heading_path"]),
                        "embedding": matrix[position],
                    }
                )
            )
            store._chunks[row.id] = row
        for run in meta["runs"]:
            store._runs.append(
                CorpusRun(
                    **(
                        run
                        | {
                            "id": UUID(run["id"]),
                            "sections": tuple(run["sections"]),
                            "started_at": datetime.fromisoformat(run["started_at"]),
                            "finished_at": datetime.fromisoformat(run["finished_at"]),
                        }
                    )
                )
            )
        return store
