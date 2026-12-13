"""Text from an uploaded PDF, page by page, with honest errors for files Marginalia cannot read."""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from marginalia.ingest.document import Block, CleanDocument, assemble

log = logging.getLogger(__name__)

PDF_SIGNATURE = b"%PDF-"
# Fewer extracted characters than this per page means there is no real text layer.
MIN_CHARS_PER_PAGE = 40
MIN_TOTAL_CHARS = 200


class PdfProblem(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class PdfText:
    pages: list[str]
    page_count: int

    @property
    def skipped(self) -> int:
        return self.page_count - len(self.pages)


def looks_like_pdf(head: bytes) -> bool:
    return head.lstrip()[:5] == PDF_SIGNATURE


def _clean_page(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\x00", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    paragraphs = re.split(r"\n\s*\n", text)
    joined = [re.sub(r"\s*\n\s*", " ", paragraph).strip() for paragraph in paragraphs]
    return "\n\n".join(re.sub(r"[ \t]+", " ", p) for p in joined if p)


def extract_pages(data: bytes, max_pages: int) -> PdfText:
    if not looks_like_pdf(data[:1024]):
        raise PdfProblem("not_pdf", "This file is not a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfProblem(
                "encrypted",
                "This PDF is password protected. Remove the password and upload it again.",
            )
        page_count = len(reader.pages)
    except PdfProblem:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as error:
        raise PdfProblem("unreadable", "This PDF could not be read. It may be damaged.") from error
    if page_count == 0:
        raise PdfProblem("empty", "This PDF has no pages.")

    pages: list[str] = []
    for index in range(min(page_count, max_pages)):
        try:
            text = reader.pages[index].extract_text() or ""
        except Exception as error:  # pypdf raises many types on odd pages; skip the page
            log.warning(
                "pdf_page_unreadable", extra={"page": index + 1, "error": type(error).__name__}
            )
            text = ""
        pages.append(_clean_page(text))

    total = sum(len(page) for page in pages)
    if total < MIN_TOTAL_CHARS or total < MIN_CHARS_PER_PAGE * len(pages):
        raise PdfProblem(
            "no_text_layer",
            "This PDF looks scanned: its pages are images with no text layer to read. "
            "Try a PDF exported from a word processor.",
        )
    return PdfText(pages=pages, page_count=page_count)


def pdf_document(filename: str, pdf: PdfText) -> CleanDocument:
    blocks: list[Block] = []
    for number, text in enumerate(pdf.pages, start=1):
        if not text:
            continue
        blocks.append(Block("heading", f"Page {number}", level=2, page=number))
        blocks.extend(Block("text", paragraph, page=number) for paragraph in text.split("\n\n"))
    return assemble(filename, blocks)
