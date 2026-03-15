"""Tests for the Market Data agent with mocked API responses."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polymarket_analyzer.agents.market_data import (
    _classify_market,
    _default_classification,
    _tavily_extract,
    market_data_agent,
)
from polymarket_analyzer.state import MarketClassification


# --- Fixtures ---

MOCK_EVENT = {
    "slug": "presidential-election-2024",
    "title": "Presidential Election 2024",
    "description": "Will the incumbent win?",
    "endDate": "2024-11-05",
    "markets": [
        {
            "id": "market-123",
            "question": "Will the incumbent win the 2024 presidential election?",
            "description": "Resolves Yes if incumbent wins.",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.55", "0.45"]),
            "volume": "1500000",
            "endDate": "2024-11-05",
            "resolutionSource": "https://apnews.com/election-results",
            "conditionId": "cond-abc",
        }
    ],
}

MOCK_EVENT_NO_RESOLUTION = {
    "slug": "crypto-market",
    "title": "Bitcoin above 100k?",
    "description": "Will BTC exceed $100,000?",
    "markets": [
        {
            "question": "Will Bitcoin exceed $100,000 by end of 2025?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.40", "0.60"]),
            "volume": "500000",
            "endDate": "2025-12-31",
            "resolutionSource": "",
        }
    ],
}

MOCK_CLASSIFICATION_JSON = json.dumps(
    {
        "category": "politics",
        "search_queries": [
            "2024 presidential election polls",
            "incumbent approval rating",
            "election prediction analysis",
        ],
        "key_entities": ["Incumbent", "Challenger"],
        "has_resolution_source": True,
        "resolution_domain": "apnews.com",
    }
)

MOCK_EXTRACT_RESULT = {
    "results": [
        {
            "url": "https://polymarket.com/event/presidential-election-2024",
            "raw_content": "Market page content about the election.",
        }
    ],
    "failed_results": [],
}


# --- _default_classification ---


class TestDefaultClassification:
    def test_returns_valid_classification(self):
        mc = _default_classification("Will Bitcoin hit 100k?")
        assert mc.category == "general"
        assert len(mc.search_queries) == 3
        assert mc.has_resolution_source is False

    def test_includes_question_in_queries(self):
        mc = _default_classification("Will Trump win?")
        assert any("Trump" in q for q in mc.search_queries)


# --- _tavily_extract ---


class TestTavilyExtract:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data.get_sync_tavily")
    @patch("polymarket_analyzer.agents.market_data.get_settings")
    async def test_basic_success(self, mock_settings, mock_tavily):
        mock_settings.return_value = MagicMock(tavily_timeout=60.0)
        mock_client = MagicMock()
        mock_client.extract.return_value = MOCK_EXTRACT_RESULT
        mock_tavily.return_value = mock_client

        content, usage = await _tavily_extract(
            "https://polymarket.com/event/test", "test query"
        )
        assert "Market page content" in content
        assert len(usage) == 1
        assert usage[0]["method"] == "extract"
        # Verify request/response capture
        assert "basic" in usage[0]["request_args"]
        assert "test query" in usage[0]["request_args"]
        assert "Market page content" in usage[0]["response_preview"]

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data.get_sync_tavily")
    @patch("polymarket_analyzer.agents.market_data.get_settings")
    async def test_basic_fails_advanced_succeeds(self, mock_settings, mock_tavily):
        mock_settings.return_value = MagicMock(tavily_timeout=60.0)
        mock_client = MagicMock()
        # Basic returns empty, advanced returns content
        mock_client.extract.side_effect = [
            {"results": [{"raw_content": ""}]},
            {"results": [{"raw_content": "Advanced content"}]},
        ]
        mock_tavily.return_value = mock_client

        content, usage = await _tavily_extract("https://example.com", "query")
        assert content == "Advanced content"
        assert len(usage) == 2  # Both basic and advanced tried

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data.get_sync_tavily")
    @patch("polymarket_analyzer.agents.market_data.get_settings")
    async def test_both_fail(self, mock_settings, mock_tavily):
        mock_settings.return_value = MagicMock(tavily_timeout=60.0)
        mock_client = MagicMock()
        mock_client.extract.side_effect = Exception("API error")
        mock_tavily.return_value = mock_client

        content, usage = await _tavily_extract("https://example.com", "query")
        assert content == ""


# --- _classify_market ---


class TestClassifyMarket:
    @patch("polymarket_analyzer.agents.market_data.get_openai")
    @patch("polymarket_analyzer.agents.market_data.get_settings")
    def test_successful_classification(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [
            MagicMock(message=MagicMock(content=MOCK_CLASSIFICATION_JSON))
        ]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        result, llm_usage = _classify_market(
            question="Will the incumbent win?",
            description="Election market",
            outcomes=["Yes", "No"],
            probability=0.55,
            page_content="Some page content",
            resolution_content="AP News content",
        )
        assert isinstance(result, MarketClassification)
        assert result.category == "politics"
        assert len(result.search_queries) == 3
        assert len(llm_usage) == 1
        assert llm_usage[0]["purpose"] == "classification"
        # Verify prompt/response are captured
        assert "Will the incumbent win?" in llm_usage[0]["prompt"]
        assert llm_usage[0]["response_text"] == MOCK_CLASSIFICATION_JSON

    @patch("polymarket_analyzer.agents.market_data.get_openai")
    @patch("polymarket_analyzer.agents.market_data.get_settings")
    def test_llm_failure_returns_default(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("API down")
        mock_openai.return_value = mock_client

        result, llm_usage = _classify_market(
            question="Test question?",
            description="",
            outcomes=[],
            probability=0.5,
            page_content="",
            resolution_content="",
        )
        assert result.category == "general"
        assert llm_usage == []


# --- market_data_agent ---


class TestMarketDataAgent:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data._classify_market")
    @patch("polymarket_analyzer.agents.market_data._tavily_extract")
    @patch("polymarket_analyzer.agents.market_data.fetch_event")
    async def test_full_pipeline_with_resolution(
        self, mock_fetch, mock_extract, mock_classify
    ):
        mock_fetch.return_value = MOCK_EVENT
        mock_extract.return_value = ("Extracted content", [{"method": "extract"}])
        mock_classify.return_value = (
            MarketClassification(
                category="politics",
                search_queries=["q1", "q2", "q3"],
                key_entities=["Entity"],
                has_resolution_source=True,
                resolution_domain="apnews.com",
            ),
            [{"agent": "market_data", "purpose": "classification"}],
        )

        state = {"polymarket_url": "https://polymarket.com/event/presidential-election-2024"}
        result = await market_data_agent(state)

        assert result["slug"] == "presidential-election-2024"
        assert result["market_data"]["question"]
        assert result["classification"]["category"] == "politics"
        assert mock_extract.call_count == 2  # page + resolution source

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data._classify_market")
    @patch("polymarket_analyzer.agents.market_data._tavily_extract")
    @patch("polymarket_analyzer.agents.market_data.fetch_event")
    async def test_uma_oracle_no_resolution(
        self, mock_fetch, mock_extract, mock_classify
    ):
        mock_fetch.return_value = MOCK_EVENT_NO_RESOLUTION
        mock_extract.return_value = ("Page content", [])
        mock_classify.return_value = (
            MarketClassification(
                category="crypto",
                search_queries=["q1"],
                key_entities=[],
                has_resolution_source=False,
            ),
            [],
        )

        state = {"polymarket_url": "https://polymarket.com/event/crypto-market"}
        result = await market_data_agent(state)

        assert result["slug"] == "crypto-market"
        assert result["classification"]["has_resolution_source"] is False
        # Only one extract call (page only, no resolution source)
        assert mock_extract.call_count == 1

    @pytest.mark.asyncio
    async def test_invalid_url(self):
        state = {"polymarket_url": "https://example.com/not-polymarket"}
        result = await market_data_agent(state)
        assert result["slug"] == ""
        assert len(result["errors"]) > 0

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data.fetch_event")
    async def test_event_not_found(self, mock_fetch):
        mock_fetch.return_value = None
        state = {"polymarket_url": "https://polymarket.com/event/nonexistent"}
        result = await market_data_agent(state)
        assert result["slug"] == "nonexistent"
        assert len(result["errors"]) > 0
        assert result["classification"]["category"] == "general"

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data.fetch_event")
    async def test_exception_returns_fallback(self, mock_fetch):
        mock_fetch.side_effect = Exception("Network error")
        state = {"polymarket_url": "https://polymarket.com/event/test-market"}
        result = await market_data_agent(state)
        assert "error" in result["errors"][0].lower()
        assert result["classification"]["category"] == "general"


# --- Workstream F1: Market Data network failures ---


class TestMarketDataNetworkFailures:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data.fetch_event")
    async def test_fetch_event_timeout(self, mock_fetch):
        """fetch_event raises timeout → agent returns fallback."""
        import httpx
        mock_fetch.side_effect = httpx.TimeoutException("Connection timed out")

        state = {"polymarket_url": "https://polymarket.com/event/test-market"}
        result = await market_data_agent(state)
        assert len(result["errors"]) > 0
        assert result["classification"]["category"] == "general"
        assert result["market_data"] == {} or result["market_data"].get("question") == ""

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data.fetch_event")
    async def test_fetch_event_connection_refused(self, mock_fetch):
        """fetch_event raises ConnectError → agent returns fallback."""
        import httpx
        mock_fetch.side_effect = httpx.ConnectError("Connection refused")

        state = {"polymarket_url": "https://polymarket.com/event/test-market"}
        result = await market_data_agent(state)
        assert len(result["errors"]) > 0
        assert result["classification"]["category"] == "general"

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.market_data.fetch_event")
    async def test_fetch_event_http_500(self, mock_fetch):
        """fetch_event raises HTTPStatusError → agent returns fallback."""
        import httpx
        mock_request = httpx.Request("GET", "https://gamma-api.polymarket.com/events")
        mock_response = httpx.Response(500, request=mock_request)
        mock_fetch.side_effect = httpx.HTTPStatusError(
            "Server error", request=mock_request, response=mock_response
        )

        state = {"polymarket_url": "https://polymarket.com/event/test-market"}
        result = await market_data_agent(state)
        assert len(result["errors"]) > 0
        assert result["classification"]["category"] == "general"
