"""The one interface every embedding model sits behind."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

import numpy as np
import numpy.typing as npt

Vector = npt.NDArray[np.float32]
DIMENSIONS = 384


class Embedder(Protocol):
    name: str
    dimensions: int

    def embed_passages(self, texts: Sequence[str]) -> list[Vector]:
        """Unit-length vectors, one per text. CPU-bound: call from a worker thread."""
        ...

    def embed_query(self, text: str) -> Vector: ...
