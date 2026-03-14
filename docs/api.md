# API Reference

## Base URL

- **Local development:** `http://localhost:8000`
- **Frontend proxy:** `/api` (proxied via Vite dev server)

## REST Endpoints

### POST /analyze

Start a new analysis pipeline.

**Request:**
```json
{
  "url": "https://polymarket.com/event/example-market"
}
```

**Response (200):**
```json
{
  "analysis_id": "a1b2c3d4",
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

### GET /analysis/{id}

Fetch a complete analysis document.

**Response (200):** Full analysis document (see [database.md](database.md) for schema).

**Error (404):**
```json
{
  "detail": "Analysis not found"
}
```

---

### GET /analyses

List analyses sorted by creation date (newest first).

**Query Parameters:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | int | 20 | Maximum results to return |
| `skip` | int | 0 | Number of results to skip |

**Response (200):** Array of analysis documents (same schema as GET /analysis/{id}).

---

### GET /analysis/{id}/logs

Get per-agent execution logs for an analysis.

**Response (200):**
```json
{
  "analysis_id": "a1b2c3d4",
  "logs": [
    {
      "analysis_id": "a1b2c3d4",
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
          "response_time_ms": 2100,
          "credits": 1,
          "result_count": 1
        }
      ],
      "llm_calls": [],
      "error": null,
      "metadata": {}
    }
  ]
}
```

---

### POST /analysis/{id}/compare

Trigger a Tavily Research API comparison for a completed analysis. Runs the Research API with the same market question and stores the result.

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

## WebSocket

### WS /ws/analysis/{id}

Real-time progress updates for a running analysis. Connect after starting an analysis to receive status updates.

**Connection:** `ws://localhost:8000/ws/analysis/{id}`

**Messages (server → client):**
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

**Status transitions:**
- `pending` → `started` → `completed` | `failed`
- Pipeline status: `running` → `completed` | `failed`

**Polling interval:** 1.5 seconds. Only sends when state changes.

**Connection lifecycle:** Server closes WebSocket when analysis completes or fails. Client should handle reconnection for in-progress analyses.

## OpenAPI Documentation

FastAPI auto-generates interactive API docs:
- **Swagger UI:** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`
