"""LangGraph pipeline wiring for the Polymarket analyzer.

Topology (fan-out/fan-in DAG with conditional enrichment):
    START → market_data → [researcher | deep_source] (parallel) → analyst
         → {confidence check} → enrichment (if low) → report_writer → END
                              → report_writer (if sufficient) → END
"""

from __future__ import annotations

import asyncio
import functools
import logging

from langgraph.graph import END, START, StateGraph

from polymarket_analyzer.agents.analyst import analyst_agent
from polymarket_analyzer.agents.deep_source import deep_source_agent
from polymarket_analyzer.agents.enrichment import enrichment_agent
from polymarket_analyzer.agents.market_data import market_data_agent
from polymarket_analyzer.agents.report_writer import report_writer_agent
from polymarket_analyzer.agents.researcher import researcher_agent
from polymarket_analyzer.db.pipeline_logger import PipelineLogger
from polymarket_analyzer.state import PipelineState

logger = logging.getLogger(__name__)


def _make_summary(agent_name: str, result: dict) -> str:
    """Build a short output summary from agent result for the progress UI."""
    if agent_name == "market_data":
        md = result.get("market_data", {})
        q = md.get("question", "")
        cat = result.get("classification", {}).get("category", "")
        return f"{q[:80]}" + (f" ({cat})" if cat else "") if q else "Market data collected"
    elif agent_name == "researcher":
        count = len(result.get("articles", []))
        return f"Found {count} relevant articles"
    elif agent_name == "deep_source":
        ds_count = len(result.get("deep_sources", []))
        cp_count = len(result.get("cross_platform", []))
        return f"{ds_count} deep sources, {cp_count} cross-platform"
    elif agent_name == "analyst":
        assessment = result.get("assessment", {})
        prob = assessment.get("probability")
        conf = assessment.get("confidence", "")
        if prob is not None:
            return f"Estimate: {prob:.0%} ({conf} confidence)"
        return "Analysis complete"
    elif agent_name == "enrichment":
        new_articles = len(result.get("articles", [])) - len(result.get("_prev_articles", []))
        assessment = result.get("assessment", {})
        conf = assessment.get("confidence", "")
        return f"Added evidence, confidence now {conf}" if conf else f"Added {new_articles} sources"
    elif agent_name == "report_writer":
        report_len = len(result.get("report", ""))
        return f"Report generated ({report_len:,} chars)"
    return "Completed"


AGENT_TIMEOUT_SECONDS = 120  # Per-agent timeout (2 minutes)


def _wrap_agent(agent_name: str, agent_fn):
    """Wrap an agent function with timeout and PipelineLogger start/complete/error calls."""

    @functools.wraps(agent_fn)
    async def wrapper(state: PipelineState) -> dict:
        analysis_id = state.get("analysis_id", "")
        pl = None

        if analysis_id:
            try:
                pl = PipelineLogger(analysis_id)
                pl.log_agent_start(agent_name)
            except Exception as e:
                logger.warning(f"Failed to log agent start for {agent_name}: {e}")
                pl = None

        try:
            result = await asyncio.wait_for(
                agent_fn(state), timeout=AGENT_TIMEOUT_SECONDS,
            )

            if pl:
                try:
                    summary = _make_summary(agent_name, result)
                    errors = result.get("errors", [])
                    if errors:
                        summary += f" (with {len(errors)} warning(s))"
                    pl.log_agent_complete(agent_name, summary)
                except Exception as e:
                    logger.warning(f"Failed to log agent complete for {agent_name}: {e}")

            return result

        except asyncio.TimeoutError:
            msg = f"{agent_name} timed out after {AGENT_TIMEOUT_SECONDS}s"
            logger.error(msg)
            if pl:
                try:
                    pl.log_agent_error(agent_name, msg)
                except Exception:
                    pass
            return {"errors": [msg]}

        except Exception as e:
            if pl:
                try:
                    pl.log_agent_error(agent_name, str(e))
                except Exception:
                    pass
            raise

    return wrapper


def _needs_enrichment(state: PipelineState) -> str:
    """Route to enrichment if analyst confidence is low, otherwise to report_writer."""
    assessment = state.get("assessment", {})
    confidence = assessment.get("confidence", "low")
    if confidence == "low":
        logger.info("Low confidence detected — routing to enrichment")
        return "enrichment"
    return "report_writer"


def build_graph() -> StateGraph:
    """Build the LangGraph StateGraph with fan-out/fan-in topology and conditional enrichment.

    Topology:
        START → market_data → [researcher, deep_source] (parallel)
             → analyst → {confidence check}
                → enrichment (low) → report_writer → END
                → report_writer (medium/high) → END

    Returns the compiled graph ready for invocation.
    """
    graph = StateGraph(PipelineState)

    # Add agent nodes (wrapped with progress logging)
    graph.add_node("market_data", _wrap_agent("market_data", market_data_agent))
    graph.add_node("researcher", _wrap_agent("researcher", researcher_agent))
    graph.add_node("deep_source", _wrap_agent("deep_source", deep_source_agent))
    graph.add_node("analyst", _wrap_agent("analyst", analyst_agent))
    graph.add_node("enrichment", _wrap_agent("enrichment", enrichment_agent))
    graph.add_node("report_writer", _wrap_agent("report_writer", report_writer_agent))

    # Wire edges: START → market_data
    graph.add_edge(START, "market_data")

    # Fan-out: market_data → [researcher, deep_source] (parallel)
    graph.add_edge("market_data", "researcher")
    graph.add_edge("market_data", "deep_source")

    # Fan-in: [researcher, deep_source] → analyst
    graph.add_edge("researcher", "analyst")
    graph.add_edge("deep_source", "analyst")

    # Conditional: analyst → enrichment (low confidence) or report_writer (sufficient)
    graph.add_conditional_edges(
        "analyst",
        _needs_enrichment,
        {"enrichment": "enrichment", "report_writer": "report_writer"},
    )

    # enrichment → report_writer
    graph.add_edge("enrichment", "report_writer")

    # report_writer → END
    graph.add_edge("report_writer", END)

    return graph.compile()
