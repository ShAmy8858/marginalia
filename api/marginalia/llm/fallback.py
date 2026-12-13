"""Try providers in order; the first one that answers wins."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Sequence

from marginalia.llm.base import LLMError, LLMProvider, LLMUnavailable, Purpose, StreamPiece, Usage

log = logging.getLogger(__name__)


class FallbackLLM:
    def __init__(self, providers: Sequence[LLMProvider]) -> None:
        self._providers = list(providers)
        self.name = "+".join(provider.name for provider in self._providers) or "none"

    async def complete(self, *, system: str, user: str, purpose: Purpose) -> tuple[str, Usage]:
        errors: list[LLMError] = []
        for provider in self._providers:
            try:
                return await provider.complete(system=system, user=user, purpose=purpose)
            except LLMError as error:
                log.warning(
                    "llm_provider_failed", extra={"provider": provider.name, "error": str(error)}
                )
                errors.append(error)
        raise LLMUnavailable(errors)

    async def stream(
        self, *, system: str, user: str, purpose: Purpose
    ) -> AsyncIterator[StreamPiece]:
        errors: list[LLMError] = []
        for provider in self._providers:
            started = False
            try:
                async for piece in provider.stream(system=system, user=user, purpose=purpose):
                    started = True
                    yield piece
                return
            except LLMError as error:
                log.warning(
                    "llm_provider_failed", extra={"provider": provider.name, "error": str(error)}
                )
                if started:
                    # Text already went to the reader; a second provider would repeat it.
                    raise LLMUnavailable([error], started=True) from error
                errors.append(error)
        raise LLMUnavailable(errors)
