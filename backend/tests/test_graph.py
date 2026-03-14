"""Tests for the LangGraph pipeline wiring."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from polymarket_analyzer.graph import build_graph
from polymarket_analyzer.state import PipelineState


class TestBuildGraph:
    def test_graph_compiles(self):
        """Graph should compile without errors."""
        graph = build_graph()
        assert graph is not None

    def test_graph_has_all_nodes(self):
        """Graph should contain all 5 agent nodes."""
        graph = build_graph()
        graph_data = graph.get_graph()
        node_ids = set(graph_data.nodes.keys())
        assert "market_data" in node_ids
        assert "researcher" in node_ids
        assert "deep_source" in node_ids
        assert "analyst" in node_ids
        assert "report_writer" in node_ids

    def test_graph_has_start_and_end(self):
        """Graph should have __start__ and __end__ nodes."""
        graph = build_graph()
        graph_data = graph.get_graph()
        node_ids = set(graph_data.nodes.keys())
        assert "__start__" in node_ids
        assert "__end__" in node_ids

    def test_graph_topology_start_to_market_data(self):
        """START should connect to market_data."""
        graph = build_graph()
        graph_data = graph.get_graph()
        edges = [(e.source, e.target) for e in graph_data.edges]
        assert ("__start__", "market_data") in edges

    def test_graph_topology_fan_out(self):
        """market_data should fan out to researcher and deep_source."""
        graph = build_graph()
        graph_data = graph.get_graph()
        edges = [(e.source, e.target) for e in graph_data.edges]
        assert ("market_data", "researcher") in edges
        assert ("market_data", "deep_source") in edges

    def test_graph_topology_fan_in(self):
        """researcher and deep_source should fan in to analyst."""
        graph = build_graph()
        graph_data = graph.get_graph()
        edges = [(e.source, e.target) for e in graph_data.edges]
        assert ("researcher", "analyst") in edges
        assert ("deep_source", "analyst") in edges

    def test_graph_topology_sequential_end(self):
        """analyst → report_writer → END."""
        graph = build_graph()
        graph_data = graph.get_graph()
        edges = [(e.source, e.target) for e in graph_data.edges]
        assert ("analyst", "report_writer") in edges
        assert ("report_writer", "__end__") in edges

    def test_graph_total_edges(self):
        """Graph should have exactly 7 edges."""
        graph = build_graph()
        graph_data = graph.get_graph()
        edges = list(graph_data.edges)
        assert len(edges) == 7

    def test_graph_node_count(self):
        """Graph should have 7 nodes (5 agents + __start__ + __end__)."""
        graph = build_graph()
        graph_data = graph.get_graph()
        assert len(graph_data.nodes) == 7


class TestGraphIntegration:
    """Integration test with all agents mocked."""

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_full_pipeline_mocked(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_report
    ):
        """All agents mocked — verifies data flows through the graph correctly."""
        # Market Data output
        mock_market.return_value = {
            "slug": "test-event",
            "market_data": {
                "question": "Will X happen?",
                "probability": 0.65,
                "volume": 1000000,
                "end_date": "2026-06-01",
            },
            "polymarket_page_content": "Page content...",
            "resolution_source_content": "",
            "classification": {
                "category": "politics",
                "search_queries": ["query1"],
                "key_entities": ["Entity A"],
                "has_resolution_source": False,
                "resolution_domain": None,
            },
            "errors": [],
            "tavily_usage": [{"agent": "market_data", "method": "extract"}],
        }

        # Researcher output
        mock_researcher.return_value = {
            "articles": [
                {"title": "News", "url": "https://news.com/1", "content": "c", "score": 0.9},
            ],
            "errors": [],
            "tavily_usage": [{"agent": "researcher", "method": "search"}],
        }

        # Deep Source output
        mock_deep.return_value = {
            "deep_sources": [
                {"url": "https://gov.com/data", "content": "data", "source_type": "official_data"},
            ],
            "cross_platform": [],
            "errors": [],
            "tavily_usage": [{"agent": "deep_source", "method": "map"}],
        }

        # Analyst output
        mock_analyst.return_value = {
            "articles": [
                {"title": "News", "url": "https://news.com/1", "content": "c", "score": 0.9},
            ],
            "evidence_inventory": {"verified_facts": [], "unverified_signals": [], "contradictions": []},
            "assessment": {
                "probability": 0.70,
                "confidence": "medium",
                "reasoning": "Based on evidence...",
                "key_factors": {},
                "market_probability": 0.65,
                "divergence_explanation": "",
            },
            "errors": [],
            "tavily_usage": [],
        }

        # Report Writer output
        mock_report.return_value = {
            "report": "# Test Report\n\nReport content.",
            "sources": {"news": ["https://news.com/1"]},
            "errors": [],
            "tavily_usage": [],
        }

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        # Verify final state has all expected fields
        assert result["slug"] == "test-event"
        assert result["market_data"]["question"] == "Will X happen?"
        assert len(result["articles"]) == 1
        assert len(result["deep_sources"]) == 1
        assert result["assessment"]["probability"] == 0.70
        assert "Test Report" in result["report"]

        # Verify parallel-safe aggregation of errors and tavily_usage
        assert isinstance(result["errors"], list)
        assert isinstance(result["tavily_usage"], list)
        # Should aggregate usage from market_data + researcher + deep_source
        assert len(result["tavily_usage"]) >= 3

        # Verify all agents were called
        mock_market.assert_called_once()
        mock_researcher.assert_called_once()
        mock_deep.assert_called_once()
        mock_analyst.assert_called_once()
        mock_report.assert_called_once()

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_errors_aggregate_across_agents(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_report
    ):
        """Errors from multiple agents should be aggregated via operator.add."""
        mock_market.return_value = {
            "slug": "s",
            "market_data": {"question": "Q", "probability": 0.5},
            "polymarket_page_content": "",
            "resolution_source_content": "",
            "classification": {"category": "general", "search_queries": ["q"]},
            "errors": ["Market warning"],
            "tavily_usage": [],
        }
        mock_researcher.return_value = {
            "articles": [],
            "errors": ["Search failed"],
            "tavily_usage": [],
        }
        mock_deep.return_value = {
            "deep_sources": [],
            "cross_platform": [],
            "errors": ["Map blocked"],
            "tavily_usage": [],
        }
        mock_analyst.return_value = {
            "evidence_inventory": {},
            "assessment": {"probability": 0.5, "confidence": "low"},
            "errors": [],
            "tavily_usage": [],
        }
        mock_report.return_value = {
            "report": "# Report",
            "sources": {},
            "errors": [],
            "tavily_usage": [],
        }

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        # Errors from market_data, researcher, and deep_source should all be present
        assert "Market warning" in result["errors"]
        assert "Search failed" in result["errors"]
        assert "Map blocked" in result["errors"]
        assert len(result["errors"]) == 3
