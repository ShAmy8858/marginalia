"""The one interface every language model sits behind."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

Purpose = Literal["answer", "rewrite"]


@dataclass(frozen=True, slots=True)
class Usage:
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class LLMError(Exception):
    """One provider failed for one call."""

    def __init__(self, provider: str, message: str, *, rate_limited: bool = False) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.rate_limited = rate_limited


class LLMUnavailable(Exception):
    """Every provider failed, or none is configured."""

    def __init__(self, errors: list[LLMError], *, started: bool = False) -> None:
        super().__init__("; ".join(str(error) for error in errors) or "no provider configured")
        self.errors = errors
        self.started = started

    @property
    def rate_limited(self) -> bool:
        return bool(self.errors) and all(error.rate_limited for error in self.errors)


@dataclass(frozen=True, slots=True)
class StreamText:
    text: str


@dataclass(frozen=True, slots=True)
class StreamDone:
    usage: Usage


StreamPiece = StreamText | StreamDone


class LLMProvider(Protocol):
    name: str

    async def complete(self, *, system: str, user: str, purpose: Purpose) -> tuple[str, Usage]: ...

    def stream(self, *, system: str, user: str, purpose: Purpose) -> AsyncIterator[StreamPiece]: ...
