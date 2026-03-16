"""Tests for MongoDB CRUD and PipelineLogger with mock collections."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from polymarket_analyzer.db.mongodb import (
    complete_analysis,
    create_analysis,
    fail_analysis,
    get_analysis,
    get_or_create_user,
    list_analyses,
    update_judge_result,
    update_research_comparison,
)
from polymarket_analyzer.db.pipeline_logger import PipelineLogger


# --- User CRUD Tests ---


class TestGetOrCreateUser:
    @patch("polymarket_analyzer.db.mongodb.get_users_collection")
    def test_creates_new_user(self, mock_coll):
        mock_collection = MagicMock()
        mock_collection.find_one.return_value = None
        mock_coll.return_value = mock_collection

        user = get_or_create_user("new@example.com")

        assert user["email"] == "new@example.com"
        assert user["created_at"] is not None
        assert user["last_login"] is not None
        mock_collection.insert_one.assert_called_once()

    @patch("polymarket_analyzer.db.mongodb.get_users_collection")
    def test_returns_existing_user(self, mock_coll):
        mock_collection = MagicMock()
        existing = {
            "email": "existing@example.com",
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "last_login": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
        mock_collection.find_one.return_value = existing
        mock_coll.return_value = mock_collection

        user = get_or_create_user("existing@example.com")

        assert user["email"] == "existing@example.com"
        mock_collection.insert_one.assert_not_called()
        mock_collection.update_one.assert_called_once()
        # Verify last_login was updated
        update_args = mock_collection.update_one.call_args[0]
        assert update_args[0] == {"email": "existing@example.com"}
        assert "last_login" in update_args[1]["$set"]


# --- MongoDB CRUD Tests ---


class TestCreateAnalysis:
    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_creates_document(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        doc = create_analysis("https://polymarket.com/event/test", "abc123")
        assert doc["_id"] == "abc123"
        assert doc["polymarket_url"] == "https://polymarket.com/event/test"
        assert doc["status"] == "running"
        assert doc["created_at"] is not None
        assert doc["articles"] == []
        assert doc["user_email"] == ""
        mock_collection.insert_one.assert_called_once()

    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_creates_document_with_user_email(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        doc = create_analysis("https://polymarket.com/event/test", "abc123", user_email="user@example.com")
        assert doc["user_email"] == "user@example.com"
        mock_collection.insert_one.assert_called_once()


class TestCompleteAnalysis:
    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_updates_with_results(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        result = {
            "slug": "test",
            "market_data": {"question": "Q"},
            "articles": [{"title": "A"}],
            "assessment": {"probability": 0.7},
            "report": "# Report",
            "errors": [],
            "tavily_usage": [],
        }
        complete_analysis("abc123", result, 5000)

        mock_collection.update_one.assert_called_once()
        call_args = mock_collection.update_one.call_args
        assert call_args[0][0] == {"_id": "abc123"}
        update = call_args[0][1]["$set"]
        assert update["status"] == "completed"
        assert update["execution_time_ms"] == 5000
        assert update["slug"] == "test"
        assert update["report"] == "# Report"


class TestFailAnalysis:
    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_marks_failed(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        fail_analysis("abc123", "Pipeline crashed")

        mock_collection.update_one.assert_called_once()
        call_args = mock_collection.update_one.call_args
        assert call_args[0][0] == {"_id": "abc123"}
        update = call_args[0][1]
        assert update["$set"]["status"] == "failed"
        assert update["$push"]["errors"] == "Pipeline crashed"


class TestGetAnalysis:
    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_returns_document(self, mock_coll):
        mock_collection = MagicMock()
        mock_collection.find_one.return_value = {"_id": "abc", "status": "completed"}
        mock_coll.return_value = mock_collection

        result = get_analysis("abc")
        assert result["_id"] == "abc"
        mock_collection.find_one.assert_called_once_with({"_id": "abc"})

    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_returns_none_when_missing(self, mock_coll):
        mock_collection = MagicMock()
        mock_collection.find_one.return_value = None
        mock_coll.return_value = mock_collection

        result = get_analysis("missing")
        assert result is None


class TestListAnalyses:
    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_returns_sorted_list(self, mock_coll):
        mock_collection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = mock_cursor
        mock_cursor.skip.return_value = mock_cursor
        mock_cursor.limit.return_value = mock_cursor
        mock_cursor.__iter__ = lambda self: iter([
            {"_id": "a1", "status": "completed"},
            {"_id": "a2", "status": "running"},
        ])
        mock_collection.find.return_value = mock_cursor
        mock_coll.return_value = mock_collection

        result = list_analyses(limit=10, skip=0)
        assert len(result) == 2
        mock_cursor.sort.assert_called_once_with("created_at", -1)
        mock_cursor.skip.assert_called_once_with(0)
        mock_cursor.limit.assert_called_once_with(10)
        # No user_email → empty query
        mock_collection.find.assert_called_once_with(
            {}, {"report": 0, "polymarket_page_content": 0}
        )

    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_filters_by_user_email(self, mock_coll):
        mock_collection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = mock_cursor
        mock_cursor.skip.return_value = mock_cursor
        mock_cursor.limit.return_value = mock_cursor
        mock_cursor.__iter__ = lambda self: iter([])
        mock_collection.find.return_value = mock_cursor
        mock_coll.return_value = mock_collection

        list_analyses(limit=20, skip=0, user_email="user@example.com")

        mock_collection.find.assert_called_once_with(
            {"user_email": "user@example.com"},
            {"report": 0, "polymarket_page_content": 0},
        )


class TestUpdateResearchComparison:
    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_updates_research_fields(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        update_research_comparison(
            "abc123",
            "Research result text",
            [{"url": "https://source.com", "title": "Source"}],
            10000,
        )

        mock_collection.update_one.assert_called_once()
        call_args = mock_collection.update_one.call_args
        update = call_args[0][1]["$set"]
        assert update["tavily_research_result"] == "Research result text"
        assert len(update["tavily_research_sources"]) == 1
        assert update["tavily_research_time_ms"] == 10000


class TestUpdateJudgeResult:
    @patch("polymarket_analyzer.db.mongodb.get_analyses_collection")
    def test_updates_judge_fields(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        judge_result = {
            "dimensions": [
                {"name": "Factual Accuracy", "pipeline_score": 7, "research_score": 6, "explanation": "..."},
            ],
            "pipeline_overall": 7,
            "research_overall": 6,
            "verdict": "Pipeline is better.",
            "model": "gpt-4.1-mini",
            "time_ms": 3000,
        }
        update_judge_result("abc123", judge_result)

        mock_collection.update_one.assert_called_once()
        call_args = mock_collection.update_one.call_args
        assert call_args[0][0] == {"_id": "abc123"}
        update = call_args[0][1]["$set"]
        assert update["llm_judge_result"]["pipeline_overall"] == 7
        assert update["llm_judge_result"]["model"] == "gpt-4.1-mini"


# --- PipelineLogger Tests ---


class TestPipelineLogger:
    @patch("polymarket_analyzer.db.pipeline_logger.get_agent_logs_collection")
    def test_log_agent_start(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        pl = PipelineLogger("analysis-1")
        pl.log_agent_start("market_data")

        mock_collection.insert_one.assert_called_once()
        doc = mock_collection.insert_one.call_args[0][0]
        assert doc["analysis_id"] == "analysis-1"
        assert doc["agent_name"] == "market_data"
        assert doc["status"] == "started"

    @patch("polymarket_analyzer.db.pipeline_logger.get_agent_logs_collection")
    def test_log_tavily_call(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        pl = PipelineLogger("analysis-1")
        pl.log_tavily_call(
            "researcher", "search", "query about X", 1500, 2, 10
        )

        mock_collection.update_one.assert_called_once()
        call_args = mock_collection.update_one.call_args
        assert call_args[0][0] == {
            "analysis_id": "analysis-1",
            "agent_name": "researcher",
        }
        pushed = call_args[0][1]["$push"]["tavily_calls"]
        assert pushed["method"] == "search"
        assert pushed["credits"] == 2
        assert pushed["result_count"] == 10

    @patch("polymarket_analyzer.db.pipeline_logger.get_agent_logs_collection")
    def test_log_llm_call(self, mock_coll):
        mock_collection = MagicMock()
        mock_coll.return_value = mock_collection

        pl = PipelineLogger("analysis-1")
        pl.log_llm_call(
            "market_data", "classification", "gpt-4o-mini", 500, 200, 800
        )

        mock_collection.update_one.assert_called_once()
        pushed = mock_collection.update_one.call_args[0][1]["$push"]["llm_calls"]
        assert pushed["purpose"] == "classification"
        assert pushed["model"] == "gpt-4o-mini"
        assert pushed["input_tokens"] == 500

    @patch("polymarket_analyzer.db.pipeline_logger.get_agent_logs_collection")
    def test_log_agent_complete(self, mock_coll):
        mock_collection = MagicMock()
        mock_collection.find_one.return_value = {
            "started_at": datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc),
        }
        mock_coll.return_value = mock_collection

        pl = PipelineLogger("analysis-1")
        pl.log_agent_complete(
            "market_data",
            "Found 3 outcomes, classified as politics",
            {"category": "politics"},
        )

        mock_collection.update_one.assert_called_once()
        update = mock_collection.update_one.call_args[0][1]["$set"]
        assert update["status"] == "completed"
        assert update["output_summary"] == "Found 3 outcomes, classified as politics"
        assert update["metadata"]["category"] == "politics"
        assert update["duration_ms"] is not None

    @patch("polymarket_analyzer.db.pipeline_logger.get_agent_logs_collection")
    def test_log_agent_complete_naive_datetime(self, mock_coll):
        """MongoDB returns naive datetimes; duration calc must handle them."""
        mock_collection = MagicMock()
        # Simulate MongoDB returning a naive datetime (no tzinfo)
        mock_collection.find_one.return_value = {
            "started_at": datetime(2026, 3, 13, 10, 0, 0),  # naive
        }
        mock_coll.return_value = mock_collection

        pl = PipelineLogger("analysis-1")
        pl.log_agent_complete("market_data", "Done")

        update = mock_collection.update_one.call_args[0][1]["$set"]
        assert update["status"] == "completed"
        assert update["duration_ms"] is not None
        assert update["duration_ms"] >= 0

    @patch("polymarket_analyzer.db.pipeline_logger.get_agent_logs_collection")
    def test_log_agent_error(self, mock_coll):
        mock_collection = MagicMock()
        mock_collection.find_one.return_value = {
            "started_at": datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc),
        }
        mock_coll.return_value = mock_collection

        pl = PipelineLogger("analysis-1")
        pl.log_agent_error("researcher", "Tavily API timeout")

        update = mock_collection.update_one.call_args[0][1]["$set"]
        assert update["status"] == "failed"
        assert update["error"] == "Tavily API timeout"

    @patch("polymarket_analyzer.db.pipeline_logger.get_agent_logs_collection")
    def test_log_agent_error_naive_datetime(self, mock_coll):
        """MongoDB returns naive datetimes; error duration calc must handle them."""
        mock_collection = MagicMock()
        mock_collection.find_one.return_value = {
            "started_at": datetime(2026, 3, 13, 10, 0, 0),  # naive
        }
        mock_coll.return_value = mock_collection

        pl = PipelineLogger("analysis-1")
        pl.log_agent_error("researcher", "API timeout")

        update = mock_collection.update_one.call_args[0][1]["$set"]
        assert update["status"] == "failed"
        assert update["error"] == "API timeout"
        assert update["duration_ms"] is not None
        assert update["duration_ms"] >= 0

    @patch("polymarket_analyzer.db.pipeline_logger.get_agent_logs_collection")
    def test_get_logs(self, mock_coll):
        mock_collection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = mock_cursor
        mock_cursor.__iter__ = lambda self: iter([
            {"_id": MagicMock(__str__=lambda self: "id1"), "agent_name": "market_data"},
            {"_id": MagicMock(__str__=lambda self: "id2"), "agent_name": "researcher"},
        ])
        mock_collection.find.return_value = mock_cursor
        mock_coll.return_value = mock_collection

        pl = PipelineLogger("analysis-1")
        logs = pl.get_logs()

        assert len(logs) == 2
        mock_collection.find.assert_called_once_with(
            {"analysis_id": "analysis-1"}
        )
        mock_cursor.sort.assert_called_once_with("started_at", 1)
