"""REST API endpoints for the Polymarket analyzer."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from polymarket_analyzer.api.auth import get_current_user
from polymarket_analyzer.db.mongodb import (
    complete_analysis,
    create_analysis,
    fail_analysis,
    get_analysis,
    list_analyses,
    update_judge_result,
    update_research_comparison,
)
from polymarket_analyzer.db.pipeline_logger import PipelineLogger

logger = logging.getLogger(__name__)

router = APIRouter()


# --- Request/Response Models ---


class AnalyzeRequest(BaseModel):
    url: str = Field(description="Polymarket event URL")
    market_id: str | None = Field(
        default=None,
        description="Optional: select a specific market in multi-market events",
    )


class AnalyzeResponse(BaseModel):
    analysis_id: str
    status: str


class AnalysisListItem(BaseModel):
    id: str = Field(alias="_id")
    polymarket_url: str
    status: str
    created_at: str | None = None
    execution_time_ms: int | None = None
    market_data: dict | None = None

    model_config = {"populate_by_name": True}


# --- Background Pipeline Runner ---


async def _run_pipeline_background(
    analysis_id: str, url: str, market_id: str = "",
) -> None:
    """Run the full pipeline in the background and update MongoDB."""
    pipeline_logger = PipelineLogger(analysis_id)

    start_time = time.time()
    try:
        from polymarket_analyzer.graph import build_graph

        graph = build_graph()

        # Run the pipeline
        result = await graph.ainvoke({
            "polymarket_url": url,
            "analysis_id": analysis_id,
            "market_id": market_id,
        })

        elapsed_ms = int((time.time() - start_time) * 1000)

        # Log per-agent usage from the aggregated tavily_usage
        for usage_entry in result.get("tavily_usage", []):
            agent = usage_entry.get("agent", "unknown")
            pipeline_logger.log_tavily_call(
                agent_name=agent,
                method=usage_entry.get("method", ""),
                query_or_url=usage_entry.get("query_or_url", ""),
                response_time_ms=usage_entry.get("response_time_ms", 0),
                credits=usage_entry.get("credits", 0),
                result_count=usage_entry.get("result_count", 0),
                request_args=usage_entry.get("request_args", ""),
                response_preview=usage_entry.get("response_preview", ""),
            )

        # Log per-agent LLM usage
        for llm_entry in result.get("llm_usage", []):
            agent = llm_entry.get("agent", "unknown")
            pipeline_logger.log_llm_call(
                agent_name=agent,
                purpose=llm_entry.get("purpose", ""),
                model=llm_entry.get("model", ""),
                input_tokens=llm_entry.get("input_tokens", 0),
                output_tokens=llm_entry.get("output_tokens", 0),
                response_time_ms=llm_entry.get("response_time_ms", 0),
                prompt=llm_entry.get("prompt", ""),
                response_text=llm_entry.get("response_text", ""),
            )

        complete_analysis(analysis_id, result, elapsed_ms)
        logger.info(
            f"Analysis {analysis_id} completed in {elapsed_ms}ms"
        )

    except Exception as e:
        elapsed_ms = int((time.time() - start_time) * 1000)
        error_msg = f"Pipeline failed: {str(e)}"
        fail_analysis(analysis_id, error_msg)
        logger.exception(f"Analysis {analysis_id} failed: {e}")


# --- Endpoints ---


@router.post("/analyze", response_model=AnalyzeResponse)
async def start_analysis(
    request: AnalyzeRequest,
    background_tasks: BackgroundTasks,
    user_email: str = Depends(get_current_user),
):
    """Start a new Polymarket analysis pipeline."""
    # Validate URL
    if "polymarket.com/event/" not in request.url:
        raise HTTPException(
            status_code=400,
            detail="URL must be a Polymarket event URL (e.g., https://polymarket.com/event/...)",
        )

    # Create analysis document
    analysis_id = str(uuid.uuid4())[:12]
    create_analysis(request.url, analysis_id, user_email=user_email)

    # Run pipeline in background
    background_tasks.add_task(
        _run_pipeline_background, analysis_id, request.url, request.market_id or "",
    )

    return AnalyzeResponse(analysis_id=analysis_id, status="running")


@router.get("/event/markets")
async def get_event_markets(url: str, _user: str = Depends(get_current_user)):
    """Fetch all markets for a Polymarket event URL.

    Returns a list of market summaries for the selection UI.
    Single-market events return a list of one item.
    """
    from polymarket_analyzer.clients.polymarket import fetch_event, parse_all_markets
    from polymarket_analyzer.utils.helpers import extract_slug

    slug = extract_slug(url)
    if not slug:
        raise HTTPException(
            status_code=400,
            detail="Could not extract event slug from URL",
        )

    try:
        event = await fetch_event(slug)
    except Exception as e:
        logger.exception(f"Failed to fetch event for slug: {slug}")
        raise HTTPException(
            status_code=502,
            detail=f"Failed to fetch event from Polymarket: {str(e)}",
        )

    if not event:
        raise HTTPException(
            status_code=404,
            detail=f"No event found for slug: {slug}",
        )

    markets = parse_all_markets(event)
    return {
        "slug": slug,
        "title": event.get("title", ""),
        "markets": markets,
    }


@router.get("/analysis/{analysis_id}")
async def get_analysis_endpoint(analysis_id: str, user_email: str = Depends(get_current_user)):
    """Fetch a single analysis by ID."""
    doc = get_analysis(analysis_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Analysis not found")

    # Authorization: only the owner can view their analysis
    if doc.get("user_email") and doc["user_email"] != user_email:
        raise HTTPException(status_code=404, detail="Analysis not found")

    # Convert _id to string for JSON serialization
    doc["_id"] = str(doc["_id"])
    # Convert datetime objects to ISO strings
    for field in ("created_at", "completed_at"):
        if doc.get(field):
            doc[field] = doc[field].isoformat()
    return doc


@router.get("/analyses")
async def list_analyses_endpoint(
    limit: int = 20, skip: int = 0, user_email: str = Depends(get_current_user),
):
    """List analyses sorted by creation date (newest first), scoped to current user."""
    docs = list_analyses(limit=limit, skip=skip, user_email=user_email)
    for doc in docs:
        doc["_id"] = str(doc["_id"])
        for field in ("created_at", "completed_at"):
            if doc.get(field):
                doc[field] = doc[field].isoformat()
    return docs


@router.get("/analysis/{analysis_id}/logs")
async def get_analysis_logs(analysis_id: str, user_email: str = Depends(get_current_user)):
    """Get execution logs for an analysis."""
    doc = get_analysis(analysis_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Analysis not found")

    # Authorization: only the owner can view their analysis logs
    if doc.get("user_email") and doc["user_email"] != user_email:
        raise HTTPException(status_code=404, detail="Analysis not found")

    pipeline_logger = PipelineLogger(analysis_id)
    logs = pipeline_logger.get_logs()

    # Convert datetime objects in logs
    for log in logs:
        for field in ("started_at", "completed_at"):
            if log.get(field):
                log[field] = log[field].isoformat()
        for call in log.get("tavily_calls", []):
            if call.get("timestamp"):
                call["timestamp"] = call["timestamp"].isoformat()
        for call in log.get("llm_calls", []):
            if call.get("timestamp"):
                call["timestamp"] = call["timestamp"].isoformat()

    return {"analysis_id": analysis_id, "logs": logs}


@router.post("/analysis/{analysis_id}/compare")
async def trigger_research_comparison(
    analysis_id: str, force: bool = False, user_email: str = Depends(get_current_user),
):
    """Trigger a Tavily Research API comparison for a completed analysis."""
    doc = get_analysis(analysis_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Analysis not found")

    # Authorization: only the owner can trigger comparisons
    if doc.get("user_email") and doc["user_email"] != user_email:
        raise HTTPException(status_code=404, detail="Analysis not found")

    if doc.get("status") != "completed":
        raise HTTPException(
            status_code=400,
            detail="Analysis must be completed before comparison",
        )
    # Return cached result only if it completed successfully and not forced
    if not force and doc.get("tavily_research_result") and doc.get("tavily_research_time_ms") is not None:
        return {
            "status": "already_completed",
            "result": doc["tavily_research_result"],
            "sources": doc.get("tavily_research_sources", []),
            "time_ms": doc.get("tavily_research_time_ms"),
        }

    # Run Research API
    try:
        from polymarket_analyzer.clients.tavily_client import get_sync_tavily

        client = get_sync_tavily()
        market_data = doc.get("market_data", {})
        question = market_data.get("question", "")
        probability = market_data.get("probability", 0)
        end_date = market_data.get("end_date", "")

        prompt = (
            f'Analyze the prediction market question: "{question}". '
            f"Current market probability: {probability:.0%}. "
            f"Market closes: {end_date}. "
            f"Research: latest news, expert analysis, key factors for/against, "
            f"probability assessment."
        )

        start = time.time()
        response = client.research(
            input=prompt,
            model="mini",
        )

        # Poll for completion (SDK uses "request_id" field)
        research_id = response.get("request_id") or response.get("id")
        if not research_id:
            raise ValueError(f"No request_id in research response: {response}")

        result = response  # fallback
        for _ in range(60):  # Max 60 polls (~5 min)
            await asyncio.sleep(5)
            result = client.get_research(research_id)
            if result.get("status") in ("completed", "failed"):
                break

        elapsed_ms = int((time.time() - start) * 1000)

        if result.get("status") == "completed":
            # SDK returns "content" for the report text
            research_result = result.get("content", result.get("report", ""))
            research_sources = result.get("sources", [])
        else:
            research_result = f"Research API failed: {result.get('error', 'unknown')}"
            research_sources = []

        update_research_comparison(
            analysis_id, research_result, research_sources, elapsed_ms
        )

        return {
            "status": "completed",
            "result": research_result,
            "sources": research_sources,
            "time_ms": elapsed_ms,
        }

    except Exception as e:
        logger.exception(f"Research comparison failed for {analysis_id}")
        raise HTTPException(
            status_code=500,
            detail="Research API comparison failed. Please try again.",
        )


@router.post("/analysis/{analysis_id}/judge")
async def trigger_llm_judge(
    analysis_id: str, force: bool = False, user_email: str = Depends(get_current_user),
):
    """Run an LLM judge to compare the pipeline report vs Research API report."""
    doc = get_analysis(analysis_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Analysis not found")

    # Authorization: only the owner can trigger judge
    if doc.get("user_email") and doc["user_email"] != user_email:
        raise HTTPException(status_code=404, detail="Analysis not found")

    if not doc.get("tavily_research_result"):
        raise HTTPException(
            status_code=400,
            detail="Research API comparison must be run first",
        )

    # Return cached result unless forced
    if not force and doc.get("llm_judge_result"):
        return doc["llm_judge_result"]

    try:
        import json

        from polymarket_analyzer.clients.openai_client import get_openai
        from polymarket_analyzer.config import get_settings

        settings = get_settings()
        client = get_openai()

        market_data = doc.get("market_data", {})
        question = market_data.get("question", "Unknown")
        probability = market_data.get("probability", 0)

        pipeline_report = doc.get("report", "")
        research_report = doc.get("tavily_research_result", "")

        # Build the judge prompt
        prompt = f"""You are an expert evaluator comparing two research reports about a prediction market question.

## Market Question
"{question}"
Current market probability: {probability:.0%}

## Report A: Multi-Agent Pipeline Report
{pipeline_report[:12000]}

## Report B: Research API Report
{research_report[:12000]}

## Evaluation Instructions

Score each report on the following 5 dimensions (1-10 scale). Be rigorous, objective, and fair.
For each dimension, provide a score for BOTH reports and a brief explanation.

**Dimensions:**
1. **Factual Accuracy & Evidence Quality**: Are claims grounded in cited, verifiable sources? Is evidence concrete (data, quotes, dates) rather than vague? Are sources authoritative?
2. **Analytical Depth**: Does the report go beyond summarizing news to provide genuine reasoning? Does it consider multiple perspectives, bull/bear cases, and uncertainties?
3. **Source Diversity & Coverage**: Does the report draw from a variety of independent sources and perspectives? Are primary/authoritative sources used (not just news aggregators)?
4. **Structure & Clarity**: Is the report well-organized, easy to follow, with clear sections? Is the writing concise and professional?
5. **Actionability**: How useful is this report for someone deciding whether to trade on this market? Does it provide a clear probability assessment with supporting reasoning?

After scoring all dimensions, provide:
- An **overall score** (1-10) for each report (not a simple average — weight dimensions by importance for the prediction market use case)
- A **verdict** (2-3 sentences): which report is more useful and why, noting key strengths and weaknesses of each

Respond in JSON format:
{{
  "dimensions": [
    {{
      "name": "Factual Accuracy & Evidence Quality",
      "pipeline_score": <int 1-10>,
      "research_score": <int 1-10>,
      "explanation": "<brief comparison>"
    }},
    // ... all 5 dimensions
  ],
  "pipeline_overall": <int 1-10>,
  "research_overall": <int 1-10>,
  "verdict": "<2-3 sentence summary>"
}}"""

        start = time.time()
        response = await asyncio.to_thread(
            client.chat.completions.create,
            model=settings.judge_model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.3,
        )
        elapsed_ms = int((time.time() - start) * 1000)

        raw = response.choices[0].message.content
        result = json.loads(raw)
        result["model"] = settings.judge_model
        result["time_ms"] = elapsed_ms

        update_judge_result(analysis_id, result)
        return result

    except Exception as e:
        logger.exception(f"LLM judge failed for {analysis_id}")
        raise HTTPException(
            status_code=500,
            detail="LLM quality assessment failed. Please try again.",
        )
