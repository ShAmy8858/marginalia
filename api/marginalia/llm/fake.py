"""Stand-ins for the language model, for tests and keyless end-to-end runs only.

Settings refuse both in production. The extractive fake answers by quoting the first sentence
of the top passages, so the guard, margin notes and highlights can be exercised without a key.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence

from marginalia.answer.prompt import PASSAGE_PATTERN
from marginalia.llm.base import LLMError, Purpose, StreamDone, StreamPiece, StreamText, Usage
from marginalia.text import sentence_spans

FAKE_MODEL = "test-model"


def _usage(text: str) -> Usage:
    return Usage("fake", FAKE_MODEL, 0, len(text.split()), 0)


class ScriptedLLM:
    """Replies with the given texts in order; an exception in the script is raised instead."""

    name = "scripted"

    def __init__(self, replies: Sequence[str | LLMError], *, piece: int = 7) -> None:
        self._replies = list(replies)
        self._piece = piece
        self.calls: list[tuple[Purpose, str]] = []

    def _next(self, purpose: Purpose, user: str) -> str:
        self.calls.append((purpose, user))
        reply = self._replies.pop(0)
        if isinstance(reply, LLMError):
            raise reply
        return reply

    async def complete(self, *, system: str, user: str, purpose: Purpose) -> tuple[str, Usage]:
        text = self._next(purpose, user)
        return text, _usage(text)

    async def stream(
        self, *, system: str, user: str, purpose: Purpose
    ) -> AsyncIterator[StreamPiece]:
        text = self._next(purpose, user)
        for start in range(0, len(text), self._piece):
            yield StreamText(text[start : start + self._piece])
        yield StreamDone(_usage(text))


class ExtractiveFakeLLM:
    """Quotes the first sentence of the first two passages, each with its citation, then adds
    one sentence without a citation so the guard has something to remove."""

    name = "fake"

    async def complete(self, *, system: str, user: str, purpose: Purpose) -> tuple[str, Usage]:
        last = user.rsplit("Last question:", 1)[-1].strip()
        return last, _usage(last)

    async def stream(
        self, *, system: str, user: str, purpose: Purpose
    ) -> AsyncIterator[StreamPiece]:
        sentences: list[str] = []
        for number, body in PASSAGE_PATTERN.findall(user)[:2]:
            first = next(iter(sentence_spans(body)), None)
            if first is not None:
                sentence = body[first[0] : first[1]].rstrip(".!? ")
                sentences.append(f"{sentence} [{number}].")
        if not sentences:
            text = "NO_ANSWER"
        else:
            text = " ".join(sentences) + " This line has no source and should never be shown."
        for word in text.split(" "):
            yield StreamText(word + " ")
        yield StreamDone(_usage(text))
