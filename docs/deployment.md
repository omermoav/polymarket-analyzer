# Deployment Guide

## Local Development

### Prerequisites

- Python 3.12+ with [uv](https://docs.astral.sh/uv/)
- Node.js 18+ with npm
- MongoDB (local or Atlas)

### Setup

```bash
# Backend
cd backend
cp .env.example .env
# Edit .env: add TAVILY_API_KEY, OPENAI_API_KEY, MONGODB_URI, JWT_SECRET
uv sync

# Frontend
cd ../frontend
npm install
```

### Running

```bash
# Terminal 1: Backend (port 8000)
cd backend
uv run uvicorn polymarket_analyzer.api.app:app --reload --host 0.0.0.0 --port 8000

# Terminal 2: Frontend (port 5173, proxies /api to backend)
cd frontend
npm run dev
```

### Testing

```bash
cd backend
uv run pytest -v              # All 326 tests
uv run pytest -v -k test_api  # API tests only
```

---

## Docker

### docker-compose (Development)

```bash
docker-compose up --build
```

This starts:
- **Backend** on port 8000
- **Frontend** on port 5173

MongoDB Atlas is used as an external service (configured via `MONGODB_URI` in `.env`).

### Backend Dockerfile

The backend Dockerfile uses a multi-stage build:
1. **Build stage:** Install Python dependencies with uv
2. **Runtime stage:** Slim Python image with only production dependencies

### Frontend

The frontend is built as static files and can be served by any static file server, or built into the backend container for single-container deployment.

```bash
cd frontend
npm run build
# Output in frontend/dist/
```

---

## AWS Elastic Beanstalk

### Prerequisites

- AWS CLI configured
- EB CLI installed (`pip install awsebcli`)
- MongoDB Atlas cluster provisioned

### Setup

1. **Create Elastic Beanstalk application:**
```bash
cd backend
eb init -p docker polymarket-analyzer
```

2. **Set environment variables:**
```bash
eb setenv \
  TAVILY_API_KEY=tvly-xxx \
  OPENAI_API_KEY=sk-xxx \
  MONGODB_URI="mongodb+srv://user:pass@cluster.mongodb.net/?retryWrites=true&w=majority" \
  MONGODB_DATABASE=polymarket_analyzer \
  OPENAI_MODEL=gpt-4o-mini \
  JUDGE_MODEL=gpt-4.1-mini \
  JWT_SECRET="your-secure-random-string-at-least-32-chars" \
  CORS_ORIGINS='["https://your-domain.com"]'
```

3. **Deploy:**
```bash
eb create polymarket-analyzer-prod
eb deploy
```

4. **Verify:**
```bash
eb open
# Or check health:
eb health
```

### Architecture Notes

- **Stateless backend:** All state lives in MongoDB Atlas. Any instance can serve any request.
- **Authentication:** JWT tokens signed with `JWT_SECRET`. Email-only login — no passwords.
- **Background tasks:** Pipeline runs as `asyncio.Task` within the FastAPI process. Each agent has a 120-second timeout. For high-traffic scaling, replace with a task queue (Celery/SQS).
- **WebSocket:** Polls MongoDB for progress, not in-memory state. Clients can reconnect to any instance.
- **Single container:** Backend serves the API and static frontend files. Frontend builds to `dist/` and is served by FastAPI's `StaticFiles` mount.

### Scaling Considerations

| Component | Scaling Strategy |
|-----------|-----------------|
| Backend API | Elastic Beanstalk auto-scaling (stateless) |
| Pipeline execution | Background asyncio.Task (single instance) |
| Database | MongoDB Atlas auto-scaling |
| Frontend | Served from backend container, or S3 + CloudFront |

---

## MongoDB Atlas Setup

1. Create a free-tier cluster at [cloud.mongodb.com](https://cloud.mongodb.com)
2. Create a database user with read/write access
3. Add your IP to the network access list (or allow `0.0.0.0/0` for Elastic Beanstalk)
4. Get the connection string and set it as `MONGODB_URI`

### Recommended Indexes

```javascript
// Connect to your cluster and run:
use polymarket_analyzer

db.users.createIndex({ "email": 1 }, { unique: true })
db.analyses.createIndex({ "user_email": 1, "created_at": -1 })
db.analyses.createIndex({ "status": 1 })
db.agent_logs.createIndex({ "analysis_id": 1 })
```

---

## Environment Variables Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `TAVILY_API_KEY` | Yes | — | Tavily API key |
| `OPENAI_API_KEY` | Yes | — | OpenAI API key |
| `MONGODB_URI` | Yes | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGODB_DATABASE` | No | `polymarket_analyzer` | Database name |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | LLM model for pipeline agents |
| `JUDGE_MODEL` | No | `gpt-4.1-mini` | LLM model for quality assessment judge |
| `JWT_SECRET` | No | `change-me-in-production` | Secret for JWT signing (must override in production) |
| `HOST` | No | `0.0.0.0` | Server bind host |
| `PORT` | No | `8000` | Server bind port |
| `CORS_ORIGINS` | No | `["http://localhost:5173","http://localhost:3000"]` | Allowed CORS origins |
| `MAX_ARTICLES` | No | `15` | Max articles from Researcher |
| `MAX_DEEP_SOURCES` | No | `15` | Max deep sources |
| `TAVILY_TIMEOUT` | No | `60.0` | Tavily API timeout (seconds) |
| `MIN_RELEVANCE_SCORE` | No | `0.35` | Minimum Tavily relevance score |
