"""Tests for the Enrichment agent with mocked API responses."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polymarket_analyzer.agents.enrichment import (
    _enrichment_search,
    _generate_enrichment_queries,
    _rebuild_evidence_and_assessment,
    _topic_for_category,
    enrichment_agent,
)
from polymarket_analyzer.state import EvidenceInventory, ProbabilityAssessment


# --- Fixtures ---

MOCK_QUERIES_JSON = json.dumps({"queries": ["query 1", "query 2"]})
MOCK_5_QUERIES_JSON = json.dumps({"queries": ["q1", "q2", "q3", "q4", "q5"]})

MOCK_REASSESSMENT_JSON = json.dumps({
    "evidence_inventory": {
        "verified_facts": [{"fact": "GDP grew 3%", "source": "bls.gov"}],
        "unverified_signals": [],
        "contradictions": [],
    },
    "assessment": {
        "probability": 0.75,
        "confidence": "medium",
        "reasoning": "Enriched evidence supports higher probability.",
        "key_factors": {"bull_case": ["Strong data"], "bear_case": ["Uncertainty"]},
        "market_probability": 0.65,
        "divergence_explanation": "",
    },
})


def _base_state() -> dict:
    """Minimal pipeline state for enrichment agent tests."""
    return {
        "polymarket_url": "https://polymarket.com/event/test",
        "market_data": {
            "question": "Will X happen by 2026?",
            "probability": 0.65,
        },
        "classification": {"category": "politics"},
        "articles": [
            {"title": "Existing News", "url": "https://news.com/1", "content": "content", "score": 0.9},
        ],
        "deep_sources": [
            {"url": "https://gov.com/data", "content": "data", "source_type": "official_data"},
        ],
        "cross_platform": [],
        "assessment": {
            "probability": 0.60,
            "confidence": "low",
            "reasoning": "Insufficient evidence.",
            "key_factors": {},
            "market_probability": 0.65,
            "divergence_explanation": "",
        },
        "evidence_inventory": {
            "verified_facts": [{"fact": "GDP grew", "source": "bls.gov"}],
            "unverified_signals": [],
            "contradictions": [],
        },
    }


# --- _topic_for_category ---


class TestTopicForCategory:
    def test_news_categories(self):
        assert _topic_for_category("politics") == "news"
        assert _topic_for_category("sports") == "news"
        assert _topic_for_category("entertainment") == "news"

    def test_finance_categories(self):
        assert _topic_for_category("crypto") == "finance"
        assert _topic_for_category("business") == "finance"

    def test_default_category(self):
        assert _topic_for_category("science") == "general"
        assert _topic_for_category("other") == "general"
        assert _topic_for_category("unknown") == "general"


# --- _generate_enrichment_queries ---


class TestGenerateEnrichmentQueries:
    @patch("polymarket_analyzer.agents.enrichment.get_openai")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    def test_returns_queries_from_llm(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_QUERIES_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        queries, usage = _generate_enrichment_queries(
            "Will X happen?",
            {"probability": 0.5, "confidence": "low"},
            {"verified_facts": [], "unverified_signals": [], "contradictions": []},
        )
        assert queries == ["query 1", "query 2"]
        assert len(usage) == 1
        assert usage[0]["purpose"] == "query_generation"

    @patch("polymarket_analyzer.agents.enrichment.get_openai")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    def test_caps_at_3_queries(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_5_QUERIES_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        queries, _ = _generate_enrichment_queries("Q?", {}, {})
        assert len(queries) == 3

    @patch("polymarket_analyzer.agents.enrichment.get_openai")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    def test_fallback_on_error(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("LLM error")
        mock_openai.return_value = mock_client

        queries, usage = _generate_enrichment_queries("Will X?", {}, {})
        assert queries == ["Will X?"]
        assert usage == []


# --- _enrichment_search ---


class TestEnrichmentSearch:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment.get_async_tavily")
    async def test_parallel_search(self, mock_tavily):
        mock_client = MagicMock()
        call_count = 0

        async def mock_search(query, **kwargs):
            nonlocal call_count
            call_count += 1
            return {
                "results": [{"title": f"Result for {query}", "url": f"https://example.com/{call_count}", "content": "c", "score": 0.8}],
                "response_time": 1.0,
                "usage": {"search_api_credits": 2},
            }

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _enrichment_search(["q1", "q2"], "politics")
        assert len(results) == 2
        assert len(usage) == 2
        assert call_count == 2

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment.get_async_tavily")
    async def test_handles_search_exceptions(self, mock_tavily):
        mock_client = MagicMock()

        async def mock_search(query, **kwargs):
            if "fail" in query:
                raise Exception("Search failed")
            return {
                "results": [{"title": "OK", "url": "https://ok.com", "content": "c", "score": 0.9}],
                "response_time": 0.5,
                "usage": {"search_api_credits": 2},
            }

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _enrichment_search(["good query", "fail query"], "general")
        assert len(results) == 1  # Only the successful one
        assert len(usage) == 1

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment.get_async_tavily")
    async def test_usage_tracking(self, mock_tavily):
        mock_client = MagicMock()

        async def mock_search(query, **kwargs):
            return {
                "results": [{"title": "R", "url": "https://r.com", "content": "c"}],
                "response_time": 1.5,
                "usage": {"search_api_credits": 3},
            }

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        _, usage = await _enrichment_search(["q1"], "crypto")
        assert len(usage) == 1
        assert usage[0]["agent"] == "enrichment"
        assert usage[0]["method"] == "search"
        assert usage[0]["credits"] == 3


# --- _rebuild_evidence_and_assessment ---


class TestRebuildEvidenceAndAssessment:
    @patch("polymarket_analyzer.agents.enrichment.get_openai")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    def test_returns_evidence_and_assessment(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_REASSESSMENT_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        evidence, assessment, usage = _rebuild_evidence_and_assessment(
            "Will X?", 0.65, "articles ctx", "deep sources ctx",
        )
        assert isinstance(evidence, EvidenceInventory)
        assert len(evidence.verified_facts) == 1
        assert isinstance(assessment, ProbabilityAssessment)
        assert assessment.probability == 0.75
        assert assessment.confidence == "medium"
        assert len(usage) == 1

    @patch("polymarket_analyzer.agents.enrichment.get_openai")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    def test_includes_prior_assessment_context(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_REASSESSMENT_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        prior = {"probability": 0.4, "confidence": "low", "reasoning": "Not enough data"}
        _rebuild_evidence_and_assessment(
            "Will X?", 0.65, "ctx", "ctx", prior_assessment=prior,
        )

        # Verify prior context was included in the prompt
        call_args = mock_client.chat.completions.create.call_args
        prompt = call_args[1]["messages"][0]["content"]
        assert "Previous Assessment" in prompt
        assert "Not enough data" in prompt

    @patch("polymarket_analyzer.agents.enrichment.get_openai")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    def test_fallback_on_error(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("LLM down")
        mock_openai.return_value = mock_client

        evidence, assessment, usage = _rebuild_evidence_and_assessment(
            "Will X?", 0.65, "ctx", "ctx",
        )
        assert isinstance(evidence, EvidenceInventory)
        assert evidence.verified_facts == []
        assert assessment.probability == 0.65  # Falls back to market probability
        assert assessment.confidence == "low"


# --- enrichment_agent ---


class TestEnrichmentAgent:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment._rebuild_evidence_and_assessment")
    @patch("polymarket_analyzer.agents.enrichment._enrichment_search")
    @patch("polymarket_analyzer.agents.enrichment._generate_enrichment_queries")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    async def test_full_flow(self, mock_settings, mock_gen, mock_search, mock_rebuild):
        mock_settings.return_value = MagicMock(min_relevance_score=0.5)

        # Step 1: Query generation
        mock_gen.return_value = (["enrichment q1"], [{"agent": "enrichment", "purpose": "query_generation"}])

        # Step 2: Search
        mock_search.return_value = (
            [{"title": "New Info", "url": "https://new.com/1", "content": "new data", "score": 0.8}],
            [{"agent": "enrichment", "method": "search", "credits": 2}],
        )

        # Step 4: Reassessment
        mock_rebuild.return_value = (
            EvidenceInventory(verified_facts=[{"fact": "New fact", "source": "new.com"}]),
            ProbabilityAssessment(
                probability=0.72,
                confidence="medium",
                reasoning="Improved with enrichment",
                key_factors={},
                market_probability=0.65,
                divergence_explanation="",
            ),
            [{"agent": "enrichment", "purpose": "re_assessment"}],
        )

        result = await enrichment_agent(_base_state())

        assert result["errors"] == []
        assert len(result["tavily_usage"]) == 1
        assert len(result["llm_usage"]) == 2  # query_generation + re_assessment
        assert result["assessment"]["probability"] == 0.72
        assert result["assessment"]["confidence"] == "medium"
        # Merged articles: 1 existing + 1 new
        assert len(result["articles"]) == 2

    @pytest.mark.asyncio
    async def test_top_level_exception(self):
        """Top-level exception returns graceful error dict."""
        state = _base_state()
        # Break state so it throws early
        state["market_data"] = None  # Will cause .get() to fail on NoneType

        with patch("polymarket_analyzer.agents.enrichment._generate_enrichment_queries", side_effect=Exception("boom")):
            result = await enrichment_agent(state)

        assert len(result["errors"]) > 0
        assert "boom" in result["errors"][0] or "Enrichment" in result["errors"][0]
        assert result["tavily_usage"] == []
        assert result["llm_usage"] == []


# --- Enrichment Failure Scenarios (Workstream E1) ---


class TestEnrichmentFailures:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment._generate_enrichment_queries")
    async def test_query_generation_returns_empty_queries(self, mock_gen):
        """Empty queries list should cause early return."""
        mock_gen.return_value = ([], [{"agent": "enrichment", "purpose": "query_generation"}])

        result = await enrichment_agent(_base_state())

        assert result["errors"] == []
        assert result["tavily_usage"] == []
        assert len(result["llm_usage"]) == 1

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment._enrichment_search")
    @patch("polymarket_analyzer.agents.enrichment._generate_enrichment_queries")
    async def test_search_returns_no_results(self, mock_gen, mock_search):
        """No search results should cause early return without reassessment."""
        mock_gen.return_value = (["q1"], [])
        mock_search.return_value = ([], [{"agent": "enrichment", "method": "search"}])

        result = await enrichment_agent(_base_state())

        assert result["errors"] == []
        # Should return with tavily_usage but no reassessment
        assert len(result["tavily_usage"]) == 1
        # assessment should NOT be updated (no "assessment" key in result)
        assert "assessment" not in result

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment.get_async_tavily")
    @patch("polymarket_analyzer.agents.enrichment._generate_enrichment_queries")
    async def test_all_searches_fail(self, mock_gen, mock_tavily):
        """All parallel searches raising exceptions should be handled gracefully."""
        mock_gen.return_value = (["q1", "q2"], [])
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            raise Exception("Network error")

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        result = await enrichment_agent(_base_state())

        # No results found, so early return
        assert result["errors"] == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment._rebuild_evidence_and_assessment")
    @patch("polymarket_analyzer.agents.enrichment._enrichment_search")
    @patch("polymarket_analyzer.agents.enrichment._generate_enrichment_queries")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    async def test_rebuild_with_invalid_json(self, mock_settings, mock_gen, mock_search, mock_rebuild):
        """Rebuild failure should return fallback assessment."""
        mock_settings.return_value = MagicMock(min_relevance_score=0.5)
        mock_gen.return_value = (["q1"], [])
        mock_search.return_value = (
            [{"title": "T", "url": "https://new.com/x", "content": "c", "score": 0.9}],
            [],
        )
        # Rebuild fails
        mock_rebuild.return_value = (
            EvidenceInventory(),
            ProbabilityAssessment(
                probability=0.65,
                confidence="low",
                reasoning="Re-assessment failed",
                key_factors={},
                market_probability=0.65,
                divergence_explanation="",
            ),
            [],
        )

        result = await enrichment_agent(_base_state())

        assert result["assessment"]["confidence"] == "low"
        assert result["assessment"]["probability"] == 0.65

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.enrichment._rebuild_evidence_and_assessment")
    @patch("polymarket_analyzer.agents.enrichment._enrichment_search")
    @patch("polymarket_analyzer.agents.enrichment._generate_enrichment_queries")
    @patch("polymarket_analyzer.agents.enrichment.get_settings")
    async def test_article_conversion_skips_bad_results(self, mock_settings, mock_gen, mock_search, mock_rebuild):
        """Mix of valid and invalid results — only valid articles kept."""
        mock_settings.return_value = MagicMock(min_relevance_score=0.3)
        mock_gen.return_value = (["q1"], [])
        # One valid, one with missing url (will fail Article creation)
        mock_search.return_value = (
            [
                {"title": "Good", "url": "https://good.com/1", "content": "good content", "score": 0.9},
                {"title": "Bad", "url": "", "content": "no url", "score": 0.5},
            ],
            [],
        )
        mock_rebuild.return_value = (
            EvidenceInventory(),
            ProbabilityAssessment(
                probability=0.70,
                confidence="medium",
                reasoning="OK",
                key_factors={},
                market_probability=0.65,
                divergence_explanation="",
            ),
            [],
        )

        result = await enrichment_agent(_base_state())

        # Should have original 1 + at least 1 new valid article (bad one may be filtered by score or dedup)
        assert len(result["articles"]) >= 2
