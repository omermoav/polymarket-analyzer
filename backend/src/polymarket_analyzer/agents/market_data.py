"""Agent 1: Market Data — Fetch Polymarket data, extract page content, classify market."""

from __future__ import annotations

import asyncio
import json
import logging

from polymarket_analyzer.clients.openai_client import get_openai
from polymarket_analyzer.clients.polymarket import fetch_event, parse_market_data
from polymarket_analyzer.clients.tavily_client import get_sync_tavily
from polymarket_analyzer.config import get_settings
from polymarket_analyzer.state import MarketClassification, PipelineState, TavilyUsage
from polymarket_analyzer.utils.helpers import (
    extract_domain,
    extract_slug,
    format_tavily_request,
    format_tavily_response,
    make_llm_usage,
)

logger = logging.getLogger(__name__)


async def _tavily_extract(
    url: str, query: str, agent_name: str = "market_data"
) -> tuple[str, list[dict]]:
    """Extract content from a URL with basic→advanced fallback.

    Returns (content, tavily_usage_records).
    """
    settings = get_settings()
    client = get_sync_tavily()
    usage: list[dict] = []

    # Try basic first (1 credit)
    extract_kwargs_basic = dict(
        urls=[url], extract_depth="basic", query=query,
        chunks_per_source=5, timeout=settings.tavily_timeout,
    )
    try:
        result = await asyncio.to_thread(
            client.extract, **extract_kwargs_basic, include_usage=True,
        )
        credits = result.get("usage", {}).get("extract_api_credits", 1)
        resp_time = int(result.get("response_time", 0) * 1000)
        usage.append(
            TavilyUsage(
                agent=agent_name, method="extract", query_or_url=url,
                credits=credits, response_time_ms=resp_time,
                result_count=len(result.get("results", [])),
                request_args=format_tavily_request("extract", **extract_kwargs_basic),
                response_preview=format_tavily_response("extract", result),
            ).model_dump()
        )

        # Check if URL is in failed_results (best practice fallback check)
        failed_urls = [f["url"] for f in result.get("failed_results", [])]
        if url not in failed_urls and result.get("results"):
            content = result["results"][0].get("raw_content", "")
            if content:
                return content, usage
    except Exception as e:
        logger.warning(f"Basic extract failed for {url}: {e}")

    # Fallback to advanced (2 credits)
    extract_kwargs_adv = dict(
        urls=[url], extract_depth="advanced", query=query,
        chunks_per_source=5, timeout=settings.tavily_timeout,
    )
    try:
        result = await asyncio.to_thread(
            client.extract, **extract_kwargs_adv, include_usage=True,
        )
        credits = result.get("usage", {}).get("extract_api_credits", 2)
        resp_time = int(result.get("response_time", 0) * 1000)
        usage.append(
            TavilyUsage(
                agent=agent_name, method="extract", query_or_url=url,
                credits=credits, response_time_ms=resp_time,
                result_count=len(result.get("results", [])),
                request_args=format_tavily_request("extract", **extract_kwargs_adv),
                response_preview=format_tavily_response("extract", result),
            ).model_dump()
        )

        failed_urls = [f["url"] for f in result.get("failed_results", [])]
        if url not in failed_urls and result.get("results"):
            return result["results"][0].get("raw_content", ""), usage
    except Exception as e:
        logger.warning(f"Advanced extract failed for {url}: {e}")

    return "", usage


def _classify_market(
    question: str,
    description: str,
    outcomes: list,
    probability: float,
    page_content: str,
    resolution_content: str,
) -> tuple[MarketClassification, list[dict]]:
    """Use LLM to classify the market and generate search queries.

    Returns (classification, llm_usage_records).
    """
    import time as _time

    settings = get_settings()
    client = get_openai()

    prompt = f"""Analyze this prediction market and produce a classification.

Market Question: {question}
Description: {description[:1000]}
Outcomes: {json.dumps(outcomes)}
Current Probability: {probability:.2f}
Page Content (excerpt): {page_content[:1500]}
Resolution Source Content (excerpt): {resolution_content[:1000]}

Respond with JSON matching this schema exactly:
{{
    "category": "politics|sports|crypto|business|entertainment|science|other",
    "search_queries": ["query1", "query2", "query3"],
    "key_entities": ["entity1", "entity2"],
    "has_resolution_source": true/false,
    "resolution_domain": "domain.com or null"
}}

Requirements:
- search_queries: 3-5 diverse search angles that would help research this market's outcome.
  Each query should be a concise web search query (under 400 chars), NOT a long prompt.
  Cover different angles: recent news, expert analysis, official data, historical context.
- key_entities: People, organizations, events, or concepts central to this market.
- has_resolution_source: true if there's a clear resolution authority/source.
- resolution_domain: the domain of the resolution source, or null."""

    try:
        t0 = _time.time()
        response = client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.2,
        )
        elapsed = int((_time.time() - t0) * 1000)
        response_text = response.choices[0].message.content
        data = json.loads(response_text)
        usage = [make_llm_usage(
            "market_data", "classification", response, elapsed,
            prompt=prompt, response_text=response_text,
        )]
        return MarketClassification(**data), usage
    except Exception as e:
        logger.error(f"Classification failed: {e}")
        return _default_classification(question), []


def _default_classification(question: str) -> MarketClassification:
    """Fallback classification when LLM fails."""
    # Generate basic search queries from the question
    short_q = question[:200]
    return MarketClassification(
        category="general",
        search_queries=[
            short_q,
            f"{short_q} latest news",
            f"{short_q} analysis prediction",
        ],
        key_entities=[],
        has_resolution_source=False,
        resolution_domain=None,
    )


async def market_data_agent(state: PipelineState) -> dict:
    """Market Data agent node function for LangGraph."""
    try:
        url = state["polymarket_url"]
        errors: list[str] = []
        tavily_usage: list[dict] = []

        # 1. Extract slug from URL
        slug = extract_slug(url)
        if not slug:
            return {
                "slug": "",
                "market_data": {},
                "polymarket_page_content": "",
                "resolution_source_content": "",
                "classification": _default_classification(
                    "Unknown market"
                ).model_dump(),
                "errors": [f"Could not extract slug from URL: {url}"],
                "tavily_usage": [],
                "llm_usage": [],
            }

        # 2. Fetch event from Polymarket Gamma API
        event = await fetch_event(slug)
        if not event:
            return {
                "slug": slug,
                "market_data": {},
                "polymarket_page_content": "",
                "resolution_source_content": "",
                "classification": _default_classification(
                    f"Market: {slug}"
                ).model_dump(),
                "errors": [f"No event found for slug: {slug}"],
                "tavily_usage": [],
                "llm_usage": [],
            }

        # 3. Parse market data (select specific market if market_id provided)
        selected_market_id = state.get("market_id", "")
        market_data = parse_market_data(event, market_id=selected_market_id or None)
        question = market_data["question"]

        # 4. Tavily Extract on Polymarket page
        page_url = market_data["polymarket_url"]
        page_content, page_usage = await _tavily_extract(page_url, question)
        tavily_usage.extend(page_usage)

        # 5. Tavily Extract on resolution source (if exists)
        resolution_content = ""
        resolution_url = market_data.get("resolution_source_url", "")
        if resolution_url and resolution_url.startswith("http"):
            resolution_content, res_usage = await _tavily_extract(
                resolution_url, question
            )
            tavily_usage.extend(res_usage)
            if not resolution_content:
                errors.append(
                    f"Could not extract resolution source: {resolution_url}"
                )
        else:
            logger.info("No resolution source URL — UMA oracle market")

        # 6. LLM Classification
        classification, llm_usage = _classify_market(
            question=question,
            description=market_data.get("description", ""),
            outcomes=market_data.get("outcomes", []),
            probability=market_data.get("probability", 0.0),
            page_content=page_content,
            resolution_content=resolution_content,
        )

        # Override resolution info from actual data
        if resolution_url and resolution_url.startswith("http"):
            classification.has_resolution_source = True
            classification.resolution_domain = extract_domain(resolution_url)
        else:
            classification.has_resolution_source = False
            classification.resolution_domain = None

        return {
            "slug": slug,
            "market_data": market_data,
            "polymarket_page_content": page_content[:5000],
            "resolution_source_content": resolution_content[:5000],
            "classification": classification.model_dump(),
            "errors": errors,
            "tavily_usage": tavily_usage,
            "llm_usage": llm_usage,
        }

    except Exception as e:
        logger.exception("Market data agent failed")
        return {
            "slug": extract_slug(state.get("polymarket_url", "")) or "",
            "market_data": {},
            "polymarket_page_content": "",
            "resolution_source_content": "",
            "classification": _default_classification(
                "Error in market data"
            ).model_dump(),
            "errors": [f"Market data agent error: {str(e)}"],
            "tavily_usage": [],
            "llm_usage": [],
        }
