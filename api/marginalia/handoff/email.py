"""Email behind one interface: Resend in production, an in-memory outbox in tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import httpx

RESEND_URL = "https://api.resend.com/emails"


class EmailError(Exception):
    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class Email:
    to: str
    subject: str
    text: str
    reply_to: str | None = None


class EmailSender(Protocol):
    name: str

    async def send(self, email: Email) -> None: ...


class ResendSender:
    name = "resend"

    def __init__(self, api_key: str, sender: str, http: httpx.AsyncClient) -> None:
        self._key = api_key
        self._from = sender
        self._http = http

    async def send(self, email: Email) -> None:
        payload: dict[str, object] = {
            "from": self._from,
            "to": [email.to],
            "subject": email.subject,
            "text": email.text,
        }
        if email.reply_to:
            payload["reply_to"] = email.reply_to
        try:
            response = await self._http.post(
                RESEND_URL,
                headers={"Authorization": f"Bearer {self._key}"},
                json=payload,
                timeout=10.0,
            )
        except httpx.HTTPError as error:
            raise EmailError(type(error).__name__, retryable=True) from error
        if response.status_code >= 500 or response.status_code == 429:
            raise EmailError(f"resend {response.status_code}", retryable=True)
        if response.status_code >= 400:
            raise EmailError(f"resend {response.status_code}", retryable=False)


@dataclass
class MemorySender:
    name: str = "memory"
    sent: list[Email] = field(default_factory=list[Email])
    fail_next: list[EmailError] = field(default_factory=list[EmailError])

    async def send(self, email: Email) -> None:
        if self.fail_next:
            raise self.fail_next.pop(0)
        self.sent.append(email)
