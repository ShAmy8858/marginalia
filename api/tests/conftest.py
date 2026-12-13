from __future__ import annotations

import asyncio
import json
import zlib
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from marginalia.container import Services, build_services
from marginalia.core.config import Settings
from marginalia.embed.hash_embedder import HashEmbedder
from marginalia.handoff.email import EmailSender
from marginalia.ingest.handbook import SOURCE, folder_pages
from marginalia.ingest.pipeline import ingest_documents
from marginalia.llm.base import LLMProvider
from marginalia.llm.fake import ExtractiveFakeLLM
from marginalia.main import create_app
from marginalia.store.memory import MemoryStore
from marginalia.store.types import ChunkRow, CorpusRun, DocumentRow

FIXTURES = Path(__file__).parent / "fixtures"
HANDBOOK_FIXTURE = FIXTURES / "handbook"
ADMIN_TOKEN = "admin-token-for-tests-0123456789"
MAINTENANCE_TOKEN = "maintenance-token-for-tests-0123456789"
# The hashed bag-of-words embedder scores lower than the real model; this threshold separates
# fixture questions from unrelated ones under it (see test_retriever).
HASH_MIN_SIMILARITY = 0.25


def pytest_asyncio_loop_factories(config: pytest.Config, item: pytest.Item) -> dict[str, Any]:
    # psycopg's async mode cannot use the Proactor loop that Windows defaults to; the selector
    # loop is the default elsewhere anyway.
    return {"selector": asyncio.SelectorEventLoop}


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def clock() -> Clock:
    return Clock()


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "database_url": None,
        "embedder": "hash",
        "llm_provider": "fake",
        "min_similarity": HASH_MIN_SIMILARITY,
        "admin_token": SecretStr(ADMIN_TOKEN),
        "maintenance_token": SecretStr(MAINTENANCE_TOKEN),
        "public_web_url": "https://marginalia.test",
        "web_origins": "https://marginalia.test",
        "handoff_to": "people-team@marginalia.test",
        "ask_per_minute": 100,
        "ask_per_day": 1000,
        "upload_per_hour": 100,
        "handoff_per_hour": 100,
        "read_per_minute": 1000,
        "llm_daily_call_limit": 10_000,
    }
    values.update(overrides)
    # Ignore any local .env. pydantic-settings accepts _env_file at runtime; its generated
    # __init__ signature does not list it.
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def settings() -> Settings:
    return make_settings()


_fixture_rows: dict[str, tuple[list[tuple[DocumentRow, list[ChunkRow]]], CorpusRun]] = {}


async def fixture_store() -> MemoryStore:
    """A fresh store holding the four fixture pages. They are chunked and embedded once per
    test run; each call copies the rows into a new store."""
    if not _fixture_rows:
        base = MemoryStore()
        await ingest_documents(
            base,
            HashEmbedder(),
            folder_pages(HANDBOOK_FIXTURE),
            source=SOURCE,
            ref="fixture",
            sections=["finance", "people-group", "total-rewards"],
        )
        chunks = list(base._chunks.values())  # pyright: ignore[reportPrivateUsage]
        documents = [
            (doc, [c for c in chunks if c.document_id == doc.id])
            for doc in base._documents.values()  # pyright: ignore[reportPrivateUsage]
        ]
        run = await base.latest_corpus_run()
        assert run is not None
        _fixture_rows["handbook"] = (documents, run)
    documents, run = _fixture_rows["handbook"]
    store = MemoryStore()
    for doc, chunks in documents:
        await store.write_document(doc, chunks)
    await store.record_corpus_run(run)
    return store


@pytest.fixture
async def store() -> MemoryStore:
    return await fixture_store()


ServicesFactory = Callable[..., Services]


@pytest.fixture
async def make_services(settings: Settings, store: MemoryStore) -> AsyncIterator[ServicesFactory]:
    built: list[Services] = []

    def _make(
        *,
        llm: LLMProvider | None = None,
        sender: EmailSender | None = None,
        settings_: Settings | None = None,
    ) -> Services:
        services = build_services(
            settings_ or settings,
            store=store,
            embedder=HashEmbedder(),
            llm=llm or ExtractiveFakeLLM(),
            sender=sender,
        )
        built.append(services)
        return services

    yield _make
    for services in built:
        await services.close()


@pytest.fixture
def make_client() -> Iterator[Callable[[Services], httpx.AsyncClient]]:
    clients: list[httpx.AsyncClient] = []

    def _make(services: Services) -> httpx.AsyncClient:
        app = create_app(services.settings, services)
        # ASGITransport does not run the lifespan, so attach the services the way it would.
        app.state.services = services
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://api.test"
        )
        clients.append(client)
        return client

    yield _make


@pytest.fixture
async def client(
    make_services: ServicesFactory, make_client: Callable[[Services], httpx.AsyncClient]
) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(make_services()) as client:
        yield client


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.strip().split("\n\n"):
        name, data = "", ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data += line.removeprefix("data: ")
        if name:
            events.append((name, json.loads(data)))
    return events


def _pdf_string(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[list[str]], *, compress: bool = True) -> bytes:
    """A small valid PDF with a real text layer: one list of lines per page."""
    objects: list[bytes] = []
    page_ids = [4 + index * 2 for index in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for index, lines in enumerate(pages):
        content_id = page_ids[index] + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode()
        )
        stream = "BT /F1 11 Tf 14 TL 72 720 Td " + " ".join(
            f"({_pdf_string(line)}) Tj T*" for line in lines
        )
        raw = (stream + " ET").encode("latin-1")
        if compress:
            data = zlib.compress(raw)
            head = f"<< /Length {len(data)} /Filter /FlateDecode >>".encode()
        else:
            data = raw
            head = f"<< /Length {len(data)} >>".encode()
        objects.append(head + b"\nstream\n" + data + b"\nendstream")

    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


POLICY_PDF_PAGES = [
    [
        "Northwind Remote Work Policy",
        "Employees may work remotely up to three days each week.",
        "Remote days must be agreed with your manager one week in advance.",
        "The company pays a home office stipend of 400 euros once a year.",
    ],
    [
        "Equipment",
        "Laptops are replaced every four years by the IT service desk.",
        "Lost equipment must be reported to security within 24 hours.",
    ],
]
