"""The citation guard. The PRD's bar: feed it malformed model output and nothing uncited, or
cited to a passage that was not retrieved, may reach the reader."""

from __future__ import annotations

import random
import re

import pytest

from marginalia.guard.citations import (
    MAX_SENTENCE_CHARS,
    check_sentence,
    parse_citations,
    strip_markers,
)

ALLOWED = range(1, 7)  # six passages were retrieved


@pytest.mark.parametrize(
    ("raw", "citations"),
    [
        ("Leave starts on the first day [1].", (1,)),
        ("Two sources agree [1, 3].", (1, 3)),
        ("Semicolons work too [2; 4].", (2, 4)),
        ("Spacing inside is fine [ 5 ].", (5,)),
        ("Adjacent markers [1][2].", (1, 2)),
        ("Repeats count once [2] and again [2].", (2,)),
        ("Marker before the stop [6]", (6,)),
    ],
)
def test_keeps_sentences_that_cite_retrieved_passages(raw: str, citations: tuple[int, ...]) -> None:
    verdict = check_sentence(raw, ALLOWED)
    assert verdict.sentence is not None
    assert verdict.sentence.citations == citations
    assert "[" not in verdict.sentence.text


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("This sentence cites nothing.", "no_citation"),
        ("Only an invented passage [9].", "unknown_passage"),
        ("Passage zero does not exist [0].", "unknown_passage"),
        ("A huge number [999].", "unknown_passage"),
        ("[1]", "empty"),
        ("  [1] [2] .  ", "empty"),
        ("- [3]", "empty"),
        ("NO_ANSWER", "refusal_marker"),
        ("I am not sure. NO_ANSWER [1]", "refusal_marker"),
        ("Unterminated marker [1", "no_citation"),
        ("Letters are not passages [a].", "no_citation"),
        ("Ranges are not accepted [1-3].", "no_citation"),
        ("Footnote syntax is not ours [^1].", "no_citation"),
        ("Parentheses are not markers (1).", "no_citation"),
        ("Full-width brackets are not markers 【1】.", "no_citation"),
        ("Words inside brackets [source 1].", "no_citation"),
        ("Passage labels are not markers [passage 2].", "no_citation"),
        ("Negative numbers [-1].", "no_citation"),
        ("Decimals [1.5].", "no_citation"),
        ("Superscript digits ¹ are not markers.", "no_citation"),
        ("Markdown links [1](https://example.com) are not citations.", "no_citation"),
    ],
)
def test_drops_malformed_or_uncited_sentences(raw: str, reason: str) -> None:
    verdict = check_sentence(raw, ALLOWED)
    assert verdict.sentence is None
    assert verdict.reason == reason


def test_keeps_valid_numbers_and_reports_invented_ones() -> None:
    verdict = check_sentence("Mostly grounded [2, 9].", ALLOWED)
    assert verdict.sentence is not None
    assert verdict.sentence.citations == (2,)
    assert verdict.sentence.rejected == (9,)


def test_drops_runaway_sentences() -> None:
    verdict = check_sentence("word " * (MAX_SENTENCE_CHARS // 4) + "[1].", ALLOWED)
    assert verdict.reason == "too_long"


def test_strips_markdown_the_model_was_told_not_to_use() -> None:
    verdict = check_sentence("- **Six** therapy sessions a year [1].", ALLOWED)
    assert verdict.sentence is not None
    assert verdict.sentence.text == "Six therapy sessions a year."
    assert strip_markers("## Heading [2] text") == "Heading text"
    assert strip_markers("1. `code` and *emphasis* [3].") == "code and emphasis."


def test_a_marker_after_the_full_stop_leaves_one_stop() -> None:
    assert strip_markers("Six sessions a year. [1].") == "Six sessions a year."
    assert strip_markers('Ask for "newbie questions." [2].') == 'Ask for "newbie questions."'
    assert strip_markers("Is it paid? [1].") == "Is it paid?"
    assert strip_markers("Six sessions a year [1].") == "Six sessions a year."
    assert strip_markers("And so on... [1]") == "And so on..."
    assert strip_markers("Based in the U.S. [1]") == "Based in the U.S."


def test_parse_citations_keeps_first_seen_order() -> None:
    assert parse_citations("b [3] a [1, 3] c [2]") == [3, 1, 2]
    assert parse_citations("none here") == []
    assert parse_citations("[1-2] [x] [^3]") == []


# Fuzzing: random malformed output never yields a sentence the guard should have stopped.

_GARBAGE_MARKERS = [
    "[",
    "]",
    "[1",
    "1]",
    "[a]",
    "[1-2]",
    "[^2]",
    "(1)",
    "【2】",
    "[[1]]",
    "[ ]",
    "[]",
    "[0]",
    "[7]",
    "[12]",
    "[1.]",
    "NO_ANSWER",
    "\n",
    "**",
    "- ",
    "##",
    "[1](x)",
]
_WORDS = ["leave", "policy", "days", "manager", "paid", "team", "member", "request", "the", "of"]


def _random_fragment(rng: random.Random) -> str:
    parts: list[str] = []
    for _ in range(rng.randint(0, 12)):
        roll = rng.random()
        if roll < 0.55:
            parts.append(rng.choice(_WORDS))
        elif roll < 0.85:
            parts.append(rng.choice(_GARBAGE_MARKERS))
        elif roll < 0.95:
            parts.append(f"[{rng.randint(0, 9)}]")
        else:
            parts.append(rng.choice([".", "!", "?", ",", ";"]))
    return " ".join(parts)


def test_fuzzed_output_never_passes_an_invalid_sentence() -> None:
    rng = random.Random(20261213)
    marker = re.compile(r"\[\s*(\d+(?:\s*[,;]\s*\d+)*)\s*\]")
    for _ in range(5000):
        raw = _random_fragment(rng)
        verdict = check_sentence(raw, ALLOWED)
        if verdict.sentence is None:
            continue
        numbers = {int(n) for m in marker.finditer(raw) for n in re.split(r"[,;]", m.group(1))}
        assert verdict.sentence.citations, raw
        assert set(verdict.sentence.citations) <= set(ALLOWED), raw
        assert set(verdict.sentence.citations) <= numbers, raw
        assert "NO_ANSWER" not in raw
        assert re.search(r"[A-Za-z]", verdict.sentence.text), raw
        assert not re.search(r"\[\s*\d+\s*\]", verdict.sentence.text), raw
