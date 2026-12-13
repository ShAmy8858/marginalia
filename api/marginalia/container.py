"""Builds the store, embedder, model chain and services from settings. The only place that
chooses an implementation; everything else depends on the interfaces."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import httpx

from marginalia.answer.service import AskService
from marginalia.core.config import Settings
from marginalia.core.ratelimit import MemoryRateLimiter, RateLimiter, UpstashRateLimiter
from marginalia.embed.base import Embedder
from marginalia.handoff.email import EmailSender
from marginalia.handoff.service import HandoffService
from marginalia.llm.base import LLMProvider
from marginalia.retrieve.retriever import Retriever
from marginalia.sessions.expiry import ExpiryScheduler
from marginalia.sessions.service import SessionService, UploadLimits
from marginalia.store.base import Store


@dataclass(slots=True)
class Services:
    settings: Settings
    store: Store
    embedder: Embedder
    llm: LLMProvider | None
    retriever: Retriever
    ask: AskService
    sessions: SessionService
    expiry: ExpiryScheduler
    handoffs: HandoffService
    limiter: RateLimiter
    # Only Resend and Upstash need outbound HTTP; without them no client (and no TLS setup).
    http: httpx.AsyncClient | None

    async def close(self) -> None:
        await self.expiry.stop()
        if self.http is not None:
            await self.http.aclose()
        await self.store.close()


def build_store(settings: Settings) -> Store:
    if settings.database_url:
        from marginalia.store.postgres import PostgresStore

        return PostgresStore.from_url(settings.database_url)
    from marginalia.store.memory import MemoryStore

    return MemoryStore.load_snapshot(settings.snapshot_path)


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedder == "hash":
        from marginalia.embed.hash_embedder import HashEmbedder

        return HashEmbedder()
    from marginalia.embed.fastembed_embedder import FastEmbedder

    return FastEmbedder(
        settings.embedding_model,
        query_instruction=settings.query_instruction,
        cache_dir=settings.model_cache_dir,
    )


def build_services(
    settings: Settings,
    *,
    store: Store | None = None,
    embedder: Embedder | None = None,
    llm: LLMProvider | None = None,
    sender: EmailSender | None = None,
) -> Services:
    """Real implementations from settings; tests pass fakes for any of them."""
    from marginalia.llm.factory import build_llm

    upstash = settings.upstash_redis_rest_url and settings.upstash_redis_rest_token
    needs_http = (sender is None and settings.resend_api_key is not None) or bool(upstash)
    http = httpx.AsyncClient(timeout=10.0) if needs_http else None
    store = store or build_store(settings)
    embedder = embedder or build_embedder(settings)
    if llm is None:
        llm = build_llm(settings)
    if sender is None and settings.resend_api_key and http is not None:
        from marginalia.handoff.email import ResendSender

        sender = ResendSender(
            settings.resend_api_key.get_secret_value(), settings.handoff_from, http
        )

    memory_limiter = MemoryRateLimiter()
    limiter: RateLimiter = memory_limiter
    if http is not None and settings.upstash_redis_rest_url and settings.upstash_redis_rest_token:
        limiter = UpstashRateLimiter(
            settings.upstash_redis_rest_url,
            settings.upstash_redis_rest_token.get_secret_value(),
            http,
            memory_limiter,
        )

    retriever = Retriever(
        store,
        embedder,
        candidates=settings.retrieval_candidates,
        keep=settings.passages_in_prompt,
        rrf_k=settings.rrf_k,
        min_similarity=settings.min_similarity,
    )
    expiry = ExpiryScheduler(store, timers=not settings.serverless)
    return Services(
        settings=settings,
        store=store,
        embedder=embedder,
        llm=llm,
        retriever=retriever,
        ask=AskService(store, retriever, llm),
        sessions=SessionService(
            store,
            embedder,
            UploadLimits(
                ttl=timedelta(minutes=settings.session_ttl_minutes),
                max_pages=settings.upload_max_pages,
                max_chunks=settings.upload_max_chunks,
                parse_seconds=settings.upload_parse_seconds,
            ),
            expiry,
            inline=settings.serverless,
        ),
        expiry=expiry,
        handoffs=HandoffService(
            store,
            sender,
            to=settings.handoff_to,
            desk_url=f"{settings.public_web_url.rstrip('/')}/desk",
            max_attempts=settings.handoff_max_attempts,
        ),
        limiter=limiter,
        http=http,
    )
