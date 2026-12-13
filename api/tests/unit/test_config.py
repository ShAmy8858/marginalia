"""Settings that change with the host."""

from __future__ import annotations

from pathlib import Path

import pytest

from marginalia.core.config import SCRATCH_HF_HOME, Settings, size_label, use_scratch_space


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


def test_vercel_moves_the_model_download_into_scratch_space() -> None:
    environ = {"VERCEL": "1"}
    use_scratch_space(environ)
    assert environ["HF_HOME"] == SCRATCH_HF_HOME


def test_scratch_space_leaves_other_hosts_and_a_chosen_home_alone() -> None:
    elsewhere: dict[str, str] = {}
    use_scratch_space(elsewhere)
    assert "HF_HOME" not in elsewhere

    chosen = {"VERCEL": "1", "HF_HOME": "/srv/models"}
    use_scratch_space(chosen)
    assert chosen["HF_HOME"] == "/srv/models"


def test_the_upload_cap_fits_under_vercels_request_limit() -> None:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert settings.upload_max_bytes < 4.5 * 1000 * 1000
    assert size_label(settings.upload_max_bytes) == "4 MB"
    assert size_label(1536 * 1024) == "1.5 MB"
