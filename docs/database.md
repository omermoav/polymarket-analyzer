# Database Schema

## Overview

The system uses MongoDB Atlas with the `polymarket_analyzer` database. Two collections store all data:

- **`analyses`** — One document per analysis run (user-facing data)
- **`agent_logs`** — Per-agent execution timeline (debugging/observability)

## Collection: `analyses`

Each analysis is a self-contained document with all agent outputs.

| Field | Type | Description |
|-------|------|-------------|
| `_id` | string | Analysis ID (8-char UUID prefix) |
| `polymarket_url` | string | Original Polymarket event URL |
| `slug` | string | Extracted event slug |
| `status` | string | `"running"` / `"completed"` / `"failed"` |
| `created_at` | datetime | When analysis was started |
| `completed_at` | datetime | When analysis finished |
| `execution_time_ms` | int | Total pipeline duration |
| `market_data` | object | Market question, probability, volume, outcomes, end_date |
| `classification` | object | Category, search_queries, key_entities |
| `articles` | array | News articles from Researcher (title, url, content, score) |
| `deep_sources` | array | Primary source content from Deep Source |
| `cross_platform` | array | Other prediction market data |
| `evidence_inventory` | object | Verified facts, unverified signals, contradictions |
| `assessment` | object | Probability estimate, confidence, reasoning, bull/bear factors |
| `report` | string | Final markdown intelligence report |
| `sources` | object | URLs grouped by type |
| `errors` | array | Warning/error messages from agents |
| `tavily_usage` | array | Every Tavily API call with timing and credits |
| `tavily_research_result` | string | Research API comparison report (null if not run) |
| `tavily_research_sources` | array | Research API sources (null if not run) |
| `tavily_research_time_ms` | int | Research API completion time (null if not run) |

### Example Document

```json
{
  "_id": "a1b2c3d4",
  "polymarket_url": "https://polymarket.com/event/example-market",
  "slug": "example-market",
  "status": "completed",
  "created_at": "2026-03-13T10:30:00Z",
  "completed_at": "2026-03-13T10:30:45Z",
  "execution_time_ms": 45200,
  "market_data": {
    "question": "Will X happen by Y?",
    "probability": 0.65,
    "volume": 1250000,
    "outcomes": ["Yes", "No"],
    "end_date": "2026-06-30"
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
  }
}
```

## Collection: `agent_logs`

Per-agent execution records enabling full traceability.

| Field | Type | Description |
|-------|------|-------------|
| `analysis_id` | string | Links to parent analysis |
| `agent_name` | string | Which agent ran |
| `status` | string | `"started"` / `"completed"` / `"failed"` |
| `started_at` | datetime | When agent started |
| `completed_at` | datetime | When agent finished |
| `duration_ms` | int | Agent execution time |
| `output_summary` | string | Human-readable summary |
| `tavily_calls` | array | Every Tavily call: method, query/URL, response_time, credits, result_count |
| `llm_calls` | array | Every LLM call: model, purpose, tokens, response_time |
| `error` | string | Error message + traceback (if failed) |
| `metadata` | object | Agent-specific debug data |

### What Gets Logged Per Agent

| Agent | Tavily Calls | LLM Calls | Key Metadata |
|-------|-------------|-----------|-------------|
| Market Data | extract (page), extract (resolution) | classify | category, has_resolution_source |
| Researcher | search ×3-5 | verify_relevance | total→filtered→deduped→verified counts |
| Deep Source | search, map, crawl, extract, cross-platform search | — | path (A/B), target domain |
| Analyst | search (gap-fill, optional) | evidence_inventory, assessment | gap_query, probability, confidence |
| Report Writer | — | generate_report | report_length |

## Indexes

The following indexes should be created for production:

```javascript
// analyses collection
db.analyses.createIndex({ "created_at": -1 })  // List queries sorted by date
db.analyses.createIndex({ "status": 1 })        // Filter by status

// agent_logs collection
db.agent_logs.createIndex({ "analysis_id": 1 })  // Fetch logs for an analysis
```
