"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from polymarket_analyzer.config import get_settings
from polymarket_analyzer.db.mongodb import close_db, get_db

logger = logging.getLogger(__name__)

# Static files directory (populated by Docker build)
STATIC_DIR = Path("/app/static")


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

    # Register auth routes under /api
    from polymarket_analyzer.api.auth import auth_router
    app.include_router(auth_router, prefix="/api")

    # Register API routes under /api prefix
    from polymarket_analyzer.api.routes import router
    app.include_router(router, prefix="/api")

    # Register WebSocket (keeps /ws prefix from the router)
    from polymarket_analyzer.api.websocket import ws_router
    app.include_router(ws_router)

    # Serve frontend static files in production (Docker build)
    if STATIC_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="static-assets")

        @app.get("/{full_path:path}")
        async def serve_spa(request: Request, full_path: str):
            """Serve the React SPA for all non-API/non-WS routes."""
            file_path = STATIC_DIR / full_path
            if file_path.is_file():
                return FileResponse(file_path)
            return FileResponse(STATIC_DIR / "index.html")

    return app


# Module-level instance for uvicorn (e.g., uvicorn polymarket_analyzer.api.app:app)
app = create_app()
