"""Tests for the Analyst agent with mocked API responses."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from polymarket_analyzer.agents.analyst import (
    _build_evidence_inventory,
    _gap_check,
    _gap_fill,
    _probability_assessment,
    _topic_for_category,
    analyst_agent,
)
from polymarket_analyzer.state import EvidenceInventory, ProbabilityAssessment


# --- Fixtures ---

MOCK_EVIDENCE_JSON = json.dumps({
    "verified_facts": [
        {"fact": "GDP grew 3.2% in Q3", "source": "https://bls.gov/gdp"},
    ],
    "unverified_signals": [
        {"signal": "Insider reports suggest positive outlook", "source": "social media"},
    ],
    "contradictions": [],
})

MOCK_ASSESSMENT_JSON = json.dumps({
    "probability": 0.72,
    "confidence": "medium",
    "reasoning": "Evidence suggests a moderate likelihood based on GDP growth data.",
    "key_factors": {
        "bull_case": ["Strong GDP growth", "Positive employment data"],
        "bear_case": ["Inflation concerns", "Global uncertainty"],
    },
    "market_probability": 0.65,
    "divergence_explanation": "System estimates higher due to recent GDP data not yet priced in.",
})

MOCK_GAP_JSON = json.dumps({"gap_query": "latest Fed interest rate decision 2026"})
MOCK_NO_GAP_JSON = json.dumps({"gap_query": None})


# --- _topic_for_category ---


class TestTopicForCategory:
    def test_news_categories(self):
        assert _topic_for_category("politics") == "news"
        assert _topic_for_category("sports") == "news"

    def test_finance_categories(self):
        assert _topic_for_category("crypto") == "finance"
        assert _topic_for_category("business") == "finance"

    def test_general_fallback(self):
        assert _topic_for_category("science") == "general"
        assert _topic_for_category("other") == "general"


# --- _gap_check ---


class TestGapCheck:
    @patch("polymarket_analyzer.agents.analyst.get_openai")
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    def test_returns_query(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_GAP_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        result, llm_usage = _gap_check("Will X happen?", "articles...", "sources...")
        assert result == "latest Fed interest rate decision 2026"
        assert len(llm_usage) == 1
        assert llm_usage[0]["purpose"] == "gap_check"
        # Verify prompt/response are captured
        assert "Will X happen?" in llm_usage[0]["prompt"]
        assert llm_usage[0]["response_text"] == MOCK_GAP_JSON

    @patch("polymarket_analyzer.agents.analyst.get_openai")
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    def test_returns_none_when_no_gap(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_NO_GAP_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        result, llm_usage = _gap_check("Will X happen?", "articles...", "sources...")
        assert result is None
        assert len(llm_usage) == 1

    @patch("polymarket_analyzer.agents.analyst.get_openai")
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    def test_returns_none_on_failure(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("LLM error")
        mock_openai.return_value = mock_client

        result, llm_usage = _gap_check("Will X happen?", "articles...", "sources...")
        assert result is None
        assert llm_usage == []


# --- _gap_fill ---


class TestGapFill:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.analyst.get_async_tavily")
    async def test_successful_fill(self, mock_tavily):
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            return {
                "results": [
                    {"title": "Fed Decision", "url": "https://news.com/fed", "content": "Rate held steady", "score": 0.9},
                ],
                "response_time": 1.2,
                "usage": {"search_api_credits": 2},
            }

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _gap_fill("Fed rate decision", "politics")
        assert len(results) == 1
        assert len(usage) == 1
        assert usage[0]["method"] == "search"

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.analyst.get_async_tavily")
    async def test_fill_failure(self, mock_tavily):
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            raise Exception("Search failed")

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _gap_fill("query", "general")
        assert results == []


# --- _build_evidence_inventory ---


class TestBuildEvidenceInventory:
    @patch("polymarket_analyzer.agents.analyst.get_openai")
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    def test_successful_inventory(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_EVIDENCE_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        result, llm_usage = _build_evidence_inventory("Will X?", "articles...", "sources...")
        assert isinstance(result, EvidenceInventory)
        assert len(result.verified_facts) == 1
        assert len(result.unverified_signals) == 1
        assert len(result.contradictions) == 0
        assert len(llm_usage) == 1
        assert llm_usage[0]["purpose"] == "evidence_inventory"
        # Verify prompt/response are captured
        assert "Will X?" in llm_usage[0]["prompt"]
        assert llm_usage[0]["response_text"] == MOCK_EVIDENCE_JSON

    @patch("polymarket_analyzer.agents.analyst.get_openai")
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    def test_failure_returns_empty(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("LLM down")
        mock_openai.return_value = mock_client

        result, llm_usage = _build_evidence_inventory("Will X?", "articles...", "sources...")
        assert isinstance(result, EvidenceInventory)
        assert result.verified_facts == []
        assert llm_usage == []


# --- _probability_assessment ---


class TestProbabilityAssessment:
    @patch("polymarket_analyzer.agents.analyst.get_openai")
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    def test_successful_assessment(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_ASSESSMENT_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        evidence = EvidenceInventory(
            verified_facts=[{"fact": "GDP grew 3.2%", "source": "bls.gov"}],
        )
        result, llm_usage = _probability_assessment("Will X?", 0.65, evidence, "articles...", "sources...")
        assert isinstance(result, ProbabilityAssessment)
        assert result.probability == 0.72
        assert result.confidence == "medium"
        assert result.market_probability == 0.65  # Overridden to actual value
        assert len(result.key_factors.get("bull_case", [])) == 2
        assert len(llm_usage) == 1
        assert llm_usage[0]["purpose"] == "probability_assessment"
        # Verify prompt/response are captured
        assert "Will X?" in llm_usage[0]["prompt"]
        assert llm_usage[0]["response_text"] == MOCK_ASSESSMENT_JSON

    @patch("polymarket_analyzer.agents.analyst.get_openai")
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    def test_failure_returns_market_probability(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("LLM error")
        mock_openai.return_value = mock_client

        evidence = EvidenceInventory()
        result, llm_usage = _probability_assessment("Will X?", 0.55, evidence, "", "")
        assert result.probability == 0.55
        assert result.confidence == "low"
        assert llm_usage == []

    @patch("polymarket_analyzer.agents.analyst.get_openai")
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    def test_clamps_probability(self, mock_settings, mock_openai):
        """Probability should be clamped to 0.0-1.0."""
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        bad_json = json.dumps({
            "probability": 1.5,  # Over 1.0
            "confidence": "high",
            "reasoning": "test",
            "key_factors": {},
            "market_probability": 0.5,
            "divergence_explanation": "",
        })
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=bad_json))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        evidence = EvidenceInventory()
        result, llm_usage = _probability_assessment("Will X?", 0.5, evidence, "", "")
        assert result.probability == 1.0  # Clamped


# --- analyst_agent ---


class TestAnalystAgent:
    def _base_state(self) -> dict:
        return {
            "polymarket_url": "https://polymarket.com/event/test",
            "market_data": {
                "question": "Will X happen by 2026?",
                "probability": 0.65,
            },
            "classification": {"category": "politics"},
            "articles": [
                {
                    "title": "News Article",
                    "url": "https://news.com/1",
                    "content": "Article content...",
                    "source": "news.com",
                    "score": 0.9,
                },
            ],
            "deep_sources": [
                {
                    "url": "https://official.gov/data",
                    "content": "Official data...",
                    "source_type": "resolution_source",
                    "relevance_note": "Resolution authority",
                },
            ],
            "cross_platform": [
                {
                    "url": "https://metaculus.com/q/1",
                    "content": "Community: 60%",
                    "source_type": "cross_platform",
                    "relevance_note": "Cross-platform",
                },
            ],
        }

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.analyst._probability_assessment")
    @patch("polymarket_analyzer.agents.analyst._build_evidence_inventory")
    @patch("polymarket_analyzer.agents.analyst._gap_check")
    async def test_full_pipeline_no_gap(self, mock_gap, mock_evidence, mock_assess):
        """Full pipeline with no evidence gap."""
        mock_gap.return_value = (None, [{"agent": "analyst", "purpose": "gap_check"}])
        mock_evidence.return_value = (
            EvidenceInventory(
                verified_facts=[{"fact": "GDP grew", "source": "bls.gov"}],
            ),
            [{"agent": "analyst", "purpose": "evidence_inventory"}],
        )
        mock_assess.return_value = (
            ProbabilityAssessment(
                probability=0.72,
                confidence="medium",
                reasoning="Based on evidence...",
                key_factors={"bull_case": ["A"], "bear_case": ["B"]},
                market_probability=0.65,
                divergence_explanation="",
            ),
            [{"agent": "analyst", "purpose": "probability_assessment"}],
        )

        result = await analyst_agent(self._base_state())
        assert result["assessment"]["probability"] == 0.72
        assert result["assessment"]["confidence"] == "medium"
        assert len(result["evidence_inventory"]["verified_facts"]) == 1
        assert result["errors"] == []
        assert result["tavily_usage"] == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.analyst._probability_assessment")
    @patch("polymarket_analyzer.agents.analyst._build_evidence_inventory")
    @patch("polymarket_analyzer.agents.analyst._gap_fill")
    @patch("polymarket_analyzer.agents.analyst._gap_check")
    async def test_pipeline_with_gap_fill(self, mock_gap, mock_fill, mock_evidence, mock_assess):
        """Pipeline with evidence gap → gap fill → articles extended."""
        mock_gap.return_value = ("latest Fed rate decision", [{"agent": "analyst", "purpose": "gap_check"}])
        mock_fill.return_value = (
            [
                {"title": "Fed Holds", "url": "https://reuters.com/fed", "content": "Rate steady", "score": 0.85},
            ],
            [{"method": "search", "credits": 2}],
        )
        mock_evidence.return_value = (EvidenceInventory(), [])
        mock_assess.return_value = (
            ProbabilityAssessment(
                probability=0.70,
                confidence="medium",
                reasoning="Updated with Fed data",
                market_probability=0.65,
            ),
            [],
        )

        result = await analyst_agent(self._base_state())
        # Original 1 article + 1 gap-fill article
        assert len(result["articles"]) == 2
        assert len(result["tavily_usage"]) == 1

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.analyst.get_settings")
    async def test_exception_returns_fallback(self, mock_settings):
        """Top-level exception returns fallback with market probability."""
        mock_settings.side_effect = Exception("Config unavailable")
        state = self._base_state()
        result = await analyst_agent(state)
        assert result["assessment"]["confidence"] == "low"
        assert result["assessment"]["probability"] == 0.65  # Market probability
        assert len(result["errors"]) > 0

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.analyst._probability_assessment")
    @patch("polymarket_analyzer.agents.analyst._build_evidence_inventory")
    @patch("polymarket_analyzer.agents.analyst._gap_check")
    async def test_gap_check_called_with_context(self, mock_gap, mock_evidence, mock_assess):
        """Gap check receives formatted articles and deep sources context."""
        mock_gap.return_value = (None, [])
        mock_evidence.return_value = (EvidenceInventory(), [])
        mock_assess.return_value = (
            ProbabilityAssessment(
                probability=0.5,
                confidence="low",
                reasoning="test",
                market_probability=0.5,
            ),
            [],
        )

        await analyst_agent(self._base_state())
        mock_gap.assert_called_once()
        call_args = mock_gap.call_args
        assert call_args[0][0] == "Will X happen by 2026?"
        assert "News Article" in call_args[0][1]  # articles_ctx
        assert "official.gov" in call_args[0][2]  # deep_sources_ctx
