# Multi-stage build for the Polymarket Analyzer backend

# Stage 1: Build frontend
FROM node:20-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Build backend
FROM python:3.12-slim AS backend-build
WORKDIR /app

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Copy dependency files
COPY backend/pyproject.toml backend/uv.lock* ./

# Install dependencies
RUN uv sync --no-dev --no-install-project

# Copy source code
COPY backend/src/ src/

# Stage 3: Runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

# Copy installed packages from build stage
COPY --from=backend-build /app/.venv /app/.venv
COPY --from=backend-build /app/src /app/src

# Copy built frontend
COPY --from=frontend-build /app/frontend/dist /app/static

# Set environment
ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH="/app/src"

EXPOSE 8000

CMD ["uvicorn", "polymarket_analyzer.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
