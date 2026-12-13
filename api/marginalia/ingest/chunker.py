"""Heading-aware chunking. A chunk never crosses a heading; inside a section, sentences are
packed into windows of about 400 tokens that overlap by about 60. Every chunk keeps its heading
path and its character offsets in the cleaned document, so it can be shown inside its page."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from marginalia.ingest.document import CleanDocument, PlacedBlock
from marginalia.text import APPROX_TOKEN, approx_tokens, sentence_spans

TARGET_TOKENS = 400
OVERLAP_TOKENS = 60
MIN_TOKENS = 4


@dataclass(frozen=True, slots=True)
class ChunkDraft:
    ordinal: int
    heading_path: tuple[str, ...]
    anchor: str | None
    text: str
    char_start: int
    char_end: int
    token_count: int
    page: int | None = None

    def embedding_text(self) -> str:
        return " › ".join(self.heading_path) + "\n\n" + self.text

    def content_hash(self, model: str) -> str:
        payload = "\n".join((model, " › ".join(self.heading_path), self.text))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class _Unit:
    start: int
    end: int
    tokens: int
    page: int | None


@dataclass(frozen=True, slots=True)
class _Heading:
    level: int
    text: str
    anchor: str | None


def _split_long(body: str, start: int, end: int, limit: int, page: int | None) -> list[_Unit]:
    """A sentence longer than a whole window is cut at token boundaries."""
    units: list[_Unit] = []
    piece_start = start
    count = 0
    last_end = start
    for match in APPROX_TOKEN.finditer(body, start, end):
        if count == limit:
            units.append(_Unit(piece_start, last_end, count, page))
            piece_start, count = match.start(), 0
        count += 1
        last_end = match.end()
    if count:
        units.append(_Unit(piece_start, last_end, count, page))
    return units


def _units(body: str, blocks: list[PlacedBlock], target: int) -> list[_Unit]:
    units: list[_Unit] = []
    for placed in blocks:
        segment = body[placed.start : placed.end]
        for start, end in sentence_spans(segment):
            absolute_start, absolute_end = placed.start + start, placed.start + end
            tokens = approx_tokens(body[absolute_start:absolute_end])
            if tokens > target:
                units.extend(
                    _split_long(body, absolute_start, absolute_end, target, placed.block.page)
                )
            elif tokens:
                units.append(_Unit(absolute_start, absolute_end, tokens, placed.block.page))
    return units


def _windows(units: list[_Unit], target: int, overlap: int) -> list[list[_Unit]]:
    windows: list[list[_Unit]] = []
    window: list[_Unit] = []
    tokens = 0
    for unit in units:
        if window and tokens + unit.tokens > target:
            windows.append(window)
            tail: list[_Unit] = []
            tail_tokens = 0
            for previous in reversed(window[1:]):
                if tail_tokens + previous.tokens > overlap:
                    break
                tail.insert(0, previous)
                tail_tokens += previous.tokens
            window, tokens = tail, tail_tokens
            if tokens + unit.tokens > target:
                window, tokens = [], 0
        window.append(unit)
        tokens += unit.tokens
    if window:
        windows.append(window)
    return windows


def chunk_document(
    doc: CleanDocument,
    *,
    target_tokens: int = TARGET_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
    min_tokens: int = MIN_TOKENS,
) -> list[ChunkDraft]:
    chunks: list[ChunkDraft] = []
    stack: list[_Heading] = []
    section: list[PlacedBlock] = []

    def emit_section() -> None:
        if not section:
            return
        path = (doc.title, *(heading.text for heading in stack))
        anchor = stack[-1].anchor if stack else None
        units = _units(doc.body, section, target_tokens)
        for window in _windows(units, target_tokens, overlap_tokens):
            count = sum(unit.tokens for unit in window)
            if count < min_tokens:
                continue
            start, end = window[0].start, window[-1].end
            chunks.append(
                ChunkDraft(
                    ordinal=len(chunks),
                    heading_path=path,
                    anchor=anchor,
                    text=doc.body[start:end],
                    char_start=start,
                    char_end=end,
                    token_count=count,
                    page=window[0].page,
                )
            )
        section.clear()

    for placed in doc.blocks:
        block = placed.block
        if block.kind == "heading":
            emit_section()
            while stack and stack[-1].level >= block.level:
                stack.pop()
            stack.append(_Heading(block.level, block.text, block.anchor))
        else:
            section.append(placed)
    emit_section()
    return chunks
