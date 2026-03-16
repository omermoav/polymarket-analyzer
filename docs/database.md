# Database Schema

## Overview

The system uses MongoDB Atlas with the `polymarket_analyzer` database. Three collections store all data:

- **`users`** — One document per user (email-only auth)
- **`analyses`** — One document per analysis run (user-facing data)
- **`agent_logs`** — Per-agent execution timeline (debugging/observability)

## Collection: `users`

One document per user, created on first login via `get_or_create_user()`.

| Field | Type | Description |
|-------|------|-------------|
| `email` | string | User email (unique identifier) |
| `created_at` | datetime | When user first logged in |
| `last_login` | datetime | Most recent login timestamp |

## Collection: `analyses`

Each analysis is a self-contained document with all agent outputs, scoped to the user who created it.

| Field | Type | Description |
|-------|------|-------------|
| `_id` | string | Analysis ID (12-char UUID prefix) |
| `polymarket_url` | string | Original Polymarket event URL |
| `user_email` | string | Email of user who created this analysis |
| `slug` | string | Extracted event slug |
| `market_id` | string | Selected market ID (for multi-market events) |
| `status` | string | `"running"` / `"completed"` / `"failed"` |
| `created_at` | datetime | When analysis was started |
| `completed_at` | datetime | When analysis finished |
| `execution_time_ms` | int | Total pipeline duration |
| `market_data` | object | Market question, probability, volume, outcomes, end_date, resolution_source_url |
| `classification` | object | Category, search_queries, key_entities, has_resolution_source, resolution_domain |
| `articles` | array | News articles from Researcher (title, url, content, score) |
| `deep_sources` | array | Primary source content from Deep Source |
| `cross_platform` | array | Other prediction market data |
| `evidence_inventory` | object | Verified facts, unverified signals, contradictions |
| `assessment` | object | Probability estimate, confidence, reasoning, bull/bear factors |
| `report` | string | Final markdown intelligence report |
| `sources` | object | URLs grouped by type |
| `errors` | array | Warning/error messages from agents |
| `tavily_usage` | array | Every Tavily API call with timing, credits, request_args, response_preview |
| `llm_usage` | array | Every LLM call with prompt, response, tokens, timing |
| `tavily_research_result` | string | Research API comparison report (null if not run) |
| `tavily_research_sources` | array | Research API sources (null if not run) |
| `tavily_research_time_ms` | int | Research API completion time (null if not run) |
| `llm_judge_result` | object | LLM judge comparison: dimensions, scores, verdict, model, time_ms (null if not run) |

### Example Document

```json
{
  "_id": "a1b2c3d4e5f6",
  "polymarket_url": "https://polymarket.com/event/example-market",
  "user_email": "user@example.com",
  "slug": "example-market",
  "market_id": "12345",
  "status": "completed",
  "created_at": "2026-03-13T10:30:00Z",
  "completed_at": "2026-03-13T10:30:45Z",
  "execution_time_ms": 45200,
  "market_data": {
    "question": "Will X happen by Y?",
    "probability": 0.65,
    "volume": 1250000,
    "outcomes": ["Yes", "No"],
    "end_date": "2026-06-30",
    "resolution_source_url": "https://example.gov/data",
    "market_id": "12345",
    "condition_id": "0xabc..."
  },
  "classification": {
    "category": "politics",
    "search_queries": ["query 1", "query 2", "query 3"],
    "key_entities": ["Entity A", "Entity B"],
    "has_resolution_source": true,
    "resolution_domain": "example.gov"
  },
  "assessment": {
    "probability": 0.72,
    "confidence": "medium",
    "reasoning": "Evidence-based analysis...",
    "key_factors": {
      "bull_case": ["Factor 1", "Factor 2"],
      "bear_case": ["Factor 3"]
    },
    "market_probability": 0.65,
    "divergence_explanation": "System estimates higher due to..."
  },
  "llm_judge_result": {
    "dimensions": [
      {"name": "Factual Accuracy", "pipeline_score": 8, "research_score": 7, "explanation": "..."}
    ],
    "pipeline_overall": 7.4,
    "research_overall": 6.8,
    "verdict": "Pipeline provides more targeted analysis...",
    "model": "gpt-4.1-mini",
    "time_ms": 5200
  }
}
```

## Collection: `agent_logs`

Per-agent execution records enabling full traceability. Includes full Tavily request/response details and LLM prompt/response text.

| Field | Type | Description |
|-------|------|-------------|
| `analysis_id` | string | Links to parent analysis |
| `agent_name` | string | Which agent ran |
| `status` | string | `"started"` / `"completed"` / `"failed"` |
| `started_at` | datetime | When agent started |
| `completed_at` | datetime | When agent finished |
| `duration_ms` | int | Agent execution time |
| `output_summary` | string | Human-readable summary |
| `tavily_calls` | array | Every Tavily call: method, query/URL, request_args, response_preview, response_time, credits, result_count |
| `llm_calls` | array | Every LLM call: purpose, model, prompt, response_text, input/output tokens, response_time |
| `error` | string | Error message + traceback (if failed) |
| `metadata` | object | Agent-specific debug data |

### What Gets Logged Per Agent

| Agent | Tavily Calls | LLM Calls | Key Metadata |
|-------|-------------|-----------|-------------|
| Market Data | extract (page), extract (resolution) | classify | category, has_resolution_source |
| Researcher | search x3-5 | verify_relevance | total->filtered->deduped->verified counts |
| Deep Source | search, map, crawl, extract, cross-platform search | — | path (A/B), target domain |
| Analyst | search (gap-fill, optional) | gap_check, evidence_inventory, assessment | gap_query, probability, confidence |
| Enrichment | search x2-3 (conditional) | query_generation, re_assessment | triggered only when confidence is low |
| Report Writer | — | generate_report | report_length |

## Indexes

The following indexes should be created for production:

```javascript
// users collection
db.users.createIndex({ "email": 1 }, { unique: true })

// analyses collection
db.analyses.createIndex({ "user_email": 1, "created_at": -1 })  // User's analyses sorted by date
db.analyses.createIndex({ "status": 1 })                         // Filter by status

// agent_logs collection
db.agent_logs.createIndex({ "analysis_id": 1 })  // Fetch logs for an analysis
```
