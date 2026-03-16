# API Reference

## Base URL

- **Local development:** `http://localhost:8000`
- **Production:** Your Elastic Beanstalk URL

## Authentication

All endpoints except `/api/auth/*` require a JWT Bearer token:

```
Authorization: Bearer <token>
```

Tokens are obtained via the login endpoint. On 401 response, the client clears stored auth and forces re-login.

---

## Auth Endpoints

### POST /api/auth/login

Email-only login/signup. Creates user in database if new.

**Request:**
```json
{
  "email": "user@example.com"
}
```

**Response (200):**
```json
{
  "token": "eyJhbGciOiJIUzI1NiIs...",
  "email": "user@example.com"
}
```

---

### GET /api/auth/me

Get current authenticated user.

**Response (200):**
```json
{
  "email": "user@example.com"
}
```

---

## Analysis Endpoints

### POST /api/analyze

Start a new analysis pipeline. Requires auth. Analysis is tagged with the authenticated user's email.

**Request:**
```json
{
  "url": "https://polymarket.com/event/example-market",
  "market_id": "optional-specific-market-id"
}
```

`market_id` is optional — used for multi-market events to select a specific market. If omitted, the first active market is used.

**Response (200):**
```json
{
  "analysis_id": "a1b2c3d4e5f6",
  "status": "running"
}
```

**Error (400):**
```json
{
  "detail": "URL must be a Polymarket event URL (e.g., https://polymarket.com/event/...)"
}
```

---

### GET /api/event/markets?url=...

Fetch all live markets for a Polymarket event URL. Used by the frontend to show market selection cards for multi-market events.

**Query Parameters:**
| Parameter | Type | Description |
|-----------|------|-------------|
| `url` | string | Polymarket event URL |

**Response (200):**
```json
{
  "markets": [
    {
      "market_id": "0x123...",
      "question": "Will X happen?",
      "probability": 0.65,
      "volume": 1250000,
      "outcomes": ["Yes", "No"],
      "end_date": "2026-06-30"
    }
  ]
}
```

---

### GET /api/analysis/{id}

Fetch a complete analysis document. Only accessible by the user who created it.

**Response (200):** Full analysis document (see [database.md](database.md) for schema).

**Error (404):**
```json
{
  "detail": "Analysis not found"
}
```

---

### GET /api/analyses

List analyses for the current authenticated user, sorted by creation date (newest first).

**Query Parameters:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | int | 20 | Maximum results to return |
| `skip` | int | 0 | Number of results to skip |

**Response (200):** Array of analysis documents.

---

### GET /api/analysis/{id}/logs

Get per-agent execution logs for an analysis. Only accessible by the user who created it. Includes full Tavily request/response details and LLM prompt/response details.

**Response (200):**
```json
{
  "analysis_id": "a1b2c3d4e5f6",
  "logs": [
    {
      "analysis_id": "a1b2c3d4e5f6",
      "agent_name": "market_data",
      "status": "completed",
      "started_at": "2026-03-13T10:30:00",
      "completed_at": "2026-03-13T10:30:05",
      "duration_ms": 5200,
      "output_summary": "Classified as politics, 4 search queries",
      "tavily_calls": [
        {
          "method": "extract",
          "query_or_url": "https://polymarket.com/event/...",
          "request_args": {"urls": ["..."], "extract_depth": "basic"},
          "response_preview": "1 result: ...",
          "response_time_ms": 2100,
          "credits": 1,
          "result_count": 1
        }
      ],
      "llm_calls": [
        {
          "purpose": "classification",
          "model": "gpt-4o-mini-2024-07-18",
          "prompt": "Full prompt text...",
          "response_text": "Full response...",
          "input_tokens": 1500,
          "output_tokens": 200,
          "response_time_ms": 1200
        }
      ],
      "error": null,
      "metadata": {}
    }
  ]
}
```

---

### POST /api/analysis/{id}/compare?force=false

Trigger a Tavily Research API comparison for a completed analysis. Only accessible by the user who created it. Results are cached; pass `force=true` to re-run.

**Response (200) — New comparison:**
```json
{
  "status": "completed",
  "result": "Research API report content...",
  "sources": [
    {"url": "https://example.com", "title": "Source Title"}
  ],
  "time_ms": 32000
}
```

**Response (200) — Already completed:**
```json
{
  "status": "already_completed",
  "result": "...",
  "sources": [...],
  "time_ms": 32000
}
```

**Error (400):**
```json
{
  "detail": "Analysis must be completed before comparison"
}
```

---

### POST /api/analysis/{id}/judge?force=false

Run an LLM judge comparison of pipeline vs Research reports. Only accessible by the user who created it. Requires the Research comparison to be completed first. Results are cached; pass `force=true` to re-run.

Uses `JUDGE_MODEL` (default: gpt-4.1-mini) to score both reports on 5 dimensions.

**Response (200):**
```json
{
  "status": "completed",
  "result": {
    "dimensions": [
      {"name": "Factual Accuracy", "pipeline_score": 8, "research_score": 7, "explanation": "..."},
      {"name": "Analytical Depth", "pipeline_score": 7, "research_score": 6, "explanation": "..."}
    ],
    "pipeline_overall": 7.4,
    "research_overall": 6.8,
    "verdict": "Pipeline report provides more targeted analysis...",
    "model": "gpt-4.1-mini",
    "time_ms": 5200
  }
}
```

---

## WebSocket

### WS /ws/analysis/{id}

Real-time progress updates for a running analysis. Connect after starting an analysis to receive status updates.

**Connection:** `ws://localhost:8000/ws/analysis/{id}`

**Messages (server -> client):**
```json
{
  "status": "running",
  "agents": {
    "market_data": {
      "status": "completed",
      "duration_ms": 5200,
      "output_summary": "Classified as politics",
      "error": null
    },
    "researcher": {
      "status": "started",
      "duration_ms": null,
      "output_summary": null,
      "error": null
    },
    "deep_source": {
      "status": "started",
      "duration_ms": null,
      "output_summary": null,
      "error": null
    },
    "analyst": {
      "status": "pending",
      "duration_ms": null,
      "output_summary": null,
      "error": null
    },
    "enrichment": {
      "status": "pending",
      "duration_ms": null,
      "output_summary": null,
      "error": null
    },
    "report_writer": {
      "status": "pending",
      "duration_ms": null,
      "output_summary": null,
      "error": null
    }
  },
  "execution_time_ms": null
}
```

**Note:** The enrichment agent only appears in the progress UI when actually triggered (analyst confidence is low). The frontend conditionally shows/hides it.

**Status transitions:**
- `pending` -> `started` -> `completed` | `failed`
- Pipeline status: `running` -> `completed` | `failed`

**Polling interval:** 1.5 seconds. Only sends when state changes.

**Connection lifecycle:** Server closes WebSocket when analysis completes or fails. Client should handle reconnection for in-progress analyses.

## OpenAPI Documentation

FastAPI auto-generates interactive API docs:
- **Swagger UI:** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`
