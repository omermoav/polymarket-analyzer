"""Supplementary enrichment agent — triggered when Analyst confidence is low.

Runs additional targeted searches to strengthen the evidence base,
then re-runs evidence inventory and probability assessment.
Only executes when the graph's conditional edge routes here.
"""

from __future__ import annotations

import asyncio
import json
import logging

from polymarket_analyzer.clients.openai_client import get_openai
from polymarket_analyzer.clients.tavily_client import get_async_tavily
from polymarket_analyzer.config import get_settings
from polymarket_analyzer.state import (
    Article,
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
from polymarket_analyzer.utils.filters import (
    deduplicate_by_url,
    filter_by_score,
)

logger = logging.getLogger(__name__)


def _topic_for_category(category: str) -> str:
    """Choose Tavily search topic based on market category."""
    if category in {"politics", "sports", "entertainment"}:
        return "news"
    if category in {"crypto", "business"}:
        return "finance"
    return "general"


def _generate_enrichment_queries(
    question: str,
    assessment: dict,
    evidence_inventory: dict,
) -> tuple[list[str], list[dict]]:
    """Use LLM to generate targeted queries addressing evidence weaknesses.

    Returns (queries, llm_usage).
    """
    import time as _time

    settings = get_settings()
    client = get_openai()

    verified = evidence_inventory.get("verified_facts", [])
    signals = evidence_inventory.get("unverified_signals", [])
    contradictions = evidence_inventory.get("contradictions", [])

    # Format evidence items so the LLM can identify specific gaps
    verified_str = "\n".join(
        f"- {f.get('fact', str(f))}" for f in verified[:8]
    ) or "None"
    signals_str = "\n".join(
        f"- {s.get('signal', str(s))}" for s in signals[:5]
    ) or "None"
    contradictions_str = "\n".join(
        f"- {c.get('claim_a', '')} vs {c.get('claim_b', '')}" for c in contradictions[:3]
    ) or "None"

    prompt = f"""You are improving a prediction market analysis that has LOW confidence due to insufficient evidence.

Market Question: {question}

Current Assessment:
- Probability: {assessment.get("probability", 0):.0%}
- Confidence: {assessment.get("confidence", "low")}
- Reasoning: {assessment.get("reasoning", "")[:500]}

Evidence Already Collected:
Verified Facts ({len(verified)}):
{verified_str}

Unverified Signals ({len(signals)}):
{signals_str}

Contradictions ({len(contradictions)}):
{contradictions_str}

Generate 2-3 targeted search queries that would address the biggest evidence gaps.
Focus on:
- Missing factual data that would strengthen or weaken the probability estimate
- Authoritative sources not yet consulted
- Recent developments that might change the analysis

Respond with JSON: {{"queries": ["query 1", "query 2", "query 3"]}}"""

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
        usage = [make_llm_usage(
            "enrichment", "query_generation", response, elapsed,
            prompt=prompt, response_text=response_text,
        )]
        queries = data.get("queries", [])[:3]
        return queries, usage
    except Exception as e:
        logger.warning(f"Enrichment query generation failed: {e}")
        return [question], []


async def _enrichment_search(
    queries: list[str], category: str,
) -> tuple[list[dict], list[dict]]:
    """Run parallel searches for enrichment queries. Returns (results, usage)."""
    client = get_async_tavily()
    usage: list[dict] = []

    search_kwargs = {
        "search_depth": "advanced",
        "topic": _topic_for_category(category),
        "max_results": 8,
        "chunks_per_source": 3,
        "include_usage": True,
    }

    responses = await asyncio.gather(
        *(client.search(q, **search_kwargs) for q in queries),
        return_exceptions=True,
    )

    all_results = []
    for query, response in zip(queries, responses):
        if isinstance(response, Exception):
            logger.warning(f"Enrichment search failed for '{query}': {response}")
            continue

        results = response.get("results", [])
        all_results.extend(results)
        credits = response.get("usage", {}).get("search_api_credits", 2)
        resp_time = int(response.get("response_time", 0) * 1000)
        per_query_kwargs = {**search_kwargs, "query": query}
        usage.append(
            TavilyUsage(
                agent="enrichment",
                method="search",
                query_or_url=f"enrichment: {query[:100]}",
                credits=credits,
                response_time_ms=resp_time,
                result_count=len(results),
                request_args=format_tavily_request("search", **per_query_kwargs),
                response_preview=format_tavily_response("search", response),
            ).model_dump()
        )

    return all_results, usage


def _rebuild_evidence_and_assessment(
    question: str,
    market_probability: float,
    articles_ctx: str,
    deep_sources_ctx: str,
    prior_assessment: dict | None = None,
) -> tuple[EvidenceInventory, ProbabilityAssessment, list[dict]]:
    """Re-run evidence inventory and probability assessment with enriched data.

    Returns (evidence_inventory, assessment, llm_usage).
    """
    import time as _time

    settings = get_settings()
    client = get_openai()
    llm_usage: list[dict] = []

    # Build prior assessment context
    prior_ctx = ""
    if prior_assessment:
        prior_ctx = f"""
Previous Assessment (LOW confidence — additional evidence has been gathered):
- Probability: {prior_assessment.get("probability", 0):.0%}
- Confidence: {prior_assessment.get("confidence", "low")}
- Reasoning: {prior_assessment.get("reasoning", "")[:300]}
"""

    # Combined prompt: evidence inventory + probability assessment in one call
    # to minimize LLM calls and latency
    prompt = f"""You are re-analyzing a prediction market question with additional evidence.

Market Question: {question}
Current Market Probability: {market_probability:.2f}
{prior_ctx}

NEWS ARTICLES:
{articles_ctx[:8000]}

DEEP SOURCES:
{deep_sources_ctx[:8000]}

Perform two tasks:

1. EVIDENCE INVENTORY: Categorize all evidence into:
   - verified_facts: [{{"fact": "...", "source": "..."}}]
   - unverified_signals: [{{"signal": "...", "source": "..."}}]
   - contradictions: [{{"claim_a": "...", "claim_b": "...", "sources": "..."}}]

2. PROBABILITY ASSESSMENT: Based on all evidence, assess:
   - probability (0.0-1.0): Your independent estimate
   - confidence (high/medium/low): Based on evidence strength
   - reasoning: Detailed evidence-based argument
   - key_factors: {{"bull_case": [...], "bear_case": [...]}}
   - market_probability: {market_probability}
   - divergence_explanation: If |estimate - market| > 10pp, explain why

Respond with JSON:
{{
    "evidence_inventory": {{
        "verified_facts": [...],
        "unverified_signals": [...],
        "contradictions": [...]
    }},
    "assessment": {{
        "probability": 0.XX,
        "confidence": "...",
        "reasoning": "...",
        "key_factors": {{"bull_case": [...], "bear_case": [...]}},
        "market_probability": {market_probability},
        "divergence_explanation": "..."
    }}
}}"""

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
        llm_usage.append(make_llm_usage(
            "enrichment", "re_assessment", response, elapsed,
            prompt=prompt, response_text=response_text,
        ))

        evidence = EvidenceInventory(**data.get("evidence_inventory", {}))

        assess_data = data.get("assessment", {})
        assess_data["market_probability"] = market_probability
        assess_data["probability"] = max(0.0, min(1.0, float(assess_data.get("probability", 0.5))))
        assessment = ProbabilityAssessment(**assess_data)

        return evidence, assessment, llm_usage

    except Exception as e:
        logger.warning(f"Enrichment re-assessment failed: {e}")
        return EvidenceInventory(), ProbabilityAssessment(
            probability=market_probability,
            confidence="low",
            reasoning=f"Re-assessment failed: {e}",
            key_factors={},
            market_probability=market_probability,
            divergence_explanation="",
        ), llm_usage


async def enrichment_agent(state: PipelineState) -> dict:
    """Enrichment agent — runs when Analyst confidence is low.

    Steps:
    1. Generate targeted queries from assessment weaknesses
    2. Run parallel searches
    3. Merge new results with existing articles (deduped)
    4. Re-run evidence inventory + probability assessment
    """
    try:
        market_data = state.get("market_data", {})
        classification = state.get("classification", {})
        question = market_data.get("question", "")
        market_probability = market_data.get("probability", 0.5)
        category = classification.get("category", "general")

        assessment = state.get("assessment", {})
        evidence_inventory = state.get("evidence_inventory", {})
        existing_articles = state.get("articles", [])
        deep_sources = state.get("deep_sources", [])
        cross_platform = state.get("cross_platform", [])

        tavily_usage: list[dict] = []
        llm_usage: list[dict] = []

        # Step 1: Generate targeted queries
        queries, query_llm = _generate_enrichment_queries(
            question, assessment, evidence_inventory,
        )
        llm_usage.extend(query_llm)

        if not queries:
            logger.info("Enrichment: no queries generated, skipping")
            return {
                "errors": [],
                "tavily_usage": [],
                "llm_usage": llm_usage,
            }

        logger.info(f"Enrichment: running {len(queries)} additional searches")

        # Step 2: Parallel searches
        raw_results, search_usage = await _enrichment_search(queries, category)
        tavily_usage.extend(search_usage)

        if not raw_results:
            logger.info("Enrichment: no new results found")
            return {
                "errors": [],
                "tavily_usage": tavily_usage,
                "llm_usage": llm_usage,
            }

        # Step 3: Filter, dedup, and merge with existing articles
        settings = get_settings()
        filtered = filter_by_score(raw_results, min_score=settings.min_relevance_score)
        deduped = deduplicate_by_url(filtered)

        # Remove URLs already in existing articles
        existing_urls = {a.get("url", "") for a in existing_articles}
        new_results = [r for r in deduped if r.get("url", "") not in existing_urls]

        new_articles = []
        for r in new_results[:10]:  # Cap new additions
            try:
                article = Article(
                    title=r.get("title", "Untitled"),
                    url=r.get("url", ""),
                    content=r.get("content", ""),
                    source=extract_domain(r.get("url", "")) or "unknown",
                    score=r.get("score", 0.0),
                    published_date=r.get("published_date"),
                )
                new_articles.append(article.model_dump())
            except Exception:
                continue

        merged_articles = existing_articles + new_articles

        # Step 4: Re-run evidence inventory + assessment with enriched data
        all_deep = deep_sources + cross_platform
        articles_ctx = format_articles_context(merged_articles)
        deep_sources_ctx = format_deep_sources_context(all_deep)

        new_evidence, new_assessment, reassess_llm = _rebuild_evidence_and_assessment(
            question, market_probability, articles_ctx, deep_sources_ctx,
            prior_assessment=assessment,
        )
        llm_usage.extend(reassess_llm)

        logger.info(
            f"Enrichment: added {len(new_articles)} articles, "
            f"confidence {assessment.get('confidence')} → {new_assessment.confidence}"
        )

        return {
            "articles": merged_articles,
            "evidence_inventory": new_evidence.model_dump(),
            "assessment": new_assessment.model_dump(),
            "errors": [],
            "tavily_usage": tavily_usage,
            "llm_usage": llm_usage,
        }

    except Exception as e:
        logger.exception("Enrichment agent failed")
        return {
            "errors": [f"Enrichment agent error: {str(e)}"],
            "tavily_usage": [],
            "llm_usage": [],
        }
