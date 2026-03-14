# Architecture

## System Overview

The Polymarket Prediction Analyzer is a multi-agent pipeline that takes a Polymarket event URL and produces an AI-powered intelligence report with probability estimates. The system is designed around three principles:

1. **Specialization** — Each agent has a distinct cognitive responsibility
2. **Parallelism** — Independent agents run concurrently via fan-out/fan-in
3. **Traceability** — Every API call is logged for debugging and cost tracking

## Pipeline Topology

```
                    ┌──────────────┐
                    │    START     │
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐
                    │ Market Data  │  Agent 1: Data Collection
                    │  (extract)   │  Polymarket API + page extraction + LLM classification
                    └──────┬───────┘
                           │
              ┌────────────┴────────────┐
              │                         │       Fan-out (parallel)
       ┌──────▼───────┐         ┌──────▼───────┐
       │  Researcher  │         │ Deep Source   │
       │  (search)    │         │ (map, crawl,  │  Agents 2 & 3
       │              │         │  extract,     │
       │              │         │  search)      │
       └──────┬───────┘         └──────┬───────┘
              │                         │
              └────────────┬────────────┘  Fan-in (wait for both)
                           │
                    ┌──────▼───────┐
                    │   Analyst    │  Agent 4: Reasoning
                    │  (search)   │  Evidence synthesis + probability assessment
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐
                    │Report Writer │  Agent 5: Synthesis
                    │              │  Markdown intelligence report
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐
                    │     END      │
                    └──────────────┘
```

## Agent Details

### Agent 1: Market Data

**Purpose:** Fetch all market data and classify the market to guide downstream agents.

**Steps:**
1. Parse URL to extract event slug
2. Fetch event from Polymarket Gamma API
3. Extract normalized market data (question, probability, volume, end_date, outcomes)
4. Tavily Extract on Polymarket page URL (basic→advanced fallback)
5. Tavily Extract on resolution source URL (if it exists)
6. LLM classification producing: category, search_queries, key_entities

**UMA Oracle Handling:** ~50% of markets have no resolution source. The agent adapts by skipping resolution extraction and generating news-heavy search queries.

### Agent 2: Researcher

**Purpose:** Search the open web for recent news, analysis, and expert opinions.

**Scope:** "What does the world know?" — Excludes prediction market domains to avoid overlap with Deep Source.

**Steps:**
1. Execute 3-5 parallel Tavily searches using classification-guided queries
2. Filter by relevance score (min 0.5)
3. Deduplicate by URL, then by domain (max 3 per domain)
4. LLM batch relevance verification
5. Cap at 15 articles

**Key parameters:** `search_depth="advanced"`, dynamic `topic` (news/finance/general), `exclude_domains` for prediction markets, dynamic `time_range` based on market end date.

### Agent 3: Deep Source

**Purpose:** Deep investigation of primary/authoritative sources and cross-platform comparison.

**Scope:** "What do primary sources say?" — Uses all 4 Tavily APIs. Zero overlap with Researcher.

**Adaptive Strategy:**

| Condition | Path | Target Domain |
|-----------|------|--------------|
| Resolution source exists | Path A | Resolution domain |
| UMA oracle (no resolution) | Path B | Category-specific authoritative domain |

**Path A:** Map resolution domain → Crawl with semantic instructions → Extract priority URLs → Cross-platform search

**Path B:** Search authoritative domains for category → Map best domain → Crawl best domain → Extract from discovered URLs → Cross-platform search

**Category-specific domains:**
- Politics: apnews.com, reuters.com, politico.com, thehill.com
- Crypto: coindesk.com, theblock.co, cointelegraph.com, decrypt.co
- Sports: espn.com, theathletic.com, cbssports.com
- Business: reuters.com, bloomberg.com, wsj.com, ft.com

### Agent 4: Analyst

**Purpose:** Synthesize all evidence and produce a probability estimate.

**Steps:**
1. Gap check — identify critical missing information
2. Gap fill — one targeted Tavily search if needed
3. Evidence inventory — categorize into verified facts, unverified signals, contradictions
4. Probability assessment — evidence-based estimate (0.0-1.0) with confidence, reasoning, bull/bear factors
5. Divergence analysis — explain differences >10pp from market probability

### Agent 5: Report Writer

**Purpose:** Generate a polished markdown intelligence report.

**Sections:** Executive Summary, Market Data, Probability Assessment, Evidence Base, Cross-Platform Comparison, Risk Factors, Sources, Disclaimer

**Fallback:** Template-based report from raw data (no LLM) if generation fails.

## Tavily API Usage

All 4 core APIs are used where each is the optimal tool:

| API | Where Used | Why This API |
|-----|-----------|-------------|
| `search()` | Researcher, Deep Source, Analyst | Broad web discovery with relevance scoring |
| `extract()` | Market Data, Deep Source | Targeted content from known URLs |
| `crawl()` | Deep Source | Deep content with semantic instructions from a domain |
| `map()` | Deep Source | URL discovery on a domain before targeted extraction |

### Credit Efficiency

~14-26 Tavily credits per analysis run. ~$0.01 OpenAI cost per run (gpt-4o-mini).

## State Management

LangGraph's `TypedDict` state is passed through the pipeline. Each agent reads what it needs and writes what it produces. The `errors` and `tavily_usage` fields use `Annotated[list, operator.add]` for parallel-safe aggregation.

## Error Resilience

Every agent follows the same pattern:
1. Top-level try/except returning `{errors: [message]}` with safe defaults
2. Extract: basic→advanced depth fallback
3. Parallel search: `asyncio.gather(return_exceptions=True)`
4. LLM: dedicated fallbacks (default classification, market probability, template report)
5. Map/Crawl: best-effort (some domains block crawlers — logged and skipped)

## Research API Comparison

After the main pipeline completes, users can trigger a Tavily Research API call with the same market question. Both results are stored and displayed side-by-side in the UI, comparing source count, execution time, and analysis depth.
