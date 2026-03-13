"""Tavily client factories.

- get_sync_tavily(): @lru_cache singleton for extract/crawl/map (sync calls).
- get_async_tavily(): New instance per call for parallel search via asyncio.gather.
"""

from functools import lru_cache

from tavily import AsyncTavilyClient, TavilyClient

from polymarket_analyzer.config import get_settings


@lru_cache(maxsize=1)
def get_sync_tavily() -> TavilyClient:
    """Cached singleton TavilyClient for sync operations (extract, crawl, map)."""
    settings = get_settings()
    return TavilyClient(api_key=settings.tavily_api_key)


def get_async_tavily() -> AsyncTavilyClient:
    """New AsyncTavilyClient per call — NOT cached.

    Each parallel search batch should get its own client instance
    to avoid connection pool conflicts in asyncio.gather.
    """
    settings = get_settings()
    return AsyncTavilyClient(api_key=settings.tavily_api_key)
