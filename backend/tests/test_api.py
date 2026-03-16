"""Tests for FastAPI routes with mocked MongoDB."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


TEST_USER_EMAIL = "test@example.com"


@pytest.fixture
def client():
    """Create a TestClient with mocked MongoDB and auth dependency overridden."""
    with patch("polymarket_analyzer.db.mongodb.get_db") as mock_db, \
         patch("polymarket_analyzer.config.get_settings") as mock_settings:
        mock_settings.return_value = MagicMock(
            tavily_api_key="test",
            openai_api_key="test",
            mongodb_uri="mongodb://localhost:27017",
            mongodb_database="test_db",
            openai_model="gpt-4o-mini",
            judge_model="gpt-4.1-mini",
            jwt_secret="test-secret",
            host="0.0.0.0",
            port=8000,
            cors_origins=["http://localhost:5173"],
            max_articles=15,
            max_deep_sources=15,
            tavily_timeout=60.0,
            min_relevance_score=0.5,
        )

        from polymarket_analyzer.api.app import create_app
        from polymarket_analyzer.api.auth import get_current_user

        app = create_app()

        # Override auth dependency to return test user without a real JWT
        app.dependency_overrides[get_current_user] = lambda: TEST_USER_EMAIL

        yield TestClient(app)

        app.dependency_overrides.clear()


class TestPostAnalyze:
    @patch("polymarket_analyzer.api.routes.create_analysis")
    def test_valid_url(self, mock_create, client):
        mock_create.return_value = {"_id": "test123"}

        response = client.post(
            "/api/analyze",
            json={"url": "https://polymarket.com/event/test-event"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "analysis_id" in data
        assert data["status"] == "running"

    @patch("polymarket_analyzer.api.routes.create_analysis")
    def test_valid_url_passes_user_email(self, mock_create, client):
        """create_analysis is called with the authenticated user's email."""
        mock_create.return_value = {"_id": "test123"}

        client.post(
            "/api/analyze",
            json={"url": "https://polymarket.com/event/test-event"},
        )
        call_kwargs = mock_create.call_args
        assert call_kwargs[1]["user_email"] == TEST_USER_EMAIL

    def test_invalid_url(self, client):
        response = client.post(
            "/api/analyze",
            json={"url": "https://google.com"},
        )
        assert response.status_code == 400
        assert "Polymarket event URL" in response.json()["detail"]

    def test_missing_url(self, client):
        response = client.post("/api/analyze", json={})
        assert response.status_code == 422  # Pydantic validation


class TestGetAnalysis:
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_found(self, mock_get, client):
        mock_get.return_value = {
            "_id": "abc123",
            "polymarket_url": "https://polymarket.com/event/test",
            "status": "completed",
            "created_at": None,
            "completed_at": None,
            "market_data": {"question": "Will X?"},
        }
        response = client.get("/api/analysis/abc123")
        assert response.status_code == 200
        assert response.json()["_id"] == "abc123"

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_found(self, mock_get, client):
        mock_get.return_value = None
        response = client.get("/api/analysis/nonexistent")
        assert response.status_code == 404


class TestListAnalyses:
    @patch("polymarket_analyzer.api.routes.list_analyses")
    def test_returns_list(self, mock_list, client):
        mock_list.return_value = [
            {
                "_id": "a1",
                "polymarket_url": "https://polymarket.com/event/test",
                "status": "completed",
                "created_at": None,
                "completed_at": None,
            },
        ]
        response = client.get("/api/analyses")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["_id"] == "a1"

    @patch("polymarket_analyzer.api.routes.list_analyses")
    def test_pagination(self, mock_list, client):
        mock_list.return_value = []
        response = client.get("/api/analyses?limit=5&skip=10")
        assert response.status_code == 200
        mock_list.assert_called_once_with(limit=5, skip=10, user_email=TEST_USER_EMAIL)

    @patch("polymarket_analyzer.api.routes.list_analyses")
    def test_scoped_to_user(self, mock_list, client):
        """list_analyses is called with the authenticated user's email."""
        mock_list.return_value = []
        client.get("/api/analyses")
        mock_list.assert_called_once_with(limit=20, skip=0, user_email=TEST_USER_EMAIL)


class TestGetAnalysisLogs:
    @patch("polymarket_analyzer.api.routes.PipelineLogger")
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_returns_logs(self, mock_get, mock_logger_cls, client):
        mock_get.return_value = {"_id": "abc", "status": "completed"}
        mock_logger = MagicMock()
        mock_logger.get_logs.return_value = [
            {
                "_id": "log1",
                "agent_name": "market_data",
                "status": "completed",
                "started_at": None,
                "completed_at": None,
                "tavily_calls": [],
                "llm_calls": [],
            },
        ]
        mock_logger_cls.return_value = mock_logger

        response = client.get("/api/analysis/abc/logs")
        assert response.status_code == 200
        data = response.json()
        assert data["analysis_id"] == "abc"
        assert len(data["logs"]) == 1

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_found(self, mock_get, client):
        mock_get.return_value = None
        response = client.get("/api/analysis/missing/logs")
        assert response.status_code == 404


class TestCompareEndpoint:
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_found(self, mock_get, client):
        mock_get.return_value = None
        response = client.post("/api/analysis/missing/compare")
        assert response.status_code == 404

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_completed(self, mock_get, client):
        mock_get.return_value = {"_id": "abc", "status": "running"}
        response = client.post("/api/analysis/abc/compare")
        assert response.status_code == 400
        assert "completed" in response.json()["detail"]

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_already_compared(self, mock_get, client):
        mock_get.return_value = {
            "_id": "abc",
            "status": "completed",
            "tavily_research_result": "Previous result",
            "tavily_research_sources": [],
            "tavily_research_time_ms": 5000,
        }
        response = client.post("/api/analysis/abc/compare")
        assert response.status_code == 200
        assert response.json()["status"] == "already_completed"

    @patch("polymarket_analyzer.api.routes.update_research_comparison")
    @patch("polymarket_analyzer.clients.tavily_client.get_sync_tavily")
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_successful_comparison(self, mock_get, mock_tavily_fn, mock_update, client):
        """Full comparison flow: research() -> poll -> completed -> stored."""
        mock_get.return_value = {
            "_id": "abc",
            "status": "completed",
            "market_data": {"question": "Will X?", "probability": 0.65, "end_date": "2026-06-01"},
        }
        mock_client = MagicMock()
        mock_client.research.return_value = {"request_id": "req-123"}
        mock_client.get_research.return_value = {
            "status": "completed",
            "content": "# Research Report\nFindings...",
            "sources": [{"url": "https://source.com/1"}],
        }
        mock_tavily_fn.return_value = mock_client

        response = client.post("/api/analysis/abc/compare")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"
        assert "Research Report" in data["result"]
        assert len(data["sources"]) == 1
        assert data["time_ms"] is not None
        mock_update.assert_called_once()

    @patch("polymarket_analyzer.api.routes.update_research_comparison")
    @patch("polymarket_analyzer.clients.tavily_client.get_sync_tavily")
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_force_bypasses_cache(self, mock_get, mock_tavily_fn, mock_update, client):
        """force=true should bypass cached result and run research again."""
        mock_get.return_value = {
            "_id": "abc",
            "status": "completed",
            "tavily_research_result": "Old result",
            "tavily_research_sources": [],
            "tavily_research_time_ms": 3000,
            "market_data": {"question": "Q?", "probability": 0.5, "end_date": ""},
        }
        mock_client = MagicMock()
        mock_client.research.return_value = {"request_id": "req-456"}
        mock_client.get_research.return_value = {
            "status": "completed",
            "content": "New research result",
            "sources": [],
        }
        mock_tavily_fn.return_value = mock_client

        response = client.post("/api/analysis/abc/compare?force=true")

        assert response.status_code == 200
        assert response.json()["result"] == "New research result"
        mock_client.research.assert_called_once()

    @patch("polymarket_analyzer.clients.tavily_client.get_sync_tavily")
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_research_api_failure(self, mock_get, mock_tavily_fn, client):
        """Research API raises exception -> 500 response."""
        mock_get.return_value = {
            "_id": "abc",
            "status": "completed",
            "market_data": {"question": "Q?", "probability": 0.5, "end_date": ""},
        }
        mock_client = MagicMock()
        mock_client.research.side_effect = Exception("API key invalid")
        mock_tavily_fn.return_value = mock_client

        response = client.post("/api/analysis/abc/compare")

        assert response.status_code == 500
        assert "API key invalid" in response.json()["detail"]

    @patch("polymarket_analyzer.api.routes.create_analysis")
    def test_analyze_with_market_id(self, mock_create, client):
        """POST /analyze with market_id should be accepted."""
        mock_create.return_value = {"_id": "test456"}

        response = client.post(
            "/api/analyze",
            json={
                "url": "https://polymarket.com/event/test-event",
                "market_id": "market-abc-123",
            },
        )
        assert response.status_code == 200
        assert response.json()["status"] == "running"


# --- Event Markets tests ---


class TestEventMarkets:
    @patch("polymarket_analyzer.clients.polymarket.parse_all_markets")
    @patch("polymarket_analyzer.clients.polymarket.fetch_event")
    @patch("polymarket_analyzer.utils.helpers.extract_slug")
    def test_valid_url_returns_markets(self, mock_slug, mock_fetch, mock_parse, client):
        mock_slug.return_value = "test-event"
        mock_fetch.return_value = {"title": "Test Event", "markets": []}
        mock_parse.return_value = [
            {"market_id": "m1", "question": "Will X?", "probability": 0.65},
        ]

        response = client.get("/api/event/markets?url=https://polymarket.com/event/test-event")

        assert response.status_code == 200
        data = response.json()
        assert data["slug"] == "test-event"
        assert data["title"] == "Test Event"
        assert len(data["markets"]) == 1

    @patch("polymarket_analyzer.utils.helpers.extract_slug")
    def test_invalid_url_returns_400(self, mock_slug, client):
        mock_slug.return_value = None

        response = client.get("/api/event/markets?url=https://not-polymarket.com")

        assert response.status_code == 400
        assert "slug" in response.json()["detail"]

    @patch("polymarket_analyzer.clients.polymarket.fetch_event")
    @patch("polymarket_analyzer.utils.helpers.extract_slug")
    def test_event_not_found_returns_404(self, mock_slug, mock_fetch, client):
        mock_slug.return_value = "nonexistent-event"
        mock_fetch.return_value = None

        response = client.get("/api/event/markets?url=https://polymarket.com/event/nonexistent")

        assert response.status_code == 404


# --- API error handling ---


class TestApiErrorHandling:
    @patch("polymarket_analyzer.clients.tavily_client.get_sync_tavily")
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_compare_research_no_request_id(self, mock_get, mock_tavily_fn, client):
        """Research API returns response without request_id -> 500."""
        mock_get.return_value = {
            "_id": "abc",
            "status": "completed",
            "market_data": {"question": "Q?", "probability": 0.5, "end_date": ""},
        }
        mock_client = MagicMock()
        mock_client.research.return_value = {}  # No request_id
        mock_tavily_fn.return_value = mock_client

        response = client.post("/api/analysis/abc/compare")

        assert response.status_code == 500
        assert "request_id" in response.json()["detail"].lower() or "No request_id" in response.json()["detail"]

    @patch("polymarket_analyzer.clients.polymarket.fetch_event")
    @patch("polymarket_analyzer.utils.helpers.extract_slug")
    def test_event_markets_fetch_exception(self, mock_slug, mock_fetch, client):
        """fetch_event raises -> 502 response."""
        mock_slug.return_value = "test"
        mock_fetch.side_effect = Exception("Connection refused")

        response = client.get("/api/event/markets?url=https://polymarket.com/event/test")

        assert response.status_code == 502
        assert "Connection refused" in response.json()["detail"]


# --- API network resilience ---


class TestApiNetworkResilience:
    @patch("polymarket_analyzer.clients.polymarket.fetch_event")
    @patch("polymarket_analyzer.utils.helpers.extract_slug")
    def test_event_markets_polymarket_timeout(self, mock_slug, mock_fetch, client):
        """fetch_event raises timeout -> 502."""
        import httpx
        mock_slug.return_value = "test"
        mock_fetch.side_effect = httpx.TimeoutException("Connection timed out")

        response = client.get("/api/event/markets?url=https://polymarket.com/event/test")

        assert response.status_code == 502

    @patch("polymarket_analyzer.clients.polymarket.fetch_event")
    @patch("polymarket_analyzer.utils.helpers.extract_slug")
    def test_event_markets_polymarket_http_error(self, mock_slug, mock_fetch, client):
        """fetch_event raises HTTP error -> 502."""
        import httpx
        mock_slug.return_value = "test"
        mock_request = httpx.Request("GET", "https://gamma-api.polymarket.com/events")
        mock_response = httpx.Response(500, request=mock_request)
        mock_fetch.side_effect = httpx.HTTPStatusError("Server error", request=mock_request, response=mock_response)

        response = client.get("/api/event/markets?url=https://polymarket.com/event/test")

        assert response.status_code == 502


# --- LLM Judge tests ---


MOCK_JUDGE_JSON = (
    '{"dimensions": [{"name": "Factual Accuracy", "pipeline_score": 7, '
    '"research_score": 6, "explanation": "Pipeline better sourced"}], '
    '"pipeline_overall": 7, "research_overall": 6, '
    '"verdict": "Pipeline provides better analysis."}'
)


class TestJudgeEndpoint:
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_found(self, mock_get, client):
        mock_get.return_value = None
        response = client.post("/api/analysis/missing/judge")
        assert response.status_code == 404

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_no_research_result(self, mock_get, client):
        mock_get.return_value = {"_id": "abc", "tavily_research_result": None}
        response = client.post("/api/analysis/abc/judge")
        assert response.status_code == 400
        assert "Research API" in response.json()["detail"]

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_cached_result(self, mock_get, client):
        mock_get.return_value = {
            "_id": "abc",
            "tavily_research_result": "report",
            "llm_judge_result": {
                "pipeline_overall": 7,
                "research_overall": 6,
                "verdict": "Cached",
                "dimensions": [],
                "model": "gpt-4.1-mini",
                "time_ms": 2000,
            },
        }
        response = client.post("/api/analysis/abc/judge")
        assert response.status_code == 200
        assert response.json()["verdict"] == "Cached"

    @patch("polymarket_analyzer.api.routes.update_judge_result")
    @patch("polymarket_analyzer.clients.openai_client.get_openai")
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_successful_judge(self, mock_get, mock_openai_fn, mock_update, client):
        mock_get.return_value = {
            "_id": "abc",
            "status": "completed",
            "tavily_research_result": "Research report text",
            "llm_judge_result": None,
            "report": "Pipeline report text",
            "market_data": {"question": "Will X?", "probability": 0.65},
        }
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_JUDGE_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai_fn.return_value = mock_client

        response = client.post("/api/analysis/abc/judge")

        assert response.status_code == 200
        data = response.json()
        assert data["pipeline_overall"] == 7
        assert data["research_overall"] == 6
        assert data["model"] == "gpt-4.1-mini"
        assert "time_ms" in data
        mock_update.assert_called_once()

    @patch("polymarket_analyzer.api.routes.update_judge_result")
    @patch("polymarket_analyzer.clients.openai_client.get_openai")
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_force_bypasses_cache(self, mock_get, mock_openai_fn, mock_update, client):
        mock_get.return_value = {
            "_id": "abc",
            "status": "completed",
            "tavily_research_result": "Research report",
            "llm_judge_result": {"pipeline_overall": 5, "verdict": "Old"},
            "report": "Pipeline report",
            "market_data": {"question": "Q?", "probability": 0.5},
        }
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content=MOCK_JUDGE_JSON))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai_fn.return_value = mock_client

        response = client.post("/api/analysis/abc/judge?force=true")

        assert response.status_code == 200
        assert response.json()["pipeline_overall"] == 7  # New result, not cached 5
        mock_client.chat.completions.create.assert_called_once()

    @patch("polymarket_analyzer.clients.openai_client.get_openai")
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_llm_failure(self, mock_get, mock_openai_fn, client):
        mock_get.return_value = {
            "_id": "abc",
            "tavily_research_result": "Research report",
            "llm_judge_result": None,
            "report": "Pipeline report",
            "market_data": {"question": "Q?", "probability": 0.5},
        }
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("Model not found")
        mock_openai_fn.return_value = mock_client

        response = client.post("/api/analysis/abc/judge")

        assert response.status_code == 500
        assert "Model not found" in response.json()["detail"]
