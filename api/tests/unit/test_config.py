"""Settings that change with the host."""

from __future__ import annotations

from pathlib import Path

import pytest

from marginalia.core.config import Settings


def test_vercel_switches_on_serverless_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERCEL", "1")
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert settings.serverless
    assert settings.model_cache_dir == Path("/tmp/fastembed")  # noqa: S108


def test_a_long_running_host_keeps_timers_and_its_own_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("SERVERLESS", raising=False)
    monkeypatch.delenv("MODEL_CACHE_DIR", raising=False)
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert not settings.serverless
    assert settings.model_cache_dir is None
