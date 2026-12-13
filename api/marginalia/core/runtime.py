"""Runs a coroutine from a command-line entry point.

Async psycopg cannot use Windows' default Proactor event loop, so every entry point asks for a
selector loop. On Linux this is the default anyway."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any


def run[T](main: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(main, loop_factory=asyncio.SelectorEventLoop)
