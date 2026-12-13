"""Deletes expired upload sessions at the moment they expire, while the process is awake.

It sleeps until the next known expiry instead of polling, so a database that scales to zero is
not kept awake. Reads already ignore expired rows, so this only controls when they are deleted.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from marginalia.store.base import Store

log = logging.getLogger(__name__)

GRACE_SECONDS = 2.0


class ExpiryScheduler:
    def __init__(
        self,
        store: Store,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        timers: bool = True,
    ) -> None:
        self._store = store
        self._clock = clock
        # Off where the process is frozen between requests: a timer would never fire there.
        self._timers = timers
        self._due: datetime | None = None
        self._task: asyncio.Task[None] | None = None
        self._running: set[asyncio.Task[None]] = set()

    def schedule(self, at: datetime) -> None:
        if not self._timers:
            return
        if self._due is not None and self._due <= at and self._task and not self._task.done():
            return
        if self._task and not self._task.done():
            self._task.cancel()
        self._due = at
        self._task = asyncio.create_task(self._wait_and_purge(at))
        self._running.add(self._task)
        self._task.add_done_callback(self._running.discard)

    async def _wait_and_purge(self, at: datetime) -> None:
        delay = max(0.0, (at - self._clock()).total_seconds()) + GRACE_SECONDS
        await asyncio.sleep(delay)
        # This task is finishing; purge() may schedule the next one in its place.
        self._due, self._task = None, None
        try:
            await self.purge()
        except Exception:
            log.exception("session_purge_failed")

    async def purge(self) -> int:
        deleted = await self._store.purge_expired_sessions(self._clock())
        if deleted:
            log.info("sessions_purged", extra={"deleted": deleted})
        upcoming = await self._store.next_session_expiry()
        if upcoming is not None:
            self.schedule(upcoming)
        return deleted

    async def stop(self) -> None:
        tasks = list(self._running)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
