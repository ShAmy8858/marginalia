"""A deterministic stand-in for tests and end-to-end runs: hashed bag of stemmed words.

Texts that share words get similar vectors, which is enough to exercise retrieval, the
confidence gate and the guard without downloading a model. Never used in production
(Settings refuses it)."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

import numpy as np

from marginalia.embed.base import DIMENSIONS, Vector
from marginalia.text import content_terms


def _bucket(term: str) -> tuple[int, float]:
    digest = hashlib.blake2b(term.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    return value % DIMENSIONS, 1.0 if (value >> 32) & 1 else -1.0


class HashEmbedder:
    name = "hash-bag-of-words"
    dimensions = DIMENSIONS

    def _embed(self, text: str) -> Vector:
        vector = np.zeros(DIMENSIONS, dtype=np.float32)
        for term in content_terms(text):
            index, sign = _bucket(term)
            vector[index] += sign
        norm = float(np.linalg.norm(vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return vector / norm

    def embed_passages(self, texts: Sequence[str]) -> list[Vector]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> Vector:
        return self._embed(text)
