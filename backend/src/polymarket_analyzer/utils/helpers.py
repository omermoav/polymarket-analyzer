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


def compute_time_range(end_date: str) -> str | None:
    """Choose Tavily search time_range based on how far away the market end date is.

    Returns: "day", "week", "month", or "year".
    """
    from datetime import datetime, timezone

    if not end_date:
        return "month"
    try:
        end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        days_until = (end - now).days
        if days_until <= 3:
            return "day"
        elif days_until <= 14:
            return "week"
        elif days_until <= 90:
            return "month"
        else:
            return "year"
    except (ValueError, TypeError):
        return "month"


def topic_for_category(category: str) -> str:
    """Choose Tavily search topic based on market category.

    Allowed values: "general", "news", "finance".
    - news: current events (politics, sports, entertainment)
    - finance: crypto, business, financial markets
    - general: science, other, unknown categories
    """
    news_categories = {"politics", "sports", "entertainment"}
    finance_categories = {"crypto", "business"}
    if category in news_categories:
        return "news"
    if category in finance_categories:
        return "finance"
    return "general"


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
            f"    {article.get('content', '')[:1200]}"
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
            f"    {source.get('content', '')[:1200]}"
        )
    return "\n\n".join(parts)


def format_sources_by_type(
    articles: list[dict],
    deep_sources: list[dict],
    cross_platform: list[dict] | None = None,
) -> dict[str, list[str]]:
    """Group all source URLs by type for the final report.

    Deduplicates URLs globally across all source types.
    """
    seen: set[str] = set()
    sources: dict[str, list[str]] = {
        "news": [],
        "deep_sources": [],
        "cross_platform": [],
    }

    # Include ALL consulted sources (no caps) so the stored sources dict
    # represents everything the pipeline accessed — comparable to the Research
    # API's sources array which also lists all sources consulted.
    for article in articles:
        url = article.get("url", "")
        if url and url not in seen:
            seen.add(url)
            sources["news"].append(url)

    for ds in deep_sources:
        url = ds.get("url", "")
        if not url or url in seen:
            continue
        seen.add(url)
        if ds.get("source_type") == "cross_platform":
            sources["cross_platform"].append(url)
        else:
            sources["deep_sources"].append(url)

    for cp in (cross_platform or []):
        url = cp.get("url", "")
        if url and url not in seen:
            seen.add(url)
            sources["cross_platform"].append(url)

    return sources


def format_tavily_request(method: str, **kwargs) -> str:
    """Format Tavily API request parameters as a readable JSON string.

    Filters out include_usage (always True) and None values.
    """
    import json

    # Remove internal params that aren't useful for display
    params = {k: v for k, v in kwargs.items()
              if v is not None and k != "include_usage"}
    return json.dumps(params, indent=2, default=str)


def format_tavily_response(method: str, result: dict) -> str:
    """Format Tavily API response into a concise readable summary.

    For search/extract/crawl: shows per-result title/URL/score/content excerpts.
    For map: shows discovered URLs.
    """
    parts: list[str] = []

    if method == "map":
        urls = result.get("results", [])
        parts.append(f"Discovered {len(urls)} URLs:")
        for i, url in enumerate(urls[:30], 1):
            parts.append(f"  [{i}] {url}")
        return "\n".join(parts)

    results = result.get("results", [])
    failed = result.get("failed_results", [])
    parts.append(f"{len(results)} results, {len(failed)} failed")

    for i, r in enumerate(results, 1):
        url = r.get("url", "")
        title = r.get("title", "")
        score = r.get("score")
        content = r.get("raw_content", "") or r.get("content", "") or ""
        excerpt = content[:300].replace("\n", " ") if content else "(empty)"

        header = f"  [{i}] {title}" if title else f"  [{i}] {url}"
        if score is not None:
            header += f"  (score: {score:.2f})"
        parts.append(header)
        if title and url:
            parts.append(f"      URL: {url}")
        parts.append(f"      {excerpt}")

    if failed:
        parts.append(f"\n  Failed URLs:")
        for f_item in failed:
            parts.append(f"    - {f_item.get('url', '?')}: {f_item.get('error', 'unknown error')}")

    return "\n".join(parts)


def make_llm_usage(
    agent: str,
    purpose: str,
    response,
    response_time_ms: int = 0,
    prompt: str = "",
    response_text: str = "",
) -> dict:
    """Build a standardized LLM usage record from an OpenAI response.

    Args:
        agent: Agent name (e.g., "market_data", "analyst").
        purpose: What this LLM call does (e.g., "classification", "gap_check").
        response: The OpenAI ChatCompletion response object.
        response_time_ms: Wall-clock time for the call in milliseconds.
        prompt: The full prompt text sent to the LLM.
        response_text: The full response text received from the LLM.

    Returns:
        Dict matching the llm_usage schema.
    """
    usage = getattr(response, "usage", None)
    model = getattr(response, "model", "")
    return {
        "agent": agent,
        "purpose": purpose,
        "model": model,
        "input_tokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
        "output_tokens": getattr(usage, "completion_tokens", 0) if usage else 0,
        "response_time_ms": response_time_ms,
        "prompt": prompt,
        "response_text": response_text,
    }
