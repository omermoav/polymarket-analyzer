"""Tests for the LangGraph pipeline wiring."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from polymarket_analyzer.graph import AGENT_TIMEOUT_SECONDS, _needs_enrichment, _wrap_agent, build_graph
from polymarket_analyzer.state import PipelineState


class TestBuildGraph:
    def test_graph_compiles(self):
        """Graph should compile without errors."""
        graph = build_graph()
        assert graph is not None

    def test_graph_has_all_nodes(self):
        """Graph should contain all 6 agent nodes."""
        graph = build_graph()
        graph_data = graph.get_graph()
        node_ids = set(graph_data.nodes.keys())
        assert "market_data" in node_ids
        assert "researcher" in node_ids
        assert "deep_source" in node_ids
        assert "analyst" in node_ids
        assert "enrichment" in node_ids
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

    def test_graph_topology_conditional_and_end(self):
        """analyst → enrichment|report_writer (conditional), enrichment → report_writer, report_writer → END."""
        graph = build_graph()
        graph_data = graph.get_graph()
        edges = [(e.source, e.target) for e in graph_data.edges]
        assert ("analyst", "enrichment") in edges
        assert ("analyst", "report_writer") in edges
        assert ("enrichment", "report_writer") in edges
        assert ("report_writer", "__end__") in edges

    def test_graph_total_edges(self):
        """Graph should have exactly 9 edges (including conditional)."""
        graph = build_graph()
        graph_data = graph.get_graph()
        edges = list(graph_data.edges)
        assert len(edges) == 9

    def test_graph_node_count(self):
        """Graph should have 8 nodes (6 agents + __start__ + __end__)."""
        graph = build_graph()
        graph_data = graph.get_graph()
        assert len(graph_data.nodes) == 8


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
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_errors_aggregate_across_agents(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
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
        # Enrichment runs because analyst confidence is "low"
        mock_enrichment.return_value = {
            "articles": [],
            "evidence_inventory": {},
            "assessment": {"probability": 0.5, "confidence": "medium"},
            "errors": ["Enrichment warning"],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_report.return_value = {
            "report": "# Report",
            "sources": {},
            "errors": [],
            "tavily_usage": [],
        }

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        # Errors from market_data, researcher, deep_source, and enrichment should all be present
        assert "Market warning" in result["errors"]
        assert "Search failed" in result["errors"]
        assert "Map blocked" in result["errors"]
        assert "Enrichment warning" in result["errors"]
        assert len(result["errors"]) == 4


# --- Workstream C1: _needs_enrichment unit tests ---


class TestNeedsEnrichment:
    def test_low_confidence_routes_to_enrichment(self):
        state = {"assessment": {"confidence": "low"}}
        assert _needs_enrichment(state) == "enrichment"

    def test_medium_confidence_routes_to_report(self):
        state = {"assessment": {"confidence": "medium"}}
        assert _needs_enrichment(state) == "report_writer"

    def test_high_confidence_routes_to_report(self):
        state = {"assessment": {"confidence": "high"}}
        assert _needs_enrichment(state) == "report_writer"

    def test_missing_assessment_routes_to_enrichment(self):
        """Default confidence is 'low', so missing assessment → enrichment."""
        assert _needs_enrichment({}) == "enrichment"


# --- Helpers for integration tests ---


def _mock_market_output():
    return {
        "slug": "test-event",
        "market_data": {"question": "Will X happen?", "probability": 0.65},
        "polymarket_page_content": "",
        "resolution_source_content": "",
        "classification": {"category": "politics", "search_queries": ["q1"]},
        "errors": [],
        "tavily_usage": [],
        "llm_usage": [],
    }


def _mock_researcher_output():
    return {
        "articles": [{"title": "News", "url": "https://news.com/1", "content": "c", "score": 0.9}],
        "errors": [],
        "tavily_usage": [],
        "llm_usage": [],
    }


def _mock_deep_source_output():
    return {
        "deep_sources": [{"url": "https://gov.com/data", "content": "data", "source_type": "official_data"}],
        "cross_platform": [],
        "errors": [],
        "tavily_usage": [],
        "llm_usage": [],
    }


def _mock_report_output():
    return {
        "report": "# Report\nContent.",
        "sources": {},
        "errors": [],
        "tavily_usage": [],
        "llm_usage": [],
    }


# --- Workstream C2: Enrichment path integration tests ---


class TestGraphEnrichmentPath:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_enrichment_path_invoked(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
    ):
        """Low confidence from analyst should trigger enrichment, then report_writer."""
        mock_market.return_value = _mock_market_output()
        mock_researcher.return_value = _mock_researcher_output()
        mock_deep.return_value = _mock_deep_source_output()
        mock_analyst.return_value = {
            "articles": [{"title": "News", "url": "https://news.com/1", "content": "c", "score": 0.9}],
            "evidence_inventory": {"verified_facts": [], "unverified_signals": [], "contradictions": []},
            "assessment": {"probability": 0.50, "confidence": "low", "reasoning": "Insufficient"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_enrichment.return_value = {
            "articles": [
                {"title": "News", "url": "https://news.com/1", "content": "c", "score": 0.9},
                {"title": "Enriched", "url": "https://new.com/2", "content": "n", "score": 0.8},
            ],
            "evidence_inventory": {"verified_facts": [{"fact": "New fact"}], "unverified_signals": [], "contradictions": []},
            "assessment": {"probability": 0.72, "confidence": "medium", "reasoning": "Improved"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_report.return_value = _mock_report_output()

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        # Enrichment was called
        mock_enrichment.assert_called_once()
        # Final assessment should be from enrichment
        assert result["assessment"]["probability"] == 0.72
        assert result["assessment"]["confidence"] == "medium"
        # Report writer was also called
        mock_report.assert_called_once()

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_enrichment_skipped_for_high_confidence(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
    ):
        """High confidence from analyst should skip enrichment."""
        mock_market.return_value = _mock_market_output()
        mock_researcher.return_value = _mock_researcher_output()
        mock_deep.return_value = _mock_deep_source_output()
        mock_analyst.return_value = {
            "articles": [{"title": "News", "url": "https://news.com/1", "content": "c", "score": 0.9}],
            "evidence_inventory": {"verified_facts": [{"fact": "Strong fact"}], "unverified_signals": [], "contradictions": []},
            "assessment": {"probability": 0.80, "confidence": "high", "reasoning": "Strong evidence"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_enrichment.return_value = {"errors": [], "tavily_usage": [], "llm_usage": []}
        mock_report.return_value = _mock_report_output()

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        # Enrichment should NOT have been called
        mock_enrichment.assert_not_called()
        # Assessment should be analyst's original
        assert result["assessment"]["probability"] == 0.80
        assert result["assessment"]["confidence"] == "high"


# --- Workstream C3: Partial failure tests ---


class TestGraphPartialFailures:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_researcher_fails_deep_source_succeeds(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
    ):
        """Researcher fails but deep_source succeeds — pipeline should complete."""
        mock_market.return_value = _mock_market_output()
        mock_researcher.return_value = {
            "articles": [],
            "errors": ["Researcher: all searches failed"],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_deep.return_value = _mock_deep_source_output()
        mock_analyst.return_value = {
            "evidence_inventory": {},
            "assessment": {"probability": 0.55, "confidence": "medium"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_enrichment.return_value = {"errors": [], "tavily_usage": [], "llm_usage": []}
        mock_report.return_value = _mock_report_output()

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        assert "Researcher: all searches failed" in result["errors"]
        assert len(result["deep_sources"]) == 1  # Deep source data preserved
        assert "Report" in result["report"]

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_both_parallel_agents_fail(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
    ):
        """Both researcher and deep_source fail — pipeline still produces a report."""
        mock_market.return_value = _mock_market_output()
        mock_researcher.return_value = {
            "articles": [],
            "errors": ["Researcher failed"],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_deep.return_value = {
            "deep_sources": [],
            "cross_platform": [],
            "errors": ["Deep source failed"],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_analyst.return_value = {
            "evidence_inventory": {},
            "assessment": {"probability": 0.5, "confidence": "low"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_enrichment.return_value = {
            "assessment": {"probability": 0.5, "confidence": "medium"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_report.return_value = _mock_report_output()

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        assert "Researcher failed" in result["errors"]
        assert "Deep source failed" in result["errors"]
        assert "Report" in result["report"]  # Report still generated


# --- Workstream E2: Pipeline failure cascading ---


class TestPipelineFailureCascading:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_market_data_fails_pipeline_continues(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
    ):
        """market_data returns errors with empty data — downstream agents still run."""
        mock_market.return_value = {
            "slug": "",
            "market_data": {},
            "polymarket_page_content": "",
            "resolution_source_content": "",
            "classification": {"category": "general", "search_queries": ["fallback"]},
            "errors": ["Market data: slug extraction failed"],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_researcher.return_value = {
            "articles": [],
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_deep.return_value = {
            "deep_sources": [],
            "cross_platform": [],
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_analyst.return_value = {
            "evidence_inventory": {},
            "assessment": {"probability": 0.5, "confidence": "low"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_enrichment.return_value = {
            "assessment": {"probability": 0.5, "confidence": "medium"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_report.return_value = _mock_report_output()

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        assert "Market data: slug extraction failed" in result["errors"]
        # All downstream agents still ran
        mock_researcher.assert_called_once()
        mock_deep.assert_called_once()
        mock_analyst.assert_called_once()
        mock_report.assert_called_once()

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_analyst_fails_routes_to_enrichment(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
    ):
        """Analyst top-level failure returns confidence='low' fallback → enrichment triggered."""
        mock_market.return_value = _mock_market_output()
        mock_researcher.return_value = _mock_researcher_output()
        mock_deep.return_value = _mock_deep_source_output()
        # Analyst returns error with low confidence fallback
        mock_analyst.return_value = {
            "evidence_inventory": {},
            "assessment": {
                "probability": 0.65,
                "confidence": "low",
                "reasoning": "Analyst failed: config error",
            },
            "errors": ["Analyst agent error: config error"],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_enrichment.return_value = {
            "assessment": {"probability": 0.60, "confidence": "medium"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_report.return_value = _mock_report_output()

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        # Enrichment was triggered because analyst returned low confidence
        mock_enrichment.assert_called_once()
        assert "Analyst agent error" in result["errors"][0] or any("Analyst" in e for e in result["errors"])

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_enrichment_fails_pipeline_still_writes_report(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
    ):
        """Enrichment returns errors — report_writer still runs."""
        mock_market.return_value = _mock_market_output()
        mock_researcher.return_value = _mock_researcher_output()
        mock_deep.return_value = _mock_deep_source_output()
        mock_analyst.return_value = {
            "evidence_inventory": {},
            "assessment": {"probability": 0.5, "confidence": "low"},
            "errors": [],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_enrichment.return_value = {
            "errors": ["Enrichment agent error: search timeout"],
            "tavily_usage": [],
            "llm_usage": [],
        }
        mock_report.return_value = _mock_report_output()

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        assert "Enrichment agent error" in result["errors"][0] or any("Enrichment" in e for e in result["errors"])
        mock_report.assert_called_once()
        assert "Report" in result["report"]

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.graph.report_writer_agent")
    @patch("polymarket_analyzer.graph.enrichment_agent")
    @patch("polymarket_analyzer.graph.analyst_agent")
    @patch("polymarket_analyzer.graph.deep_source_agent")
    @patch("polymarket_analyzer.graph.researcher_agent")
    @patch("polymarket_analyzer.graph.market_data_agent")
    async def test_all_agents_return_errors(
        self, mock_market, mock_researcher, mock_deep, mock_analyst, mock_enrichment, mock_report
    ):
        """All agents return errors — errors aggregated, pipeline still completes."""
        mock_market.return_value = {
            "slug": "", "market_data": {}, "polymarket_page_content": "",
            "resolution_source_content": "",
            "classification": {"category": "general", "search_queries": ["q"]},
            "errors": ["Market error"],
            "tavily_usage": [], "llm_usage": [],
        }
        mock_researcher.return_value = {
            "articles": [],
            "errors": ["Researcher error"],
            "tavily_usage": [], "llm_usage": [],
        }
        mock_deep.return_value = {
            "deep_sources": [], "cross_platform": [],
            "errors": ["Deep source error"],
            "tavily_usage": [], "llm_usage": [],
        }
        mock_analyst.return_value = {
            "evidence_inventory": {},
            "assessment": {"probability": 0.5, "confidence": "low"},
            "errors": ["Analyst error"],
            "tavily_usage": [], "llm_usage": [],
        }
        mock_enrichment.return_value = {
            "assessment": {"probability": 0.5, "confidence": "medium"},
            "errors": ["Enrichment error"],
            "tavily_usage": [], "llm_usage": [],
        }
        mock_report.return_value = {
            "report": "# Minimal Report",
            "sources": {},
            "errors": ["Report error"],
            "tavily_usage": [], "llm_usage": [],
        }

        graph = build_graph()
        result = await graph.ainvoke({"polymarket_url": "https://polymarket.com/event/test", "analysis_id": ""})

        # All 6 errors should be aggregated
        assert len(result["errors"]) == 6
        assert "Market error" in result["errors"]
        assert "Researcher error" in result["errors"]
        assert "Deep source error" in result["errors"]
        assert "Analyst error" in result["errors"]
        assert "Enrichment error" in result["errors"]
        assert "Report error" in result["errors"]
        # Pipeline still produced a report
        assert "Minimal Report" in result["report"]


# --- Agent timeout tests ---


class TestAgentTimeout:
    def test_timeout_constant_is_reasonable(self):
        """Timeout should be between 30s and 300s."""
        assert 30 <= AGENT_TIMEOUT_SECONDS <= 300

    @pytest.mark.asyncio
    async def test_timeout_returns_error(self):
        """An agent that exceeds the timeout should return an error dict, not raise."""

        async def slow_agent(state):
            await asyncio.sleep(10)  # Will be cancelled by timeout
            return {"articles": [], "errors": []}

        wrapped = _wrap_agent("test_agent", slow_agent)

        with patch.object(
            __import__("polymarket_analyzer.graph", fromlist=["AGENT_TIMEOUT_SECONDS"]),
            "AGENT_TIMEOUT_SECONDS", 0.1,  # 100ms timeout for fast test
        ):
            from polymarket_analyzer import graph as graph_module
            original = graph_module.AGENT_TIMEOUT_SECONDS
            graph_module.AGENT_TIMEOUT_SECONDS = 0.1
            try:
                # Re-wrap with the patched timeout
                wrapped = _wrap_agent("test_agent", slow_agent)
                result = await wrapped({"analysis_id": ""})
                assert "errors" in result
                assert any("timed out" in e for e in result["errors"])
            finally:
                graph_module.AGENT_TIMEOUT_SECONDS = original

    @pytest.mark.asyncio
    async def test_fast_agent_completes_normally(self):
        """An agent that finishes quickly should return its normal result."""

        async def fast_agent(state):
            return {"articles": [{"title": "Test"}], "errors": []}

        wrapped = _wrap_agent("test_agent", fast_agent)
        result = await wrapped({"analysis_id": ""})
        assert result["articles"] == [{"title": "Test"}]
        assert result["errors"] == []
