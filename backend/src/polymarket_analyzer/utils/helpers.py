"""Utility functions for URL parsing and data formatting."""

from __future__ import annotations

import re
from urllib.parse import urlparse


def extract_slug(url: str) -> str | None:
    """Extract the event slug from a Polymarket URL.

    Supports formats:
        https://polymarket.com/event/slug-name
        https://polymarket.com/event/slug-name/sub-market
        https://www.polymarket.com/event/slug-name
    """
    match = re.search(r"polymarket\.com/event/([^/?#]+)", url)
    return match.group(1) if match else None


def extract_domain(url: str) -> str:
    """Extract domain from a URL, stripping 'www.' prefix.

    >>> extract_domain("https://www.example.com/page")
    'example.com'
    """
    parsed = urlparse(url)
    domain = parsed.netloc or ""
    if domain.startswith("www."):
        domain = domain[4:]
    return domain


def format_articles_context(articles: list[dict]) -> str:
    """Format articles into a text block for LLM context."""
    if not articles:
        return "No articles found."

    parts = []
    for i, article in enumerate(articles, 1):
        parts.append(
            f"[{i}] {article.get('title', 'Untitled')}\n"
            f"    Source: {article.get('source', 'unknown')} | "
            f"Score: {article.get('score', 0):.2f}\n"
            f"    URL: {article.get('url', '')}\n"
            f"    {article.get('content', '')[:500]}"
        )
    return "\n\n".join(parts)


def format_deep_sources_context(deep_sources: list[dict]) -> str:
    """Format deep sources into a text block for LLM context."""
    if not deep_sources:
        return "No deep sources found."

    parts = []
    for i, source in enumerate(deep_sources, 1):
        parts.append(
            f"[{i}] ({source.get('source_type', 'unknown')}) "
            f"{source.get('url', '')}\n"
            f"    {source.get('relevance_note', '')}\n"
            f"    {source.get('content', '')[:500]}"
        )
    return "\n\n".join(parts)


def format_sources_by_type(
    articles: list[dict], deep_sources: list[dict]
) -> dict[str, list[str]]:
    """Group all source URLs by type for the final report."""
    sources: dict[str, list[str]] = {
        "news": [],
        "deep_sources": [],
        "cross_platform": [],
    }

    for article in articles:
        url = article.get("url", "")
        if url:
            sources["news"].append(url)

    for ds in deep_sources:
        url = ds.get("url", "")
        if not url:
            continue
        if ds.get("source_type") == "cross_platform":
            sources["cross_platform"].append(url)
        else:
            sources["deep_sources"].append(url)

    return sources
