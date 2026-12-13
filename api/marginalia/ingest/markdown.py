"""Turns a Hugo handbook page into a CleanDocument: front matter, shortcodes, HTML, links and
code removed; headings, paragraphs, list items and table rows kept as separate blocks."""

from __future__ import annotations

import html
import re

from marginalia.ingest.document import Block, CleanDocument, assemble

_FRONT_MATTER = re.compile(r"\A(?:---\s*\n(.*?)\n---|\+\+\+\s*\n(.*?)\n\+\+\+)\s*(?:\n|\Z)", re.S)
_FM_TITLE = re.compile(r"""^title\s*[:=]\s*(?P<q>["']?)(?P<title>.+?)(?P=q)\s*$""", re.M)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_FENCE = re.compile(r"^\s*(```|~~~)")
_SHORTCODE = re.compile(r"\{\{[<%].*?[%>]\}\}", re.S)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_HEADING_ID = re.compile(r"\s*\{#([\w-]+)\}\s*$")
_KRAMDOWN_ATTR = re.compile(r"\{:[^}]*\}")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\((?:[^()]|\([^)]*\))*\)")
_REF_LINK = re.compile(r"\[([^\]]+)\]\[[^\]]*\]")
_LINK_DEFINITION = re.compile(r"^\s*\[[^\]]+\]:\s+\S+.*$")
_FOOTNOTE = re.compile(r"\[\^[^\]]+\]")
_AUTOLINK = re.compile(r"<(https?://[^>]+)>")
_BREAK = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_STRONG = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_EMPHASIS_STAR = re.compile(r"(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])")
_EMPHASIS_UNDERSCORE = re.compile(r"(?<![\w_])_(?=\S)([^_]+?)(?<=\S)_(?![\w_])")
_INLINE_CODE = re.compile(r"`([^`]*)`")
_SPACES = re.compile(r"[ \t ]+")
_SLUG_DROP = re.compile(r"[^\w\- ]+")

HANDBOOK_SITE = "https://handbook.gitlab.com"


def handbook_url(path: str) -> str:
    """content/handbook/a/b/_index.md -> https://handbook.gitlab.com/handbook/a/b/"""
    relative = path.split("content/", 1)[-1]
    relative = re.sub(r"(?:/_index|/index)?\.md$", "", relative)
    return f"{HANDBOOK_SITE}/{relative.strip('/')}/"


def heading_slug(text: str) -> str:
    """Hugo's default heading id: lower case, punctuation removed, spaces to hyphens."""
    return _SLUG_DROP.sub("", text.lower()).strip().replace(" ", "-")


def inline(text: str) -> str:
    text = html.unescape(text)
    text = _SHORTCODE.sub(" ", text)
    text = _IMAGE.sub(" ", text)
    text = _LINK.sub(r"\1", text)
    text = _REF_LINK.sub(r"\1", text)
    text = _FOOTNOTE.sub("", text)
    text = _AUTOLINK.sub(r"\1", text)
    text = _BREAK.sub(" ", text)
    text = _TAG.sub("", text)
    text = _KRAMDOWN_ATTR.sub("", text)
    text = _STRONG.sub(r"\2", text)
    text = _EMPHASIS_STAR.sub(r"\1", text)
    text = _EMPHASIS_UNDERSCORE.sub(r"\1", text)
    text = _INLINE_CODE.sub(r"\1", text)
    return _SPACES.sub(" ", text).strip()


def _table_cells(line: str) -> list[str]:
    inner = line.strip().strip("|")
    return [inline(cell) for cell in re.split(r"(?<!\\)\|", inner)]


def _table_rows(lines: list[str]) -> list[str]:
    """Each body row becomes 'Header: value; Header: value' so it reads as a sentence."""
    if len(lines) >= 2 and _TABLE_SEPARATOR.match(lines[1]):
        header, body = _table_cells(lines[0]), lines[2:]
    else:
        header, body = [], lines
    rows: list[str] = []
    for line in body:
        cells = _table_cells(line)
        pairs = [
            f"{header[i]}: {cell}" if i < len(header) and header[i] else cell
            for i, cell in enumerate(cells)
            if cell
        ]
        if pairs:
            rows.append("; ".join(pairs))
    return rows


def front_matter_title(source: str) -> tuple[str | None, str]:
    match = _FRONT_MATTER.match(source)
    if not match:
        return None, source
    meta = match.group(1) or match.group(2) or ""
    title_match = _FM_TITLE.search(meta)
    title = inline(title_match.group("title")) if title_match else None
    return title, source[match.end() :]


def clean_markdown(source: str, fallback_title: str) -> CleanDocument:
    title, body = front_matter_title(source.replace("\r\n", "\n"))
    body = _HTML_COMMENT.sub("", body)

    blocks: list[Block] = []
    paragraph: list[str] = []
    table: list[str] = []
    in_fence = False

    def flush_paragraph() -> None:
        if paragraph:
            text = inline(" ".join(paragraph))
            if text:
                blocks.append(Block("text", text))
            paragraph.clear()

    def flush_table() -> None:
        if table:
            blocks.extend(Block("text", row) for row in _table_rows(table))
            table.clear()

    for raw in body.split("\n"):
        if _FENCE.match(raw):
            flush_paragraph()
            flush_table()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = raw.rstrip()
        if _TABLE_ROW.match(line):
            flush_paragraph()
            table.append(line)
            continue
        flush_table()
        if not line.strip() or _LINK_DEFINITION.match(line):
            flush_paragraph()
            continue
        stripped = re.sub(r"^\s*(?:>\s?)+", "", line)
        heading = _HEADING.match(stripped)
        if heading:
            flush_paragraph()
            raw_text = heading.group(2)
            explicit = _HEADING_ID.search(raw_text)
            text = inline(_HEADING_ID.sub("", raw_text))
            if text:
                anchor = explicit.group(1) if explicit else heading_slug(text)
                blocks.append(Block("heading", text, level=len(heading.group(1)), anchor=anchor))
            continue
        if _LIST_ITEM.match(stripped):
            flush_paragraph()
            paragraph.append(_LIST_ITEM.sub("", stripped))
            continue
        if re.fullmatch(r"\s*(</?(details|summary|div|p|span)[^>]*>\s*)+", stripped):
            flush_paragraph()
            continue
        if re.match(r"\s*<summary>", stripped):
            flush_paragraph()
            summary = inline(stripped)
            if summary:
                blocks.append(Block("text", summary))
            continue
        paragraph.append(stripped.strip())
    flush_paragraph()
    flush_table()

    if title is None:
        first_h1 = next((b.text for b in blocks if b.kind == "heading" and b.level == 1), None)
        title = first_h1 or fallback_title
    # The page title is the root of every heading path; an H1 repeating it adds nothing.
    blocks = [b for b in blocks if not (b.kind == "heading" and b.level == 1 and b.text == title)]
    return assemble(title, blocks)
