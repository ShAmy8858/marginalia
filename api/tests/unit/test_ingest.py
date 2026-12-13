from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest

from marginalia.embed.hash_embedder import HashEmbedder
from marginalia.ingest.chunker import TARGET_TOKENS, chunk_document
from marginalia.ingest.handbook import SOURCE, folder_pages, page_document
from marginalia.ingest.markdown import clean_markdown, handbook_url, heading_slug
from marginalia.ingest.pdf import PdfProblem, extract_pages, pdf_document
from marginalia.ingest.pipeline import ingest_documents
from marginalia.store.memory import MemoryStore
from marginalia.text import approx_tokens
from tests.conftest import HANDBOOK_FIXTURE, POLICY_PDF_PAGES, make_pdf

PAGE = """---
title: "Paid Time Off"
description: Ignore me
---

# Paid Time Off

{{< alert >}}
## Taking leave {#taking-leave}

Tell your **manager** in [Slack](https://slack.com) and see the [policy](/handbook/pto/).
<!-- a comment -->
<br/>Use `PTO by Deel` to *record* it.[^1]

```shell
rm -rf /
```

| Country | Days |
|---------|------|
| Ireland | 20 |
| Japan | 10 |

### Public holidays

- [x] Observe local holidays
- Swap them if needed

[^1]: Footnote text.
"""


def test_markdown_becomes_clean_blocks() -> None:
    doc = clean_markdown(PAGE, "fallback")
    assert doc.title == "Paid Time Off"
    texts = [block.block.text for block in doc.blocks]
    assert "Paid Time Off" not in texts  # the H1 that repeats the title is dropped
    assert "Taking leave" in texts
    assert "Tell your manager in Slack and see the policy." in texts
    assert "Use PTO by Deel to record it." in texts
    assert "Country: Ireland; Days: 20" in texts
    assert "Country: Japan; Days: 10" in texts
    assert "Observe local holidays" in texts
    assert not any("rm -rf" in text or "{{" in text or "<" in text for text in texts)


def test_headings_keep_hugo_anchors() -> None:
    doc = clean_markdown(PAGE, "fallback")
    headings = {b.block.text: b.block.anchor for b in doc.blocks if b.block.kind == "heading"}
    assert headings["Taking leave"] == "taking-leave"
    assert headings["Public holidays"] == "public-holidays"
    assert heading_slug("Managers: Who should I pick?") == "managers-who-should-i-pick"


def test_block_offsets_index_the_body() -> None:
    doc = clean_markdown(PAGE, "fallback")
    for placed in doc.blocks:
        assert doc.body[placed.start : placed.end] == placed.block.text


@pytest.mark.parametrize(
    ("path", "url"),
    [
        (
            "content/handbook/total-rewards/benefits/modern-health.md",
            "https://handbook.gitlab.com/handbook/total-rewards/benefits/modern-health/",
        ),
        (
            "content/handbook/finance/travel/_index.md",
            "https://handbook.gitlab.com/handbook/finance/travel/",
        ),
    ],
)
def test_handbook_urls(path: str, url: str) -> None:
    assert handbook_url(path) == url


def test_page_without_front_matter_title_uses_its_folder_name() -> None:
    page = page_document("content/handbook/finance/travel/_index.md", "Some text.", "finance")
    assert page is not None
    assert page.title == "Travel"
    assert page_document("content/handbook/x/empty.md", "---\ntitle: X\n---\n", "x") is None


def test_fixture_pages_load() -> None:
    pages = folder_pages(HANDBOOK_FIXTURE)
    assert len(pages) == 4  # ATTRIBUTION.md at the top level is skipped
    assert {page.section for page in pages} == {"finance", "people-group", "total-rewards"}


@pytest.fixture(scope="module")
def fixture_chunks() -> list[tuple[str, list]]:  # type: ignore[type-arg]
    return [(page.doc.body, chunk_document(page.doc)) for page in folder_pages(HANDBOOK_FIXTURE)]


def test_chunk_text_is_exactly_its_slice_of_the_page(fixture_chunks: list) -> None:  # type: ignore[type-arg]
    for body, chunks in fixture_chunks:
        assert chunks
        for chunk in chunks:
            assert body[chunk.char_start : chunk.char_end] == chunk.text


def test_chunks_stay_inside_one_section(fixture_chunks: list) -> None:  # type: ignore[type-arg]
    page = clean_markdown(PAGE, "fallback")
    headings = [b for b in page.blocks if b.block.kind == "heading"]
    for chunk in chunk_document(page):
        inside = [h for h in headings if chunk.char_start < h.start < chunk.char_end]
        assert not inside, f"{chunk.heading_path} crosses {inside}"
    for _, chunks in fixture_chunks:
        for chunk in chunks:
            assert chunk.token_count <= TARGET_TOKENS + 60


def test_heading_path_starts_with_the_page_title(fixture_chunks: list) -> None:  # type: ignore[type-arg]
    page = clean_markdown(PAGE, "fallback")
    paths = [chunk.heading_path for chunk in chunk_document(page)]
    assert ("Paid Time Off", "Taking leave") in paths
    assert ("Paid Time Off", "Taking leave", "Public holidays") in paths


def test_long_sections_are_windowed_with_overlap() -> None:
    sentences = " ".join(f"Sentence number {i} talks about leave policy rules." for i in range(300))
    doc = clean_markdown(f"---\ntitle: Long\n---\n\n## Rules\n\n{sentences}\n", "x")
    chunks = chunk_document(doc)
    assert len(chunks) > 3
    for first, second in pairwise(chunks):
        assert second.char_start < first.char_end, "neighbouring windows overlap"
        assert approx_tokens(first.text) <= TARGET_TOKENS + 60


def test_content_hash_depends_on_model_and_heading() -> None:
    page = clean_markdown(PAGE, "fallback")
    chunk = chunk_document(page)[0]
    assert chunk.content_hash("a") == chunk.content_hash("a")
    assert chunk.content_hash("a") != chunk.content_hash("b")
    assert chunk.embedding_text().startswith(" › ".join(chunk.heading_path))


async def test_reingest_reuses_embeddings_and_prunes_removed_pages(tmp_path: Path) -> None:
    store = MemoryStore()
    pages = folder_pages(HANDBOOK_FIXTURE)
    first = await ingest_documents(
        store, HashEmbedder(), pages, source=SOURCE, ref="a", sections=["x"]
    )
    assert first.embedded == first.chunks > 0
    second = await ingest_documents(
        store, HashEmbedder(), pages[:2], source=SOURCE, ref="b", sections=["x"]
    )
    assert second.embedded == 0
    assert second.pruned == 2
    documents, passages = await store.corpus_counts()
    assert documents == 2
    assert passages == second.chunks

    store.save_snapshot(tmp_path)
    loaded = MemoryStore.load_snapshot(tmp_path)
    assert await loaded.corpus_counts() == (documents, passages)
    run = await loaded.latest_corpus_run()
    assert run is not None and run.ref == "b"


def test_pdf_pages_become_page_sections() -> None:
    pdf = extract_pages(make_pdf(POLICY_PDF_PAGES), max_pages=50)
    assert pdf.page_count == 2
    doc = pdf_document("policy.pdf", pdf)
    chunks = chunk_document(doc)
    assert [c.page for c in chunks] == [1, 2]
    assert chunks[0].heading_path == ("policy.pdf", "Page 1")
    assert "three days each week" in chunks[0].text


def test_pdf_page_limit_reads_only_the_first_pages() -> None:
    pdf = extract_pages(make_pdf(POLICY_PDF_PAGES), max_pages=1)
    assert pdf.page_count == 2
    assert len(pdf.pages) == 1
    assert pdf.skipped == 1


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"PK\x03\x04 a zip file", "not_pdf"),
        (b"%PDF-1.7\nnot really a pdf", "unreadable"),
        (make_pdf([[], []]), "no_text_layer"),
    ],
)
def test_pdf_problems_are_named(data: bytes, code: str) -> None:
    with pytest.raises(PdfProblem) as problem:
        extract_pages(data, max_pages=10)
    assert problem.value.code == code
    assert problem.value.message.endswith(".")
