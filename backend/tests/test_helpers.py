"""Tests for utility helper functions."""

from polymarket_analyzer.utils.helpers import (
    extract_domain,
    extract_slug,
    format_articles_context,
    format_deep_sources_context,
    format_sources_by_type,
)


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
