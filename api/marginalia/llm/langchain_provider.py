"""Groq and Gemini through LangChain chat models, behind LLMProvider."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Mapping
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from marginalia.llm.base import LLMError, Purpose, StreamDone, StreamPiece, StreamText, Usage


def is_rate_limit(exc: BaseException) -> bool:
    if "RateLimit" in type(exc).__name__:
        return True
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status == 429:
        return True
    text = str(exc)[:300]
    return "429" in text or "RESOURCE_EXHAUSTED" in text or "rate limit" in text.lower()


def _usage(meta: Mapping[str, Any], provider: str, model: str, started: float) -> Usage:
    return Usage(
        provider=provider,
        model=model,
        input_tokens=int(meta.get("input_tokens", 0)),
        output_tokens=int(meta.get("output_tokens", 0)),
        latency_ms=round((time.perf_counter() - started) * 1000),
    )


class LangChainProvider:
    def __init__(
        self,
        name: str,
        models: Mapping[Purpose, BaseChatModel],
        model_names: Mapping[Purpose, str],
        timeout_seconds: float,
    ) -> None:
        self.name = name
        self._models = dict(models)
        self._names = dict(model_names)
        self._timeout = timeout_seconds

    @staticmethod
    def _messages(system: str, user: str) -> list[BaseMessage]:
        return [SystemMessage(content=system), HumanMessage(content=user)]

    async def complete(self, *, system: str, user: str, purpose: Purpose) -> tuple[str, Usage]:
        started = time.perf_counter()
        try:
            async with asyncio.timeout(self._timeout):
                message = await self._models[purpose].ainvoke(self._messages(system, user))
        except TimeoutError as exc:
            raise LLMError(self.name, "timed out") from exc
        except Exception as exc:  # provider SDKs raise many types; all mean "this provider failed"
            raise LLMError(self.name, type(exc).__name__, rate_limited=is_rate_limit(exc)) from exc
        meta = getattr(message, "usage_metadata", None) or {}
        return str(message.text), _usage(meta, self.name, self._names[purpose], started)

    async def stream(
        self, *, system: str, user: str, purpose: Purpose
    ) -> AsyncIterator[StreamPiece]:
        started = time.perf_counter()
        meta: dict[str, int] = {"input_tokens": 0, "output_tokens": 0}
        try:
            async with asyncio.timeout(self._timeout * 2):
                async for chunk in self._models[purpose].astream(self._messages(system, user)):
                    usage = getattr(chunk, "usage_metadata", None) or {}
                    for key in meta:
                        meta[key] += int(usage.get(key, 0))
                    # Gemini sends a list of content blocks, Groq a string; .text reads the
                    # text from either and leaves out reasoning blocks.
                    text = str(chunk.text)
                    if text:
                        yield StreamText(text)
        except TimeoutError as exc:
            raise LLMError(self.name, "timed out") from exc
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(self.name, type(exc).__name__, rate_limited=is_rate_limit(exc)) from exc
        yield StreamDone(_usage(meta, self.name, self._names[purpose], started))
