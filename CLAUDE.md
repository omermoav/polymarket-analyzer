# Polymarket Prediction Analyzer

## Assignment Context

Tavily engineering take-home assignment. Build a multi-agent system using LangGraph + all 4 Tavily APIs (search, extract, crawl, map) to solve a real-world information task. Deploy on AWS with MongoDB Atlas and a React UI.

**Assignment PDF:** `docs/tavily_engineering_home_assignment.pdf`
**Detailed plan file:** `.claude/plans/delegated-pondering-elephant.md`
**Reference architecture:** [Tavily market-researcher](https://github.com/tavily-ai/market-researcher) — 3-node fan-out/fan-in DAG using Research API + search. Our architecture is more sophisticated (5-node, all 4 core APIs, richer collaboration).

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
- Full connectivity: Frontend ↔ Backend ↔ MongoDB Atlas
- Testing: correctness, error handling, data logging

**Evaluation Criteria:** Functionality, Creativity, Code Quality, UI/UX Design, Deployment, Documentation & Demo
**Deliverables:** GitHub repo, demo video (3-5min), live URL, credentials

### Core Thesis

Can a task-specific multi-agent pipeline (built with Tavily's core APIs) outperform Tavily's generic Research endpoint on the same domain-specific research task? The system analyzes Polymarket prediction markets, then runs the Research API on the same question for side-by-side comparison.

---

## Architecture

5-agent fan-out/fan-in DAG (same pattern as Tavily's market-researcher reference):
```
START → market_data → [researcher | deep_source] (parallel) → analyst → report_writer → END
```

| # | Agent | Responsibility | Tavily APIs | LLM Calls |
|---|-------|---------------|-------------|-----------|
| 1 | **Market Data** | Data collection: fetch Polymarket API + extract page + classify market | `extract()` ×1-2 | 1 (classification) |
| 2 | **Researcher** | Information retrieval: multi-angle news search + filtering + verification | `search()` ×3-5 | 1 (relevance check) |
| 3 | **Deep Source** | Deep analysis: adaptive investigation of primary sources + cross-platform comparison. Uses all 4 Tavily APIs. | `map()` ×1, `crawl()` ×1, `extract()` ×1-2, `search()` ×1-2 | 0 |
| 4 | **Analyst** | Reasoning: evidence categorization, gap-fill, probability assessment | `search()` ×0-1 (gap-fill) | 2-3 |
| 5 | **Report Writer** | Synthesis: markdown intelligence report | — | 1 |

**Per-run cost:** ~14-26 Tavily credits, ~5 LLM calls (gpt-4o-mini), ~$0.01 OpenAI

### Agent Collaboration Flow

Classification drives downstream: `classification.search_queries` → Researcher queries; `classification.category` → Deep Source domain selection and search topic; `classification.has_resolution_source` → Deep Source Path A vs B; all evidence → Analyst gap-fill and synthesis.

---

## Agent Details

### Agent 1: Market Data (`agents/market_data.py`)

**Steps:**
1. Parse URL → extract event slug via regex
2. Fetch event from Polymarket Gamma API (`GET /events?slug={slug}`)
3. Extract normalized market data: question, description, outcomes, probability, volume, end_date, resolution_source
4. Tavily Extract on Polymarket page URL (basic→advanced fallback, query=market_question, chunks_per_source=5)
5. Tavily Extract on resolution source URL if exists (same fallback pattern, chunks_per_source=5)
6. LLM classification (gpt-4o-mini, JSON mode, temperature=0.2): category, search_queries (3-5), key_entities, has_resolution_source, resolution_domain

**UMA oracle handling:** ~50%+ of markets have empty `resolutionSource`. Skip resolution extract, use description as context, classify with news-heavy search queries.
**Error fallback:** Default classification with category="general", generic queries from market question.

### Agent 2: Researcher (`agents/researcher.py`)

**Scope: "What does the world know?"** — EXCLUDES prediction market domains (zero overlap with Deep Source).

**Steps:**
1. Read search_queries from classification (3-5 diverse angles)
2. Parallel async Tavily Search via `asyncio.gather(return_exceptions=True)`: `search_depth="advanced"`, dynamic `topic` via `_topic_for_category()`, `max_results=10`, `chunks_per_source=3`, dynamic `time_range` based on end_date, `exclude_domains=["metaculus.com","kalshi.com","manifold.markets","polymarket.com"]`
3. Score filtering: min_score=0.5
4. URL dedup → domain dedup (max 3 per domain)
5. LLM batch relevance check (gpt-4o-mini, JSON mode)
6. Convert to Article models, cap at 15

### Agent 3: Deep Source (`agents/deep_source.py`)

**Scope: "What do primary sources say?"** — Targeted investigation using all 4 Tavily APIs.

**Adaptive Dual-Path Strategy:**

**Path A (resolution source exists):**
1. Map resolution domain → discover URLs (limit=30, max_depth=2)
2. Crawl resolution domain → content with semantic instructions (max_depth=1, limit=15, chunks_per_source=3)
3. Extract priority URLs from Map results (basic→advanced fallback, chunks_per_source=3)
4. Cross-platform search (metaculus.com, kalshi.com, manifold.markets)

**Path B (UMA oracle / no resolution source):**
1. Search authoritative domains via `CATEGORY_DOMAINS` mapping
2. Map best domain (best-effort — some domains block crawlers)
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

**Domain accessibility (tested live):** Search works 24/24. Extract works for all with basic→advanced fallback. Map/Crawl blocked by reuters.com and metaculus.com (0 results). Resilience: Search→Extract is the reliable backbone; Map/Crawl add value when they work.

### Agent 4: Analyst (`agents/analyst.py`)

1. **Gap check** (gpt-4o-mini, JSON, temp=0.2): identify single most critical info gap → search query or null
2. **Gap fill** (if gap found): one Tavily search with gap query
3. **Evidence inventory** (gpt-4o-mini, JSON, temp=0.1): verified_facts, unverified_signals, contradictions
4. **Probability assessment** (gpt-4o-mini, JSON, temp=0.3): probability (0.0-1.0), confidence, reasoning, bull/bear factors, market_probability, divergence_explanation (if >10pp gap)
5. **Fallback:** market probability with confidence="low"

### Agent 5: Report Writer (`agents/report_writer.py`)

1. Build context from all state data
2. Single gpt-4o-mini call (temp=0.4, max_tokens=4000, text mode)
3. Sections: Executive Summary, Market Data, Probability Assessment, Evidence Base, Cross-Platform Comparison, Risk Factors, Sources, Disclaimer
4. **Fallback:** template-based report from raw data without LLM

---

## State Management

```python
class PipelineState(TypedDict):
    polymarket_url: str
    slug: str
    market_data: dict              # {question, description, outcomes, probability, volume, end_date, resolution_source_url}
    polymarket_page_content: str
    resolution_source_content: str
    classification: dict           # MarketClassification.model_dump()
    articles: list[dict]           # List of Article dicts
    deep_sources: list[dict]       # List of DeepSource dicts
    cross_platform: list[dict]
    evidence_inventory: dict       # EvidenceInventory
    assessment: dict               # ProbabilityAssessment
    report: str
    sources: dict
    errors: Annotated[list[str], operator.add]        # parallel-safe
    tavily_usage: Annotated[list[dict], operator.add]  # parallel-safe
```

**Pydantic Models** (`state.py`): `MarketClassification`, `Article`, `DeepSource`, `EvidenceInventory`, `ProbabilityAssessment`, `TavilyUsage` — all with Field descriptions, validated, serialized via `.model_dump()`.

---

## Tech Stack

- **Backend:** Python 3.12, FastAPI, LangGraph (>=1.1.0), Tavily SDK (>=0.7.20), OpenAI (>=2.20.0), pymongo[srv], Pydantic, httpx
- **Frontend:** React 19, Vite 6, Tailwind CSS v4 (zero-config, `@import "tailwindcss"` + `@tailwindcss/vite` plugin), shadcn/ui, TypeScript 5.9, react-markdown, remark-gfm
- **Database:** MongoDB Atlas (analyses + agent_logs collections)
- **Deployment:** Docker, AWS Elastic Beanstalk
- **Dev tooling:** uv (Python), npm (Frontend), pytest + pytest-asyncio (testing)

## Project Structure

```
backend/src/polymarket_analyzer/
├── config.py          # Pydantic Settings (env vars)
├── state.py           # TypedDict state + Pydantic models
├── graph.py           # LangGraph StateGraph wiring
├── run.py             # CLI entry point
├── __main__.py        # python -m support
├── agents/            # 5 agents (market_data, researcher, deep_source, analyst, report_writer)
├── clients/           # tavily_client, openai_client, polymarket API
├── utils/             # helpers, filters
├── api/               # FastAPI app, routes, websocket
└── db/                # MongoDB CRUD, pipeline_logger
backend/tests/         # pytest tests per module
frontend/src/          # React app with UrlInput, ProgressTracker, ReportView
```

## Running

```bash
cd backend
cp .env.example .env   # Fill in API keys
uv sync
uv run pytest -v       # Run tests
```

## Environment Variables

Required: `TAVILY_API_KEY`, `OPENAI_API_KEY`, `MONGODB_URI`
Optional: `MONGODB_DATABASE` (default: polymarket_analyzer), `OPENAI_MODEL` (default: gpt-4o-mini)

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
- **`get_sync_tavily()`** — `@lru_cache` singleton for extract/crawl/map
- **`get_async_tavily()`** — New instance per call for parallel search via asyncio.gather
- Sync calls wrapped in `asyncio.to_thread()` to avoid blocking the event loop

### Per-Method Patterns
- **search:** Queries <400 chars, 3-5 sub-queries for breadth, dynamic `topic` per category, `time_range` based on end_date, `exclude_domains` for Researcher / `include_domains` for Deep Source, post-filtering: score→dedup→domain dedup→LLM verify
- **extract:** basic→advanced fallback checking `failed_results`, `query` always provided, `chunks_per_source` tuned per agent (5 for Market Data, 3 elsewhere)
- **crawl:** Semantic `instructions` from market question, conservative `max_depth=1`, `allow_external=False`, `exclude_paths` for irrelevant content
- **map:** Map-then-Extract pattern (discover URLs → filter → extract), `instructions` for semantic discovery, `allow_external=False`
- **research()** (comparison endpoint only): `model="mini"`, `output_schema` for structured comparison, polled via `get_research()` until complete

---

## MongoDB Schema

**Database:** `polymarket_analyzer`

### Collection: `analyses`
One document per analysis: `polymarket_url`, `slug`, `status` (running/completed/failed), `created_at`/`completed_at`, `execution_time_ms`, `market_data`, `classification`, `articles`, `deep_sources`, `cross_platform`, `evidence_inventory`, `assessment`, `report`, `sources`, `errors`, `tavily_usage`, `tavily_research_result`/`sources`/`time_ms` (Research API comparison)

### Collection: `agent_logs`
Per-agent execution: `analysis_id`, `agent_name`, `status`, `started_at`/`completed_at`, `duration_ms`, `output_summary`, `tavily_calls` (list), `llm_calls` (list), `error`, `metadata`

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | /analyze | Start analysis. Body: `{"url": "..."}`. Returns `{analysis_id, status}` |
| GET | /analysis/{id} | Fetch full analysis document |
| GET | /analyses | List analyses (paginated) |
| GET | /analysis/{id}/logs | Full execution logs |
| POST | /analysis/{id}/compare | Trigger Research API comparison |
| WS | /ws/analysis/{id} | Real-time progress stream |

## Frontend Design

**3-view state machine:** Input → Progress → Report

1. **Input View:** UrlInput (validates polymarket.com) + AnalysisHistory sidebar
2. **Progress View:** 5 agent cards — pending → running → completed/failed. WebSocket-driven.
3. **Report View:** Probability Comparison Hero (system vs. market), rendered markdown report, Execution Log Panel (timeline, per-agent cards, cost summary), Export button, "Compare with Tavily Research" tab

---

## Implementation Milestones

### Milestone 1: Project Scaffolding & Core Models
pyproject.toml, config.py, state.py, .env.example, CLAUDE.md, .gitignore, tests/test_models.py

### Milestone 2: Client Factories & Utilities
clients/tavily_client.py, clients/openai_client.py, clients/polymarket.py, utils/helpers.py, utils/filters.py, tests/test_helpers.py, tests/test_filters.py

### Milestone 3: Market Data Agent
agents/market_data.py, tests/test_market_data.py — Polymarket API + Extract + LLM classification + UMA oracle handling

### Milestone 4: Researcher Agent
agents/researcher.py, tests/test_researcher.py — Parallel search + score filtering + dedup + LLM verification

### Milestone 5: Deep Source Agent
agents/deep_source.py, tests/test_deep_source.py — Adaptive dual-path (Path A/B) + Map + Crawl + Extract + cross-platform search

### Milestone 6: Analyst + Report Writer Agents
agents/analyst.py, agents/report_writer.py, tests/ — Gap-check → gap-fill → evidence inventory → probability assessment; markdown report with fallback

### Milestone 7: LangGraph Wiring & CLI
graph.py, run.py, __main__.py — StateGraph fan-out/fan-in, CLI with URL argument

### Milestone 8: FastAPI Backend + MongoDB
api/app.py, api/routes.py, api/websocket.py, db/mongodb.py, db/pipeline_logger.py — REST + WebSocket + CRUD + PipelineLogger + Research API comparison endpoint

### Milestone 9: React Frontend
All frontend/ files — Vite + React + Tailwind v4 + shadcn/ui. UrlInput, ProgressTracker, ReportView, AnalysisHistory, ExportButton

### Milestone 10: Documentation & Deployment
README.md, docs/ (architecture.md, database.md, deployment.md, api.md), Dockerfile, docker-compose.yml

---

## Error Resilience Pattern (All Agents)

1. **Top-level try/except** — Returns `{errors: [message]}` with empty defaults on failure
2. **Extract fallback** — basic → advanced depth escalation, checks `failed_results` array
3. **Parallel search resilience** — `asyncio.gather(return_exceptions=True)`
4. **LLM fallbacks** — Classification→defaults; Assessment→market probability; Report→template
5. **Map/Crawl best-effort** — Blocked domains logged and skipped; Search→Extract is the backbone

## Key Design Decisions

- **5 agents** map 1:1 to research phases: collect, search, investigate, reason, write
- **Fan-out/fan-in** matches Tavily's market-researcher pattern; parallelism cuts wall-clock time ~40%
- **Classification drives downstream** — agents build on each other's work, not independent silos
- **All 4 Tavily APIs** used where each is the optimal tool (not interchangeable)
- **Researcher excludes** prediction market domains; **Deep Source includes** them — zero overlap
- **gpt-4o-mini** everywhere: ~$0.01/run, ~1000 runs in $10 budget
- **Stateless backend** for horizontal scaling — all state in MongoDB
- **Research API comparison** is central to thesis, not a bonus feature

## Workflow Preferences

- User reviews code for each milestone before committing
- No `Co-Authored-By` in commit messages
- Tests included in every milestone
- All Tavily calls follow best practices (see `tavily-best-practices` skill references in `.claude/skills/`)
