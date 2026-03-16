# Polymarket Prediction Analyzer

A multi-agent AI pipeline that analyzes Polymarket prediction markets using [Tavily](https://tavily.com/) APIs for real-time web intelligence. Built with LangGraph for agent orchestration, the system produces probability estimates, evidence-based reports, and cross-platform market comparisons — then benchmarks its results against Tavily's Research API.

## Core Thesis

**Can a task-specific multi-agent pipeline outperform a generic Research endpoint on domain-specific research?**

This system builds a specialized 6-agent pipeline for prediction market analysis using Tavily's core APIs (`search`, `extract`, `crawl`, `map`), then runs Tavily's Research API on the same question for side-by-side comparison — including an LLM judge scoring both reports on 5 quality dimensions. The comparison reveals trade-offs between customization and generalization in AI research systems.

## Architecture

```
START → Market Data → [Researcher | Deep Source] (parallel) → Analyst
     → {confidence check} → Enrichment (if low) → Report Writer → END
                          → Report Writer (if medium/high) → END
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

| Agent | Role | Tavily APIs |
|-------|------|-------------|
| **Market Data** | Fetch Polymarket data, classify market type | `extract` |
| **Researcher** | Multi-angle web search, filtering, verification | `search` |
| **Deep Source** | Primary source investigation, cross-platform comparison | `map`, `crawl`, `extract`, `search` |
| **Analyst** | Evidence synthesis, gap-fill, probability assessment | `search` (gap-fill) |
| **Enrichment** | Conditional: additional evidence when Analyst confidence is low | `search` |
| **Report Writer** | Markdown intelligence report generation | — |

All 4 Tavily APIs are used where each is the optimal tool. Fan-out/fan-in parallelism (Researcher + Deep Source run concurrently) cuts wall-clock time ~40%. Conditional enrichment improves output quality for hard markets.

## Tech Stack

- **Backend:** Python 3.12, FastAPI, LangGraph, Tavily SDK, OpenAI (gpt-4o-mini), pymongo
- **Frontend:** React 19, Vite 6, Tailwind CSS v4, shadcn/ui, TypeScript, react-markdown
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

Open [http://localhost:5173](http://localhost:5173), log in with your email, and paste a Polymarket URL.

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
uv run pytest -v   # 326 tests
```

## Example

1. Open the app and log in with your email
2. Paste a Polymarket URL, e.g.: `https://polymarket.com/event/us-forces-enter-iran`
3. If the event has multiple markets, select one from the cards
4. Watch the 6-agent pipeline execute in real-time (Market Data → Researcher + Deep Source → Analyst → Report Writer)
5. View the generated intelligence report with probability estimate, evidence base, and numbered source references
6. Click **"Compare with Research API"** to run Tavily's Research API on the same question and see side-by-side metrics (execution time, sources, credits, report length) and domain coverage analysis
7. Click **"Run LLM Quality Assessment"** for a judge model to score both reports on 5 dimensions
8. Browse the **Execution Log** panel to inspect every Tavily API call and LLM prompt/response

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `TAVILY_API_KEY` | Yes | — | Tavily API key |
| `OPENAI_API_KEY` | Yes | — | OpenAI API key |
| `MONGODB_URI` | Yes | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGODB_DATABASE` | No | `polymarket_analyzer` | Database name |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | LLM model for pipeline agents |
| `JUDGE_MODEL` | No | `gpt-4.1-mini` | LLM model for quality assessment judge |
| `JWT_SECRET` | No | `change-me-in-production` | Secret key for JWT token signing |
| `PORT` | No | `8000` | Backend server port |
| `CORS_ORIGINS` | No | `["http://localhost:5173"]` | Allowed CORS origins |

## Project Structure

```
backend/
├── src/polymarket_analyzer/
│   ├── agents/          # 6 specialized agents
│   │   ├── market_data.py
│   │   ├── researcher.py
│   │   ├── deep_source.py
│   │   ├── analyst.py
│   │   ├── enrichment.py
│   │   └── report_writer.py
│   ├── api/             # FastAPI endpoints, WebSocket, auth (JWT)
│   ├── clients/         # Tavily, OpenAI, Polymarket API clients
│   ├── db/              # MongoDB CRUD + pipeline logger
│   ├── utils/           # Helpers and filters
│   ├── config.py        # Environment configuration
│   ├── state.py         # Pipeline state + Pydantic models
│   ├── graph.py         # LangGraph StateGraph wiring + agent timeouts
│   └── run.py           # CLI entry point
└── tests/               # pytest test suite (326 tests)

frontend/
├── src/
│   ├── components/      # LoginPage, UrlInput, MarketSelector, ProgressTracker,
│   │                    # ReportView, ResearchComparison, AnalysisHistory
│   ├── App.tsx          # Auth gate + 5-view state machine
│   ├── api.ts           # REST + WebSocket + auth token management
│   ├── types.ts         # TypeScript interfaces
│   └── index.css        # Tailwind v4 theme
└── vite.config.ts       # Dev proxy + plugins
```

## API Reference

All endpoints except auth require JWT Bearer token (`Authorization: Bearer <token>`).

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/auth/login` | Email-only login/signup. Body: `{"email": "..."}` |
| `GET` | `/api/auth/me` | Get current user email |
| `POST` | `/api/analyze` | Start analysis. Body: `{"url": "...", "market_id": "..."}` |
| `GET` | `/api/event/markets?url=...` | Fetch all live markets for a Polymarket event |
| `GET` | `/api/analysis/{id}` | Fetch full analysis document |
| `GET` | `/api/analyses` | List analyses for current user (paginated) |
| `GET` | `/api/analysis/{id}/logs` | Execution logs with Tavily + LLM call details |
| `POST` | `/api/analysis/{id}/compare` | Trigger Research API comparison |
| `POST` | `/api/analysis/{id}/judge` | Run LLM judge quality assessment |
| `WS` | `/ws/analysis/{id}` | Real-time progress stream |

See [docs/api.md](docs/api.md) for detailed request/response examples.

## Documentation

- [Architecture](docs/architecture.md) — Agent design, pipeline topology, Tavily API usage
- [Database](docs/database.md) — MongoDB schema and collections
- [API Reference](docs/api.md) — REST and WebSocket endpoints
- [Deployment](docs/deployment.md) — Docker and AWS setup

## License

MIT
