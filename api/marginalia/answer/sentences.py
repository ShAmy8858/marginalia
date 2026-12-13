"""Splits streamed model text into complete sentences. A sentence is released only when the
text after it proves it has ended, so its citation markers are always attached to it."""

from __future__ import annotations

import re
from dataclasses import dataclass

from marginalia.text import ABBREVIATIONS

_CITATIONS = r"(?:[ \t]*\[[^\[\]\n]{0,16}\])*"
# End punctuation, closing quotes or brackets, citation markers, then whitespace and more text.
# The next sentence must start with something other than "[": a bracket right after a full
# stop is this sentence's citation still arriving.
_END = re.compile(r"[.!?]+[\"'”’)]*(" + _CITATIONS + r")([ \t]*\n[ \t\n]*|[ \t]+)(?=[^\s\[])")
_LINE_BREAK = re.compile(r"[ \t]*\n[ \t\n]*(?=\S)")


@dataclass(frozen=True, slots=True)
class RawSentence:
    text: str
    paragraph: int


def _is_abbreviation(text: str, dot: int) -> bool:
    start = dot
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    token = text[start : dot + 1].rstrip(".").lower()
    return token in ABBREVIATIONS or (len(token) == 1 and token.isalpha())


class SentenceStream:
    def __init__(self) -> None:
        self._buffer = ""
        self._paragraph = 0

    def feed(self, text: str) -> list[RawSentence]:
        self._buffer += text
        sentences: list[RawSentence] = []
        while True:
            boundary = self._next_boundary()
            if boundary is None:
                return sentences
            cut, resume, gap = boundary
            sentence = self._buffer[:cut].strip()
            if sentence:
                sentences.append(RawSentence(sentence, self._paragraph))
            if gap.count("\n") >= 2:
                self._paragraph += 1
            self._buffer = self._buffer[resume:]

    def close(self) -> list[RawSentence]:
        rest = self._buffer.strip()
        self._buffer = ""
        return [RawSentence(rest, self._paragraph)] if rest else []

    def _next_boundary(self) -> tuple[int, int, str] | None:
        end = _END.search(self._buffer)
        while end is not None and _is_abbreviation(self._buffer, end.start()):
            end = _END.search(self._buffer, end.end())
        line = _LINE_BREAK.search(self._buffer)
        candidates: list[tuple[int, int, str]] = []
        if end is not None:
            candidates.append((end.end(1), end.end(), end.group(2)))
        if line is not None and self._buffer[: line.start()].strip():
            candidates.append((line.start(), line.end(), line.group(0)))
        if not candidates:
            return None
        return min(candidates, key=lambda candidate: candidate[0])
