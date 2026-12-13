"""bge-small-en-v1.5 through fastembed: ONNX on CPU, no PyTorch."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from marginalia.embed.base import DIMENSIONS, Vector

BATCH_SIZE = 32


class FastEmbedder:
    dimensions = DIMENSIONS

    def __init__(
        self, model: str, *, query_instruction: str = "", cache_dir: Path | None = None
    ) -> None:
        from fastembed import TextEmbedding

        self.name = model
        self._instruction = query_instruction
        self._model = TextEmbedding(model, cache_dir=str(cache_dir) if cache_dir else None)
        # One ONNX session shared by request handlers and the upload worker.
        self._lock = threading.Lock()

    def embed_passages(self, texts: Sequence[str]) -> list[Vector]:
        with self._lock:
            vectors = list(self._model.embed(list(texts), batch_size=BATCH_SIZE))
        return [np.asarray(vector, dtype=np.float32) for vector in vectors]

    def embed_query(self, text: str) -> Vector:
        with self._lock:
            vector = next(iter(self._model.query_embed(self._instruction + text)))
        return np.asarray(vector, dtype=np.float32)
