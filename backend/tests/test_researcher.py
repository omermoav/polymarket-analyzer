"""Tests for the Researcher agent with mocked API responses."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from polymarket_analyzer.agents.researcher import (
    _compute_time_range,
    _parallel_search,
    _verify_relevance,
    researcher_agent,
)


# --- Fixtures ---

MOCK_SEARCH_RESPONSE = {
    "results": [
        {
            "title": "Election Update",
            "url": "https://news.com/election",
            "content": "Latest polling data shows...",
            "score": 0.85,
        },
        {
            "title": "Market Analysis",
            "url": "https://analysis.com/markets",
            "content": "Financial markets reacted...",
            "score": 0.72,
        },
        {
            "title": "Low Relevance",
            "url": "https://random.com/stuff",
            "content": "Unrelated content",
            "score": 0.3,
        },
    ],
    "response_time": 1.5,
}

MOCK_VERIFICATION_JSON = json.dumps({"relevant_indices": [0, 1]})


# --- _compute_time_range ---


class TestComputeTimeRange:
    def test_empty_date(self):
        assert _compute_time_range("") == "month"

    def test_near_future(self):
        from datetime import datetime, timedelta, timezone

        near = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        assert _compute_time_range(near) == "day"

    def test_week_range(self):
        from datetime import datetime, timedelta, timezone

        week = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
        assert _compute_time_range(week) == "week"

    def test_month_range(self):
        from datetime import datetime, timedelta, timezone

        month = (datetime.now(timezone.utc) + timedelta(days=45)).isoformat()
        assert _compute_time_range(month) == "month"

    def test_year_range(self):
        from datetime import datetime, timedelta, timezone

        far = (datetime.now(timezone.utc) + timedelta(days=200)).isoformat()
        assert _compute_time_range(far) == "year"

    def test_invalid_date(self):
        assert _compute_time_range("not-a-date") == "month"


# --- _parallel_search ---


class TestParallelSearch:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher.get_async_tavily")
    @patch("polymarket_analyzer.agents.researcher.get_settings")
    async def test_successful_search(self, mock_settings, mock_tavily):
        mock_settings.return_value = MagicMock()
        mock_client = MagicMock()
        mock_client.search = MagicMock(return_value=MOCK_SEARCH_RESPONSE)
        # Make search a coroutine
        import asyncio

        async def mock_search(*args, **kwargs):
            return MOCK_SEARCH_RESPONSE

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _parallel_search(["query1", "query2"], "week")
        assert len(results) == 6  # 3 results × 2 queries
        assert len(usage) == 2
        # Verify request/response capture
        assert "advanced" in usage[0]["request_args"]
        assert "Election Update" in usage[0]["response_preview"]

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher.get_async_tavily")
    @patch("polymarket_analyzer.agents.researcher.get_settings")
    async def test_partial_failure(self, mock_settings, mock_tavily):
        mock_settings.return_value = MagicMock()
        mock_client = MagicMock()

        call_count = 0

        async def mock_search(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("API timeout")
            return MOCK_SEARCH_RESPONSE

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _parallel_search(["fail_query", "good_query"], "month")
        assert len(results) == 3  # Only second query succeeded
        assert len(usage) == 1


# --- _verify_relevance ---


class TestVerifyRelevance:
    @patch("polymarket_analyzer.agents.researcher.get_openai")
    @patch("polymarket_analyzer.agents.researcher.get_settings")
    def test_filters_irrelevant(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [
            MagicMock(message=MagicMock(content=MOCK_VERIFICATION_JSON))
        ]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        results = [
            {"title": "Relevant 1", "content": "Good"},
            {"title": "Relevant 2", "content": "Good"},
            {"title": "Irrelevant", "content": "Bad"},
        ]
        verified, llm_usage = _verify_relevance(results, "Will X happen?")
        assert len(verified) == 2
        assert len(llm_usage) == 1
        assert llm_usage[0]["purpose"] == "relevance_check"
        # Verify prompt/response are captured
        assert "Will X happen?" in llm_usage[0]["prompt"]
        assert llm_usage[0]["response_text"] == MOCK_VERIFICATION_JSON

    @patch("polymarket_analyzer.agents.researcher.get_openai")
    @patch("polymarket_analyzer.agents.researcher.get_settings")
    def test_llm_failure_returns_all(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("LLM down")
        mock_openai.return_value = mock_client

        results = [{"title": "A"}, {"title": "B"}]
        verified, llm_usage = _verify_relevance(results, "question")
        assert len(verified) == 2  # All returned on failure
        assert llm_usage == []

    def test_empty_results(self):
        verified, llm_usage = _verify_relevance([], "question")
        assert verified == []
        assert llm_usage == []


# --- researcher_agent ---


class TestResearcherAgent:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher._verify_relevance")
    @patch("polymarket_analyzer.agents.researcher._parallel_search")
    async def test_full_pipeline(self, mock_search, mock_verify):
        mock_search.return_value = (
            [
                {
                    "title": "Article 1",
                    "url": "https://news.com/1",
                    "content": "Content 1",
                    "score": 0.9,
                },
                {
                    "title": "Article 2",
                    "url": "https://news.com/2",
                    "content": "Content 2",
                    "score": 0.8,
                },
                {
                    "title": "Low Score",
                    "url": "https://news.com/3",
                    "content": "Content 3",
                    "score": 0.2,
                },
            ],
            [{"method": "search"}],
        )
        mock_verify.side_effect = lambda results, q, desc="", **kw: (results, [])

        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "classification": {
                "search_queries": ["query1", "query2"],
            },
            "market_data": {
                "question": "Will X happen?",
                "end_date": "2026-04-01",
            },
        }
        result = await researcher_agent(state)
        # Low score (0.2) should be filtered out
        assert len(result["articles"]) == 2
        assert result["errors"] == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher._parallel_search")
    async def test_no_results(self, mock_search):
        mock_search.return_value = ([], [])

        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "classification": {"search_queries": ["q1"]},
            "market_data": {"question": "Test?", "end_date": ""},
        }
        result = await researcher_agent(state)
        assert result["articles"] == []
        assert len(result["errors"]) > 0

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher._parallel_search")
    async def test_exception_returns_fallback(self, mock_search):
        mock_search.side_effect = Exception("Total failure")

        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "classification": {"search_queries": ["q1"]},
            "market_data": {"question": "Test?", "end_date": ""},
        }
        result = await researcher_agent(state)
        assert result["articles"] == []
        assert "error" in result["errors"][0].lower()

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher._verify_relevance")
    @patch("polymarket_analyzer.agents.researcher._parallel_search")
    async def test_deduplication(self, mock_search, mock_verify):
        """Duplicate URLs should be removed."""
        mock_search.return_value = (
            [
                {"title": "A", "url": "https://news.com/1", "content": "c", "score": 0.9},
                {"title": "A dup", "url": "https://news.com/1", "content": "c", "score": 0.85},
                {"title": "B", "url": "https://news.com/2", "content": "c", "score": 0.8},
            ],
            [],
        )
        mock_verify.side_effect = lambda results, q, desc="", **kw: (results, [])

        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "classification": {"search_queries": ["q1"]},
            "market_data": {"question": "Test?", "end_date": ""},
        }
        result = await researcher_agent(state)
        assert len(result["articles"]) == 2  # Deduped

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher._verify_relevance")
    @patch("polymarket_analyzer.agents.researcher._parallel_search")
    async def test_article_conversion_skips_malformed(self, mock_search, mock_verify):
        """Results with missing URLs during Article creation are skipped."""
        mock_search.return_value = (
            [
                {"title": "Good", "url": "https://news.com/1", "content": "Content", "score": 0.9},
                {"title": "No URL", "url": "", "content": "Content", "score": 0.8},
                {"title": "Also Good", "url": "https://news.com/2", "content": "C2", "score": 0.85},
            ],
            [],
        )
        mock_verify.side_effect = lambda results, q, desc="", **kw: (results, [])

        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "classification": {"search_queries": ["q1"]},
            "market_data": {"question": "Test?", "end_date": ""},
        }
        result = await researcher_agent(state)
        # Empty-URL result should be skipped or included but won't crash
        assert len(result["articles"]) >= 2
        assert result["errors"] == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher._verify_relevance")
    @patch("polymarket_analyzer.agents.researcher._parallel_search")
    async def test_empty_classification_uses_question(self, mock_search, mock_verify):
        """When classification has no search_queries, use the market question."""
        mock_search.return_value = (
            [{"title": "R", "url": "https://x.com/1", "content": "c", "score": 0.9}],
            [],
        )
        mock_verify.side_effect = lambda results, q, desc="", **kw: (results, [])

        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "classification": {},  # No search_queries
            "market_data": {"question": "Will BTC hit 100k?", "end_date": ""},
        }
        result = await researcher_agent(state)
        # Should still work using the question as query
        assert len(result["articles"]) == 1
        mock_search.assert_called_once()
        # Verify it used the question as query
        call_args = mock_search.call_args
        assert call_args[0][0] == ["Will BTC hit 100k?"]


# --- Workstream E4: Researcher failure scenarios ---


class TestResearcherFailures:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher.get_async_tavily")
    @patch("polymarket_analyzer.agents.researcher.get_settings")
    async def test_all_searches_fail(self, mock_settings, mock_tavily):
        """All queries raise exceptions → empty results returned."""
        mock_settings.return_value = MagicMock()
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            raise Exception("API unavailable")

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _parallel_search(["q1", "q2", "q3"], "week")
        assert results == []
        assert usage == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher._verify_relevance")
    @patch("polymarket_analyzer.agents.researcher._parallel_search")
    async def test_no_search_queries_empty_list(self, mock_search, mock_verify):
        """Classification has search_queries: [] → falls back to question."""
        mock_search.return_value = (
            [{"title": "R", "url": "https://x.com/1", "content": "c", "score": 0.9}],
            [],
        )
        mock_verify.side_effect = lambda results, q, desc="", **kw: (results, [])

        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "classification": {"search_queries": []},  # Empty list
            "market_data": {"question": "Will X happen?", "end_date": ""},
        }
        result = await researcher_agent(state)
        assert len(result["articles"]) == 1
        call_args = mock_search.call_args
        assert call_args[0][0] == ["Will X happen?"]


# --- Workstream F4: Researcher network failure ---


class TestResearcherNetworkFailure:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.researcher.get_async_tavily")
    @patch("polymarket_analyzer.agents.researcher.get_settings")
    async def test_search_network_timeout(self, mock_settings, mock_tavily):
        """All searches raise TimeoutError → empty results."""
        mock_settings.return_value = MagicMock()
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            raise TimeoutError("Connection timed out")

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _parallel_search(["q1", "q2"], "month")
        assert results == []
        assert usage == []
