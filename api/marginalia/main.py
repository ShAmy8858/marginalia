"""The FastAPI app factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from marginalia.api.routes import router
from marginalia.container import Services, build_services
from marginalia.core.config import Settings, get_settings
from marginalia.core.errors import install_error_handlers
from marginalia.core.logging import configure_logging
from marginalia.core.middleware import RequestContextMiddleware

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or (services.settings if services else get_settings())
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        active = services or build_services(settings)
        app.state.services = active
        try:
            await active.expiry.purge()
        except Exception:
            log.exception("startup_purge_failed")
        documents, passages = 0, 0
        try:
            documents, passages = await active.store.corpus_counts()
        except Exception:
            log.exception("startup_corpus_check_failed")
        log.info(
            "api_ready",
            extra={
                "store": active.store.kind,
                "documents": documents,
                "passages": passages,
                "model": active.ask.model_name,
                "embedder": active.embedder.name,
            },
        )
        try:
            yield
        finally:
            await active.close()

    production = settings.environment == "production"
    app = FastAPI(
        title="Marginalia API",
        version="0.1.0",
        description="Answers from a company's own documents, with every sentence cited.",
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None,
        openapi_url=None if production else "/openapi.json",
    )
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-Id"],
        expose_headers=["X-Request-Id", "Retry-After"],
        max_age=600,
    )
    app.add_middleware(
        RequestContextMiddleware,
        production=production,
        upload_max_bytes=settings.upload_max_bytes,
    )
    app.include_router(router)
    return app
