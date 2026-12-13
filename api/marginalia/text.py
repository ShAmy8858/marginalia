"""Small, pure text helpers shared by chunking, keyword search and the support locator."""

from __future__ import annotations

import re
from collections.abc import Iterator

WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?")
APPROX_TOKEN = re.compile(r"\w+|[^\w\s]")

# A sentence ends at . ! or ? (optionally followed by closing quotes or brackets), then
# whitespace. Abbreviations and initials are checked separately.
_SENTENCE_END = re.compile(r"[.!?]+[\"'”’)\]]*(?=\s)")
ABBREVIATIONS = frozenset(
    {
        "e.g",
        "i.e",
        "etc",
        "vs",
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "inc",
        "ltd",
        "co",
        "jr",
        "sr",
        "st",
        "no",
        "approx",
        "dept",
        "fig",
        "u.s",
        "u.k",
        "a.m",
        "p.m",
    }
)

STOPWORDS = frozenset(
    """a about above after again against all am an and any are as at be because been before
    being below between both but by can could did do does doing down during each few for from
    further had has have having he her here hers herself him himself his how i if in into is it
    its itself just me more most my myself no nor not now of off on once only or other our ours
    ourselves out over own same she should so some such than that the their theirs them
    themselves then there these they this those through to too under until up very was we were
    what when where which while who whom why will with would you your yours yourself
    yourselves get got may might must shall also via per""".split()  # noqa: SIM905
)


def approx_tokens(text: str) -> int:
    """Roughly the number of model tokens: words and punctuation marks counted separately."""
    return len(APPROX_TOKEN.findall(text))


def words(text: str) -> list[str]:
    return [match.group(0).lower().replace("’", "'") for match in WORD.finditer(text)]


def stem(word: str) -> str:
    """A light suffix stripper: enough to match 'policies' with 'policy' and 'requested' with
    'request'. Not a linguistic stemmer."""
    if len(word) <= 3 or word.isdigit():
        return word
    for suffix, replacement in (
        ("'s", ""),
        ("ies", "y"),
        ("sses", "ss"),
        ("ing", ""),
        ("ed", ""),
        ("es", ""),
        ("s", ""),
    ):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            if suffix == "s" and word.endswith("ss"):
                return word
            return word[: -len(suffix)] + replacement
    return word


def content_terms(text: str) -> list[str]:
    """Stemmed words with stopwords removed, in order."""
    return [stem(word) for word in words(text) if word not in STOPWORDS]


def _is_abbreviation(text: str, end: int) -> bool:
    start = end
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    token = text[start:end].rstrip(".!?").lower()
    if token in ABBREVIATIONS:
        return True
    # A single capital letter ("J. Smith") is an initial, not a sentence.
    return len(token) == 1 and token.isalpha()


def sentence_spans(text: str) -> Iterator[tuple[int, int]]:
    """Yield (start, end) of each sentence, trimmed of surrounding whitespace. A line break
    also ends a sentence: the cleaners put each paragraph, list item and row on its own line."""
    for line in re.finditer(r"[^\n]+", text):
        line_start, line_end = line.span()
        cursor = line_start
        for match in _SENTENCE_END.finditer(text, line_start, line_end):
            if _is_abbreviation(text, match.start() + 1):
                continue
            yield from _trimmed(text, cursor, match.end())
            cursor = match.end()
        if cursor < line_end:
            yield from _trimmed(text, cursor, line_end)


def _trimmed(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if end > start:
        yield start, end
