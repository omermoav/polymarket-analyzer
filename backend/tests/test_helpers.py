"""Tests for utility helper functions."""

from unittest.mock import MagicMock

from polymarket_analyzer.utils.helpers import (
    compute_time_range,
    extract_domain,
    extract_slug,
    format_articles_context,
    format_deep_sources_context,
    format_sources_by_type,
    format_tavily_request,
    format_tavily_response,
    make_llm_usage,
    topic_for_category,
)


class TestComputeTimeRange:
    def test_empty_date(self):
        assert compute_time_range("") == "month"

    def test_near_future(self):
        from datetime import datetime, timedelta, timezone

        near = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        assert compute_time_range(near) == "day"

    def test_week_range(self):
        from datetime import datetime, timedelta, timezone

        week = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
        assert compute_time_range(week) == "week"

    def test_month_range(self):
        from datetime import datetime, timedelta, timezone

        month = (datetime.now(timezone.utc) + timedelta(days=45)).isoformat()
        assert compute_time_range(month) == "month"

    def test_year_range(self):
        from datetime import datetime, timedelta, timezone

        far = (datetime.now(timezone.utc) + timedelta(days=200)).isoformat()
        assert compute_time_range(far) == "year"

    def test_invalid_date(self):
        assert compute_time_range("not-a-date") == "month"


class TestTopicForCategory:
    def test_news_categories(self):
        assert topic_for_category("politics") == "news"
        assert topic_for_category("sports") == "news"
        assert topic_for_category("entertainment") == "news"

    def test_finance_categories(self):
        assert topic_for_category("crypto") == "finance"
        assert topic_for_category("business") == "finance"

    def test_general_fallback(self):
        assert topic_for_category("science") == "general"
        assert topic_for_category("other") == "general"
        assert topic_for_category("unknown") == "general"


class TestExtractSlug:
    def test_standard_url(self):
        url = "https://polymarket.com/event/presidential-election-2024"
        assert extract_slug(url) == "presidential-election-2024"

    def test_url_with_sub_market(self):
        url = "https://polymarket.com/event/presidential-election-2024/will-trump-win"
        assert extract_slug(url) == "presidential-election-2024"

    def test_url_with_www(self):
        url = "https://www.polymarket.com/event/bitcoin-100k"
        assert extract_slug(url) == "bitcoin-100k"

    def test_url_with_query_params(self):
        url = "https://polymarket.com/event/my-event?ref=abc"
        assert extract_slug(url) == "my-event"

    def test_url_with_fragment(self):
        url = "https://polymarket.com/event/my-event#section"
        assert extract_slug(url) == "my-event"

    def test_invalid_url_no_event(self):
        assert extract_slug("https://polymarket.com/markets") is None

    def test_invalid_url_different_domain(self):
        assert extract_slug("https://example.com/event/slug") is None

    def test_empty_string(self):
        assert extract_slug("") is None

    def test_not_a_url(self):
        assert extract_slug("random text") is None


class TestExtractDomain:
    def test_standard_url(self):
        assert extract_domain("https://example.com/page") == "example.com"

    def test_strips_www(self):
        assert extract_domain("https://www.example.com") == "example.com"

    def test_subdomain(self):
        assert extract_domain("https://docs.example.com/api") == "docs.example.com"

    def test_with_port(self):
        assert extract_domain("https://example.com:8080/path") == "example.com:8080"

    def test_empty_string(self):
        assert extract_domain("") == ""

    def test_no_scheme(self):
        # urlparse without scheme puts everything in path
        assert extract_domain("example.com") == ""


class TestFormatArticlesContext:
    def test_empty_list(self):
        assert format_articles_context([]) == "No articles found."

    def test_formats_articles(self):
        articles = [
            {
                "title": "Test Article",
                "source": "example.com",
                "score": 0.85,
                "url": "https://example.com/1",
                "content": "Some content",
            }
        ]
        result = format_articles_context(articles)
        assert "[1] Test Article" in result
        assert "example.com" in result
        assert "0.85" in result


class TestFormatDeepSourcesContext:
    def test_empty_list(self):
        assert format_deep_sources_context([]) == "No deep sources found."

    def test_formats_sources(self):
        sources = [
            {
                "url": "https://bls.gov/data",
                "source_type": "resolution_source",
                "relevance_note": "Official data",
                "content": "Employment data",
            }
        ]
        result = format_deep_sources_context(sources)
        assert "resolution_source" in result
        assert "bls.gov" in result


class TestFormatSourcesByType:
    def test_groups_correctly(self):
        articles = [{"url": "https://news.com/1"}, {"url": "https://bbc.com/2"}]
        deep_sources = [
            {"url": "https://bls.gov/data", "source_type": "resolution_source"},
            {"url": "https://metaculus.com/q/1", "source_type": "cross_platform"},
        ]
        result = format_sources_by_type(articles, deep_sources)
        assert len(result["news"]) == 2
        assert len(result["deep_sources"]) == 1
        assert len(result["cross_platform"]) == 1

    def test_empty_inputs(self):
        result = format_sources_by_type([], [])
        assert result == {"news": [], "deep_sources": [], "cross_platform": []}

    def test_skips_empty_urls(self):
        articles = [{"url": ""}, {"url": "https://x.com"}]
        result = format_sources_by_type(articles, [])
        assert len(result["news"]) == 1

    def test_includes_cross_platform_param(self):
        articles = [{"url": "https://news.com/1"}]
        cross_platform = [
            {"url": "https://kalshi.com/q/1"},
            {"url": "https://metaculus.com/q/2"},
        ]
        result = format_sources_by_type(articles, [], cross_platform)
        assert len(result["cross_platform"]) == 2
        assert len(result["news"]) == 1

    def test_deduplicates_across_types(self):
        articles = [{"url": "https://news.com/1"}]
        deep_sources = [{"url": "https://news.com/1", "source_type": "resolution_source"}]
        cross_platform = [{"url": "https://news.com/1"}]
        result = format_sources_by_type(articles, deep_sources, cross_platform)
        total = len(result["news"]) + len(result["deep_sources"]) + len(result["cross_platform"])
        assert total == 1  # URL appears only once (in news, first seen)


class TestMakeLlmUsage:
    def test_basic_fields(self):
        mock_response = MagicMock()
        mock_response.model = "gpt-4o-mini"
        mock_response.usage = MagicMock(prompt_tokens=100, completion_tokens=50)

        result = make_llm_usage("analyst", "gap_check", mock_response, 500)
        assert result["agent"] == "analyst"
        assert result["purpose"] == "gap_check"
        assert result["model"] == "gpt-4o-mini"
        assert result["input_tokens"] == 100
        assert result["output_tokens"] == 50
        assert result["response_time_ms"] == 500
        assert result["prompt"] == ""
        assert result["response_text"] == ""

    def test_with_prompt_and_response(self):
        mock_response = MagicMock()
        mock_response.model = "gpt-4o-mini"
        mock_response.usage = MagicMock(prompt_tokens=200, completion_tokens=100)

        result = make_llm_usage(
            "market_data", "classification", mock_response, 800,
            prompt="Analyze this market...",
            response_text='{"category": "politics"}',
        )
        assert result["prompt"] == "Analyze this market..."
        assert result["response_text"] == '{"category": "politics"}'
        assert result["input_tokens"] == 200
        assert result["output_tokens"] == 100

    def test_no_usage_attribute(self):
        mock_response = MagicMock(spec=[])  # No attributes
        result = make_llm_usage("researcher", "relevance_check", mock_response, 300)
        assert result["input_tokens"] == 0
        assert result["output_tokens"] == 0
        assert result["model"] == ""

    def test_none_usage(self):
        mock_response = MagicMock()
        mock_response.model = "gpt-4o-mini"
        mock_response.usage = None

        result = make_llm_usage("analyst", "evidence_inventory", mock_response, 400)
        assert result["input_tokens"] == 0
        assert result["output_tokens"] == 0


class TestFormatTavilyRequest:
    def test_formats_search_params(self):
        result = format_tavily_request(
            "search", query="test query", search_depth="advanced",
            max_results=10, topic="news",
        )
        assert "test query" in result
        assert "advanced" in result
        assert "news" in result

    def test_excludes_include_usage(self):
        result = format_tavily_request(
            "search", query="test", include_usage=True,
        )
        assert "include_usage" not in result

    def test_excludes_none_values(self):
        result = format_tavily_request(
            "search", query="test", time_range=None,
        )
        assert "time_range" not in result

    def test_extract_params(self):
        result = format_tavily_request(
            "extract", urls=["https://example.com"],
            extract_depth="basic", query="test",
        )
        assert "example.com" in result
        assert "basic" in result


class TestFormatTavilyResponse:
    def test_search_response(self):
        response = {
            "results": [
                {"title": "Article A", "url": "https://a.com/1", "score": 0.9, "content": "Short content"},
                {"title": "Article B", "url": "https://b.com/2", "score": 0.7, "content": "More content"},
            ],
            "failed_results": [],
        }
        result = format_tavily_response("search", response)
        assert "2 results, 0 failed" in result
        assert "Article A" in result
        assert "0.90" in result
        assert "Article B" in result

    def test_map_response(self):
        response = {
            "results": ["https://a.com/1", "https://a.com/2", "https://a.com/3"],
        }
        result = format_tavily_response("map", response)
        assert "Discovered 3 URLs" in result
        assert "https://a.com/1" in result

    def test_extract_with_failures(self):
        response = {
            "results": [
                {"url": "https://ok.com/1", "raw_content": "Extracted text here"},
            ],
            "failed_results": [
                {"url": "https://fail.com/2", "error": "timeout"},
            ],
        }
        result = format_tavily_response("extract", response)
        assert "1 results, 1 failed" in result
        assert "Extracted text" in result
        assert "fail.com" in result
        assert "timeout" in result

    def test_empty_response(self):
        response = {"results": [], "failed_results": []}
        result = format_tavily_response("search", response)
        assert "0 results, 0 failed" in result
