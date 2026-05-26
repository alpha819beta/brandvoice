"""FastAPI application entrypoint."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from brandvoice.api import brands, evals, health, runs
from brandvoice.config import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("brandvoice")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="BrandVoice API",
        description="Agentic content engine for on-brand, multi-channel output.",
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(brands.router)
    app.include_router(runs.router)
    app.include_router(evals.router)

    @app.on_event("startup")
    async def _on_startup() -> None:
        log.info(
            "BrandVoice API starting. providers: openai=%s anthropic=%s",
            settings.has_openai,
            settings.has_anthropic,
        )

    return app


app = create_app()
