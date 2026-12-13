from __future__ import annotations

from datetime import UTC, datetime

import pytest

from marginalia.embed.hash_embedder import HashEmbedder
from marginalia.guard.support import support_ratio, support_spans
from marginalia.retrieve.fusion import reciprocal_rank_fusion
from marginalia.retrieve.retriever import Retriever
from marginalia.store.memory import MemoryStore
from marginalia.store.types import CorpusScope
from tests.conftest import HASH_MIN_SIMILARITY

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def test_fusion_rewards_agreement_and_breaks_ties_by_first_seen() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "d", "a"]], k=60)
    order = [item for item, _ in fused]
    assert order[:2] == ["b", "a"]  # ranked 2 and 1 beats ranked 1 and 3
    assert set(order) == {"a", "b", "c", "d"}
    assert fused[0][1] == pytest.approx(1 / 62 + 1 / 61)
    assert [item for item, _ in reciprocal_rank_fusion([["x"], ["y"]])] == ["x", "y"]


def _retriever(store: MemoryStore) -> Retriever:
    return Retriever(
        store, HashEmbedder(), candidates=20, keep=6, rrf_k=60, min_similarity=HASH_MIN_SIMILARITY
    )


@pytest.mark.parametrize(
    ("question", "title"),
    [
        ("How many therapy sessions does Modern Health include?", "Modern Health"),
        ("What is the phone number for International SOS?", "Travel Safety and Security"),
        ("What should an onboarding buddy do first?", "GitLab Onboarding Buddies"),
        (
            "What should I do before going on parental leave?",
            "Leave of Absence Toolkit for Team Members and Managers",
        ),
    ],
)
async def test_relevant_page_is_retrieved(store: MemoryStore, question: str, title: str) -> None:
    retrieval = await _retriever(store).search(question, CorpusScope(), NOW)
    assert retrieval.confident
    assert title in [hit.title for hit in retrieval.passages[:3]]
    assert len(retrieval.passages) == 6


@pytest.mark.parametrize(
    "question",
    [
        "What is the capital of Mongolia?",
        "How do I configure a Kubernetes ingress controller?",
        "What is the stock price today?",
    ],
)
async def test_unrelated_questions_are_not_confident(store: MemoryStore, question: str) -> None:
    retrieval = await _retriever(store).search(question, CorpusScope(), NOW)
    assert not retrieval.confident
    assert len(retrieval.nearest) == 3
    sections = {(hit.title, hit.heading_path) for hit in retrieval.nearest}
    assert len(sections) == 3, "nearest pages are distinct sections"


async def test_keyword_only_match_still_surfaces(store: MemoryStore) -> None:
    # An exact identifier the embedding cannot know about is found by the text search.
    retrieval = await _retriever(store).search(
        "philadelphia@internationalsos.com", CorpusScope(), NOW
    )
    assert any("internationalsos" in hit.text for hit in retrieval.passages)


PASSAGE = (
    "All GitLab team members are eligible from day one. "
    "Team members get 6 complimentary therapy sessions per year with licensed professionals. "
    "Coaching is available too."
)


def test_support_spans_highlight_the_supporting_words() -> None:
    spans = support_spans("You get six therapy sessions per year with licensed people.", PASSAGE)
    assert spans
    text = " ".join(PASSAGE[s:e] for s, e in spans)
    assert "therapy sessions per year" in text
    assert all(PASSAGE.index("Team members") <= s for s, _ in spans), "best sentence only"


def test_support_spans_skip_unrelated_sentences() -> None:
    assert support_spans("The office has a rooftop garden.", PASSAGE) == []
    assert support_spans("", PASSAGE) == []


def test_support_ratio() -> None:
    assert support_ratio("therapy sessions per year", PASSAGE) == 1.0
    assert support_ratio("rooftop garden", PASSAGE) == 0.0
    assert 0 < support_ratio("therapy sessions in the rooftop garden", PASSAGE) < 1
