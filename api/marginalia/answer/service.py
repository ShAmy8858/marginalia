"""The ask use case: retrieve, gate, generate, guard, and emit events for the reader.

No sentence is emitted before the guard has accepted it. Notes are numbered in the order the
answer first cites them, the way a book numbers its notes."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from marginalia.answer.prompt import (
    ANSWER_SYSTEM,
    REWRITE_SYSTEM,
    Turn,
    answer_prompt,
    clean_rewrite,
    rewrite_prompt,
)
from marginalia.answer.sentences import RawSentence, SentenceStream
from marginalia.guard.citations import check_sentence
from marginalia.guard.support import support_spans
from marginalia.llm.base import LLMProvider, LLMUnavailable, StreamText
from marginalia.retrieve.retriever import Retrieval, Retriever
from marginalia.store.base import Store
from marginalia.store.types import CorpusScope, Hit, QuestionRecord, SearchScope

log = logging.getLogger(__name__)

EventName = Literal["meta", "note", "sentence", "dropped", "refusal", "done", "error"]
RefusalReason = Literal[
    "low_confidence", "model_declined", "no_supported_sentences", "model_unavailable"
]


@dataclass(frozen=True, slots=True)
class Event:
    name: EventName
    data: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AskRequest:
    question: str
    scope: SearchScope
    history: Sequence[Turn] = ()


@dataclass(slots=True)
class _Run:
    question_id: UUID
    looked_for: str
    started: float
    retrieval: Retrieval | None = None
    notes: dict[int, int] = field(default_factory=dict[int, int])
    kept: int = 0
    dropped: int = 0
    declined: bool = False
    model: str | None = None


def _hit_summary(hit: Hit) -> dict[str, Any]:
    return {
        "passageId": str(hit.passage_id),
        "title": hit.title,
        "headingPath": list(hit.heading_path),
        "url": hit.url,
        "page": hit.page,
    }


class AskService:
    def __init__(
        self,
        store: Store,
        retriever: Retriever,
        llm: LLMProvider | None,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        record_questions: bool = True,
    ) -> None:
        self._store = store
        self._retriever = retriever
        self._llm = llm
        self._clock = clock
        # Off for evaluation runs, so test questions do not fill the desk.
        self._record_questions = record_questions

    @property
    def model_name(self) -> str | None:
        return self._llm.name if self._llm else None

    async def _standalone(self, request: AskRequest) -> str:
        if not request.history or self._llm is None:
            return request.question.strip()
        try:
            text, _ = await self._llm.complete(
                system=REWRITE_SYSTEM,
                user=rewrite_prompt(request.question, request.history),
                purpose="rewrite",
            )
        except LLMUnavailable:
            text = ""
        return clean_rewrite(text, request.question, request.history)

    def _refusal(self, run: _Run, reason: RefusalReason) -> Event:
        nearest = run.retrieval.nearest if run.retrieval else []
        return Event(
            "refusal",
            {
                "reason": reason,
                "lookedFor": run.looked_for,
                "nearest": [_hit_summary(hit) for hit in nearest],
            },
        )

    def _accept(self, raw: RawSentence, run: _Run, passages: Sequence[Hit]) -> list[Event]:
        verdict = check_sentence(raw.text, range(1, len(passages) + 1))
        if verdict.sentence is None:
            if verdict.reason == "refusal_marker":
                run.declined = True
            else:
                run.dropped += 1
            return []
        events: list[Event] = []
        citations: list[dict[str, Any]] = []
        for number in verdict.sentence.citations:
            hit = passages[number - 1]
            if number not in run.notes:
                run.notes[number] = len(run.notes) + 1
                events.append(Event("note", {"n": run.notes[number], **_hit_summary(hit)}))
            spans = support_spans(verdict.sentence.text, hit.text)
            citations.append({"n": run.notes[number], "spans": [list(span) for span in spans]})
        events.append(
            Event(
                "sentence",
                {
                    "index": run.kept,
                    "paragraph": raw.paragraph,
                    "text": verdict.sentence.text,
                    "citations": citations,
                },
            )
        )
        run.kept += 1
        return events

    async def ask(self, request: AskRequest) -> AsyncIterator[Event]:
        run = _Run(uuid4(), request.question.strip(), time.perf_counter())
        outcome: Literal["answered", "refused"] = "refused"
        reason: RefusalReason | None = None
        try:
            run.looked_for = await self._standalone(request)
            run.retrieval = await self._retriever.search(
                run.looked_for, request.scope, self._clock()
            )
            yield Event(
                "meta",
                {
                    "questionId": str(run.question_id),
                    "lookedFor": run.looked_for,
                    "scope": "corpus" if isinstance(request.scope, CorpusScope) else "upload",
                    "bestSimilarity": run.retrieval.best_similarity,
                },
            )
            if not run.retrieval.confident:
                reason = "low_confidence"
            elif self._llm is None:
                reason = "model_unavailable"
            else:
                async for event in self._generate(request, run):
                    yield event
                if run.kept:
                    outcome = "answered"
                else:
                    reason = "model_declined" if run.declined else "no_supported_sentences"
                    if run.model is None:
                        reason = "model_unavailable"
            if reason is not None:
                yield self._refusal(run, reason)
            if run.dropped:
                yield Event("dropped", {"count": run.dropped})
            yield Event(
                "done",
                {
                    "outcome": outcome,
                    "model": run.model,
                    "latencyMs": round((time.perf_counter() - run.started) * 1000),
                },
            )
        finally:
            if (
                self._record_questions
                and isinstance(request.scope, CorpusScope)
                and run.retrieval is not None
            ):
                await self._record(request, run, outcome, reason)

    async def _generate(self, request: AskRequest, run: _Run) -> AsyncIterator[Event]:
        assert run.retrieval is not None and self._llm is not None
        passages = run.retrieval.passages
        splitter = SentenceStream()
        try:
            async for piece in self._llm.stream(
                system=ANSWER_SYSTEM,
                user=answer_prompt(request.question, passages, request.history),
                purpose="answer",
            ):
                if isinstance(piece, StreamText):
                    for raw in splitter.feed(piece.text):
                        for event in self._accept(raw, run, passages):
                            yield event
                else:
                    run.model = piece.usage.model
            for raw in splitter.close():
                for event in self._accept(raw, run, passages):
                    yield event
        except LLMUnavailable as error:
            log.warning("answer_stream_failed", extra={"started": error.started})
            if run.kept:
                yield Event(
                    "error",
                    {
                        "code": "answer_interrupted",
                        "message": "The answer stopped partway. What is shown is cited; ask "
                        "again for the rest.",
                    },
                )
                run.model = run.model or "unknown"

    async def _record(
        self, request: AskRequest, run: _Run, outcome: str, reason: RefusalReason | None
    ) -> None:
        retrieval = run.retrieval
        assert retrieval is not None
        record = QuestionRecord(
            id=run.question_id,
            text=request.question.strip(),
            standalone=run.looked_for,
            outcome="answered" if outcome == "answered" else "refused",
            reason=reason,
            top_score=retrieval.best_similarity,
            retrieved=[_hit_summary(hit) for hit in retrieval.passages],
            kept=run.kept,
            dropped=run.dropped,
            model=run.model,
            latency_ms=round((time.perf_counter() - run.started) * 1000),
            created_at=self._clock(),
        )
        try:
            await self._store.record_question(record)
        except Exception:
            # The reader already has the answer; a logging failure must not turn into an error.
            log.exception("question_record_failed")
