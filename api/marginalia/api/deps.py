"""Request-scoped helpers: the services, the caller's IP, rate limits and token checks."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
from dataclasses import dataclass
from typing import Literal

from fastapi import Request
from pydantic import SecretStr

from marginalia.container import Services
from marginalia.core.errors import AppError

GLOBAL_KEY = "global"


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


def client_ip(request: Request, trusted_hops: int) -> str:
    """The caller's address for rate limiting.

    Each proxy appends the address it received the request from, so only the entries the
    trusted proxies wrote can be believed. Counting from the right skips them; whatever a
    client put at the left of the header is never used.
    """
    peer = request.client.host if request.client else "unknown"
    if trusted_hops <= 0:
        return peer
    chain = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",")]
    chain = [part for part in chain if part]
    if not chain:
        return peer
    return chain[max(0, len(chain) - trusted_hops)]


AddressKind = Literal["public", "internal", "invalid"]


@dataclass(frozen=True, slots=True)
class ProxyHop:
    from_right: int
    kind: AddressKind


def address_kind(value: str) -> AddressKind:
    """Public, internal (private, shared or loopback) or not an address at all."""
    try:
        return "public" if ipaddress.ip_address(value).is_global else "internal"
    except ValueError:
        return "invalid"


def proxy_hops(request: Request) -> tuple[list[ProxyHop], int]:
    """What the proxies in front of the API wrote, without the addresses themselves.

    Returns each X-Forwarded-For entry's position from the right and kind, and the hop count
    that picks the first public address from the right: the visitor as the outermost proxy saw
    them. Used once after deploying to set TRUSTED_PROXY_HOPS (docs/RUNBOOK.md).
    """
    chain = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",")]
    hops = [
        ProxyHop(from_right=position, kind=address_kind(part))
        for position, part in enumerate(reversed([part for part in chain if part]), start=1)
    ]
    suggested = next((hop.from_right for hop in hops if hop.kind == "public"), 0)
    return hops, suggested


def caller_key(ip: str) -> str:
    """The rate-limit key for an address: a hash, so the counter store never holds the IP."""
    return hashlib.sha256(f"marginalia:{ip}".encode()).hexdigest()[:32]


async def limit(
    request: Request, bucket: str, allowed: int, window_seconds: int, message: str
) -> None:
    services = get_services(request)
    ip = client_ip(request, services.settings.trusted_proxy_hops)
    key = f"{bucket}:{caller_key(ip)}"
    result = await services.limiter.hit(key, allowed, window_seconds)
    if not result.allowed:
        raise AppError(
            429, "rate_limited", message, headers={"Retry-After": str(result.reset_seconds)}
        )


async def limit_ask(request: Request, model_calls: int) -> None:
    settings = get_services(request).settings
    await limit(
        request,
        "ask:min",
        settings.ask_per_minute,
        60,
        "You are asking quickly. Wait a few seconds and ask again.",
    )
    await limit(
        request,
        "ask:day",
        settings.ask_per_day,
        86_400,
        f"You have asked {settings.ask_per_day} questions today, this demo's limit for one "
        "visitor. It resets at midnight UTC.",
    )
    services = get_services(request)
    budget = await services.limiter.hit(
        f"{GLOBAL_KEY}:llm:day", settings.llm_daily_call_limit, 86_400, amount=model_calls
    )
    if not budget.allowed:
        raise AppError(
            429,
            "daily_quota_spent",
            "Today's free model quota for this demo is spent. It resets at midnight UTC.",
            headers={"Retry-After": str(budget.reset_seconds)},
        )


def _matches(request: Request, secret: SecretStr | None) -> None:
    if secret is None:
        raise AppError(404, "not_found", "Not found.")
    expected = f"Bearer {secret.get_secret_value()}".encode()
    given = request.headers.get("authorization", "").encode()
    if not hmac.compare_digest(given, expected):
        raise AppError(401, "unauthorized", "The token is missing or wrong.")


def require_admin(request: Request) -> None:
    _matches(request, get_services(request).settings.admin_token)


def require_maintenance(request: Request) -> None:
    _matches(request, get_services(request).settings.maintenance_token)


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()
