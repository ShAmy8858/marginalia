"""A cleaned document: plain text with each heading and paragraph on its own line, and the
position of every block, so a chunk can be placed back in its page."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

BlockKind = Literal["heading", "text"]


@dataclass(frozen=True, slots=True)
class Block:
    kind: BlockKind
    text: str
    level: int = 0
    page: int | None = None
    anchor: str | None = None


@dataclass(frozen=True, slots=True)
class PlacedBlock:
    block: Block
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class CleanDocument:
    title: str
    body: str
    blocks: tuple[PlacedBlock, ...] = field(default_factory=tuple)


def assemble(title: str, blocks: list[Block]) -> CleanDocument:
    """Join blocks with blank lines and record where each one sits in the joined text."""
    parts: list[str] = []
    placed: list[PlacedBlock] = []
    cursor = 0
    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        if parts:
            parts.append("\n\n")
            cursor += 2
        parts.append(text)
        placed.append(
            PlacedBlock(
                Block(block.kind, text, block.level, block.page, block.anchor),
                cursor,
                cursor + len(text),
            )
        )
        cursor += len(text)
    return CleanDocument(title=title, body="".join(parts), blocks=tuple(placed))
