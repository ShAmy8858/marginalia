"""The evaluation harness, on the fixture corpus with the extractive fake model."""

from __future__ import annotations

import pytest

from evals import run as run_module
from evals.run import EvalQuestion, ModelBusy, evaluate, load_questions, page_url
from marginalia.embed.hash_embedder import HashEmbedder
from marginalia.llm.base import LLMError
from marginalia.llm.fake import ExtractiveFakeLLM, ScriptedLLM
from marginalia.llm.fallback import FallbackLLM
from marginalia.store.memory import MemoryStore
from tests.conftest import make_settings

MODERN_HEALTH = "https://handbook.gitlab.com/handbook/total-rewards/benefits/modern-health/"
QUESTIONS = [
    EvalQuestion(
        id="mh",
        question="How many therapy sessions does Modern Health include each year?",
        expect="answer",
        urls=(MODERN_HEALTH,),
        facts=("therapy",),
    ),
    EvalQuestion(
        id="off",
        question="What is the capital of Mongolia?",
        expect="refuse",
    ),
]


def test_question_file_is_well_formed() -> None:
    questions = load_questions()
    assert len(questions) == 50
    assert len({q.id for q in questions}) == 50
    for question in questions:
        if question.expect == "answer":
            assert question.urls and question.facts, question.id
            assert all(url.endswith("/") and "#" not in url for url in question.urls)
        else:
            assert not question.urls


def test_page_url_drops_the_anchor() -> None:
    assert page_url(MODERN_HEALTH + "#eligibility") == MODERN_HEALTH
    assert page_url(None) is None


async def test_retrieval_mode(store: MemoryStore) -> None:
    report = await evaluate(
        QUESTIONS,
        settings=make_settings(),
        store=store,
        embedder=HashEmbedder(),
        llm=None,
        mode="retrieval",
    )
    metrics = report["metrics"]
    assert metrics["retrievalHitAt6"] == 1.0
    assert metrics["gateBlockedUnanswerable"] == 1.0
    assert metrics["correct"] == 1.0
    assert "citationSupport" not in metrics
    assert report["corpus"]["documents"] == 4
    assert len(report["sweep"]) > 10


async def test_full_mode_scores_citations_and_refusals(store: MemoryStore) -> None:
    report = await evaluate(
        QUESTIONS,
        settings=make_settings(),
        store=store,
        embedder=HashEmbedder(),
        llm=ExtractiveFakeLLM(),
        mode="full",
    )
    metrics = report["metrics"]
    assert metrics["correctRefusals"] == 1.0
    assert metrics["falseRefusals"] == 0.0
    # The fake quotes its passages, so every kept sentence is supported...
    assert metrics["citationSupport"] == 1.0
    # ...and its one uncited sentence per answer is dropped by the guard.
    assert metrics["sentencesDropped"] == 1
    answered = report["questions"][0]
    assert answered["outcome"] == "answered"
    assert answered["citesExpectedPage"] is True
    assert answered["notes"]
    assert (await store.unanswered(None, 10)).items == [], "eval runs do not fill the desk"


async def test_a_busy_model_is_asked_again_instead_of_scored(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "BUSY_WAIT_SECONDS", 0.0)
    llm = ScriptedLLM(
        [
            LLMError("groq", "429", rate_limited=True),
            "Modern Health includes therapy sessions each year [1].",
        ]
    )
    report = await evaluate(
        QUESTIONS[:1],
        settings=make_settings(),
        store=store,
        embedder=HashEmbedder(),
        llm=FallbackLLM([llm]),  # as build_llm wraps every provider
        mode="full",
    )
    [answered] = report["questions"]
    assert answered["outcome"] == "answered"
    assert answered["model"] is not None
    assert report["model"] == answered["model"]
    assert len(llm.calls) == 2


async def test_a_model_that_stays_busy_stops_the_run_instead_of_being_scored(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "BUSY_WAIT_SECONDS", 0.0)
    busy = [LLMError("groq", "429", rate_limited=True)] * (run_module.BUSY_RETRIES + 1)
    llm = ScriptedLLM(list(busy))
    with pytest.raises(ModelBusy, match=QUESTIONS[0].id):
        await evaluate(
            QUESTIONS[:1],
            settings=make_settings(),
            store=store,
            embedder=HashEmbedder(),
            llm=FallbackLLM([llm]),
            mode="full",
        )
    assert len(llm.calls) == run_module.BUSY_RETRIES + 1
