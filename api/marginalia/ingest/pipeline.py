"""Chunk documents, embed only what changed, and write them to the store."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4, uuid5

from marginalia.embed.base import Embedder, Vector
from marginalia.ingest.chunker import ChunkDraft, chunk_document
from marginalia.ingest.handbook import SourceDocument
from marginalia.store.base import Store
from marginalia.store.types import ChunkRow, CorpusRun, DocumentRow

# Documents get stable ids from their source and path, so a re-ingest updates them in place.
DOCUMENT_NAMESPACE = UUID("5b1d6a1e-3f0c-4d47-9a39-2c4f1e7b8d10")
EMBED_BATCH = 128

Progress = Callable[[int, int], None]


@dataclass(frozen=True, slots=True)
class IngestReport:
    documents: int
    chunks: int
    embedded: int
    reused: int
    pruned: int
    seconds: float


def document_id(source: str, path: str) -> UUID:
    return uuid5(DOCUMENT_NAMESPACE, f"{source}:{path}")


async def embed_in_batches(
    embedder: Embedder, texts: Sequence[str], progress: Progress | None = None
) -> list[Vector]:
    vectors: list[Vector] = []
    for start in range(0, len(texts), EMBED_BATCH):
        batch = texts[start : start + EMBED_BATCH]
        vectors.extend(await asyncio.to_thread(embedder.embed_passages, batch))
        if progress:
            progress(len(vectors), len(texts))
    return vectors


async def ingest_documents(
    store: Store,
    embedder: Embedder,
    documents: Sequence[SourceDocument],
    *,
    source: str,
    ref: str,
    sections: Sequence[str],
    prune: bool = True,
    progress: Progress | None = None,
) -> IngestReport:
    started_at = datetime.now(UTC)
    clock = time.perf_counter()

    drafts: dict[str, list[ChunkDraft]] = {doc.path: chunk_document(doc.doc) for doc in documents}
    known = await store.known_chunks(source)

    pending: dict[str, str] = {}
    for chunks in drafts.values():
        for draft in chunks:
            digest = draft.content_hash(embedder.name)
            if digest not in known and digest not in pending:
                pending[digest] = draft.embedding_text()
    fresh = dict(
        zip(
            pending.keys(),
            await embed_in_batches(embedder, list(pending.values()), progress),
            strict=True,
        )
    )

    total = reused = 0
    for doc in documents:
        doc_id = document_id(source, doc.path)
        used: set[UUID] = set()
        rows: list[ChunkRow] = []
        for draft in drafts[doc.path]:
            digest = draft.content_hash(embedder.name)
            previous = known.get(digest)
            if previous is not None:
                reused += 1
                embedding = previous.embedding
                # Keep a passage's id when it stays in the same document, so links survive.
                same_place = previous.document_id == doc_id and previous.id not in used
                chunk_id = previous.id if same_place else uuid4()
            else:
                embedding = fresh[digest]
                chunk_id = uuid4()
            used.add(chunk_id)
            rows.append(
                ChunkRow(
                    id=chunk_id,
                    document_id=doc_id,
                    ordinal=draft.ordinal,
                    heading_path=draft.heading_path,
                    anchor=draft.anchor,
                    text=draft.text,
                    char_start=draft.char_start,
                    char_end=draft.char_end,
                    token_count=draft.token_count,
                    content_hash=digest,
                    embedding=embedding,
                )
            )
        total += len(rows)
        await store.write_document(
            DocumentRow(
                id=doc_id,
                source=source,
                path=doc.path,
                title=doc.title,
                url=doc.url,
                section=doc.section,
                licence=doc.licence,
                body=doc.doc.body,
            ),
            rows,
        )

    pruned = await store.prune_documents(source, {doc.path for doc in documents}) if prune else 0
    await store.record_corpus_run(
        CorpusRun(
            id=uuid4(),
            source=source,
            ref=ref,
            sections=tuple(sections),
            embedding_model=embedder.name,
            documents=len(documents),
            chunks=total,
            embedded=len(fresh),
            reused=reused,
            started_at=started_at,
            finished_at=datetime.now(UTC),
        )
    )
    return IngestReport(
        documents=len(documents),
        chunks=total,
        embedded=len(fresh),
        reused=reused,
        pruned=pruned,
        seconds=round(time.perf_counter() - clock, 1),
    )
