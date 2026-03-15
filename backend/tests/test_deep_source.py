"""Tests for the Deep Source agent with mocked API responses."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polymarket_analyzer.agents.deep_source import (
    CATEGORY_DOMAINS,
    CROSS_PLATFORM_DOMAINS,
    DEFAULT_DOMAINS,
    _authoritative_search,
    _cross_platform_search,
    _results_to_deep_sources,
    _select_best_domain,
    _tavily_crawl,
    _tavily_extract,
    _tavily_map,
    _topic_for_category,
    deep_source_agent,
)


# --- Fixtures ---

MOCK_MAP_RESPONSE = {
    "results": [
        "https://resolution.gov/page1",
        "https://resolution.gov/page2",
        "https://resolution.gov/data/stats",
    ],
    "response_time": 0.8,
    "usage": {"map_api_credits": 1},
}

MOCK_CRAWL_RESPONSE = {
    "results": [
        {
            "url": "https://resolution.gov/main",
            "raw_content": "Official resolution criteria and data...",
        },
        {
            "url": "https://resolution.gov/updates",
            "raw_content": "Latest updates on the topic...",
        },
    ],
    "response_time": 2.5,
    "usage": {"crawl_api_credits": 3},
}

MOCK_EXTRACT_RESPONSE = {
    "results": [
        {
            "url": "https://resolution.gov/page1",
            "raw_content": "Detailed page 1 content...",
        },
        {
            "url": "https://resolution.gov/page2",
            "raw_content": "Detailed page 2 content...",
        },
    ],
    "failed_results": [],
    "response_time": 1.2,
    "usage": {"extract_api_credits": 2},
}

MOCK_EXTRACT_WITH_FAILURES = {
    "results": [
        {
            "url": "https://example.com/page1",
            "raw_content": "Page 1 content...",
        },
    ],
    "failed_results": [
        {"url": "https://example.com/page2", "error": "timeout"},
    ],
    "response_time": 1.0,
    "usage": {"extract_api_credits": 1},
}

MOCK_EXTRACT_RETRY_RESPONSE = {
    "results": [
        {
            "url": "https://example.com/page2",
            "raw_content": "Page 2 recovered via advanced...",
        },
    ],
    "failed_results": [],
    "response_time": 2.0,
    "usage": {"extract_api_credits": 2},
}

MOCK_SEARCH_CROSS_PLATFORM = {
    "results": [
        {
            "title": "Metaculus Question",
            "url": "https://metaculus.com/questions/12345",
            "content": "Community prediction: 65%",
            "score": 0.8,
        },
        {
            "title": "Kalshi Market",
            "url": "https://kalshi.com/markets/test",
            "content": "Current price: $0.62",
            "score": 0.7,
        },
        {
            "title": "Low relevance",
            "url": "https://manifold.markets/old",
            "content": "Old data",
            "score": 0.2,
        },
    ],
    "response_time": 1.0,
    "usage": {"search_api_credits": 2},
}

MOCK_SEARCH_AUTHORITATIVE = {
    "results": [
        {
            "title": "AP: Breaking News",
            "url": "https://apnews.com/article/election-update",
            "content": "Latest election developments...",
            "score": 0.9,
        },
        {
            "title": "Reuters Report",
            "url": "https://reuters.com/world/politics",
            "content": "Political analysis...",
            "score": 0.85,
        },
    ],
    "response_time": 1.3,
    "usage": {"search_api_credits": 2},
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

    def test_general_fallback(self):
        assert _topic_for_category("science") == "general"
        assert _topic_for_category("other") == "general"
        assert _topic_for_category("unknown") == "general"


# --- Constants ---


class TestConstants:
    def test_category_domains_has_required_categories(self):
        for category in ["politics", "business", "crypto", "sports", "entertainment", "science"]:
            assert category in CATEGORY_DOMAINS

    def test_default_domains_not_empty(self):
        assert len(DEFAULT_DOMAINS) > 0

    def test_cross_platform_domains(self):
        assert "metaculus.com" in CROSS_PLATFORM_DOMAINS
        assert "kalshi.com" in CROSS_PLATFORM_DOMAINS
        assert "manifold.markets" in CROSS_PLATFORM_DOMAINS


# --- _select_best_domain ---


class TestSelectBestDomain:
    def test_returns_domain_from_first_result(self):
        results = [
            {"url": "https://apnews.com/article/test", "score": 0.9},
            {"url": "https://reuters.com/world/test", "score": 0.8},
        ]
        assert _select_best_domain(results) == "https://apnews.com"

    def test_empty_results(self):
        assert _select_best_domain([]) is None

    def test_no_url(self):
        assert _select_best_domain([{"score": 0.9}]) is None


# --- _results_to_deep_sources ---


class TestResultsToDeepSources:
    def test_converts_raw_content(self):
        results = [
            {"url": "https://example.com/1", "raw_content": "Content here"},
        ]
        sources = _results_to_deep_sources(results, "official_data", "Test note")
        assert len(sources) == 1
        assert sources[0]["source_type"] == "official_data"
        assert sources[0]["relevance_note"] == "Test note"
        assert sources[0]["content"] == "Content here"

    def test_falls_back_to_content_field(self):
        results = [
            {"url": "https://example.com/1", "content": "Search content"},
        ]
        sources = _results_to_deep_sources(results, "cross_platform", "Note")
        assert len(sources) == 1
        assert sources[0]["content"] == "Search content"

    def test_skips_empty_content(self):
        results = [
            {"url": "https://example.com/1", "raw_content": ""},
            {"url": "https://example.com/2", "raw_content": "Has content"},
        ]
        sources = _results_to_deep_sources(results, "official_data", "Note")
        assert len(sources) == 1

    def test_truncates_long_content(self):
        results = [
            {"url": "https://example.com/1", "raw_content": "x" * 10000},
        ]
        sources = _results_to_deep_sources(results, "official_data", "Note")
        assert len(sources[0]["content"]) == 5000


# --- _tavily_map ---


class TestTavilyMap:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_successful_map(self, mock_tavily):
        mock_client = MagicMock()
        mock_client.map.return_value = MOCK_MAP_RESPONSE
        mock_tavily.return_value = mock_client

        urls, usage = await _tavily_map("https://resolution.gov", "Will X happen?")
        assert len(urls) == 3
        assert len(usage) == 1
        assert usage[0]["method"] == "map"
        assert usage[0]["result_count"] == 3

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_map_failure(self, mock_tavily):
        mock_client = MagicMock()
        mock_client.map.side_effect = Exception("Blocked by domain")
        mock_tavily.return_value = mock_client

        urls, usage = await _tavily_map("https://reuters.com", "question")
        assert urls == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_map_empty_results(self, mock_tavily):
        mock_client = MagicMock()
        mock_client.map.return_value = {"results": [], "response_time": 0.5}
        mock_tavily.return_value = mock_client

        urls, usage = await _tavily_map("https://reuters.com", "question")
        assert urls == []
        assert len(usage) == 1


# --- _tavily_crawl ---


class TestTavilyCrawl:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_successful_crawl(self, mock_tavily):
        mock_client = MagicMock()
        mock_client.crawl.return_value = MOCK_CRAWL_RESPONSE
        mock_tavily.return_value = mock_client

        pages, usage = await _tavily_crawl("https://resolution.gov", "Will X happen?")
        assert len(pages) == 2
        assert len(usage) == 1
        assert usage[0]["method"] == "crawl"

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_crawl_failure(self, mock_tavily):
        mock_client = MagicMock()
        mock_client.crawl.side_effect = Exception("Timeout")
        mock_tavily.return_value = mock_client

        pages, usage = await _tavily_crawl("https://example.com", "question")
        assert pages == []


# --- _tavily_extract ---


class TestTavilyExtract:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_settings")
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_successful_extract(self, mock_tavily, mock_settings):
        mock_settings.return_value = MagicMock(tavily_timeout=60.0)
        mock_client = MagicMock()
        mock_client.extract.return_value = MOCK_EXTRACT_RESPONSE
        mock_tavily.return_value = mock_client

        results, usage = await _tavily_extract(
            ["https://example.com/1", "https://example.com/2"], "question"
        )
        assert len(results) == 2
        assert len(usage) == 1

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_settings")
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_extract_with_advanced_retry(self, mock_tavily, mock_settings):
        mock_settings.return_value = MagicMock(tavily_timeout=60.0)
        mock_client = MagicMock()
        mock_client.extract.side_effect = [
            MOCK_EXTRACT_WITH_FAILURES,
            MOCK_EXTRACT_RETRY_RESPONSE,
        ]
        mock_tavily.return_value = mock_client

        results, usage = await _tavily_extract(
            ["https://example.com/page1", "https://example.com/page2"], "question"
        )
        # 1 from basic + 1 from advanced retry
        assert len(results) == 2
        # 2 usage records (basic + advanced retry)
        assert len(usage) == 2

    @pytest.mark.asyncio
    async def test_extract_empty_urls(self):
        results, usage = await _tavily_extract([], "question")
        assert results == []
        assert usage == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_settings")
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_extract_caps_at_20_urls(self, mock_tavily, mock_settings):
        mock_settings.return_value = MagicMock(tavily_timeout=60.0)
        mock_client = MagicMock()
        mock_client.extract.return_value = MOCK_EXTRACT_RESPONSE
        mock_tavily.return_value = mock_client

        urls = [f"https://example.com/{i}" for i in range(30)]
        await _tavily_extract(urls, "question")

        # Verify extract was called with max 20 URLs
        call_args = mock_client.extract.call_args
        assert len(call_args.kwargs["urls"]) <= 20


# --- _cross_platform_search ---


class TestCrossPlatformSearch:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_async_tavily")
    async def test_filters_low_scores(self, mock_tavily):
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            return MOCK_SEARCH_CROSS_PLATFORM

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _cross_platform_search("Will X happen?")
        # Score 0.2 should be filtered out (threshold >0.3)
        assert len(results) == 2
        assert len(usage) == 1
        assert usage[0]["method"] == "search"

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_async_tavily")
    async def test_search_failure(self, mock_tavily):
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            raise Exception("API error")

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _cross_platform_search("question")
        assert results == []


# --- _authoritative_search ---


class TestAuthoritativeSearch:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_async_tavily")
    async def test_uses_category_domains(self, mock_tavily):
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            # Verify include_domains is set correctly
            assert "include_domains" in kwargs
            assert kwargs["include_domains"] == CATEGORY_DOMAINS["politics"]
            return MOCK_SEARCH_AUTHORITATIVE

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _authoritative_search("Will Biden win?", "politics")
        assert len(results) == 2

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_async_tavily")
    async def test_uses_default_domains_for_unknown_category(self, mock_tavily):
        mock_client = MagicMock()

        async def mock_search(*args, **kwargs):
            assert kwargs["include_domains"] == DEFAULT_DOMAINS
            return MOCK_SEARCH_AUTHORITATIVE

        mock_client.search = mock_search
        mock_tavily.return_value = mock_client

        results, usage = await _authoritative_search("question", "unknown_category")
        assert len(results) == 2


# --- deep_source_agent ---


class TestDeepSourceAgent:
    def _base_state(self, has_resolution=True) -> dict:
        """Create a base state dict for testing."""
        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "market_data": {
                "question": "Will X happen by end of 2026?",
                "end_date": "2026-12-31",
            },
            "classification": {
                "category": "politics",
                "has_resolution_source": has_resolution,
                "resolution_domain": "resolution.gov" if has_resolution else None,
            },
        }
        if has_resolution:
            state["market_data"]["resolution_source_url"] = "https://resolution.gov/data"
        else:
            state["market_data"]["resolution_source_url"] = ""
        return state

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    async def test_path_a_resolution_source(
        self, mock_map, mock_crawl, mock_extract, mock_cross
    ):
        """Path A: resolution source exists → map + crawl + extract + cross-platform."""
        mock_map.return_value = (
            ["https://resolution.gov/page1", "https://resolution.gov/page2"],
            [{"method": "map"}],
        )
        mock_crawl.return_value = (
            [{"url": "https://resolution.gov/main", "raw_content": "Crawled content"}],
            [{"method": "crawl"}],
        )
        mock_extract.return_value = (
            [{"url": "https://resolution.gov/page1", "raw_content": "Extracted content"}],
            [{"method": "extract"}],
        )
        mock_cross.return_value = (
            [{"url": "https://metaculus.com/q/1", "content": "Prediction: 70%", "score": 0.8}],
            [{"method": "search"}],
        )

        result = await deep_source_agent(self._base_state(has_resolution=True))
        assert len(result["deep_sources"]) > 0
        assert len(result["cross_platform"]) > 0
        assert result["errors"] == []

        # Verify map and crawl were called with resolution URL
        mock_map.assert_called_once()
        mock_crawl.assert_called_once()
        mock_extract.assert_called_once()
        mock_cross.assert_called_once()

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    @patch("polymarket_analyzer.agents.deep_source._authoritative_search")
    async def test_path_b_uma_oracle(
        self, mock_auth, mock_map, mock_crawl, mock_extract, mock_cross
    ):
        """Path B: UMA oracle → authoritative search + map + crawl + extract + cross-platform."""
        mock_auth.return_value = (
            [
                {"url": "https://apnews.com/article/test", "content": "AP content", "score": 0.9},
                {"url": "https://reuters.com/article/test", "content": "Reuters", "score": 0.8},
            ],
            [{"method": "search"}],
        )
        mock_map.return_value = (
            ["https://apnews.com/related-page"],
            [{"method": "map"}],
        )
        mock_crawl.return_value = (
            [{"url": "https://apnews.com/deep", "raw_content": "Crawled AP content"}],
            [{"method": "crawl"}],
        )
        mock_extract.return_value = (
            [
                {"url": "https://apnews.com/article/test", "raw_content": "Full AP article"},
                {"url": "https://reuters.com/article/test", "raw_content": "Full Reuters article"},
            ],
            [{"method": "extract"}],
        )
        mock_cross.return_value = (
            [{"url": "https://kalshi.com/m/test", "content": "Price: $0.55", "score": 0.7}],
            [{"method": "search"}],
        )

        result = await deep_source_agent(self._base_state(has_resolution=False))
        assert len(result["deep_sources"]) > 0
        assert len(result["cross_platform"]) > 0
        assert result["errors"] == []

        # Path B should call authoritative search
        mock_auth.assert_called_once()
        mock_map.assert_called_once()
        mock_crawl.assert_called_once()

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    @patch("polymarket_analyzer.agents.deep_source._authoritative_search")
    async def test_path_b_map_returns_no_urls(
        self, mock_auth, mock_map, mock_crawl, mock_extract, mock_cross
    ):
        """Path B: map returns 0 URLs (domain blocks crawlers) — pipeline continues."""
        mock_auth.return_value = (
            [{"url": "https://reuters.com/article/test", "content": "Reuters", "score": 0.9}],
            [{"method": "search"}],
        )
        mock_map.return_value = ([], [{"method": "map"}])  # 0 URLs
        mock_crawl.return_value = ([], [{"method": "crawl"}])  # 0 pages
        mock_extract.return_value = (
            [{"url": "https://reuters.com/article/test", "raw_content": "Extracted Reuters"}],
            [{"method": "extract"}],
        )
        mock_cross.return_value = ([], [])

        result = await deep_source_agent(self._base_state(has_resolution=False))
        # Should still have sources from extract (search-discovered URLs)
        assert len(result["deep_sources"]) > 0
        assert result["errors"] == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    async def test_deduplication(self, mock_map, mock_crawl, mock_extract, mock_cross):
        """Duplicate URLs from map + crawl should be deduplicated."""
        mock_map.return_value = (
            ["https://resolution.gov/page1"],
            [],
        )
        mock_crawl.return_value = (
            [
                {"url": "https://resolution.gov/page1", "raw_content": "Crawl content"},
                {"url": "https://resolution.gov/page2", "raw_content": "Page 2"},
            ],
            [],
        )
        mock_extract.return_value = (
            [{"url": "https://resolution.gov/page1", "raw_content": "Extract content"}],
            [],
        )
        mock_cross.return_value = ([], [])

        result = await deep_source_agent(self._base_state(has_resolution=True))
        urls = [ds["url"] for ds in result["deep_sources"]]
        assert len(urls) == len(set(urls))  # No duplicates

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_settings")
    async def test_exception_returns_fallback(self, mock_settings):
        """Top-level exception returns empty results with error."""
        mock_settings.side_effect = Exception("Config unavailable")
        state = self._base_state(has_resolution=True)
        result = await deep_source_agent(state)
        assert result["deep_sources"] == []
        assert result["cross_platform"] == []
        assert len(result["errors"]) > 0
        assert "error" in result["errors"][0].lower()

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    async def test_tavily_usage_tracked(self, mock_map, mock_crawl, mock_extract, mock_cross):
        """All Tavily API calls should be tracked in tavily_usage."""
        mock_map.return_value = (["https://resolution.gov/p1"], [{"method": "map", "credits": 1}])
        mock_crawl.return_value = (
            [{"url": "https://resolution.gov/main", "raw_content": "Content"}],
            [{"method": "crawl", "credits": 3}],
        )
        mock_extract.return_value = (
            [{"url": "https://resolution.gov/p1", "raw_content": "Content"}],
            [{"method": "extract", "credits": 2}],
        )
        mock_cross.return_value = (
            [{"url": "https://metaculus.com/q/1", "content": "Data", "score": 0.8}],
            [{"method": "search", "credits": 2}],
        )

        result = await deep_source_agent(self._base_state(has_resolution=True))
        assert len(result["tavily_usage"]) == 4  # map + crawl + extract + cross-platform

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    async def test_path_a_no_map_results_skips_extract(
        self, mock_map, mock_crawl, mock_extract, mock_cross
    ):
        """Path A: if map returns 0 URLs, extract is not called."""
        mock_map.return_value = ([], [{"method": "map"}])
        mock_crawl.return_value = (
            [{"url": "https://resolution.gov/main", "raw_content": "Crawled"}],
            [{"method": "crawl"}],
        )
        mock_cross.return_value = ([], [])

        result = await deep_source_agent(self._base_state(has_resolution=True))
        # Extract should NOT have been called since map returned 0 URLs
        mock_extract.assert_not_called()
        # But crawl results should still be present
        assert len(result["deep_sources"]) > 0

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    @patch("polymarket_analyzer.agents.deep_source._authoritative_search")
    async def test_path_b_no_auth_results(
        self, mock_auth, mock_map, mock_crawl, mock_extract, mock_cross
    ):
        """Path B: if authoritative search returns 0 results, skip map/crawl/extract."""
        mock_auth.return_value = ([], [{"method": "search"}])
        mock_cross.return_value = ([], [])

        result = await deep_source_agent(self._base_state(has_resolution=False))
        # No domain to target → map and crawl should not be called
        mock_map.assert_not_called()
        mock_crawl.assert_not_called()
        mock_extract.assert_not_called()
        assert result["deep_sources"] == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    @patch("polymarket_analyzer.agents.deep_source._authoritative_search")
    async def test_path_b_category_selection(
        self, mock_auth, mock_map, mock_crawl, mock_extract, mock_cross
    ):
        """Path B uses the correct category from classification."""
        mock_auth.return_value = ([], [])
        mock_cross.return_value = ([], [])

        state = self._base_state(has_resolution=False)
        state["classification"]["category"] = "crypto"
        await deep_source_agent(state)

        # Verify authoritative_search was called with "crypto" category
        mock_auth.assert_called_once_with(
            "Will X happen by end of 2026?", "crypto"
        )


# --- Workstream E5: Deep Source failure scenarios ---


class TestDeepSourceFailures:
    def _base_state(self, has_resolution=True) -> dict:
        state = {
            "polymarket_url": "https://polymarket.com/event/test",
            "market_data": {
                "question": "Will X happen by end of 2026?",
                "end_date": "2026-12-31",
            },
            "classification": {
                "category": "politics",
                "has_resolution_source": has_resolution,
                "resolution_domain": "resolution.gov" if has_resolution else None,
            },
        }
        if has_resolution:
            state["market_data"]["resolution_source_url"] = "https://resolution.gov/data"
        else:
            state["market_data"]["resolution_source_url"] = ""
        return state

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    @patch("polymarket_analyzer.agents.deep_source._authoritative_search")
    async def test_path_b_all_apis_return_empty(
        self, mock_auth, mock_map, mock_crawl, mock_extract, mock_cross
    ):
        """Path B: auth returns results but map/crawl/extract all empty → no crash."""
        mock_auth.return_value = (
            [{"url": "https://apnews.com/1", "content": "AP", "score": 0.9}],
            [{"method": "search"}],
        )
        mock_map.return_value = ([], [{"method": "map"}])
        mock_crawl.return_value = ([], [{"method": "crawl"}])
        mock_extract.return_value = ([], [{"method": "extract"}])
        mock_cross.return_value = ([], [])

        result = await deep_source_agent(self._base_state(has_resolution=False))
        assert result["deep_sources"] == []
        assert result["cross_platform"] == []
        assert isinstance(result["errors"], list)
        # Tavily usage should still be tracked
        assert len(result["tavily_usage"]) >= 3

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source._cross_platform_search")
    @patch("polymarket_analyzer.agents.deep_source._tavily_extract")
    @patch("polymarket_analyzer.agents.deep_source._tavily_crawl")
    @patch("polymarket_analyzer.agents.deep_source._tavily_map")
    async def test_cross_platform_raises_triggers_top_level_catch(
        self, mock_map, mock_crawl, mock_extract, mock_cross
    ):
        """Cross-platform raising an uncaught exception → top-level catch, agent doesn't crash."""
        mock_map.return_value = (
            ["https://resolution.gov/p1"],
            [{"method": "map"}],
        )
        mock_crawl.return_value = (
            [{"url": "https://resolution.gov/main", "raw_content": "Crawled"}],
            [{"method": "crawl"}],
        )
        mock_extract.return_value = (
            [{"url": "https://resolution.gov/p1", "raw_content": "Extracted"}],
            [{"method": "extract"}],
        )
        mock_cross.side_effect = Exception("Unexpected cross-platform error")

        result = await deep_source_agent(self._base_state(has_resolution=True))
        # Top-level except catches → returns empty with error
        assert len(result["errors"]) > 0
        assert "error" in result["errors"][0].lower()


# --- Workstream F3: Deep Source network failures ---


class TestDeepSourceNetworkFailures:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_map_network_timeout(self, mock_tavily):
        """Map raises TimeoutError → returns empty gracefully."""
        mock_client = MagicMock()
        mock_client.map.side_effect = TimeoutError("Connection timed out")
        mock_tavily.return_value = mock_client

        urls, usage = await _tavily_map("https://example.com", "question")
        assert urls == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.deep_source.get_settings")
    @patch("polymarket_analyzer.agents.deep_source.get_sync_tavily")
    async def test_extract_network_failure(self, mock_tavily, mock_settings):
        """Extract raises ConnectionError → returns empty gracefully."""
        mock_settings.return_value = MagicMock(tavily_timeout=60.0)
        mock_client = MagicMock()
        mock_client.extract.side_effect = ConnectionError("Connection refused")
        mock_tavily.return_value = mock_client

        results, usage = await _tavily_extract(
            ["https://example.com/1"], "question"
        )
        assert results == []
