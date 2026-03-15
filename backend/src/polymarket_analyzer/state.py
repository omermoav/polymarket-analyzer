"""Pipeline state and Pydantic models for the multi-agent system."""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from pydantic import BaseModel, Field


# --- Pydantic Models ---


class MarketClassification(BaseModel):
    """LLM-generated classification of a Polymarket market."""

    category: str = Field(
        description="Market category: politics, sports, crypto, business, entertainment, science, other"
    )
    search_queries: list[str] = Field(
        description="3-5 diverse search angles for the Researcher agent"
    )
    key_entities: list[str] = Field(
        description="People, organizations, events mentioned"
    )
    has_resolution_source: bool = Field(
        description="Whether the market has a known resolution source"
    )
    resolution_domain: str | None = Field(
        default=None,
        description="Domain of the resolution source (e.g. 'bls.gov')",
    )


class Article(BaseModel):
    """A news article found by the Researcher agent."""

    title: str
    url: str
    content: str
    source: str = Field(description="Domain name")
    score: float = Field(description="Tavily relevance score (0.0-1.0)")
    published_date: str | None = None


class DeepSource(BaseModel):
    """A deep source found by the Deep Source agent."""

    url: str
    content: str
    source_type: str = Field(
        description="resolution_source, cross_platform, or official_data"
    )
    relevance_note: str = Field(
        description="Why this source is relevant"
    )


class EvidenceInventory(BaseModel):
    """Categorized evidence compiled by the Analyst agent."""

    verified_facts: list[dict[str, str]] = Field(
        default_factory=list,
        description="Facts backed by credible sources with URLs",
    )
    unverified_signals: list[dict[str, str]] = Field(
        default_factory=list,
        description="Claims without hard evidence",
    )
    contradictions: list[dict[str, str]] = Field(
        default_factory=list,
        description="Conflicting information across sources",
    )


class ProbabilityAssessment(BaseModel):
    """System probability estimate from the Analyst agent."""

    probability: float = Field(
        description="System estimate (0.0-1.0)"
    )
    confidence: str = Field(
        description="high, medium, or low"
    )
    reasoning: str = Field(
        description="Detailed evidence-based argument"
    )
    key_factors: dict = Field(
        default_factory=dict,
        description="Bull and bear cases: {bull_case: [...], bear_case: [...]}",
    )
    market_probability: float = Field(
        description="Polymarket price for comparison"
    )
    divergence_explanation: str = Field(
        default="",
        description="Why system differs from market (if >10pp gap)",
    )


class TavilyUsage(BaseModel):
    """Record of a single Tavily API call for cost tracking."""

    agent: str
    method: str = Field(description="search, extract, crawl, or map")
    query_or_url: str
    credits: int = 0
    response_time_ms: int = 0
    result_count: int = 0
    request_args: str = Field(default="", description="JSON of request parameters sent to Tavily")
    response_preview: str = Field(default="", description="Formatted summary of the response")


# --- Pipeline State ---


class PipelineState(TypedDict):
    """Shared state passed through the LangGraph pipeline."""

    # Input
    polymarket_url: str
    analysis_id: str  # Set by API routes for progress logging; empty for CLI
    market_id: str  # Optional: select a specific market in multi-market events

    # Market Data Agent
    slug: str
    market_data: dict
    polymarket_page_content: str
    resolution_source_content: str
    classification: dict

    # Researcher Agent
    articles: list[dict]

    # Deep Source Agent
    deep_sources: list[dict]
    cross_platform: list[dict]

    # Analyst Agent
    evidence_inventory: dict
    assessment: dict

    # Report Writer
    report: str
    sources: dict

    # Metadata (parallel-safe via operator.add)
    errors: Annotated[list[str], operator.add]
    tavily_usage: Annotated[list[dict], operator.add]
    llm_usage: Annotated[list[dict], operator.add]
