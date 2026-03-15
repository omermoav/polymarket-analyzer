"""Agent 4: Analyst — Evidence synthesis, gap-fill, and probability assessment.

Steps:
1. Gap check: identify most critical info gap → optional search query
2. Gap fill: one Tavily search if gap found
3. Evidence inventory: categorize verified_facts, unverified_signals, contradictions
4. Probability assessment: 0.0-1.0 estimate with confidence and divergence analysis
"""

from __future__ import annotations

import json
import logging

from polymarket_analyzer.clients.openai_client import get_openai
from polymarket_analyzer.clients.tavily_client import get_async_tavily
from polymarket_analyzer.config import get_settings
from polymarket_analyzer.state import (
    EvidenceInventory,
    PipelineState,
    ProbabilityAssessment,
    TavilyUsage,
)
from polymarket_analyzer.utils.helpers import (
    extract_domain,
    format_articles_context,
    format_deep_sources_context,
    format_tavily_request,
    format_tavily_response,
    make_llm_usage,
)

logger = logging.getLogger(__name__)


def _topic_for_category(category: str) -> str:
    """Choose Tavily search topic based on market category."""
    if category in {"politics", "sports", "entertainment"}:
        return "news"
    if category in {"crypto", "business"}:
        return "finance"
    return "general"


def _gap_check(
    question: str, articles_ctx: str, deep_sources_ctx: str
) -> tuple[str | None, list[dict]]:
    """Identify the single most critical information gap.

    Returns (search_query_or_none, llm_usage_records).
    """
    import time as _time

    settings = get_settings()
    client = get_openai()

    prompt = f"""You are analyzing evidence for a prediction market question.

Market Question: {question}

NEWS ARTICLES:
{articles_ctx[:3000]}

DEEP SOURCES:
{deep_sources_ctx[:3000]}

Identify the single most critical information gap that would help assess the probability of this outcome. If the evidence is sufficient, return null.

Respond with JSON:
{{"gap_query": "concise search query to fill the gap" or null}}"""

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
            "analyst", "gap_check", response, elapsed,
            prompt=prompt, response_text=response_text,
        )]
        return data.get("gap_query"), usage
    except Exception as e:
        logger.warning(f"Gap check failed: {e}")
        return None, []


async def _gap_fill(
    query: str, category: str
) -> tuple[list[dict], list[dict]]:
    """Fill an evidence gap with one Tavily search. Returns (results, usage)."""
    client = get_async_tavily()
    usage: list[dict] = []

    search_kwargs = dict(
        query=query, search_depth="advanced",
        topic=_topic_for_category(category),
        max_results=8, chunks_per_source=3,
    )
    try:
        response = await client.search(
            query, search_depth="advanced",
            topic=_topic_for_category(category),
            max_results=8, chunks_per_source=3,
            include_usage=True,
        )
        results = response.get("results", [])
        credits = response.get("usage", {}).get("search_api_credits", 2)
        resp_time = int(response.get("response_time", 0) * 1000)
        usage.append(
            TavilyUsage(
                agent="analyst",
                method="search",
                query_or_url=f"gap-fill: {query[:100]}",
                credits=credits,
                response_time_ms=resp_time,
                result_count=len(results),
                request_args=format_tavily_request("search", **search_kwargs),
                response_preview=format_tavily_response("search", response),
            ).model_dump()
        )
        return results, usage
    except Exception as e:
        logger.warning(f"Gap fill search failed: {e}")
        return [], usage


def _build_evidence_inventory(
    question: str, articles_ctx: str, deep_sources_ctx: str
) -> tuple[EvidenceInventory, list[dict]]:
    """Categorize all evidence into verified facts, signals, and contradictions.

    Returns (evidence_inventory, llm_usage_records).
    """
    import time as _time

    settings = get_settings()
    client = get_openai()

    prompt = f"""Categorize the following evidence for the prediction market question.

Market Question: {question}

NEWS ARTICLES:
{articles_ctx[:4000]}

DEEP SOURCES:
{deep_sources_ctx[:4000]}

Categorize the most significant evidence into exactly one category each.
Focus on the 5-10 most important items per category.

1. verified_facts: Claims backed by credible, named sources with specific data points.
   Each item: {{"fact": "the claim", "source": "source URL or name"}}

2. unverified_signals: Claims, rumors, or analysis without hard evidence.
   Each item: {{"signal": "the claim", "source": "where it came from"}}

3. contradictions: Cases where sources disagree with each other.
   Each item: {{"claim_a": "first position", "claim_b": "opposing position", "sources": "which sources"}}

Respond with JSON:
{{
    "verified_facts": [...],
    "unverified_signals": [...],
    "contradictions": [...]
}}"""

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
        usage = [make_llm_usage(
            "analyst", "evidence_inventory", response, elapsed,
            prompt=prompt, response_text=response_text,
        )]
        return EvidenceInventory(**data), usage
    except Exception as e:
        logger.warning(f"Evidence inventory failed: {e}")
        return EvidenceInventory(), []


def _probability_assessment(
    question: str,
    market_probability: float,
    evidence_inventory: EvidenceInventory,
    articles_ctx: str,
    deep_sources_ctx: str,
) -> tuple[ProbabilityAssessment, list[dict]]:
    """Produce a probability estimate with confidence and reasoning.

    Returns (assessment, llm_usage_records).
    """
    import time as _time

    settings = get_settings()
    client = get_openai()

    evidence_summary = json.dumps(evidence_inventory.model_dump(), indent=2)

    prompt = f"""You are a prediction market analyst. Assess the probability of the following outcome.

Market Question: {question}
Current Market Probability: {market_probability:.2f}

EVIDENCE INVENTORY:
{evidence_summary[:3000]}

ADDITIONAL CONTEXT (articles):
{articles_ctx[:2000]}

ADDITIONAL CONTEXT (deep sources):
{deep_sources_ctx[:2000]}

Provide your independent probability assessment. Do NOT simply echo the market probability — use the evidence to form your own estimate.

Respond with JSON:
{{
    "probability": 0.XX,
    "confidence": "high|medium|low",
    "reasoning": "Detailed evidence-based reasoning for your estimate...",
    "key_factors": {{
        "bull_case": ["factor supporting higher probability", ...],
        "bear_case": ["factor supporting lower probability", ...]
    }},
    "market_probability": {market_probability},
    "divergence_explanation": "If your estimate differs from market by >10pp, explain why. Otherwise empty string."
}}

Rules:
- probability must be between 0.0 and 1.0
- confidence: "high" if evidence is strong and consistent, "medium" if mixed, "low" if scarce
- reasoning: reference specific evidence from the inventory
- divergence_explanation: required if |your estimate - market_probability| > 0.10"""

    try:
        t0 = _time.time()
        response = client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.3,
        )
        elapsed = int((_time.time() - t0) * 1000)
        response_text = response.choices[0].message.content
        data = json.loads(response_text)
        # Ensure market_probability is set correctly
        data["market_probability"] = market_probability
        # Clamp probability to valid range
        data["probability"] = max(0.0, min(1.0, float(data.get("probability", 0.5))))
        usage = [make_llm_usage(
            "analyst", "probability_assessment", response, elapsed,
            prompt=prompt, response_text=response_text,
        )]
        return ProbabilityAssessment(**data), usage
    except Exception as e:
        logger.warning(f"Probability assessment failed: {e}")
        return ProbabilityAssessment(
            probability=market_probability,
            confidence="low",
            reasoning=f"Assessment failed ({e}). Using market probability as fallback.",
            key_factors={},
            market_probability=market_probability,
            divergence_explanation="",
        ), []


async def analyst_agent(state: PipelineState) -> dict:
    """Analyst agent node function for LangGraph."""
    try:
        market_data = state.get("market_data", {})
        classification = state.get("classification", {})
        question = market_data.get("question", "")
        market_probability = market_data.get("probability", 0.5)
        category = classification.get("category", "general")

        articles = state.get("articles", [])
        deep_sources = state.get("deep_sources", [])
        cross_platform = state.get("cross_platform", [])

        # Deduplicate: remove articles whose URLs already appear in deep_sources/cross_platform
        deep_urls = {ds.get("url", "") for ds in deep_sources + cross_platform if ds.get("url")}
        articles = [a for a in articles if a.get("url", "") not in deep_urls]

        # Combine deep_sources + cross_platform for context
        all_deep = deep_sources + cross_platform

        articles_ctx = format_articles_context(articles)
        deep_sources_ctx = format_deep_sources_context(all_deep)

        tavily_usage: list[dict] = []
        llm_usage: list[dict] = []
        errors: list[str] = []

        # Step 1: Gap check
        gap_query, gap_check_llm = _gap_check(question, articles_ctx, deep_sources_ctx)
        llm_usage.extend(gap_check_llm)

        # Step 2: Gap fill (if gap found)
        if gap_query:
            logger.info(f"Filling evidence gap: {gap_query}")
            gap_results, gap_usage = await _gap_fill(gap_query, category)
            tavily_usage.extend(gap_usage)

            # Append gap-fill results to articles context
            if gap_results:
                gap_articles = [
                    {
                        "title": r.get("title", "Gap fill result"),
                        "url": r.get("url", ""),
                        "content": r.get("content", ""),
                        "source": extract_domain(r.get("url", "")) or "unknown",
                        "score": r.get("score", 0),
                    }
                    for r in gap_results
                ]
                articles = articles + gap_articles
                articles_ctx = format_articles_context(articles)

        # Step 3: Evidence inventory
        evidence_inventory, evidence_llm = _build_evidence_inventory(
            question, articles_ctx, deep_sources_ctx
        )
        llm_usage.extend(evidence_llm)

        # Step 4: Probability assessment
        assessment, assessment_llm = _probability_assessment(
            question,
            market_probability,
            evidence_inventory,
            articles_ctx,
            deep_sources_ctx,
        )
        llm_usage.extend(assessment_llm)

        return {
            "articles": articles,  # May include gap-fill results
            "evidence_inventory": evidence_inventory.model_dump(),
            "assessment": assessment.model_dump(),
            "errors": errors,
            "tavily_usage": tavily_usage,
            "llm_usage": llm_usage,
        }

    except Exception as e:
        logger.exception("Analyst agent failed")
        market_probability = state.get("market_data", {}).get("probability", 0.5)
        return {
            "evidence_inventory": EvidenceInventory().model_dump(),
            "assessment": ProbabilityAssessment(
                probability=market_probability,
                confidence="low",
                reasoning=f"Analyst failed: {e}",
                key_factors={},
                market_probability=market_probability,
                divergence_explanation="",
            ).model_dump(),
            "errors": [f"Analyst agent error: {str(e)}"],
            "tavily_usage": [],
            "llm_usage": [],
        }
