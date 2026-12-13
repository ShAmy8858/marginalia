"""Finds the words in a passage that an answer sentence drew on, for the highlighter stroke.

Lexical, not semantic: the passage sentence that shares the most distinctive words with the
answer sentence is chosen, and the runs of shared words inside it become the highlighted spans.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from marginalia.text import STOPWORDS, WORD, content_terms, sentence_spans, stem

MAX_GAP = 3
MAX_SPANS = 4


@dataclass(frozen=True, slots=True)
class _Token:
    start: int
    end: int
    term: str
    is_stopword: bool


def _weight(term: str) -> float:
    if term.isdigit():
        return 2.0
    return 1.0 + min(len(term), 12) / 6.0


def _tokens(text: str, start: int, end: int) -> list[_Token]:
    tokens: list[_Token] = []
    for match in WORD.finditer(text, start, end):
        word = match.group(0).lower()
        tokens.append(_Token(match.start(), match.end(), stem(word), word in STOPWORDS))
    return tokens


def support_ratio(sentence: str, passage: str) -> float:
    """Share of the sentence's content words that appear in the passage (0 to 1)."""
    wanted = set(content_terms(sentence))
    if not wanted:
        return 0.0
    present = set(content_terms(passage))
    return len(wanted & present) / len(wanted)


def support_spans(sentence: str, passage: str) -> list[tuple[int, int]]:
    """Character spans in the passage to highlight, best supporting sentence first."""
    wanted = set(content_terms(sentence))
    if not wanted:
        return []

    best_score, best_tokens = 0.0, list[_Token]()
    for start, end in sentence_spans(passage):
        tokens = _tokens(passage, start, end)
        matched = {t.term for t in tokens if not t.is_stopword and t.term in wanted}
        if not matched:
            continue
        score = sum(_weight(term) for term in matched) / math.sqrt(max(len(tokens), 4))
        if score > best_score:
            best_score, best_tokens = score, tokens
    if not best_tokens:
        return []

    spans: list[tuple[int, int]] = []
    run_start: int | None = None
    run_end = 0
    gap = 0
    run_weight = 0.0
    for token in best_tokens:
        hit = not token.is_stopword and token.term in wanted
        if hit:
            if run_start is None:
                run_start, run_weight = token.start, 0.0
            run_end = token.end
            run_weight += _weight(token.term)
            gap = 0
        elif run_start is not None:
            gap += 1
            if gap > MAX_GAP:
                if run_weight >= 2.0:
                    spans.append((run_start, run_end))
                run_start, gap = None, 0
    if run_start is not None and run_weight >= 2.0:
        spans.append((run_start, run_end))
    return spans[:MAX_SPANS]
