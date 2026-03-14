"""LangGraph pipeline wiring for the Polymarket analyzer.

Topology (fan-out/fan-in DAG):
    START → market_data → [researcher | deep_source] (parallel) → analyst → report_writer → END
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from polymarket_analyzer.agents.analyst import analyst_agent
from polymarket_analyzer.agents.deep_source import deep_source_agent
from polymarket_analyzer.agents.market_data import market_data_agent
from polymarket_analyzer.agents.report_writer import report_writer_agent
from polymarket_analyzer.agents.researcher import researcher_agent
from polymarket_analyzer.state import PipelineState


def build_graph() -> StateGraph:
    """Build the LangGraph StateGraph with fan-out/fan-in topology.

    Returns the compiled graph ready for invocation.
    """
    graph = StateGraph(PipelineState)

    # Add agent nodes
    graph.add_node("market_data", market_data_agent)
    graph.add_node("researcher", researcher_agent)
    graph.add_node("deep_source", deep_source_agent)
    graph.add_node("analyst", analyst_agent)
    graph.add_node("report_writer", report_writer_agent)

    # Wire edges: START → market_data
    graph.add_edge(START, "market_data")

    # Fan-out: market_data → [researcher, deep_source] (parallel)
    graph.add_edge("market_data", "researcher")
    graph.add_edge("market_data", "deep_source")

    # Fan-in: [researcher, deep_source] → analyst
    graph.add_edge("researcher", "analyst")
    graph.add_edge("deep_source", "analyst")

    # Sequential: analyst → report_writer → END
    graph.add_edge("analyst", "report_writer")
    graph.add_edge("report_writer", END)

    return graph.compile()
