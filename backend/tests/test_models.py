"""Tests for Pydantic models and PipelineState definition."""

import pytest
from pydantic import ValidationError

from polymarket_analyzer.state import (
    Article,
    DeepSource,
    EvidenceInventory,
    MarketClassification,
    PipelineState,
    ProbabilityAssessment,
    TavilyUsage,
)


# --- MarketClassification ---


class TestMarketClassification:
    def test_valid_classification(self):
        mc = MarketClassification(
            category="politics",
            search_queries=["query1", "query2", "query3"],
            key_entities=["Biden", "Trump"],
            has_resolution_source=True,
            resolution_domain="apnews.com",
        )
        assert mc.category == "politics"
        assert len(mc.search_queries) == 3
        assert mc.has_resolution_source is True
        assert mc.resolution_domain == "apnews.com"

    def test_resolution_domain_defaults_to_none(self):
        mc = MarketClassification(
            category="sports",
            search_queries=["q1"],
            key_entities=[],
            has_resolution_source=False,
        )
        assert mc.resolution_domain is None

    def test_missing_required_field_raises(self):
        with pytest.raises(ValidationError):
            MarketClassification(
                category="politics",
                # missing search_queries, key_entities, has_resolution_source
            )

    def test_serialization_roundtrip(self):
        mc = MarketClassification(
            category="crypto",
            search_queries=["bitcoin price", "eth merge"],
            key_entities=["Bitcoin"],
            has_resolution_source=False,
        )
        data = mc.model_dump()
        assert isinstance(data, dict)
        assert data["category"] == "crypto"
        mc2 = MarketClassification(**data)
        assert mc2 == mc


# --- Article ---


class TestArticle:
    def test_valid_article(self):
        a = Article(
            title="Test Article",
            url="https://example.com/article",
            content="Some content here",
            source="example.com",
            score=0.85,
        )
        assert a.title == "Test Article"
        assert a.score == 0.85
        assert a.published_date is None

    def test_with_published_date(self):
        a = Article(
            title="News",
            url="https://x.com",
            content="c",
            source="x.com",
            score=0.5,
            published_date="2026-03-10",
        )
        assert a.published_date == "2026-03-10"

    def test_missing_required_fields_raises(self):
        with pytest.raises(ValidationError):
            Article(title="Only title")

    def test_serialization(self):
        a = Article(
            title="T", url="https://x.com", content="c", source="x.com", score=0.9
        )
        data = a.model_dump()
        assert data["score"] == 0.9
        assert data["published_date"] is None


# --- DeepSource ---


class TestDeepSource:
    def test_valid_deep_source(self):
        ds = DeepSource(
            url="https://bls.gov/report",
            content="Employment data...",
            source_type="resolution_source",
            relevance_note="Official resolution authority",
        )
        assert ds.source_type == "resolution_source"

    def test_cross_platform_type(self):
        ds = DeepSource(
            url="https://metaculus.com/q/123",
            content="Metaculus probability: 65%",
            source_type="cross_platform",
            relevance_note="Cross-platform comparison",
        )
        assert ds.source_type == "cross_platform"

    def test_missing_fields_raises(self):
        with pytest.raises(ValidationError):
            DeepSource(url="https://x.com")


# --- EvidenceInventory ---


class TestEvidenceInventory:
    def test_defaults_to_empty_lists(self):
        ei = EvidenceInventory()
        assert ei.verified_facts == []
        assert ei.unverified_signals == []
        assert ei.contradictions == []

    def test_with_data(self):
        ei = EvidenceInventory(
            verified_facts=[{"fact": "GDP grew 3%", "source": "https://bls.gov"}],
            unverified_signals=[{"signal": "Rumors of merger"}],
            contradictions=[{"contradiction": "Conflicting polls"}],
        )
        assert len(ei.verified_facts) == 1
        assert len(ei.unverified_signals) == 1
        assert len(ei.contradictions) == 1

    def test_serialization(self):
        ei = EvidenceInventory(
            verified_facts=[{"fact": "test", "source": "url"}]
        )
        data = ei.model_dump()
        assert isinstance(data["verified_facts"], list)
        assert data["unverified_signals"] == []


# --- ProbabilityAssessment ---


class TestProbabilityAssessment:
    def test_valid_assessment(self):
        pa = ProbabilityAssessment(
            probability=0.72,
            confidence="high",
            reasoning="Strong evidence supports this outcome",
            key_factors={"bull_case": ["factor1"], "bear_case": ["factor2"]},
            market_probability=0.65,
        )
        assert pa.probability == 0.72
        assert pa.confidence == "high"
        assert pa.divergence_explanation == ""

    def test_with_divergence(self):
        pa = ProbabilityAssessment(
            probability=0.85,
            confidence="medium",
            reasoning="Analysis suggests higher probability",
            market_probability=0.60,
            divergence_explanation="Market underpricing due to recency bias",
        )
        assert pa.divergence_explanation == "Market underpricing due to recency bias"
        assert abs(pa.probability - pa.market_probability) > 0.10

    def test_key_factors_defaults_to_empty_dict(self):
        pa = ProbabilityAssessment(
            probability=0.5,
            confidence="low",
            reasoning="Insufficient data",
            market_probability=0.5,
        )
        assert pa.key_factors == {}

    def test_missing_required_raises(self):
        with pytest.raises(ValidationError):
            ProbabilityAssessment(probability=0.5)


# --- TavilyUsage ---


class TestTavilyUsage:
    def test_valid_usage(self):
        tu = TavilyUsage(
            agent="researcher",
            method="search",
            query_or_url="AI trends 2026",
        )
        assert tu.agent == "researcher"
        assert tu.method == "search"
        assert tu.credits == 0  # default
        assert tu.response_time_ms == 0  # default
        assert tu.result_count == 0  # default

    def test_with_credits(self):
        tu = TavilyUsage(
            agent="deep_source",
            method="crawl",
            query_or_url="https://docs.example.com",
            credits=3,
            response_time_ms=1500,
            result_count=5,
        )
        assert tu.credits == 3
        assert tu.response_time_ms == 1500
        assert tu.result_count == 5

    def test_serialization(self):
        tu = TavilyUsage(
            agent="market_data", method="extract", query_or_url="https://polymarket.com"
        )
        data = tu.model_dump()
        assert data["agent"] == "market_data"
        assert "response_time_ms" in data
        assert "result_count" in data
        assert data["credits"] == 0


# --- PipelineState ---


class TestPipelineState:
    def test_state_is_typed_dict(self):
        """PipelineState is a TypedDict, not a class to instantiate."""
        annotations = PipelineState.__annotations__
        assert "polymarket_url" in annotations
        assert "slug" in annotations
        assert "market_data" in annotations
        assert "articles" in annotations
        assert "deep_sources" in annotations
        assert "evidence_inventory" in annotations
        assert "assessment" in annotations
        assert "report" in annotations
        assert "errors" in annotations
        assert "tavily_usage" in annotations

    def test_state_has_all_agent_fields(self):
        """Verify every agent's output fields are present."""
        annotations = PipelineState.__annotations__
        # Market Data
        assert "classification" in annotations
        assert "polymarket_page_content" in annotations
        assert "resolution_source_content" in annotations
        # Researcher
        assert "articles" in annotations
        # Deep Source
        assert "deep_sources" in annotations
        assert "cross_platform" in annotations
        # Analyst
        assert "evidence_inventory" in annotations
        assert "assessment" in annotations
        # Report Writer
        assert "report" in annotations
        assert "sources" in annotations
