"""Hybrid retrieval: vector and full-text search merged by rank fusion, then a confidence gate
on the best cosine similarity. Below the gate, Marginalia refuses without calling the model."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from marginalia.embed.base import Embedder
from marginalia.retrieve.fusion import reciprocal_rank_fusion
from marginalia.store.base import Store
from marginalia.store.types import Hit, SearchScope

NEAREST_PAGES = 3


@dataclass(frozen=True, slots=True)
class Retrieval:
    query: str
    passages: list[Hit]
    best_similarity: float | None
    confident: bool
    nearest: list[Hit]


def nearest_pages(hits: list[Hit], limit: int = NEAREST_PAGES) -> list[Hit]:
    """The closest distinct sections, so a refusal still points somewhere useful."""
    seen: set[tuple[str, tuple[str, ...]]] = set()
    pages: list[Hit] = []
    for hit in hits:
        key = (hit.title, hit.heading_path)
        if key in seen:
            continue
        seen.add(key)
        pages.append(hit)
        if len(pages) == limit:
            break
    return pages


class Retriever:
    def __init__(
        self,
        store: Store,
        embedder: Embedder,
        *,
        candidates: int,
        keep: int,
        rrf_k: int,
        min_similarity: float,
    ) -> None:
        self._store = store
        self._embedder = embedder
        self._candidates = candidates
        self._keep = keep
        self._rrf_k = rrf_k
        self.min_similarity = min_similarity

    async def search(self, query: str, scope: SearchScope, now: datetime) -> Retrieval:
        vector = await asyncio.to_thread(self._embedder.embed_query, query)
        vector_hits, text_hits = await asyncio.gather(
            self._store.vector_search(vector, self._candidates, scope, now),
            self._store.text_search(query, self._candidates, scope, now),
        )
        similarity = {hit.passage_id: hit.score for hit in vector_hits}
        by_id: dict[UUID, Hit] = {hit.passage_id: hit for hit in text_hits}
        by_id.update({hit.passage_id: hit for hit in vector_hits})

        fused = reciprocal_rank_fusion(
            [[hit.passage_id for hit in vector_hits], [hit.passage_id for hit in text_hits]],
            k=self._rrf_k,
        )
        ranked = [by_id[passage_id] for passage_id, _ in fused]
        best = max(similarity.values(), default=None)
        return Retrieval(
            query=query,
            passages=ranked[: self._keep],
            best_similarity=best,
            confident=best is not None and best >= self.min_similarity,
            nearest=nearest_pages(ranked),
        )
