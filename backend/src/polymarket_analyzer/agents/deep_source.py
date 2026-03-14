"""Agent 3: Deep Source — Adaptive investigation of primary sources + cross-platform comparison.

Uses all 4 Tavily APIs (map, crawl, extract, search) for every market.

Path A (resolution source exists):
    Map + Crawl resolution domain → Extract priority URLs → Cross-platform search

Path B (UMA oracle / no resolution source):
    Search authoritative domains → Map + Crawl best domain (best-effort)
    → Extract combined URLs → Cross-platform search
"""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import urlparse

from polymarket_analyzer.clients.tavily_client import get_async_tavily, get_sync_tavily
from polymarket_analyzer.config import get_settings
from polymarket_analyzer.state import DeepSource, PipelineState, TavilyUsage
from polymarket_analyzer.utils.helpers import (
    extract_domain,
    format_tavily_request,
    format_tavily_response,
)

logger = logging.getLogger(__name__)

# Category-specific authoritative domains for UMA oracle markets (Path B)
CATEGORY_DOMAINS = {
    "politics": ["apnews.com", "reuters.com", "politico.com", "thehill.com"],
    "business": ["reuters.com", "bloomberg.com", "wsj.com", "ft.com"],
    "crypto": ["coindesk.com", "theblock.co", "cointelegraph.com", "decrypt.co"],
    "sports": ["espn.com", "theathletic.com", "cbssports.com"],
    "entertainment": ["variety.com", "deadline.com", "hollywoodreporter.com"],
    "science": ["nature.com", "sciencedaily.com", "newscientist.com"],
}
DEFAULT_DOMAINS = ["reuters.com", "apnews.com", "bbc.com"]

# Cross-platform prediction market domains
CROSS_PLATFORM_DOMAINS = ["metaculus.com", "kalshi.com", "manifold.markets"]

# Common irrelevant paths to exclude from crawl
EXCLUDED_PATHS = [
    "/blog/.*",
    "/changelog/.*",
    "/careers/.*",
    "/about/.*",
    "/contact/.*",
]


def _topic_for_category(category: str) -> str:
    """Choose Tavily search topic based on market category.

    Allowed values: "general", "news", "finance".
    """
    if category in {"politics", "sports", "entertainment"}:
        return "news"
    if category in {"crypto", "business"}:
        return "finance"
    return "general"


async def _tavily_map(url: str, question: str) -> tuple[list[str], list[dict]]:
    """Map a domain to discover relevant URLs. Returns (urls, usage)."""
    client = get_sync_tavily()
    usage: list[dict] = []

    map_kwargs = dict(
        url=url,
        instructions=f"Find pages related to: {question}",
        limit=30, max_depth=2, max_breadth=20,
        allow_external=False,
    )
    try:
        result = await asyncio.to_thread(
            client.map, **map_kwargs, include_usage=True,
        )
        credits = result.get("usage", {}).get("map_api_credits", 1)
        resp_time = int(result.get("response_time", 0) * 1000)
        urls = result.get("results", [])
        usage.append(
            TavilyUsage(
                agent="deep_source",
                method="map",
                query_or_url=url,
                credits=credits,
                response_time_ms=resp_time,
                result_count=len(urls),
                request_args=format_tavily_request("map", **map_kwargs),
                response_preview=format_tavily_response("map", result),
            ).model_dump()
        )
        return urls, usage
    except Exception as e:
        logger.warning(f"Map failed for {url}: {e}")
        return [], usage


async def _tavily_crawl(
    url: str, question: str
) -> tuple[list[dict], list[dict]]:
    """Crawl a domain for content with semantic instructions. Returns (pages, usage)."""
    client = get_sync_tavily()
    usage: list[dict] = []

    crawl_kwargs = dict(
        url=url,
        instructions=(
            f"Find information about: {question}, "
            "including official statements, data, and resolution criteria"
        ),
        max_depth=1, limit=15, chunks_per_source=3,
        allow_external=False, exclude_paths=EXCLUDED_PATHS,
        extract_depth="basic",
    )
    try:
        result = await asyncio.to_thread(
            client.crawl, **crawl_kwargs, include_usage=True,
        )
        credits = result.get("usage", {}).get("crawl_api_credits", 3)
        resp_time = int(result.get("response_time", 0) * 1000)
        pages = result.get("results", [])
        usage.append(
            TavilyUsage(
                agent="deep_source",
                method="crawl",
                query_or_url=url,
                credits=credits,
                response_time_ms=resp_time,
                result_count=len(pages),
                request_args=format_tavily_request("crawl", **crawl_kwargs),
                response_preview=format_tavily_response("crawl", result),
            ).model_dump()
        )
        return pages, usage
    except Exception as e:
        logger.warning(f"Crawl failed for {url}: {e}")
        return [], usage


async def _tavily_extract(
    urls: list[str], question: str
) -> tuple[list[dict], list[dict]]:
    """Extract content from URLs with basic→advanced fallback. Returns (results, usage)."""
    if not urls:
        return [], []

    settings = get_settings()
    client = get_sync_tavily()
    usage: list[dict] = []

    # Cap at 20 URLs per API call
    urls = urls[:20]

    # Try basic first
    extract_kwargs_basic = dict(
        urls=urls, extract_depth="basic", query=question,
        chunks_per_source=3, timeout=settings.tavily_timeout,
    )
    try:
        result = await asyncio.to_thread(
            client.extract, **extract_kwargs_basic, include_usage=True,
        )
        credits = result.get("usage", {}).get("extract_api_credits", len(urls))
        resp_time = int(result.get("response_time", 0) * 1000)
        results = result.get("results", [])
        failed = [f["url"] for f in result.get("failed_results", [])]
        usage.append(
            TavilyUsage(
                agent="deep_source",
                method="extract",
                query_or_url=f"{len(urls)} URLs (basic)",
                credits=credits,
                response_time_ms=resp_time,
                result_count=len(results),
                request_args=format_tavily_request("extract", **extract_kwargs_basic),
                response_preview=format_tavily_response("extract", result),
            ).model_dump()
        )

        # Retry failed URLs with advanced
        if failed:
            extract_kwargs_adv = dict(
                urls=failed, extract_depth="advanced", query=question,
                chunks_per_source=3, timeout=settings.tavily_timeout,
            )
            try:
                retry_result = await asyncio.to_thread(
                    client.extract, **extract_kwargs_adv, include_usage=True,
                )
                retry_credits = retry_result.get("usage", {}).get(
                    "extract_api_credits", len(failed) * 2
                )
                retry_time = int(retry_result.get("response_time", 0) * 1000)
                retry_results = retry_result.get("results", [])
                usage.append(
                    TavilyUsage(
                        agent="deep_source",
                        method="extract",
                        query_or_url=f"{len(failed)} URLs (advanced retry)",
                        credits=retry_credits,
                        response_time_ms=retry_time,
                        result_count=len(retry_results),
                        request_args=format_tavily_request("extract", **extract_kwargs_adv),
                        response_preview=format_tavily_response("extract", retry_result),
                    ).model_dump()
                )
                results.extend(retry_results)
            except Exception as e:
                logger.warning(f"Advanced extract retry failed: {e}")

        return results, usage
    except Exception as e:
        logger.warning(f"Extract failed: {e}")
        return [], usage


async def _cross_platform_search(
    question: str,
) -> tuple[list[dict], list[dict]]:
    """Search cross-platform prediction markets. Returns (results, usage)."""
    client = get_async_tavily()
    usage: list[dict] = []

    search_kwargs = dict(
        query=question, search_depth="advanced", topic="general",
        max_results=5, include_domains=CROSS_PLATFORM_DOMAINS,
    )
    try:
        response = await client.search(
            question, search_depth="advanced", topic="general",
            max_results=5, include_domains=CROSS_PLATFORM_DOMAINS,
            include_usage=True,
        )
        results = response.get("results", [])
        credits = response.get("usage", {}).get("search_api_credits", 2)
        resp_time = int(response.get("response_time", 0) * 1000)
        usage.append(
            TavilyUsage(
                agent="deep_source",
                method="search",
                query_or_url=f"cross-platform: {question[:100]}",
                credits=credits,
                response_time_ms=resp_time,
                result_count=len(results),
                request_args=format_tavily_request("search", **search_kwargs),
                response_preview=format_tavily_response("search", response),
            ).model_dump()
        )
        # Filter by score >0.3
        results = [r for r in results if r.get("score", 0) > 0.3]
        return results, usage
    except Exception as e:
        logger.warning(f"Cross-platform search failed: {e}")
        return [], usage


async def _authoritative_search(
    question: str, category: str
) -> tuple[list[dict], list[dict]]:
    """Search category-specific authoritative domains (Path B). Returns (results, usage)."""
    client = get_async_tavily()
    usage: list[dict] = []
    domains = CATEGORY_DOMAINS.get(category, DEFAULT_DOMAINS)

    search_kwargs = dict(
        query=question, search_depth="advanced",
        topic=_topic_for_category(category),
        max_results=10, include_domains=domains,
    )
    try:
        response = await client.search(
            question, search_depth="advanced",
            topic=_topic_for_category(category),
            max_results=10, include_domains=domains,
            include_usage=True,
        )
        results = response.get("results", [])
        credits = response.get("usage", {}).get("search_api_credits", 2)
        resp_time = int(response.get("response_time", 0) * 1000)
        usage.append(
            TavilyUsage(
                agent="deep_source",
                method="search",
                query_or_url=f"authoritative ({category}): {question[:100]}",
                credits=credits,
                response_time_ms=resp_time,
                result_count=len(results),
                request_args=format_tavily_request("search", **search_kwargs),
                response_preview=format_tavily_response("search", response),
            ).model_dump()
        )
        return results, usage
    except Exception as e:
        logger.warning(f"Authoritative search failed: {e}")
        return [], usage


def _select_best_domain(results: list[dict]) -> str | None:
    """Select the best domain URL from search results for map/crawl targeting."""
    if not results:
        return None
    best = results[0]
    url = best.get("url", "")
    if not url:
        return None
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def _results_to_deep_sources(
    results: list[dict], source_type: str, relevance_note: str
) -> list[dict]:
    """Convert raw Tavily results to DeepSource dicts."""
    sources = []
    for r in results:
        url = r.get("url", "")
        content = r.get("raw_content", "") or r.get("content", "") or ""
        if not content:
            continue
        try:
            ds = DeepSource(
                url=url,
                content=content[:5000],
                source_type=source_type,
                relevance_note=relevance_note,
            )
            sources.append(ds.model_dump())
        except Exception:
            continue
    return sources


async def deep_source_agent(state: PipelineState) -> dict:
    """Deep Source agent node function for LangGraph."""
    try:
        settings = get_settings()
        classification = state.get("classification", {})
        market_data = state.get("market_data", {})
        question = market_data.get("question", "")
        has_resolution = classification.get("has_resolution_source", False)
        resolution_domain = classification.get("resolution_domain")
        resolution_url = market_data.get("resolution_source_url", "")
        category = classification.get("category", "general")

        all_deep_sources: list[dict] = []
        tavily_usage: list[dict] = []
        errors: list[str] = []

        if has_resolution and resolution_url and resolution_url.startswith("http"):
            # --- Path A: Resolution source exists ---

            # 1. Map resolution domain
            map_urls, map_usage = await _tavily_map(resolution_url, question)
            tavily_usage.extend(map_usage)

            # 2. Crawl resolution domain
            crawl_pages, crawl_usage = await _tavily_crawl(
                resolution_url, question
            )
            tavily_usage.extend(crawl_usage)

            # 3. Extract priority URLs from map results
            if map_urls:
                extract_results, extract_usage = await _tavily_extract(
                    map_urls, question
                )
                tavily_usage.extend(extract_usage)
                all_deep_sources.extend(
                    _results_to_deep_sources(
                        extract_results,
                        "resolution_source",
                        f"Extracted from resolution domain: {resolution_domain}",
                    )
                )

            # Add crawl results
            all_deep_sources.extend(
                _results_to_deep_sources(
                    crawl_pages,
                    "resolution_source",
                    f"Crawled from resolution domain: {resolution_domain}",
                )
            )

        else:
            # --- Path B: UMA oracle (no resolution source) ---

            # 1. Search authoritative sources for this category
            auth_results, auth_usage = await _authoritative_search(
                question, category
            )
            tavily_usage.extend(auth_usage)

            # Select best domain for map/crawl
            best_domain_url = _select_best_domain(auth_results)

            # 2. Map best authoritative domain (best-effort)
            map_urls: list[str] = []
            if best_domain_url:
                map_urls, map_usage = await _tavily_map(
                    best_domain_url, question
                )
                tavily_usage.extend(map_usage)
                if not map_urls:
                    logger.info(
                        f"Map returned 0 URLs for {best_domain_url} — "
                        "some domains block crawlers"
                    )

            # 3. Crawl best authoritative domain (best-effort)
            if best_domain_url:
                crawl_pages, crawl_usage = await _tavily_crawl(
                    best_domain_url, question
                )
                tavily_usage.extend(crawl_usage)
                all_deep_sources.extend(
                    _results_to_deep_sources(
                        crawl_pages,
                        "official_data",
                        f"Crawled from authoritative source: "
                        f"{extract_domain(best_domain_url)}",
                    )
                )

            # 4. Extract from map-discovered + search-discovered URLs
            search_urls = [
                r.get("url", "") for r in auth_results if r.get("url")
            ]
            combined_urls = list(
                dict.fromkeys(map_urls + search_urls)
            )  # dedup preserving order
            if combined_urls:
                extract_results, extract_usage = await _tavily_extract(
                    combined_urls, question
                )
                tavily_usage.extend(extract_usage)
                all_deep_sources.extend(
                    _results_to_deep_sources(
                        extract_results,
                        "official_data",
                        f"Extracted from authoritative sources ({category})",
                    )
                )

        # --- Both paths: Cross-platform comparison ---
        cross_results, cross_usage = await _cross_platform_search(question)
        tavily_usage.extend(cross_usage)
        cross_platform = _results_to_deep_sources(
            cross_results,
            "cross_platform",
            "Cross-platform prediction market comparison",
        )

        # Deduplicate deep sources by URL
        seen_urls: set[str] = set()
        deduped_sources: list[dict] = []
        for ds in all_deep_sources:
            url = ds.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                deduped_sources.append(ds)

        # Cap at max_deep_sources
        deduped_sources = deduped_sources[: settings.max_deep_sources]

        return {
            "deep_sources": deduped_sources,
            "cross_platform": cross_platform,
            "errors": errors,
            "tavily_usage": tavily_usage,
            "llm_usage": [],
        }

    except Exception as e:
        logger.exception("Deep source agent failed")
        return {
            "deep_sources": [],
            "cross_platform": [],
            "errors": [f"Deep source agent error: {str(e)}"],
            "tavily_usage": [],
            "llm_usage": [],
        }
