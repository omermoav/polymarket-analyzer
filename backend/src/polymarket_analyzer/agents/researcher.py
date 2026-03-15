"""Agent 2: Researcher — Multi-angle news search with filtering and verification."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from polymarket_analyzer.clients.openai_client import get_openai
from polymarket_analyzer.clients.tavily_client import get_async_tavily
from polymarket_analyzer.config import get_settings
from polymarket_analyzer.state import Article, PipelineState, TavilyUsage
from polymarket_analyzer.utils.helpers import (
    extract_domain,
    format_tavily_request,
    format_tavily_response,
    make_llm_usage,
)
from polymarket_analyzer.utils.filters import (
    deduplicate_by_domain,
    deduplicate_by_url,
    filter_by_score,
)

logger = logging.getLogger(__name__)

# Prediction market domains excluded from Researcher (handled by Deep Source)
EXCLUDED_DOMAINS = [
    "metaculus.com",
    "kalshi.com",
    "manifold.markets",
    "polymarket.com",
]


def _compute_time_range(end_date: str) -> str | None:
    """Choose time_range based on how far away the market end date is."""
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


def _topic_for_category(category: str) -> str:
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


async def _parallel_search(
    queries: list[str], time_range: str | None, category: str = "general"
) -> tuple[list[dict], list[dict]]:
    """Run parallel Tavily searches and return (results, usage)."""
    settings = get_settings()
    client = get_async_tavily()
    usage: list[dict] = []

    search_kwargs = {
        "search_depth": "advanced",
        "topic": _topic_for_category(category),
        "max_results": 10,
        "chunks_per_source": 3,
        "exclude_domains": EXCLUDED_DOMAINS,
        "include_answer": False,
        "include_usage": True,
    }
    if time_range:
        search_kwargs["time_range"] = time_range

    responses = await asyncio.gather(
        *(client.search(q, **search_kwargs) for q in queries),
        return_exceptions=True,
    )

    all_results = []
    for query, response in zip(queries, responses):
        if isinstance(response, Exception):
            logger.warning(f"Search failed for query '{query}': {response}")
            continue

        results = response.get("results", [])
        all_results.extend(results)
        credits = response.get("usage", {}).get("search_api_credits", 2)
        resp_time = int(response.get("response_time", 0) * 1000)
        per_query_kwargs = {**search_kwargs, "query": query}
        usage.append(
            TavilyUsage(
                agent="researcher",
                method="search",
                query_or_url=query,
                credits=credits,
                response_time_ms=resp_time,
                result_count=len(results),
                request_args=format_tavily_request("search", **per_query_kwargs),
                response_preview=format_tavily_response("search", response),
            ).model_dump()
        )

    return all_results, usage


def _verify_relevance(
    results: list[dict], question: str, description: str = "",
    max_to_verify: int = 20,
) -> tuple[list[dict], list[dict]]:
    """Use LLM to batch-verify relevance of top results.

    Returns (verified_results, llm_usage_records).
    """
    import time as _time

    if not results:
        return [], []

    settings = get_settings()
    client = get_openai()
    to_verify = results[:max_to_verify]

    summaries = []
    for i, r in enumerate(to_verify):
        summaries.append(
            f"[{i}] {r.get('title', 'Untitled')} — {r.get('content', '')[:200]}"
        )

    desc_line = f"\nDescription: {description[:300]}" if description else ""

    prompt = f"""Given this prediction market question:
"{question}"{desc_line}

Rate the relevance of each search result below. Return a JSON object with
an array of indices that ARE relevant to answering this question.

Search Results:
{chr(10).join(summaries)}

Respond with JSON: {{"relevant_indices": [0, 2, 5, ...]}}
Only include indices of results that contain information directly useful
for predicting the outcome of the market question."""

    try:
        t0 = _time.time()
        response = client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.1,
        )
        elapsed = int((_time.time() - t0) * 1000)
        response_text = response.choices[0].message.content
        data = json.loads(response_text)
        relevant_indices = set(data.get("relevant_indices", range(len(to_verify))))

        verified = [r for i, r in enumerate(to_verify) if i in relevant_indices]
        # Add back any results beyond the verification batch
        verified.extend(results[max_to_verify:])
        usage = [make_llm_usage(
            "researcher", "relevance_check", response, elapsed,
            prompt=prompt, response_text=response_text,
        )]
        return verified, usage
    except Exception as e:
        logger.warning(f"Relevance verification failed: {e}")
        return results, []  # Return unfiltered on failure


async def researcher_agent(state: PipelineState) -> dict:
    """Researcher agent node function for LangGraph."""
    try:
        settings = get_settings()
        classification = state.get("classification", {})
        market_data = state.get("market_data", {})
        question = market_data.get("question", "")
        end_date = market_data.get("end_date", "")

        # 1. Get search queries from classification
        queries = classification.get("search_queries", [])
        if not queries:
            queries = [question] if question else ["market analysis"]

        # 2. Compute time range and topic
        time_range = _compute_time_range(end_date)
        category = classification.get("category", "general")

        # 3. Parallel search
        all_results, tavily_usage = await _parallel_search(
            queries, time_range, category
        )

        if not all_results:
            return {
                "articles": [],
                "errors": ["Researcher: no search results returned"],
                "tavily_usage": tavily_usage,
                "llm_usage": [],
            }

        # 4. Sort by relevance score (highest first)
        sorted_results = sorted(
            all_results, key=lambda x: x.get("score", 0), reverse=True
        )

        # 5. Score filtering
        filtered = filter_by_score(sorted_results, min_score=settings.min_relevance_score)

        # 6. URL deduplication
        deduped_url = deduplicate_by_url(filtered)

        # 7. Domain deduplication (max 5 per domain)
        deduped_domain = deduplicate_by_domain(deduped_url, max_per_domain=5)

        # 8. LLM relevance verification
        description = market_data.get("description", "")
        verified, llm_usage = _verify_relevance(deduped_domain, question, description)

        # 9. Convert to Article models, cap at MAX_ARTICLES
        articles = []
        for r in verified[: settings.max_articles]:
            try:
                article = Article(
                    title=r.get("title", "Untitled"),
                    url=r.get("url", ""),
                    content=r.get("content", ""),
                    source=extract_domain(r.get("url", "")) or "unknown",
                    score=r.get("score", 0.0),
                    published_date=r.get("published_date"),
                )
                articles.append(article.model_dump())
            except Exception:
                continue

        return {
            "articles": articles,
            "errors": [],
            "tavily_usage": tavily_usage,
            "llm_usage": llm_usage,
        }

    except Exception as e:
        logger.exception("Researcher agent failed")
        return {
            "articles": [],
            "errors": [f"Researcher agent error: {str(e)}"],
            "tavily_usage": [],
            "llm_usage": [],
        }
