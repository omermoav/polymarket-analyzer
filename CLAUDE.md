# Polymarket Prediction Analyzer

## What This Is

Multi-agent LangGraph pipeline that analyzes Polymarket prediction markets using Tavily APIs (search, extract, crawl, map). Produces a probability estimate, intelligence report, and side-by-side comparison with Tavily's Research API.

## Architecture

5-agent fan-out/fan-in DAG:
```
START → market_data → [researcher | deep_source] (parallel) → analyst → report_writer → END
```

| Agent | Role | Tavily APIs |
|-------|------|-------------|
| Market Data | Fetch Polymarket API + extract page + classify market | extract() |
| Researcher | Multi-angle news search + filtering + verification | search() ×3-5 |
| Deep Source | Map/crawl resolution domain + cross-platform comparison | map(), crawl(), extract(), search() |
| Analyst | Evidence synthesis + probability assessment | search() (gap-fill) |
| Report Writer | Markdown report generation | — |

## Tech Stack

- **Backend:** Python 3.12, FastAPI, LangGraph, Tavily SDK, OpenAI (gpt-4o-mini), pymongo
- **Frontend:** React 19, Vite 6, Tailwind CSS v4, shadcn/ui, TypeScript 5.9
- **Database:** MongoDB Atlas
- **Deployment:** Docker, AWS Elastic Beanstalk

## Project Structure

```
backend/src/polymarket_analyzer/
├── config.py          # Pydantic Settings (env vars)
├── state.py           # TypedDict state + Pydantic models
├── graph.py           # LangGraph StateGraph wiring
├── run.py             # CLI entry point
├── agents/            # 5 agents (market_data, researcher, deep_source, analyst, report_writer)
├── clients/           # tavily_client, openai_client, polymarket API
├── utils/             # helpers, filters
├── api/               # FastAPI app, routes, websocket
└── db/                # MongoDB CRUD, pipeline_logger
frontend/src/          # React app with UrlInput, ProgressTracker, ReportView
```

## Running

```bash
# Backend
cd backend
cp .env.example .env   # Fill in API keys
uv sync
uv run uvicorn polymarket_analyzer.api.app:create_app --factory --reload

# Frontend
cd frontend
npm install
npm run dev

# CLI
cd backend
uv run python -m polymarket_analyzer "https://polymarket.com/event/..."
```

## Environment Variables

Required: `TAVILY_API_KEY`, `OPENAI_API_KEY`, `MONGODB_URI`
Optional: `MONGODB_DATABASE` (default: polymarket_analyzer), `OPENAI_MODEL` (default: gpt-4o-mini)

## Key Design Decisions

- **AsyncTavilyClient** for parallel search; sync TavilyClient for extract/crawl/map (wrapped in `asyncio.to_thread()`)
- **Researcher excludes** prediction market domains; **Deep Source includes** them — zero overlap
- **Extract fallback:** basic → advanced depth escalation
- **Map-then-Extract pattern:** discover URLs → filter → extract targeted content
- **All LLM calls:** gpt-4o-mini with JSON mode, ~$0.01/run
- **PipelineLogger:** every Tavily and OpenAI call logged to agent_logs collection

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | /analyze | Start analysis |
| GET | /analysis/{id} | Get full analysis |
| GET | /analyses | List analyses |
| GET | /analysis/{id}/logs | Execution logs |
| POST | /analysis/{id}/compare | Run Research API comparison |
| WS | /ws/analysis/{id} | Real-time progress |

## MongoDB Collections

- **analyses** — One document per analysis (market data, articles, assessment, report, research comparison)
- **agent_logs** — Per-agent execution timeline (tavily_calls, llm_calls, duration, errors)
