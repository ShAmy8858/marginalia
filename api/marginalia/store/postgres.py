"""The production store: Postgres with pgvector (HNSW, cosine) and full-text search."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

import numpy as np
from pgvector.sqlalchemy import Vector
from sqlalchemy import Row, bindparam, delete, func, insert, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from marginalia.embed.base import DIMENSIONS
from marginalia.embed.base import Vector as Embedding
from marginalia.store.base import context_window, decode_cursor, encode_cursor, section_url
from marginalia.store.models import (
    Chunk,
    CorpusRunModel,
    Document,
    HandoffModel,
    QuestionModel,
    SessionChunk,
    SessionModel,
)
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

MAX_QUERY_CHARS = 2000
_TERM = re.compile(r"[A-Za-z0-9]+")
_VECTOR = bindparam("vector", type_=Vector(DIMENSIONS))


def create_engine(url: str) -> AsyncEngine:
    return create_async_engine(
        url,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
        pool_recycle=300,
        # Neon's pooled endpoint runs PgBouncer in transaction mode.
        connect_args={"prepare_threshold": None},
    )


_CORPUS_VECTOR = text(
    """
    SELECT c.id, d.title, c.heading_path, d.url, c.anchor, NULL::int AS page, c.text,
           1 - (c.embedding <=> :vector) AS score
    FROM chunks c JOIN documents d ON d.id = c.document_id
    ORDER BY c.embedding <=> :vector
    LIMIT :limit
    """
).bindparams(_VECTOR)

_UPLOAD_VECTOR = text(
    """
    SELECT sc.id, s.filename AS title, sc.heading_path, NULL::text AS url, NULL::text AS anchor,
           sc.page, sc.text, 1 - (sc.embedding <=> :vector) AS score
    FROM session_chunks sc JOIN sessions s ON s.id = sc.session_id
    WHERE sc.session_id = :session_id AND s.expires_at > :now
    ORDER BY sc.embedding <=> :vector
    LIMIT :limit
    """
).bindparams(_VECTOR)

# Keyword search scored like BM25's term weighting: each query word that a passage contains
# adds ln(1 + (N - n + 0.5) / (n + 0.5)), where n is how many of the N passages searched contain
# it. Postgres's ts_rank has no such weighting, so "team member" would outrank "parking". The
# question goes through to_tsvector, never through tsquery syntax, so it cannot inject operators.
# Cover density (ts_rank_cd, which favours headings and nearby words) only breaks ties.
_SCORED_TEXT = """
    WITH words AS (
        SELECT DISTINCT t.lexeme, quote_literal(t.lexeme)::tsquery AS tsq
        FROM unnest(tsvector_to_array(to_tsvector('english', :query))) AS t(lexeme)
    ),
    any_word AS (
        SELECT to_tsquery('simple', string_agg(quote_literal(lexeme), ' | ')) AS tsq FROM words
    ),
    searched AS ({searched}),
    pairs AS (SELECT p.id, w.lexeme FROM searched p JOIN words w ON p.tsv @@ w.tsq),
    stats AS (SELECT lexeme, count(*) AS n FROM pairs GROUP BY lexeme),
    total AS (SELECT greatest(count(*), 1) AS n FROM searched),
    scores AS (
        SELECT pairs.id,
               sum(ln(1 + (total.n - stats.n + 0.5) / (stats.n + 0.5)))::float8 AS score
        FROM pairs JOIN stats USING (lexeme), total
        GROUP BY pairs.id
    )
    {select}
    JOIN scores ON scores.id = {alias}.id, any_word
    ORDER BY scores.score DESC, ts_rank_cd({alias}.tsv, any_word.tsq, 32) DESC, {alias}.id
    LIMIT :limit
"""

_CORPUS_TEXT = text(
    _SCORED_TEXT.format(
        searched="SELECT id, tsv FROM chunks",
        select="""SELECT c.id, d.title, c.heading_path, d.url, c.anchor, NULL::int AS page,
                  c.text, scores.score
           FROM chunks c JOIN documents d ON d.id = c.document_id""",
        alias="c",
    )
)

_UPLOAD_TEXT = text(
    _SCORED_TEXT.format(
        searched="""SELECT sc.id, sc.tsv FROM session_chunks sc
                    JOIN sessions s ON s.id = sc.session_id
                    WHERE sc.session_id = :session_id AND s.expires_at > :now""",
        select="""SELECT sc.id, s.filename AS title, sc.heading_path, NULL::text AS url,
                  NULL::text AS anchor, sc.page, sc.text, scores.score
           FROM session_chunks sc JOIN sessions s ON s.id = sc.session_id""",
        alias="sc",
    )
)


def _hit(row: Row[Any]) -> Hit:
    return Hit(
        passage_id=row.id,
        title=row.title,
        heading_path=tuple(row.heading_path),
        url=section_url(row.url, row.anchor),
        page=row.page,
        text=row.text,
        score=float(row.score),
    )


def _session(row: Any) -> SessionRecord:
    return SessionRecord(
        id=row.id,
        token_hash=row.token_hash,
        filename=row.filename,
        status=row.status,
        created_at=row.created_at,
        expires_at=row.expires_at,
        page_count=row.page_count,
        pages_read=row.pages_read,
        chunk_count=row.chunk_count,
        chunks_embedded=row.chunks_embedded,
        skipped_pages=row.skipped_pages,
        error=row.error,
        body=row.body,
    )


def _question(row: Any) -> QuestionRecord:
    return QuestionRecord(
        id=row.id,
        text=row.text,
        standalone=row.standalone,
        outcome=row.outcome,
        reason=row.reason,
        top_score=row.top_score,
        retrieved=list(row.retrieved),
        kept=row.kept,
        dropped=row.dropped,
        model=row.model,
        latency_ms=row.latency_ms,
        created_at=row.created_at,
    )


def _handoff(row: Any) -> HandoffRecord:
    return HandoffRecord(
        id=row.id,
        question_id=row.question_id,
        email=row.email,
        name=row.name,
        note=row.note,
        idempotency_key=row.idempotency_key,
        status=row.status,
        created_at=row.created_at,
        attempts=row.attempts,
        last_error=row.last_error,
        sent_at=row.sent_at,
        next_attempt_at=row.next_attempt_at,
    )


class PostgresStore:
    kind = "postgres"

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @classmethod
    def from_url(cls, url: str) -> PostgresStore:
        return cls(create_engine(url))

    async def ping(self) -> bool:
        async with self._engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True

    async def close(self) -> None:
        await self._engine.dispose()

    # Corpus ---------------------------------------------------------------------------------

    async def known_chunks(self, source: str) -> dict[str, KnownChunk]:
        query = (
            select(Chunk.content_hash, Chunk.id, Chunk.document_id, Chunk.embedding)
            .join(Document, Document.id == Chunk.document_id)
            .where(Document.source == source)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return {
            row.content_hash: KnownChunk(
                row.id, row.document_id, np.asarray(row.embedding, dtype=np.float32)
            )
            for row in rows
        }

    async def write_document(self, document: DocumentRow, chunks: Sequence[ChunkRow]) -> None:
        values = {
            "id": document.id,
            "source": document.source,
            "path": document.path,
            "title": document.title,
            "url": document.url,
            "section": document.section,
            "licence": document.licence,
            "body": document.body,
        }
        upsert = pg_insert(Document).values(values)
        upsert = upsert.on_conflict_do_update(
            index_elements=[Document.id],
            set_={key: upsert.excluded[key] for key in values if key != "id"}
            | {"updated_at": func.now()},
        )
        async with self._engine.begin() as connection:
            await connection.execute(upsert)
            await connection.execute(delete(Chunk).where(Chunk.document_id == document.id))
            if chunks:
                await connection.execute(
                    insert(Chunk),
                    [
                        {
                            "id": chunk.id,
                            "document_id": chunk.document_id,
                            "ordinal": chunk.ordinal,
                            "heading_path": list(chunk.heading_path),
                            "heading": " › ".join(chunk.heading_path),
                            "anchor": chunk.anchor,
                            "text": chunk.text,
                            "char_start": chunk.char_start,
                            "char_end": chunk.char_end,
                            "token_count": chunk.token_count,
                            "content_hash": chunk.content_hash,
                            "embedding": chunk.embedding,
                        }
                        for chunk in chunks
                    ],
                )

    async def prune_documents(self, source: str, keep_paths: Collection[str]) -> int:
        statement = delete(Document).where(
            Document.source == source, Document.path.not_in(list(keep_paths))
        )
        async with self._engine.begin() as connection:
            result = await connection.execute(statement)
        return result.rowcount

    async def record_corpus_run(self, run: CorpusRun) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                insert(CorpusRunModel).values(
                    id=run.id,
                    source=run.source,
                    ref=run.ref,
                    sections=list(run.sections),
                    embedding_model=run.embedding_model,
                    documents=run.documents,
                    chunks=run.chunks,
                    embedded=run.embedded,
                    reused=run.reused,
                    started_at=run.started_at,
                    finished_at=run.finished_at,
                )
            )

    async def latest_corpus_run(self) -> CorpusRun | None:
        query = select(CorpusRunModel).order_by(CorpusRunModel.finished_at.desc()).limit(1)
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).first()
        if row is None:
            return None
        return CorpusRun(
            id=row.id,
            source=row.source,
            ref=row.ref,
            sections=tuple(row.sections),
            embedding_model=row.embedding_model,
            documents=row.documents,
            chunks=row.chunks,
            embedded=row.embedded,
            reused=row.reused,
            started_at=row.started_at,
            finished_at=row.finished_at,
        )

    async def corpus_counts(self) -> tuple[int, int]:
        async with self._engine.connect() as connection:
            documents = await connection.scalar(select(func.count()).select_from(Document))
            chunks = await connection.scalar(select(func.count()).select_from(Chunk))
        return int(documents or 0), int(chunks or 0)

    # Search ---------------------------------------------------------------------------------

    async def vector_search(
        self, vector: Embedding, limit: int, scope: SearchScope, now: datetime
    ) -> list[Hit]:
        params: dict[str, Any] = {"vector": vector, "limit": limit}
        if isinstance(scope, CorpusScope):
            statement = _CORPUS_VECTOR
        else:
            statement = _UPLOAD_VECTOR
            params |= {"session_id": scope.session_id, "now": now}
        async with self._engine.connect() as connection:
            rows = (await connection.execute(statement, params)).all()
        return [_hit(row) for row in rows]

    async def text_search(
        self, query: str, limit: int, scope: SearchScope, now: datetime
    ) -> list[Hit]:
        if not _TERM.search(query):
            return []
        params: dict[str, Any] = {"query": query[:MAX_QUERY_CHARS], "limit": limit}
        if isinstance(scope, CorpusScope):
            statement = _CORPUS_TEXT
        else:
            statement = _UPLOAD_TEXT
            params |= {"session_id": scope.session_id, "now": now}
        async with self._engine.connect() as connection:
            rows = (await connection.execute(statement, params)).all()
        return [_hit(row) for row in rows]

    async def passage(
        self, passage_id: UUID, session_id: UUID | None, now: datetime
    ) -> PassageView | None:
        corpus = (
            select(
                Chunk.id,
                Chunk.heading_path,
                Chunk.anchor,
                Chunk.text,
                Chunk.char_start,
                Chunk.char_end,
                Document.title,
                Document.url,
                Document.licence,
                Document.body,
            )
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.id == passage_id)
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(corpus)).first()
            if row is not None:
                before, after = context_window(row.body, row.char_start, row.char_end)
                return PassageView(
                    passage_id=row.id,
                    source="handbook",
                    title=row.title,
                    heading_path=tuple(row.heading_path),
                    url=section_url(row.url, row.anchor),
                    page=None,
                    licence=row.licence,
                    text=row.text,
                    before=before,
                    after=after,
                )
            if session_id is None:
                return None
            upload = (
                select(
                    SessionChunk.id,
                    SessionChunk.heading_path,
                    SessionChunk.page,
                    SessionChunk.text,
                    SessionChunk.char_start,
                    SessionChunk.char_end,
                    SessionModel.filename,
                    SessionModel.body,
                )
                .join(SessionModel, SessionModel.id == SessionChunk.session_id)
                .where(
                    SessionChunk.id == passage_id,
                    SessionChunk.session_id == session_id,
                    SessionModel.expires_at > now,
                )
            )
            row = (await connection.execute(upload)).first()
        if row is None:
            return None
        before, after = context_window(row.body, row.char_start, row.char_end)
        return PassageView(
            passage_id=row.id,
            source="upload",
            title=row.filename,
            heading_path=tuple(row.heading_path),
            url=None,
            page=row.page,
            licence=None,
            text=row.text,
            before=before,
            after=after,
        )

    # Upload sessions ------------------------------------------------------------------------

    @staticmethod
    def _session_values(record: SessionRecord) -> dict[str, Any]:
        return {
            "status": record.status,
            "page_count": record.page_count,
            "pages_read": record.pages_read,
            "chunk_count": record.chunk_count,
            "chunks_embedded": record.chunks_embedded,
            "skipped_pages": record.skipped_pages,
            "error": record.error,
            "body": record.body,
        }

    async def create_session(self, record: SessionRecord) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                insert(SessionModel).values(
                    id=record.id,
                    token_hash=record.token_hash,
                    filename=record.filename,
                    created_at=record.created_at,
                    expires_at=record.expires_at,
                    **self._session_values(record),
                )
            )

    async def save_session(self, record: SessionRecord) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                update(SessionModel)
                .where(SessionModel.id == record.id)
                .values(**self._session_values(record), updated_at=func.now())
            )

    async def session_by_token(self, token_hash: str, now: datetime) -> SessionRecord | None:
        query = select(SessionModel).where(
            SessionModel.token_hash == token_hash, SessionModel.expires_at > now
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).first()
        return _session(row) if row is not None else None

    async def write_session_chunks(
        self, session_id: UUID, chunks: Sequence[SessionChunkRow]
    ) -> None:
        if not chunks:
            return
        async with self._engine.begin() as connection:
            await connection.execute(
                insert(SessionChunk),
                [
                    {
                        "id": chunk.id,
                        "session_id": session_id,
                        "ordinal": chunk.ordinal,
                        "page": chunk.page,
                        "heading_path": list(chunk.heading_path),
                        "heading": " › ".join(chunk.heading_path),
                        "text": chunk.text,
                        "char_start": chunk.char_start,
                        "char_end": chunk.char_end,
                        "token_count": chunk.token_count,
                        "embedding": chunk.embedding,
                    }
                    for chunk in chunks
                ],
            )

    async def delete_session(self, session_id: UUID) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(delete(SessionModel).where(SessionModel.id == session_id))

    async def purge_expired_sessions(self, now: datetime) -> int:
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(SessionModel).where(SessionModel.expires_at <= now)
            )
        return result.rowcount

    async def next_session_expiry(self) -> datetime | None:
        async with self._engine.connect() as connection:
            return await connection.scalar(select(func.min(SessionModel.expires_at)))

    # Questions and handoffs -----------------------------------------------------------------

    async def record_question(self, record: QuestionRecord) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                insert(QuestionModel).values(
                    id=record.id,
                    text=record.text,
                    standalone=record.standalone,
                    outcome=record.outcome,
                    reason=record.reason,
                    top_score=record.top_score,
                    retrieved=record.retrieved,
                    kept=record.kept,
                    dropped=record.dropped,
                    model=record.model,
                    latency_ms=record.latency_ms,
                    created_at=record.created_at,
                )
            )

    async def question(self, question_id: UUID) -> QuestionRecord | None:
        query = select(QuestionModel).where(QuestionModel.id == question_id)
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).first()
        return _question(row) if row is not None else None

    async def unanswered(self, cursor: str | None, limit: int) -> Page[QuestionRecord]:
        query = select(QuestionModel).where(QuestionModel.outcome == "refused")
        position = decode_cursor(cursor)
        if position is not None:
            query = query.where(
                tuple_(QuestionModel.created_at, QuestionModel.id) < tuple_(*position)
            )
        query = query.order_by(QuestionModel.created_at.desc(), QuestionModel.id.desc())
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query.limit(limit + 1))).all()
        items = [_question(row) for row in rows[:limit]]
        more = len(rows) > limit
        next_cursor = encode_cursor(items[-1].created_at, items[-1].id) if more else None
        return Page(items, next_cursor)

    async def create_handoff(self, record: HandoffRecord) -> tuple[HandoffRecord, bool]:
        statement = (
            pg_insert(HandoffModel)
            .values(
                id=record.id,
                question_id=record.question_id,
                email=record.email,
                name=record.name,
                note=record.note,
                idempotency_key=record.idempotency_key,
                status=record.status,
                attempts=record.attempts,
                created_at=record.created_at,
            )
            .on_conflict_do_nothing(index_elements=[HandoffModel.idempotency_key])
            .returning(HandoffModel.id)
        )
        async with self._engine.begin() as connection:
            inserted = (await connection.execute(statement)).first()
            if inserted is not None:
                return record, True
            row = (
                await connection.execute(
                    select(HandoffModel).where(
                        HandoffModel.idempotency_key == record.idempotency_key
                    )
                )
            ).one()
        return _handoff(row), False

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
        async with self._engine.begin() as connection:
            await connection.execute(
                update(HandoffModel)
                .where(HandoffModel.id == handoff_id)
                .values(
                    status=status,
                    attempts=attempts,
                    last_error=last_error,
                    sent_at=sent_at,
                    next_attempt_at=next_attempt_at,
                    updated_at=func.now(),
                )
            )

    async def handoffs(self, cursor: str | None, limit: int) -> Page[HandoffRecord]:
        query = select(HandoffModel)
        position = decode_cursor(cursor)
        if position is not None:
            query = query.where(
                tuple_(HandoffModel.created_at, HandoffModel.id) < tuple_(*position)
            )
        query = query.order_by(HandoffModel.created_at.desc(), HandoffModel.id.desc())
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query.limit(limit + 1))).all()
        items = [_handoff(row) for row in rows[:limit]]
        more = len(rows) > limit
        next_cursor = encode_cursor(items[-1].created_at, items[-1].id) if more else None
        return Page(items, next_cursor)

    async def due_handoffs(self, now: datetime, limit: int) -> list[HandoffRecord]:
        query = (
            select(HandoffModel)
            .where(
                HandoffModel.status == "pending",
                (HandoffModel.next_attempt_at.is_(None)) | (HandoffModel.next_attempt_at <= now),
            )
            .order_by(HandoffModel.created_at)
            .limit(limit)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return [_handoff(row) for row in rows]

    async def purge_old_records(self, before: datetime) -> int:
        async with self._engine.begin() as connection:
            handoffs = await connection.execute(
                delete(HandoffModel).where(HandoffModel.created_at < before)
            )
            questions = await connection.execute(
                delete(QuestionModel).where(
                    QuestionModel.created_at < before,
                    ~select(HandoffModel.id)
                    .where(HandoffModel.question_id == QuestionModel.id)
                    .exists(),
                )
            )
        return handoffs.rowcount + questions.rowcount
