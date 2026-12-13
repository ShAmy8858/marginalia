"""The citation guard. A sentence reaches the reader only if it cites at least one passage that
was actually retrieved for this question. Everything here is pure and unit-tested."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

REFUSAL_MARKER = "NO_ANSWER"
MAX_SENTENCE_CHARS = 1200

# [1]  [1, 2]  [1;2]  [ 3 ]  also "[1][2]" as two markers. "[1](url)" is a link, not a marker.
CITATION = re.compile(r"\[\s*(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)\s*\](?!\()")
# Anything that looks like a citation attempt but is not a clean list of numbers.
MALFORMED = re.compile(r"\[(?:[^\[\]\n]{0,12})\]|\[\s*\d+\s*(?=$|[^\d\s,;\]])")
_MARKDOWN_LEAD = re.compile(r"^\s*(?:#{1,6}\s+|[-*+•]\s+|\d{1,2}[.)]\s+|>\s*)+")
_MARKDOWN_EMPHASIS = re.compile(r"(\*\*|__|\*|`)")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([.,;:!?)])")
_SPACES = re.compile(r"\s+")
# A stop the model added after the sentence had already ended: "a year. [1]." or
# '"newbie questions." [2].' leave "..", or ".\"." once the marker is gone. An ellipsis stays.
_EXTRA_STOP = re.compile(r"(?<![.!?])([.!?][\"\u201d\u2019')\]]*)\.$")
_BRACKETS = re.compile(r"[\[\]]")
_LETTER = re.compile(r"[A-Za-z]")

DropReason = Literal["no_citation", "unknown_passage", "empty", "refusal_marker", "too_long"]


@dataclass(frozen=True, slots=True)
class CheckedSentence:
    text: str
    citations: tuple[int, ...]
    rejected: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Verdict:
    sentence: CheckedSentence | None
    reason: DropReason | None

    @property
    def kept(self) -> bool:
        return self.sentence is not None


def parse_citations(raw: str) -> list[int]:
    """Every number inside well-formed citation markers, in order, without repeats."""
    numbers: list[int] = []
    for match in CITATION.finditer(raw):
        for part in re.split(r"[,;]", match.group(1)):
            number = int(part.strip())
            if number not in numbers:
                numbers.append(number)
    return numbers


def strip_markers(raw: str) -> str:
    """The sentence as the reader sees it: no markers, no markdown, no stray brackets.

    Removing one marker can join the pieces around it into another ("[ [^2] 1]"), so markers
    are removed until none are left, and any bracket that survives goes too."""
    text = raw
    for _ in range(8):
        stripped = MALFORMED.sub(" ", CITATION.sub(" ", text))
        if stripped == text:
            break
        text = stripped
    text = _BRACKETS.sub(" ", text)
    text = _MARKDOWN_LEAD.sub("", text)
    text = _MARKDOWN_EMPHASIS.sub("", text)
    text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
    text = _SPACES.sub(" ", text).strip()
    return _EXTRA_STOP.sub(r"\1", text)


def check_sentence(raw: str, allowed: Collection[int]) -> Verdict:
    """Keep the sentence with its valid citations, or say why it was dropped."""
    if REFUSAL_MARKER in raw:
        return Verdict(None, "refusal_marker")
    text = strip_markers(raw)
    if not _LETTER.search(text):
        return Verdict(None, "empty")
    if len(text) > MAX_SENTENCE_CHARS:
        return Verdict(None, "too_long")
    cited = parse_citations(raw)
    valid = tuple(n for n in cited if n in allowed)
    rejected = tuple(n for n in cited if n not in allowed)
    if not cited:
        return Verdict(None, "no_citation")
    if not valid:
        return Verdict(None, "unknown_passage")
    return Verdict(CheckedSentence(text, valid, rejected), None)
