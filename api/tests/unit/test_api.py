"""The HTTP surface, through the real app with in-memory services."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from marginalia.container import Services
from marginalia.handoff.email import MemorySender
from marginalia.llm.fake import ScriptedLLM
from tests.conftest import (
    ADMIN_TOKEN,
    MAINTENANCE_TOKEN,
    POLICY_PDF_PAGES,
    ServicesFactory,
    make_pdf,
    make_settings,
    parse_sse,
)

ClientFactory = Callable[[Services], httpx.AsyncClient]
ANSWERABLE = "How many therapy sessions does Modern Health include each year?"


async def _ask(client: httpx.AsyncClient, **body: Any) -> list[tuple[str, dict[str, Any]]]:
    headers = body.pop("headers", {})
    response = await client.post("/v1/ask", json=body, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return parse_sse(response.text)


def _data(events: list[tuple[str, dict[str, Any]]], name: str) -> list[dict[str, Any]]:
    return [data for event, data in events if event == name]


async def test_health_and_readiness(client: httpx.AsyncClient) -> None:
    assert (await client.get("/healthz")).json() == {"status": "ok"}
    ready = (await client.get("/readyz")).json()
    assert ready["status"] == "ok"
    assert ready["documents"] == 4
    assert ready["store"] == "memory"


async def test_corpus_names_its_source_and_licence(client: httpx.AsyncClient) -> None:
    corpus = (await client.get("/v1/corpus")).json()
    assert corpus["name"] == "GitLab Handbook"
    assert corpus["licence"] == "CC BY-SA 4.0"
    assert corpus["documents"] == 4
    assert corpus["sections"] == ["finance", "people-group", "total-rewards"]
    assert corpus["ref"] == "fixture"


async def test_ask_streams_cited_sentences_only(client: httpx.AsyncClient) -> None:
    events = await _ask(client, question=ANSWERABLE)
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert names.index("note") < names.index("sentence")
    sentences = _data(events, "sentence")
    assert len(sentences) == 2
    assert all(s["citations"] for s in sentences)
    assert all("never be shown" not in s["text"] for s in sentences)
    assert _data(events, "dropped") == [{"count": 1}]


async def test_cited_passage_opens_with_context(client: httpx.AsyncClient) -> None:
    events = await _ask(client, question=ANSWERABLE)
    note = _data(events, "note")[0]
    passage = (await client.get(f"/v1/passages/{note['passageId']}")).json()
    assert passage["source"] == "handbook"
    assert passage["headingPath"] == note["headingPath"]
    assert passage["url"] == note["url"]
    assert passage["licence"] == "CC BY-SA 4.0"
    assert passage["text"]
    assert isinstance(passage["before"], str) and isinstance(passage["after"], str)


async def test_unknown_passage_is_404(client: httpx.AsyncClient) -> None:
    response = await client.get("/v1/passages/00000000-0000-4000-8000-000000000000")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "passage_not_found"


async def test_refusal_names_what_was_looked_for(client: httpx.AsyncClient) -> None:
    events = await _ask(client, question="What is the capital of Mongolia?")
    refusal = _data(events, "refusal")[0]
    assert refusal["reason"] == "low_confidence"
    assert refusal["lookedFor"] == "What is the capital of Mongolia?"
    assert len(refusal["nearest"]) == 3
    assert not _data(events, "sentence")


@pytest.mark.parametrize(
    "body",
    [
        {"question": ""},
        {"question": "x"},
        {"question": "x" * 501},
        {"question": "fine question", "scope": "everything"},
        {"question": "fine question", "history": [{"question": "a", "answer": "b"}] * 4},
        {"question": "fine question", "extra": True},
    ],
)
async def test_bad_ask_bodies_are_422(client: httpx.AsyncClient, body: dict[str, Any]) -> None:
    response = await client.post("/v1/ask", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


async def test_upload_flow(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/v1/sessions",
        files={"file": ("Remote policy.pdf", make_pdf(POLICY_PDF_PAGES), "application/pdf")},
    )
    assert response.status_code == 202, response.text
    created = response.json()
    token = created["token"]
    assert created["status"] == "processing"
    auth = {"Authorization": f"Bearer {token}"}

    state: dict[str, Any] = {}
    for _ in range(200):
        state = (await client.get("/v1/sessions/current", headers=auth)).json()
        if state["status"] != "processing":
            break
        await asyncio.sleep(0.01)
    assert state["status"] == "ready"
    assert state["pagesRead"] == 2
    assert "token" not in state

    events = await _ask(
        client,
        question="How many days a week can employees work remotely?",
        scope="upload",
        headers=auth,
    )
    meta = _data(events, "meta")[0]
    assert meta["scope"] == "upload"
    note = _data(events, "note")[0]
    assert note["page"] == 1
    assert note["url"] is None

    # The upload's passage opens with the token and not without it.
    assert (await client.get(f"/v1/passages/{note['passageId']}")).status_code == 404
    passage = await client.get(f"/v1/passages/{note['passageId']}", headers=auth)
    assert passage.json()["source"] == "upload"

    # Questions about a private file are not logged for the desk.
    assert (
        await client.get("/v1/desk/unanswered", headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})
    ).json()["items"] == []

    assert (await client.delete("/v1/sessions/current", headers=auth)).status_code == 204
    gone = await client.get("/v1/sessions/current", headers=auth)
    assert gone.status_code == 404
    assert gone.json()["error"]["code"] == "session_not_found"


async def test_upload_scope_needs_a_live_session(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/v1/ask",
        json={"question": "anything at all", "scope": "upload"},
        headers={"Authorization": "Bearer nope"},
    )
    assert response.status_code == 404


async def test_upload_rejections(client: httpx.AsyncClient) -> None:
    not_pdf = await client.post(
        "/v1/sessions", files={"file": ("a.pdf", b"hello there", "application/pdf")}
    )
    assert not_pdf.status_code == 415
    assert not_pdf.json()["error"]["code"] == "not_pdf"

    empty = await client.post("/v1/sessions", files={"file": ("a.pdf", b"", "application/pdf")})
    assert empty.status_code == 422


async def test_oversized_upload_is_413(client: httpx.AsyncClient) -> None:
    big = b"%PDF-1.7\n" + b"0" * (4 * 1024 * 1024 + 10)
    response = await client.post(
        "/v1/sessions", files={"file": ("big.pdf", big, "application/pdf")}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.json()["error"]["message"] == "The file is larger than 4 MB."


async def test_oversized_json_is_413(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/v1/ask",
        content=b'{"question": "' + b"x" * 40_000 + b'"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413


async def test_handoff_after_refusal(
    make_services: ServicesFactory, make_client: ClientFactory
) -> None:
    sender = MemorySender()
    async with make_client(make_services(sender=sender)) as client:
        events = await _ask(client, question="What is the capital of Mongolia?")
        question_id = _data(events, "meta")[0]["questionId"]
        body = {"questionId": question_id, "email": "sam@example.com", "name": "Sam"}
        headers = {"Idempotency-Key": "handoff-0001"}

        first = await client.post("/v1/handoffs", json=body, headers=headers)
        again = await client.post("/v1/handoffs", json=body, headers=headers)
        assert first.status_code == 201
        assert first.json() == again.json()
        assert first.json()["status"] == "sent"
        assert len(sender.sent) == 1
        assert "What is the capital of Mongolia?" in sender.sent[0].text

        desk = await client.get(
            "/v1/desk/handoffs", headers={"Authorization": f"Bearer {ADMIN_TOKEN}"}
        )
        assert desk.json()["items"][0]["email"] == "sam@example.com"


async def test_handoff_honeypot_stores_nothing(
    make_services: ServicesFactory, make_client: ClientFactory
) -> None:
    sender = MemorySender()
    async with make_client(make_services(sender=sender)) as client:
        events = await _ask(client, question="What is the capital of Mongolia?")
        question_id = _data(events, "meta")[0]["questionId"]
        response = await client.post(
            "/v1/handoffs",
            json={"questionId": question_id, "email": "bot@example.com", "website": "spam"},
        )
        assert response.status_code == 201
        assert sender.sent == []


@pytest.mark.parametrize(
    ("body", "headers", "status"),
    [
        ({"email": "not-an-email"}, {}, 422),
        ({"email": "a@b.co", "note": "x" * 2001}, {}, 422),
        ({"email": "a@b.co"}, {"Idempotency-Key": "short"}, 400),
    ],
)
async def test_handoff_validation(
    client: httpx.AsyncClient, body: dict[str, Any], headers: dict[str, str], status: int
) -> None:
    events = await _ask(client, question="What is the capital of Mongolia?")
    body = {"questionId": _data(events, "meta")[0]["questionId"], **body}
    response = await client.post("/v1/handoffs", json=body, headers=headers)
    assert response.status_code == status


async def test_handoff_for_unknown_question_is_404(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/v1/handoffs",
        json={"questionId": "00000000-0000-4000-8000-000000000000", "email": "a@b.co"},
    )
    assert response.status_code == 404


async def test_desk_needs_the_admin_token(client: httpx.AsyncClient) -> None:
    assert (await client.get("/v1/desk/unanswered")).status_code == 401
    wrong = {"Authorization": "Bearer wrong-token-wrong-token-wrong"}
    assert (await client.get("/v1/desk/unanswered", headers=wrong)).status_code == 401
    events = await _ask(client, question="What is the capital of Mongolia?")
    ok = await client.get("/v1/desk/unanswered", headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})
    [item] = ok.json()["items"]
    assert item["question"] == "What is the capital of Mongolia?"
    assert item["id"] == _data(events, "meta")[0]["questionId"]
    assert len(item["nearest"]) == 3


async def test_client_ip_report_is_for_the_owner_and_holds_no_addresses(
    client: httpx.AsyncClient,
) -> None:
    assert (await client.get("/v1/desk/client-ip")).status_code == 401
    response = await client.get(
        "/v1/desk/client-ip",
        headers={
            "Authorization": f"Bearer {ADMIN_TOKEN}",
            "X-Forwarded-For": "1.2.3.4, 9.9.9.9, 10.16.0.5",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["suggestedTrustedProxyHops"] == 2
    assert [hop["kind"] for hop in body["forwardedFor"]] == ["internal", "public", "public"]
    assert "9.9.9.9" not in response.text and "1.2.3.4" not in response.text


async def test_desk_is_hidden_when_no_token_is_set(
    make_services: ServicesFactory, make_client: ClientFactory
) -> None:
    services = make_services(settings_=make_settings(admin_token=None))
    async with make_client(services) as client:
        assert (await client.get("/v1/desk/unanswered")).status_code == 404


async def test_maintenance_purge(client: httpx.AsyncClient) -> None:
    assert (await client.post("/v1/maintenance/purge")).status_code == 401
    response = await client.post(
        "/v1/maintenance/purge", headers={"Authorization": f"Bearer {MAINTENANCE_TOKEN}"}
    )
    assert response.json() == {"sessionsDeleted": 0, "handoffsSent": 0, "recordsDeleted": 0}


async def test_ask_rate_limit(make_services: ServicesFactory, make_client: ClientFactory) -> None:
    services = make_services(settings_=make_settings(ask_per_minute=2))
    async with make_client(services) as client:
        for _ in range(2):
            await _ask(client, question="What is the capital of Mongolia?")
        limited = await client.post("/v1/ask", json={"question": "One more question"})
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"
        assert int(limited.headers["Retry-After"]) > 0


async def test_daily_model_budget_is_shared(
    make_services: ServicesFactory, make_client: ClientFactory
) -> None:
    services = make_services(settings_=make_settings(llm_daily_call_limit=1))
    async with make_client(services) as client:
        await _ask(client, question=ANSWERABLE)
        spent = await client.post("/v1/ask", json={"question": ANSWERABLE})
        assert spent.status_code == 429
        assert spent.json()["error"]["code"] == "daily_quota_spent"


async def test_model_stream_crash_becomes_an_error_event(
    make_services: ServicesFactory, make_client: ClientFactory
) -> None:
    class Crashes(ScriptedLLM):
        async def stream(self, **_: Any) -> Any:  # type: ignore[override]
            raise RuntimeError("boom")
            yield  # pragma: no cover

    async with make_client(make_services(llm=Crashes([]))) as client:
        events = await _ask(client, question=ANSWERABLE)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "internal_error"
        assert "boom" not in str(events)


async def test_security_headers_and_request_id(client: httpx.AsyncClient) -> None:
    response = await client.get("/v1/corpus")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-request-id"]
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


async def test_cors_allows_only_the_site(client: httpx.AsyncClient) -> None:
    allowed = await client.options(
        "/v1/ask",
        headers={
            "Origin": "https://marginalia.test",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert allowed.headers["access-control-allow-origin"] == "https://marginalia.test"
    denied = await client.options(
        "/v1/ask",
        headers={"Origin": "https://evil.test", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in denied.headers
