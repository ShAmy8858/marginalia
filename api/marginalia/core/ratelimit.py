"""Fixed-window rate limits: Upstash Redis when configured, in-process otherwise."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RateResult:
    allowed: bool
    count: int
    limit: int
    reset_seconds: int


class RateLimiter(Protocol):
    async def hit(
        self, key: str, limit: int, window_seconds: int, amount: int = 1
    ) -> RateResult: ...


def _window(now: float, window_seconds: int) -> tuple[int, int]:
    index = int(now // window_seconds)
    reset = int((index + 1) * window_seconds - now) or 1
    return index, reset


class MemoryRateLimiter:
    """One process only. Good for local runs, tests and as the Upstash fallback."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._counts: dict[str, int] = {}

    async def hit(self, key: str, limit: int, window_seconds: int, amount: int = 1) -> RateResult:
        now = self._clock()
        index, reset = _window(now, window_seconds)
        bucket = f"{key}:{index}"
        count = self._counts.get(bucket, 0) + amount
        self._counts[bucket] = count
        if len(self._counts) > 50_000:
            current = {k: v for k, v in self._counts.items() if k.endswith(f":{index}")}
            self._counts = current
        return RateResult(count <= limit, count, limit, reset)


class UpstashRateLimiter:
    def __init__(
        self,
        url: str,
        token: str,
        http: httpx.AsyncClient,
        fallback: MemoryRateLimiter,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._url = url.rstrip("/")
        self._token = token
        self._http = http
        self._fallback = fallback
        self._clock = clock

    async def hit(self, key: str, limit: int, window_seconds: int, amount: int = 1) -> RateResult:
        index, reset = _window(self._clock(), window_seconds)
        bucket = f"marginalia:rl:{key}:{index}"
        try:
            response = await self._http.post(
                f"{self._url}/pipeline",
                headers={"Authorization": f"Bearer {self._token}"},
                json=[["INCRBY", bucket, amount], ["EXPIRE", bucket, window_seconds + 5]],
                timeout=2.0,
            )
            response.raise_for_status()
            count = int(response.json()[0]["result"])
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as error:
            log.warning("rate_limiter_fallback", extra={"error": type(error).__name__})
            return await self._fallback.hit(key, limit, window_seconds, amount)
        return RateResult(count <= limit, count, limit, reset)
