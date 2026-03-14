"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from polymarket_analyzer.config import get_settings
from polymarket_analyzer.db.mongodb import close_db, get_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle: connect/disconnect MongoDB."""
    # Startup
    try:
        get_db()
        logger.info("MongoDB connected on startup")
    except Exception as e:
        logger.warning(f"MongoDB connection deferred: {e}")

    yield

    # Shutdown
    close_db()
    logger.info("MongoDB disconnected on shutdown")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="Polymarket Prediction Analyzer",
        description="Multi-agent pipeline for analyzing Polymarket prediction markets using Tavily APIs",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register routes
    from polymarket_analyzer.api.routes import router
    app.include_router(router)

    # Register WebSocket
    from polymarket_analyzer.api.websocket import ws_router
    app.include_router(ws_router)

    return app


# Module-level instance for uvicorn (e.g., uvicorn polymarket_analyzer.api.app:app)
app = create_app()
