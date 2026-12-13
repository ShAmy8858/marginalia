"""Loads GitLab Handbook pages from section archives at a pinned commit."""

from __future__ import annotations

import logging
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import httpx

from marginalia.ingest.document import CleanDocument
from marginalia.ingest.markdown import clean_markdown, handbook_url

log = logging.getLogger(__name__)

SOURCE = "handbook"
LICENCE = "CC BY-SA 4.0"
LICENCE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
CORPUS_NAME = "GitLab Handbook"
CORPUS_URL = "https://handbook.gitlab.com/handbook/"
ATTRIBUTION = "© GitLab B.V. and contributors"
GITLAB_API = "https://gitlab.com/api/v4"
MAX_PAGE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class SourceDocument:
    source: str
    path: str
    title: str
    url: str
    section: str
    licence: str
    doc: CleanDocument


def archive_path(cache_dir: Path, ref: str, section: str) -> Path:
    return cache_dir / f"handbook-{ref[:12]}-{section}.tar.gz"


def download_section(
    project: str, ref: str, section: str, cache_dir: Path, *, timeout: float = 180.0
) -> Path:
    """Fetches content/handbook/<section> as a tar.gz once; later runs reuse the file."""
    target = archive_path(cache_dir, ref, section)
    if target.exists() and target.stat().st_size > 0:
        return target
    cache_dir.mkdir(parents=True, exist_ok=True)
    url = f"{GITLAB_API}/projects/{quote(project, safe='')}/repository/archive.tar.gz"
    params = {"sha": ref, "path": f"content/handbook/{section}"}
    partial = target.with_suffix(".part")
    with httpx.stream("GET", url, params=params, timeout=timeout, follow_redirects=True) as reply:
        reply.raise_for_status()
        with partial.open("wb") as file:
            for chunk in reply.iter_bytes():
                file.write(chunk)
    partial.replace(target)
    log.info(
        "handbook_section_downloaded", extra={"section": section, "bytes": target.stat().st_size}
    )
    return target


def iter_pages(archive: Path, section: str) -> Iterator[SourceDocument]:
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if not member.isfile() or not member.name.endswith(".md"):
                continue
            if member.size > MAX_PAGE_BYTES:
                log.warning("handbook_page_skipped_size", extra={"page": member.name})
                continue
            marker = member.name.find("content/handbook/")
            if marker < 0:
                continue
            path = member.name[marker:]
            extracted = tar.extractfile(member)
            if extracted is None:
                continue
            page = page_document(path, extracted.read().decode("utf-8", errors="replace"), section)
            if page is not None:
                yield page


def page_document(path: str, source: str, section: str) -> SourceDocument | None:
    """One handbook page, by its repository path (content/handbook/...), or None if empty."""
    fallback = Path(path).parent.name if path.endswith("_index.md") else Path(path).stem
    doc = clean_markdown(source, fallback.replace("-", " ").capitalize())
    if not doc.body:
        return None
    return SourceDocument(
        source=SOURCE,
        path=path,
        title=doc.title,
        url=handbook_url(path),
        section=section,
        licence=LICENCE,
        doc=doc,
    )


def folder_pages(folder: Path) -> list[SourceDocument]:
    """Pages from a local copy laid out like content/handbook/: section/.../page.md. Files at
    the top level are notes (such as an attribution file) and are skipped."""
    pages: list[SourceDocument] = []
    for file in sorted(folder.rglob("*.md")):
        relative = file.relative_to(folder).as_posix()
        if "/" not in relative:
            continue
        page = page_document(
            f"content/handbook/{relative}",
            file.read_text(encoding="utf-8"),
            relative.split("/", 1)[0],
        )
        if page is not None:
            pages.append(page)
    return pages
