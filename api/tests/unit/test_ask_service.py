"""The ask flow end to end in memory, with a scripted model."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest

from marginalia.answer.service import AskRequest, AskService, Event
from marginalia.embed.hash_embedder import HashEmbedder
from marginalia.llm.base import LLMError, LLMProvider, Purpose, StreamPiece, StreamText, Usage
from marginalia.llm.fake import ExtractiveFakeLLM, ScriptedLLM
from marginalia.llm.fallback import FallbackLLM
from marginalia.retrieve.retriever import Retriever
from marginalia.store.memory import MemoryStore
from marginalia.store.types import CorpusScope, UploadScope
from tests.conftest import HASH_MIN_SIMILARITY

QUESTION = "How many therapy sessions does Modern Health include each year?"


def _service(store: MemoryStore, llm: LLMProvider | None) -> AskService:
    retriever = Retriever(
        store,
        HashEmbedder(),
        candidates=20,
        keep=6,
        rrf_k=60,
        min_similarity=HASH_MIN_SIMILARITY,
    )
    return AskService(store, retriever, llm)


async def _run(service: AskService, question: str = QUESTION, **kwargs: Any) -> list[Event]:
    request = AskRequest(question=question, scope=kwargs.pop("scope", CorpusScope()), **kwargs)
    return [event async for event in service.ask(request)]


def _names(events: list[Event]) -> list[str]:
    return [event.name for event in events]


def _of(events: list[Event], name: str) -> list[dict[str, Any]]:
    return [event.data for event in events if event.name == name]


async def test_answer_keeps_cited_sentences_and_drops_the_rest(store: MemoryStore) -> None:
    llm = ScriptedLLM(
        [
            "Modern Health includes six therapy sessions a year [1]. "
            "It also includes six coaching sessions [1, 2]. "
            "This sentence has no source. "
            "This one cites a passage that was never retrieved [9]."
        ]
    )
    events = await _run(_service(store, llm))

    assert _names(events)[0] == "meta"
    assert _names(events)[-1] == "done"
    sentences = _of(events, "sentence")
    assert [s["text"] for s in sentences] == [
        "Modern Health includes six therapy sessions a year.",
        "It also includes six coaching sessions.",
    ]
    assert _of(events, "dropped") == [{"count": 2}]
    assert _of(events, "done")[0]["outcome"] == "answered"


async def test_every_sentence_follows_the_notes_it_cites(store: MemoryStore) -> None:
    llm = ScriptedLLM(["First fact [3]. Second fact [1]. Third fact [3, 1]."])
    events = await _run(_service(store, llm))

    seen: set[int] = set()
    for event in events:
        if event.name == "note":
            seen.add(event.data["n"])
        if event.name == "sentence":
            assert {c["n"] for c in event.data["citations"]} <= seen
    # Notes are numbered by first citation, like a book: passage 3 becomes note 1.
    notes = _of(events, "note")
    assert [n["n"] for n in notes] == [1, 2]
    assert [c["n"] for c in _of(events, "sentence")[2]["citations"]] == [1, 2]


async def test_note_carries_where_the_passage_lives(store: MemoryStore) -> None:
    events = await _run(_service(store, ScriptedLLM(["Six sessions a year [1]."])))
    note = _of(events, "note")[0]
    assert note["title"]
    assert note["headingPath"][0] == note["title"]
    assert note["url"].startswith("https://handbook.gitlab.com/handbook/")
    assert len(note["passageId"]) == 36


async def test_highlight_spans_point_into_the_passage(store: MemoryStore) -> None:
    events = await _run(
        _service(
            store,
            ScriptedLLM(["Team members get 6 complimentary therapy sessions per year [1]."]),
        )
    )
    note = _of(events, "note")[0]
    passage = await store.passage(UUID(note["passageId"]), None, datetime.now(UTC))
    assert passage is not None
    spans = _of(events, "sentence")[0]["citations"][0]["spans"]
    assert spans, "a near-quote should highlight something"
    for start, end in spans:
        assert 0 <= start < end <= len(passage.text)
    highlighted = " ".join(passage.text[s:e] for s, e in spans).lower()
    assert "therapy" in highlighted


async def test_fully_malformed_output_becomes_a_refusal(store: MemoryStore) -> None:
    llm = ScriptedLLM(
        [
            "Sure! Here is what I found:\n\n"
            "- Therapy sessions are included (1)\n"
            "- Coaching is included [source 2]\n"
            "- Crisis support is available [^3]\n"
            "Let me know if you need anything else"
        ]
    )
    events = await _run(_service(store, llm))
    assert not _of(events, "sentence")
    refusal = _of(events, "refusal")[0]
    assert refusal["reason"] == "no_supported_sentences"
    assert 1 <= len(refusal["nearest"]) <= 3
    # "Sure!", "Here is what I found:", three list items, and the sign-off.
    assert _of(events, "dropped")[0]["count"] == 6
    assert _of(events, "done")[0]["outcome"] == "refused"


async def test_model_declining_is_reported_as_such(store: MemoryStore) -> None:
    events = await _run(_service(store, ScriptedLLM(["NO_ANSWER"])))
    assert _of(events, "refusal")[0]["reason"] == "model_declined"
    assert not _of(events, "dropped")


async def test_unrelated_question_is_refused_without_calling_the_model(
    store: MemoryStore,
) -> None:
    llm = ScriptedLLM([])
    events = await _run(_service(store, llm), "How do I configure a Kubernetes ingress?")
    refusal = _of(events, "refusal")[0]
    assert refusal["reason"] == "low_confidence"
    assert refusal["lookedFor"] == "How do I configure a Kubernetes ingress?"
    assert len(refusal["nearest"]) == 3
    assert llm.calls == []


async def test_no_model_configured_refuses_honestly(store: MemoryStore) -> None:
    events = await _run(_service(store, None))
    assert _of(events, "refusal")[0]["reason"] == "model_unavailable"


class Down:
    """A provider that fails before sending anything."""

    name = "down"

    async def complete(self, *, system: str, user: str, purpose: Purpose) -> tuple[str, Usage]:
        raise LLMError("down", "timeout")

    async def stream(
        self, *, system: str, user: str, purpose: Purpose
    ) -> AsyncIterator[StreamPiece]:
        raise LLMError("down", "timeout")
        yield StreamText("")  # makes this an async generator


class Breaks(Down):
    """A provider that fails after its first sentence."""

    name = "breaks"

    async def stream(
        self, *, system: str, user: str, purpose: Purpose
    ) -> AsyncIterator[StreamPiece]:
        yield StreamText("Six therapy sessions a year [1]. And then")
        raise LLMError("breaks", "connection reset")


async def test_model_failure_before_any_text_is_model_unavailable(store: MemoryStore) -> None:
    events = await _run(_service(store, FallbackLLM([Down()])))
    assert _of(events, "refusal")[0]["reason"] == "model_unavailable"
    assert _of(events, "done")[0]["outcome"] == "refused"


async def test_fallback_answers_when_the_first_provider_is_down(store: MemoryStore) -> None:
    llm = FallbackLLM([Down(), ScriptedLLM(["Six therapy sessions a year [1]."])])
    events = await _run(_service(store, llm))
    assert [s["text"] for s in _of(events, "sentence")] == ["Six therapy sessions a year."]


async def test_failure_mid_answer_keeps_what_was_cited(store: MemoryStore) -> None:
    llm = FallbackLLM([Breaks(), ScriptedLLM(["This must not be used [1]."])])
    events = await _run(_service(store, llm))
    # The second provider is not asked: it would repeat what the reader already has.
    assert [s["text"] for s in _of(events, "sentence")] == ["Six therapy sessions a year."]
    assert _of(events, "error")[0]["code"] == "answer_interrupted"
    assert _of(events, "done")[0]["outcome"] == "answered"


async def test_follow_up_is_rewritten_before_retrieval(store: MemoryStore) -> None:
    from marginalia.answer.prompt import Turn

    llm = ScriptedLLM(
        [
            "Who is eligible for Modern Health?",
            "All team members from day one [1].",
        ]
    )
    events = await _run(
        _service(store, llm),
        "Who can use it?",
        history=[Turn("What is Modern Health?", "A mental wellness benefit.")],
    )
    assert llm.calls[0][0] == "rewrite"
    assert _of(events, "meta")[0]["lookedFor"] == "Who is eligible for Modern Health?"
    assert "Modern Health" in llm.calls[1][1]


async def test_corpus_questions_are_recorded_for_the_desk(store: MemoryStore) -> None:
    service = _service(store, ScriptedLLM(["NO_ANSWER"]))
    events = await _run(service)
    question_id = _of(events, "meta")[0]["questionId"]
    page = await store.unanswered(None, 10)
    assert [str(q.id) for q in page.items] == [question_id]
    assert page.items[0].reason == "model_declined"
    assert page.items[0].retrieved


async def test_questions_about_an_upload_are_not_recorded(store: MemoryStore) -> None:
    events = await _run(_service(store, ScriptedLLM([])), scope=UploadScope(uuid4()))
    assert _of(events, "refusal")[0]["reason"] == "low_confidence"
    assert (await store.unanswered(None, 10)).items == []


async def test_extractive_fake_exercises_the_guard(store: MemoryStore) -> None:
    events = await _run(_service(store, ExtractiveFakeLLM()))
    assert len(_of(events, "sentence")) == 2
    assert _of(events, "dropped") == [{"count": 1}]
    assert all("never be shown" not in s["text"] for s in _of(events, "sentence"))


@pytest.mark.parametrize("piece", [1, 3, 50])
async def test_streaming_granularity_does_not_change_the_answer(
    store: MemoryStore, piece: int
) -> None:
    text = "Six therapy sessions a year [1]. Coaching too [2].\n\nCrisis support [1]."
    events = await _run(_service(store, ScriptedLLM([text], piece=piece)))
    sentences = _of(events, "sentence")
    assert [s["text"] for s in sentences] == [
        "Six therapy sessions a year.",
        "Coaching too.",
        "Crisis support.",
    ]
    assert [s["paragraph"] for s in sentences] == [0, 0, 1]
