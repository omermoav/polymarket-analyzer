"""Tests for FastAPI routes with mocked MongoDB."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    """Create a TestClient with mocked MongoDB."""
    with patch("polymarket_analyzer.db.mongodb.get_db") as mock_db, \
         patch("polymarket_analyzer.config.get_settings") as mock_settings:
        mock_settings.return_value = MagicMock(
            tavily_api_key="test",
            openai_api_key="test",
            mongodb_uri="mongodb://localhost:27017",
            mongodb_database="test_db",
            openai_model="gpt-4o-mini",
            host="0.0.0.0",
            port=8000,
            cors_origins=["http://localhost:5173"],
            max_articles=15,
            max_deep_sources=15,
            tavily_timeout=60.0,
            min_relevance_score=0.5,
        )

        from polymarket_analyzer.api.app import create_app
        app = create_app()
        yield TestClient(app)


class TestPostAnalyze:
    @patch("polymarket_analyzer.api.routes.create_analysis")
    def test_valid_url(self, mock_create, client):
        mock_create.return_value = {"_id": "test123"}

        response = client.post(
            "/analyze",
            json={"url": "https://polymarket.com/event/test-event"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "analysis_id" in data
        assert data["status"] == "running"

    def test_invalid_url(self, client):
        response = client.post(
            "/analyze",
            json={"url": "https://google.com"},
        )
        assert response.status_code == 400
        assert "Polymarket event URL" in response.json()["detail"]

    def test_missing_url(self, client):
        response = client.post("/analyze", json={})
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
        response = client.get("/analysis/abc123")
        assert response.status_code == 200
        assert response.json()["_id"] == "abc123"

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_found(self, mock_get, client):
        mock_get.return_value = None
        response = client.get("/analysis/nonexistent")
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
        response = client.get("/analyses")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["_id"] == "a1"

    @patch("polymarket_analyzer.api.routes.list_analyses")
    def test_pagination(self, mock_list, client):
        mock_list.return_value = []
        response = client.get("/analyses?limit=5&skip=10")
        assert response.status_code == 200
        mock_list.assert_called_once_with(limit=5, skip=10)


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

        response = client.get("/analysis/abc/logs")
        assert response.status_code == 200
        data = response.json()
        assert data["analysis_id"] == "abc"
        assert len(data["logs"]) == 1

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_found(self, mock_get, client):
        mock_get.return_value = None
        response = client.get("/analysis/missing/logs")
        assert response.status_code == 404


class TestCompareEndpoint:
    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_found(self, mock_get, client):
        mock_get.return_value = None
        response = client.post("/analysis/missing/compare")
        assert response.status_code == 404

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_not_completed(self, mock_get, client):
        mock_get.return_value = {"_id": "abc", "status": "running"}
        response = client.post("/analysis/abc/compare")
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
        response = client.post("/analysis/abc/compare")
        assert response.status_code == 200
        assert response.json()["status"] == "already_completed"
