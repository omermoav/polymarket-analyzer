# Architecture

## System Overview

The Polymarket Prediction Analyzer is a multi-agent pipeline that takes a Polymarket event URL and produces an AI-powered intelligence report with probability estimates. The system is designed around three principles:

1. **Specialization** — Each agent has a distinct cognitive responsibility
2. **Parallelism** — Independent agents run concurrently via fan-out/fan-in
3. **Traceability** — Every Tavily and LLM call is logged with full request/response for debugging and cost tracking

## Pipeline Topology

6-agent fan-out/fan-in DAG with conditional enrichment:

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
                    │  Confidence  │  Conditional routing
                    │    Check     │  via add_conditional_edges
                    └──┬───────┬───┘
                       │       │
              Low      │       │  Medium/High
                       │       │
                ┌──────▼──┐    │
                │Enrichment│   │  Agent 5 (conditional)
                │ (search) │   │  Additional evidence + re-assessment
                └──────┬──┘    │
                       │       │
                       └───┬───┘
                           │
                    ┌──────▼───────┐
                    │Report Writer │  Agent 6: Synthesis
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
3. Select specific market by `market_id` (for multi-market events), otherwise use first market
4. Extract normalized market data (question, probability, volume, end_date, outcomes, resolution_source)
5. Tavily Extract on Polymarket page URL (basic->advanced fallback, `chunks_per_source=5`)
6. Tavily Extract on resolution source URL if exists (same fallback)
7. LLM classification (gpt-4o-mini, JSON mode, temperature=0.2) producing: category, search_queries (3-5), key_entities, has_resolution_source, resolution_domain

**UMA Oracle Handling:** ~50% of markets have no resolution source. The agent adapts by skipping resolution extraction and generating news-heavy search queries.

### Agent 2: Researcher

**Purpose:** Search the open web for recent news, analysis, and expert opinions.

**Scope:** "What does the world know?" — Excludes prediction market domains to avoid overlap with Deep Source.

**Steps:**
1. Execute 3-5 parallel Tavily searches using classification-guided queries
2. Filter by relevance score (min 0.35)
3. Deduplicate by URL, then by domain (max 5 per domain)
4. LLM batch relevance check (gpt-4o-mini, JSON mode, temperature=0.0, 400-char content previews, opt-out framing)
5. Cap at 15 articles

**Key parameters:** `search_depth="advanced"`, dynamic `topic` via `topic_for_category()` (news/finance/general), `exclude_domains` for prediction markets, dynamic `time_range` via `compute_time_range()` based on market end date, `chunks_per_source=3`.

### Agent 3: Deep Source

**Purpose:** Deep investigation of primary/authoritative sources and cross-platform comparison.

**Scope:** "What do primary sources say?" — Uses all 4 Tavily APIs. Zero overlap with Researcher.

**Adaptive Strategy:**

| Condition | Path | Target Domain |
|-----------|------|--------------|
| Resolution source exists | Path A | Resolution domain |
| UMA oracle (no resolution) | Path B | Category-specific authoritative domain |

**Path A:** Map resolution domain -> Crawl with semantic instructions -> Extract priority URLs -> Cross-platform search (with dynamic `time_range`)

**Path B:** Search authoritative domains for category -> Map best domain -> Crawl best domain -> Extract from discovered URLs -> Cross-platform search (with dynamic `time_range`)

All search calls include explicit `chunks_per_source=3` and dynamic `time_range`.

**Category-specific domains:**
- Politics: apnews.com, reuters.com, politico.com, thehill.com
- Crypto: coindesk.com, theblock.co, cointelegraph.com, decrypt.co
- Sports: espn.com, theathletic.com, cbssports.com
- Business: reuters.com, bloomberg.com, wsj.com, ft.com
- Entertainment: variety.com, deadline.com, hollywoodreporter.com
- Science: nature.com, sciencedaily.com, newscientist.com

### Agent 4: Analyst

**Purpose:** Synthesize all evidence and produce a probability estimate.

**Steps:**
0. Source dedup — remove articles whose URLs already appear in deep_sources/cross_platform (prevents duplicate evidence inflation)
1. Gap check (gpt-4o-mini, JSON, temp=0.2) — identify single most critical info gap
2. Gap fill — one targeted Tavily search if needed (`max_results=8`)
3. Evidence inventory (gpt-4o-mini, JSON, temp=0.0) — categorize into verified facts, unverified signals, contradictions (8K context cap)
4. Probability assessment (gpt-4o-mini, JSON, temp=0.0) — evidence-based estimate (0.0-1.0) with confidence, reasoning, bull/bear factors (8K context cap)
5. Divergence analysis — explain differences >10pp from market probability

### Agent 5: Enrichment (Conditional)

**Purpose:** Additional evidence gathering when Analyst confidence is low. Routed via LangGraph `add_conditional_edges`.

**Steps:**
1. Query generation (gpt-4o-mini, JSON, temp=0.3) — 2-3 targeted search queries based on evidence gaps
2. Parallel search — 2-3 Tavily searches (advanced depth, `max_results=8`)
3. Merge — filter by score (min 0.35), dedup by URL, cap at 10 new articles
4. Re-assessment (gpt-4o-mini, JSON, temp=0.2) — combined evidence inventory + probability assessment

### Agent 6: Report Writer

**Purpose:** Generate a polished markdown intelligence report.

**Sections:** Executive Summary, Market Data, Probability Assessment, Evidence Base, Cross-Platform Comparison, Risk Factors, Sources, Disclaimer

**Sources** use numbered references (e.g., `[1]`, `[2]`) matching inline citations.

**Fallback:** Template-based report from raw data (no LLM) if generation fails.

## Agent Timeout

Each agent is wrapped with `asyncio.wait_for()` and a 120-second timeout (`AGENT_TIMEOUT_SECONDS`). If an agent exceeds this limit, it returns a timeout error and the pipeline continues with degraded results.

## Tavily API Usage

All 4 core APIs are used where each is the optimal tool:

| API | Where Used | Why This API |
|-----|-----------|-------------|
| `search()` | Researcher, Deep Source, Analyst, Enrichment | Broad web discovery with relevance scoring |
| `extract()` | Market Data, Deep Source | Targeted content from known URLs |
| `crawl()` | Deep Source | Deep content with semantic instructions from a domain |
| `map()` | Deep Source | URL discovery on a domain before targeted extraction |

### Credit Efficiency

~14-26 Tavily credits per analysis (no enrichment) or ~18-32 (with enrichment). ~$0.01 OpenAI cost per run (gpt-4o-mini). ~5-7 LLM calls per run.

## State Management

LangGraph's `TypedDict` state is passed through the pipeline. Each agent reads what it needs and writes what it produces. The `errors`, `tavily_usage`, and `llm_usage` fields use `Annotated[list, operator.add]` for parallel-safe aggregation.

## Error Resilience

Every agent follows the same pattern:
1. Top-level try/except returning `{errors: [message]}` with safe defaults
2. Extract: basic->advanced depth fallback, checks `failed_results` array
3. Parallel search: `asyncio.gather(return_exceptions=True)`
4. LLM: dedicated fallbacks (default classification, market probability, original assessment, template report)
5. Map/Crawl: best-effort (some domains block crawlers — logged and skipped)

## Research API Comparison

After the main pipeline completes, users can trigger a Tavily Research API call with the same market question. Both results are stored and displayed side-by-side in the UI, comparing:
- Execution time, source count, Tavily credits, report length
- Source coverage (pipeline-only / shared / research-only domains)
- Side-by-side markdown reports

### LLM Judge Assessment

An LLM judge (gpt-4.1-mini) scores both pipeline and Research reports on 5 dimensions: Factual Accuracy, Analytical Depth, Source Diversity, Structure & Clarity, Actionability. Each scored 1-10 with an overall verdict. Results are cached in MongoDB.
