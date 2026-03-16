# Polymarket Prediction Analyzer

## Assignment Context

Tavily engineering take-home assignment. Build a multi-agent system using LangGraph + all 4 Tavily APIs (search, extract, crawl, map) to solve a real-world information task. Deploy on AWS with MongoDB Atlas and a React UI.

**Assignment PDF:** `docs/tavily_engineering_home_assignment.pdf`
**Reference architecture:** [Tavily market-researcher](https://github.com/tavily-ai/market-researcher) — 3-node fan-out/fan-in DAG using Research API + search. Our architecture is more sophisticated (6-node, all 4 core APIs, conditional routing, richer collaboration).

### Assignment Requirements

**Part 1 — Multi-Agent System:**
- LangGraph to coordinate agent workflows
- Tavily API: `search`, `extract`, `crawl`, `map` — all 4 must be used
- OpenAI API key with $10 cap
- Agents with distinct responsibilities (retrieval, synthesis, reasoning)
- Modularity and clear role separation

**Part 2 — Deployment:**
- Backend: Python on AWS (Elastic Beanstalk)
- Database: MongoDB Atlas via official pymongo client
- Frontend: React UI — submit queries, trigger pipeline, view results, export
- Full connectivity: Frontend <> Backend <> MongoDB Atlas
- Testing: correctness, error handling, data logging

**Evaluation Criteria:** Functionality, Creativity, Code Quality, UI/UX Design, Deployment, Documentation & Demo
**Deliverables:** GitHub repo, demo video (3-5min), live URL, credentials

### Core Thesis

Can a task-specific multi-agent pipeline (built with Tavily's core APIs) outperform Tavily's generic Research endpoint on the same domain-specific research task? The system analyzes Polymarket prediction markets, then runs the Research API on the same question for side-by-side comparison.

---

## Architecture

6-agent fan-out/fan-in DAG with conditional enrichment:
```
START → market_data → [researcher | deep_source] (parallel) → analyst
     → {confidence check} → enrichment (if low) → report_writer → END
                          → report_writer (if medium/high) → END
```

```mermaid
graph TD
    START([START]) --> MD["🗃️ Market Data
    ―――――――――――――――
    extract() x1-2
    LLM: classification"]

    MD --> |"search_queries
    category"| R["🔍 Researcher
    ―――――――――――――――
    search() x3-5
    LLM: relevance check"]

    MD --> |"category
    has_resolution_source"| DS["🔬 Deep Source
    ―――――――――――――――
    map() · crawl()
    extract() · search()
    All 4 Tavily APIs"]

    R --> |articles| A["🧠 Analyst
    ―――――――――――――――
    search() x0-1 (gap-fill)
    LLM: evidence + assessment"]

    DS --> |"deep_sources
    cross_platform"| A

    A --> |confidence?| CHECK{Low confidence?}

    CHECK --> |"✅ medium/high"| RW["📝 Report Writer
    ―――――――――――――――
    LLM: markdown report"]

    CHECK --> |"⚠️ low"| EN["🔄 Enrichment
    ―――――――――――――――
    search() x2-3
    LLM: re-assessment"]

    EN --> RW
    RW --> DONE([END])

    style START fill:#4ade80,stroke:#16a34a,color:#000
    style DONE fill:#4ade80,stroke:#16a34a,color:#000
    style MD fill:#60a5fa,stroke:#2563eb,color:#000
    style R fill:#818cf8,stroke:#6366f1,color:#000
    style DS fill:#818cf8,stroke:#6366f1,color:#000
    style A fill:#f59e0b,stroke:#d97706,color:#000
    style EN fill:#fb923c,stroke:#ea580c,color:#000
    style RW fill:#34d399,stroke:#059669,color:#000
    style CHECK fill:#fbbf24,stroke:#d97706,color:#000
```

| # | Agent | Responsibility | Tavily APIs | LLM Calls |
|---|-------|---------------|-------------|-----------|
| 1 | **Market Data** | Data collection: fetch Polymarket API + extract page + classify market | `extract()` x1-2 | 1 (classification) |
| 2 | **Researcher** | Information retrieval: multi-angle news search + filtering + verification | `search()` x3-5 | 1 (relevance check) |
| 3 | **Deep Source** | Deep analysis: adaptive investigation of primary sources + cross-platform comparison. Uses all 4 Tavily APIs. | `map()` x1, `crawl()` x1, `extract()` x1-2, `search()` x1-2 | 0 |
| 4 | **Analyst** | Reasoning: source dedup, evidence categorization, gap-fill, probability assessment | `search()` x0-1 (gap-fill) | 2-3 |
| 5 | **Enrichment** | Conditional: additional evidence gathering when Analyst confidence is low, then re-assessment | `search()` x2-3 | 2 (query generation + combined re-assessment) |
| 6 | **Report Writer** | Synthesis: markdown intelligence report with numbered source references | -- | 1 |

**Per-run cost:** ~14-26 Tavily credits (no enrichment) or ~18-32 (with enrichment), ~5-7 LLM calls (gpt-4o-mini), ~$0.01 OpenAI

### Agent Collaboration Flow

Classification drives downstream: `classification.search_queries` -> Researcher queries; `classification.category` -> Deep Source domain selection and search topic; `classification.has_resolution_source` -> Deep Source Path A vs B; all evidence -> Analyst gap-fill and synthesis. **Conditional routing:** If Analyst confidence is "low", the Enrichment agent runs additional searches and re-assesses before Report Writer. This is implemented via LangGraph's `add_conditional_edges`.

---

## Agent Details

### Agent 1: Market Data (`agents/market_data.py`)

**Steps:**
1. Parse URL -> extract event slug via regex
2. Fetch event from Polymarket Gamma API (`GET /events?slug={slug}`)
3. Select specific market by `market_id` if provided (for multi-market events), otherwise use first market
4. Extract normalized market data: question, description, outcomes, probability, volume, end_date, resolution_source
5. Tavily Extract on Polymarket page URL (basic->advanced fallback, query=market_question, chunks_per_source=5)
6. Tavily Extract on resolution source URL if exists (same fallback pattern, chunks_per_source=5)
7. LLM classification (gpt-4o-mini, JSON mode, temperature=0.2): category, search_queries (3-5), key_entities, has_resolution_source, resolution_domain

**UMA oracle handling:** ~50%+ of markets have empty `resolutionSource`. Skip resolution extract, use description as context, classify with news-heavy search queries.
**Error fallback:** Default classification with category="general", generic queries from market question.

### Agent 2: Researcher (`agents/researcher.py`)

**Scope: "What does the world know?"** -- EXCLUDES prediction market domains (zero overlap with Deep Source).

**Steps:**
1. Read search_queries from classification (3-5 diverse angles)
2. Parallel async Tavily Search via `asyncio.gather(return_exceptions=True)`: `search_depth="advanced"`, dynamic `topic` via `topic_for_category()`, `max_results=10`, `chunks_per_source=3`, dynamic `time_range` based on end_date, `exclude_domains=["metaculus.com","kalshi.com","manifold.markets","polymarket.com"]`
3. Score filtering: min_score=0.35
4. URL dedup -> domain dedup (max 5 per domain)
5. LLM batch relevance check (gpt-4o-mini, JSON mode, temperature=0.0, top 20 results, 400-char content previews, opt-out framing)
6. Convert to Article models, cap at 15

### Agent 3: Deep Source (`agents/deep_source.py`)

**Scope: "What do primary sources say?"** -- Targeted investigation using all 4 Tavily APIs.

**Adaptive Dual-Path Strategy:**

**Path A (resolution source exists):**
1. Map resolution domain -> discover URLs (limit=30, max_depth=2)
2. Crawl resolution domain -> content with semantic instructions (max_depth=1, limit=15, chunks_per_source=3)
3. Extract priority URLs from Map results (basic->advanced fallback, chunks_per_source=3)
4. Cross-platform search (metaculus.com, kalshi.com, manifold.markets) with dynamic `time_range`

**Path B (UMA oracle / no resolution source):**
1. Search authoritative domains via `CATEGORY_DOMAINS` mapping with dynamic `time_range`
2. Map best domain (best-effort -- some domains block crawlers)
3. Crawl best domain (best-effort)
4. Extract from map-discovered + search-discovered URLs
5. Cross-platform search (same as Path A)

```python
CATEGORY_DOMAINS = {
    "politics": ["apnews.com", "reuters.com", "politico.com", "thehill.com"],
    "business": ["reuters.com", "bloomberg.com", "wsj.com", "ft.com"],
    "crypto": ["coindesk.com", "theblock.co", "cointelegraph.com", "decrypt.co"],
    "sports": ["espn.com", "theathletic.com", "cbssports.com"],
    "entertainment": ["variety.com", "deadline.com", "hollywoodreporter.com"],
    "science": ["nature.com", "sciencedaily.com", "newscientist.com"],
}
DEFAULT_DOMAINS = ["reuters.com", "apnews.com", "bbc.com"]
```

**Domain accessibility (tested live):** Search works 24/24. Extract works for all with basic->advanced fallback. Map/Crawl blocked by reuters.com and metaculus.com (0 results). Resilience: Search->Extract is the reliable backbone; Map/Crawl add value when they work.

### Agent 4: Analyst (`agents/analyst.py`)

0. **Source dedup:** Remove articles whose URLs already appear in deep_sources/cross_platform (prevents duplicate evidence inflation from parallel agents)
1. **Gap check** (gpt-4o-mini, JSON, temp=0.2): identify single most critical info gap -> search query or null
2. **Gap fill** (if gap found): one Tavily search with gap query (max_results=8)
3. **Evidence inventory** (gpt-4o-mini, JSON, temp=0.0): verified_facts, unverified_signals, contradictions (8K context cap for articles + deep sources)
4. **Probability assessment** (gpt-4o-mini, JSON, temp=0.0): probability (0.0-1.0), confidence, reasoning, bull/bear factors, market_probability, divergence_explanation (if >10pp gap), 8K context cap
5. **Fallback:** market probability with confidence="low"

### Agent 5: Enrichment (`agents/enrichment.py`)

**Conditional agent** — only runs when Analyst confidence is "low". Routed via `add_conditional_edges` in graph.py.

1. **Query generation** (gpt-4o-mini, JSON, temp=0.3): LLM generates 2-3 targeted search queries based on Analyst's assessment and evidence gaps
2. **Parallel search:** 2-3 Tavily searches (advanced depth, dynamic topic by category, max_results=8)
3. **Merge:** Filter by score (min 0.35), dedup by URL against existing articles, cap at 10 new articles
4. **Re-assessment** (gpt-4o-mini, JSON, temp=0.2): Combined evidence inventory + probability assessment in a single LLM call using all merged evidence
5. **Fallback:** On failure, returns original Analyst assessment unchanged

### Agent 6: Report Writer (`agents/report_writer.py`)

1. Build context from all state data
2. Single gpt-4o-mini call (temp=0.4, max_tokens=4000, text mode)
3. Sections: Executive Summary, Market Data, Probability Assessment, Evidence Base, Cross-Platform Comparison, Risk Factors, Sources, Disclaimer
4. Sources section uses numbered references (e.g., `[1]`, `[2]`) matching inline citations in the report body
5. **Fallback:** template-based report from raw data without LLM

---

## State Management

```python
class PipelineState(TypedDict):
    # Input
    polymarket_url: str
    analysis_id: str             # Set by API routes for progress logging; empty for CLI
    market_id: str               # Optional: select a specific market in multi-market events

    # Market Data Agent
    slug: str
    market_data: dict            # {question, description, outcomes, probability, volume, end_date, resolution_source_url, market_id, condition_id}
    polymarket_page_content: str
    resolution_source_content: str
    classification: dict         # MarketClassification.model_dump()

    # Researcher Agent
    articles: list[dict]         # List of Article dicts

    # Deep Source Agent
    deep_sources: list[dict]     # List of DeepSource dicts
    cross_platform: list[dict]

    # Analyst Agent
    evidence_inventory: dict     # EvidenceInventory
    assessment: dict             # ProbabilityAssessment

    # Report Writer
    report: str
    sources: dict

    # Metadata (parallel-safe via operator.add)
    errors: Annotated[list[str], operator.add]
    tavily_usage: Annotated[list[dict], operator.add]   # TavilyUsage records
    llm_usage: Annotated[list[dict], operator.add]      # LLM call records
```

**Pydantic Models** (`state.py`): `MarketClassification`, `Article`, `DeepSource`, `EvidenceInventory`, `ProbabilityAssessment`, `TavilyUsage` -- all with Field descriptions, validated, serialized via `.model_dump()`.

---

## Tech Stack

- **Backend:** Python 3.12, FastAPI, LangGraph (>=1.1.0), Tavily SDK (>=0.7.20), OpenAI (>=2.20.0), pymongo[srv], Pydantic, httpx, PyJWT
- **Frontend:** React 19, Vite 6, Tailwind CSS v4 (zero-config, `@import "tailwindcss"` + `@tailwindcss/vite` plugin), shadcn/ui, TypeScript 5.9, react-markdown, remark-gfm
- **Database:** MongoDB Atlas (analyses + agent_logs + users collections)
- **Deployment:** Docker, AWS Elastic Beanstalk
- **Dev tooling:** uv (Python), npm (Frontend), pytest + pytest-asyncio (testing)

## Project Structure

```
backend/src/polymarket_analyzer/
  config.py          # Pydantic Settings (env vars)
  state.py           # TypedDict state + Pydantic models
  graph.py           # LangGraph StateGraph wiring
  run.py             # CLI entry point
  __main__.py        # python -m support
  agents/            # 6 agents (market_data, researcher, deep_source, analyst, enrichment, report_writer)
  clients/           # tavily_client, openai_client, polymarket (Gamma API client)
  utils/             # helpers (slug extraction, compute_time_range, topic_for_category, formatting), filters (score/dedup)
  api/               # FastAPI app, routes, websocket, auth (JWT email-only)
  db/                # MongoDB CRUD (mongodb.py), per-agent logging (pipeline_logger.py)

backend/tests/       # pytest tests per module
  test_models.py, test_helpers.py, test_filters.py, test_market_data.py,
  test_researcher.py, test_deep_source.py, test_analyst.py, test_report_writer.py,
  test_graph.py, test_polymarket.py, test_api.py, test_db.py, test_auth.py

frontend/src/
  App.tsx             # Root: auth gate + 4-view state machine (input -> select -> progress -> report)
  api.ts              # Backend API client (REST + WebSocket + auth token management)
  types.ts            # TypeScript interfaces matching backend models
  main.tsx            # Vite entry point
  components/
    LoginPage.tsx      # Email-only login form
    UrlInput.tsx       # URL input with polymarket.com validation
    MarketSelector.tsx # Multi-market selection cards (probability, volume, outcomes)
    ProgressTracker.tsx # 5 agent cards with real-time WebSocket status
    ReportView.tsx     # Report rendering, execution logs, Tavily Research comparison
    ResearchComparison.tsx # Research API comparison: metrics dashboard + side-by-side reports + LLM judge
    AnalysisHistory.tsx # Previous analyses sidebar
```

## Running

```bash
# Backend
cd backend
cp .env.example .env   # Fill in API keys
uv sync
uv run pytest -v       # Run tests

# Frontend
cd frontend
npm install
npm run dev            # Dev server
npm run build          # Production build
```

## Environment Variables

Required: `TAVILY_API_KEY`, `OPENAI_API_KEY`, `MONGODB_URI`
Optional: `MONGODB_DATABASE` (default: polymarket_analyzer), `OPENAI_MODEL` (default: gpt-4o-mini), `JUDGE_MODEL` (default: gpt-4.1-mini — used for LLM judge comparison), `JWT_SECRET` (default: change-me-in-production — must override in production)

---

## Polymarket Client (`clients/polymarket.py`)

Fetches event data from the Gamma API and provides market selection for multi-market events.

### Key Functions

| Function | Purpose |
|----------|---------|
| `fetch_event(slug)` | Async fetch event from Gamma API by slug |
| `_is_active_market(market)` | Filter using Gamma API `active`/`closed` fields (matches Polymarket UI exactly) |
| `parse_all_markets(event)` | Return summaries of all live markets for the selection UI |
| `parse_market_data(event, market_id?)` | Extract normalized data for a specific market (or first market) |

### Market Filtering

The Gamma API returns all markets including placeholder slots ("Person B", "team A", "another outcome") and resolved/closed markets. Filtering uses two API fields:

- **`active=True`** -- Real, tradeable market shown in the Polymarket UI
- **`active=False`** -- Placeholder slot or hidden market
- **`closed=True`** -- Resolved/settled market

`_is_active_market()` keeps only markets with `active=True AND closed=False`, which matches the Polymarket UI exactly without fragile regex patterns.

---

## Tavily API Parameter Reference (Validated Against Official Docs)

| API | Key Parameters | Notes |
|-----|---------------|-------|
| **search** | `topic`: `"general"` / `"news"` / `"finance"` only. `chunks_per_source`: 1-3. `search_depth`: `"basic"` / `"advanced"` | Advanced = 2 credits, returns reranked chunks |
| **extract** | `chunks_per_source`: 1-5 (requires `query`). `extract_depth`: `"basic"` / `"advanced"`. `timeout`: 1.0-60.0. Max 20 URLs/call | Check `failed_results` array for fallback |
| **crawl** | `chunks_per_source`: 1-5 (requires `instructions`). `max_depth`: 1-5. `timeout`: 10-150. `extract_depth`: basic/advanced | `instructions` adds 2 credits/10 pages |
| **map** | `limit`, `max_depth`, `max_breadth`, `instructions`, `allow_external`. Returns URLs only (no content) | No `chunks_per_source` |

All calls use `include_usage=True` for credit tracking.

## Tavily Best Practices Applied

### Client Architecture
- **`get_sync_tavily()`** -- `@lru_cache` singleton for extract/crawl/map
- **`get_async_tavily()`** -- New instance per call for parallel search via asyncio.gather
- Sync calls wrapped in `asyncio.to_thread()` to avoid blocking the event loop

### Per-Method Patterns
- **search:** Queries <400 chars, 3-5 sub-queries for breadth, dynamic `topic` per category, `time_range` based on end_date, `exclude_domains` for Researcher / `include_domains` for Deep Source, post-filtering: score->dedup->domain dedup->LLM verify
- **extract:** basic->advanced fallback checking `failed_results`, `query` always provided, `chunks_per_source` tuned per agent (5 for Market Data, 3 elsewhere)
- **crawl:** Semantic `instructions` from market question, conservative `max_depth=1`, `allow_external=False`, `exclude_paths` for irrelevant content
- **map:** Map-then-Extract pattern (discover URLs -> filter -> extract), `instructions` for semantic discovery, `allow_external=False`
- **research()** (comparison endpoint only): `model="mini"`, `output_schema` for structured comparison, polled via `get_research()` until complete

---

## Execution Logging

### Tavily Call Logging
Every Tavily API call is captured with full request/response detail:
- `request_args`: JSON of all parameters sent to the Tavily API
- `response_preview`: Formatted summary of the response (result count, URLs, content previews)
- Plus: `method`, `query_or_url`, `credits`, `response_time_ms`, `result_count`

### LLM Call Logging
Every OpenAI API call is captured:
- `prompt`: Full prompt text sent to the LLM
- `response_text`: Full response text received
- Plus: `purpose`, `model`, `input_tokens`, `output_tokens`, `response_time_ms`

Both are accumulated in `PipelineState` via `Annotated[list[dict], operator.add]` for parallel-safe aggregation, then flushed to MongoDB `agent_logs` collection after pipeline completion.

---

## MongoDB Schema

**Database:** `polymarket_analyzer`

### Collection: `users`
One document per user: `email`, `created_at`, `last_login`. Created on first login via `get_or_create_user()`.

### Collection: `analyses`
One document per analysis: `polymarket_url`, `user_email`, `slug`, `status` (running/completed/failed), `created_at`/`completed_at`, `execution_time_ms`, `market_data`, `classification`, `articles`, `deep_sources`, `cross_platform`, `evidence_inventory`, `assessment`, `report`, `sources`, `errors`, `tavily_usage`, `llm_usage`, `tavily_research_result`/`tavily_research_sources`/`tavily_research_time_ms` (Research API comparison), `llm_judge_result` (LLM judge comparison — dimensions, scores, verdict, model, time_ms)

### Collection: `agent_logs`
Per-agent execution: `analysis_id`, `agent_name`, `status` (started/completed/failed), `started_at`/`completed_at`, `duration_ms`, `output_summary`, `tavily_calls` (list of call records with request_args/response_preview), `llm_calls` (list of call records with prompt/response_text), `error`, `metadata`

## API Endpoints

All endpoints except auth are protected via JWT Bearer token (`Authorization: Bearer <token>`). The `get_current_user` FastAPI dependency extracts the email from the JWT on every request.

| Method | Path | Description |
|--------|------|-------------|
| POST | /api/auth/login | Email-only login/signup. Body: `{"email": "..."}`. Returns `{token, email}`. Creates user in DB if new. |
| GET | /api/auth/me | Get current user email. Requires auth. |
| POST | /api/analyze | Start analysis (requires auth). Body: `{"url": "...", "market_id": "..."}` (market_id optional). Tags analysis with `user_email`. Returns `{analysis_id, status}` |
| GET | /api/event/markets?url=... | Fetch all live markets for a Polymarket event URL (requires auth) |
| GET | /api/analysis/{id} | Fetch full analysis document (requires auth) |
| GET | /api/analyses | List analyses scoped to current user (requires auth, paginated, newest first) |
| GET | /api/analysis/{id}/logs | Full execution logs with Tavily + LLM call details (requires auth) |
| POST | /api/analysis/{id}/compare?force=false | Trigger Research API comparison (requires auth). `force=true` bypasses cache. |
| POST | /api/analysis/{id}/judge?force=false | Run LLM judge comparison of pipeline vs Research reports (requires auth). Uses `judge_model` (gpt-4.1-mini). `force=true` bypasses cache. |
| WS | /ws/analysis/{id} | Real-time progress stream (polls MongoDB every 1.5s, sends on change) |

## Frontend Design

**Auth gate:** App checks localStorage for stored JWT. If absent, shows LoginPage (email-only form). On login, stores token+email in localStorage. All API calls include `Authorization: Bearer <token>`. On 401 response, clears stored auth and reloads (forces re-login). Header shows user email and logout button.

**5-view state machine:** Login -> Input -> Select -> Progress -> Report

0. **Login View:** LoginPage — email input, calls `POST /api/auth/login`, stores JWT in localStorage.
1. **Input View:** UrlInput (validates polymarket.com) + AnalysisHistory sidebar (scoped to current user) + feature highlights
2. **Select View:** MarketSelector -- cards for each live market showing probability (color-coded, `<1%` for sub-1%), question, volume, outcomes, end date. Shown only for multi-market events; single-market events skip to progress. Uses `GET /event/markets` endpoint.
3. **Progress View:** 6 agent cards (enrichment only shown when triggered) -- pending -> running (spinner) -> completed/failed. WebSocket-driven with polling fallback. Shows agent output summaries and durations.
4. **Report View:**
   - Probability Comparison Hero: system estimate vs. market price with divergence display (shows divergence when >10pp gap)
   - Rendered markdown report (react-markdown + remark-gfm) with numbered source references
   - Execution Log Panel: agent-grouped timeline with expandable Tavily request/response details and LLM prompt/response details, cost summary
   - Export button
   - Research API Comparison (`ResearchComparison.tsx`): Collapsible panel with 3 states (idle/loading/done). Triggers `POST /analysis/{id}/compare`, shows metrics dashboard with 4 performance cards (time, sources, credits, report length), source coverage pills (pipeline-only/shared/research-only with domain breakdown), and side-by-side markdown reports. "Re-run" button passes `force=true` to bypass cache. All metrics computed client-side from `Analysis` data via `computeMetrics()`. Credits shown as pipeline exact total vs Research "4-110" range (mini model doesn't report exact usage). **LLM Quality Assessment** (`JudgePanel`): Triggers `POST /analysis/{id}/judge` using `gpt-4.1-mini` to score both reports on 5 dimensions (Factual Accuracy, Analytical Depth, Source Diversity, Structure & Clarity, Actionability) with 1-10 scores, overall scores, and a verdict. Cached in MongoDB. "Re-run" button passes `force=true`.

---

## Error Resilience Pattern (All Agents)

1. **Top-level try/except** -- Returns `{errors: [message]}` with empty defaults on failure
2. **Extract fallback** -- basic -> advanced depth escalation, checks `failed_results` array
3. **Parallel search resilience** -- `asyncio.gather(return_exceptions=True)`
4. **LLM fallbacks** -- Classification->defaults; Assessment->market probability; Enrichment->original assessment; Report->template
5. **Map/Crawl best-effort** -- Blocked domains logged and skipped; Search->Extract is the backbone

## Key Design Decisions

- **6 agents** map 1:1 to research phases: collect, search, investigate, reason, (enrich), write
- **Fan-out/fan-in with conditional enrichment** — parallelism cuts wall-clock time ~40%; conditional edge routes to Enrichment when Analyst confidence is low, improving output quality for hard markets
- **Source dedup in Analyst** — removes articles whose URLs already appear in deep_sources/cross_platform, preventing duplicate evidence inflation from parallel agents
- **Classification drives downstream** -- agents build on each other's work, not independent silos
- **All 4 Tavily APIs** used where each is the optimal tool (not interchangeable)
- **Researcher excludes** prediction market domains; **Deep Source includes** them -- zero overlap
- **gpt-4o-mini** everywhere: ~$0.01/run, ~1000 runs in $10 budget
- **Stateless backend** for horizontal scaling -- all state in MongoDB
- **Research API comparison** is central to thesis, not a bonus feature
- **Market selection** uses Gamma API `active`/`closed` fields to match Polymarket UI exactly
- **Full traceability** -- every Tavily and LLM call logged with full request/response for debugging and demo

## Workflow Preferences

- User reviews code for each milestone before committing
- No `Co-Authored-By` in commit messages
- Tests included in every milestone
- All Tavily calls follow best practices (see `tavily-best-practices` skill references in `.claude/skills/`)

---

## IMPORTANT: Keeping This File Up-to-Date

**This file is the single source of truth for the project's architecture.** New Claude sessions rely on it entirely to understand the codebase without re-reading every file.

**When code changes affect the architecture, API contracts, data models, or component structure described in this file, update the relevant sections before committing.** Do not update for minor bug fixes or internal refactors that don't change the architecture. Specifically:

- **New or changed state fields** -- update the `PipelineState` section
- **New or changed API endpoints** -- update the API Endpoints table
- **New or changed frontend views/components** -- update the Frontend Design section and Project Structure
- **New or changed agents or agent behavior** -- update the Agent Details section
- **New or changed Pydantic models** -- update the State Management section
- **New or changed MongoDB collections/fields** -- update the MongoDB Schema section
- **New or changed Polymarket client functions or filtering logic** -- update the Polymarket Client section
- **New or changed logging/tracing behavior** -- update the Execution Logging section
- **New files or directories** -- update the Project Structure section
- **New design decisions or architectural patterns** -- update Key Design Decisions

This file must remain **self-contained** -- a new session should be able to understand the full architecture, all API contracts, data flow, and design decisions by reading only this file. Do not defer to external docs or plan files for architectural context.
