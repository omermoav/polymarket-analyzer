# Polymarket Prediction Analyzer

A multi-agent AI pipeline that analyzes Polymarket prediction markets using [Tavily](https://tavily.com/) APIs for real-time web intelligence. Built with LangGraph for agent orchestration, the system produces probability estimates, evidence-based reports, and cross-platform market comparisons — then benchmarks its results against Tavily's Research API.

## Core Thesis

**Can a task-specific multi-agent pipeline outperform a generic Research endpoint on domain-specific research?**

This system builds a specialized 5-agent pipeline for prediction market analysis using Tavily's core APIs (`search`, `extract`, `crawl`, `map`), then runs Tavily's Research API on the same question for side-by-side comparison. The comparison reveals trade-offs between customization and generalization in AI research systems.

## Architecture

```
START → Market Data → [Researcher | Deep Source] (parallel) → Analyst → Report Writer → END
```

| Agent | Role | Tavily APIs |
|-------|------|-------------|
| **Market Data** | Fetch Polymarket data, classify market type | `extract` |
| **Researcher** | Multi-angle web search, filtering, verification | `search` |
| **Deep Source** | Primary source investigation, cross-platform comparison | `map`, `crawl`, `extract`, `search` |
| **Analyst** | Evidence synthesis, probability assessment | `search` (gap-fill) |
| **Report Writer** | Markdown intelligence report generation | — |

All 4 Tavily APIs are used where each is the optimal tool. Fan-out/fan-in parallelism (Researcher + Deep Source run concurrently) cuts wall-clock time ~40%.

## Tech Stack

- **Backend:** Python 3.12, FastAPI, LangGraph, Tavily SDK, OpenAI (gpt-4o-mini), pymongo
- **Frontend:** React 19, Vite 6, Tailwind CSS v4, TypeScript, react-markdown
- **Database:** MongoDB Atlas
- **Deployment:** Docker, AWS Elastic Beanstalk

## Quick Start

### Prerequisites

- Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 18+
- API keys: [Tavily](https://app.tavily.com/), [OpenAI](https://platform.openai.com/)
- MongoDB Atlas cluster (or local MongoDB)

### Setup

```bash
# Clone the repository
git clone <repo-url>
cd polymarket-analyzer

# Backend
cd backend
cp .env.example .env
# Edit .env with your API keys and MongoDB URI
uv sync

# Frontend
cd ../frontend
npm install
```

### Run Locally

```bash
# Terminal 1: Backend
cd backend
uv run uvicorn polymarket_analyzer.api.app:app --reload --host 0.0.0.0 --port 8000

# Terminal 2: Frontend
cd frontend
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) and paste a Polymarket URL.

### Run with Docker

```bash
docker-compose up --build
```

### CLI Usage

```bash
cd backend
uv run python -m polymarket_analyzer "https://polymarket.com/event/some-market"
```

### Run Tests

```bash
cd backend
uv run pytest -v
```

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `TAVILY_API_KEY` | Yes | — | Tavily API key |
| `OPENAI_API_KEY` | Yes | — | OpenAI API key |
| `MONGODB_URI` | Yes | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGODB_DATABASE` | No | `polymarket_analyzer` | Database name |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | LLM model to use |
| `PORT` | No | `8000` | Backend server port |
| `CORS_ORIGINS` | No | `["http://localhost:5173"]` | Allowed CORS origins |

## Project Structure

```
backend/
├── src/polymarket_analyzer/
│   ├── agents/          # 5 specialized agents
│   ├── api/             # FastAPI endpoints + WebSocket
│   ├── clients/         # Tavily, OpenAI, Polymarket API clients
│   ├── db/              # MongoDB CRUD + pipeline logger
│   ├── utils/           # Helpers and filters
│   ├── config.py        # Environment configuration
│   ├── state.py         # Pipeline state + Pydantic models
│   ├── graph.py         # LangGraph StateGraph wiring
│   └── run.py           # CLI entry point
└── tests/               # pytest test suite (209 tests)

frontend/
├── src/
│   ├── components/      # UrlInput, ProgressTracker, ReportView, AnalysisHistory
│   ├── App.tsx          # 3-view state machine
│   ├── api.ts           # REST + WebSocket client
│   ├── types.ts         # TypeScript interfaces
│   └── index.css        # Tailwind v4 theme
└── vite.config.ts       # Dev proxy + plugins
```

## API Reference

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/analyze` | Start analysis. Body: `{"url": "..."}` |
| `GET` | `/analysis/{id}` | Fetch full analysis |
| `GET` | `/analyses?limit=20&skip=0` | List analyses (paginated) |
| `GET` | `/analysis/{id}/logs` | Execution logs |
| `POST` | `/analysis/{id}/compare` | Trigger Research API comparison |
| `WS` | `/ws/analysis/{id}` | Real-time progress |

See [docs/api.md](docs/api.md) for detailed request/response examples.

## Documentation

- [Architecture](docs/architecture.md) — Agent design, pipeline topology, Tavily API usage
- [Database](docs/database.md) — MongoDB schema and collections
- [API Reference](docs/api.md) — REST and WebSocket endpoints
- [Deployment](docs/deployment.md) — Docker and AWS setup

## License

MIT
