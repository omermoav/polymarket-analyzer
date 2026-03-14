"""Per-agent execution logging to MongoDB."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from polymarket_analyzer.db.mongodb import get_agent_logs_collection

logger = logging.getLogger(__name__)


class PipelineLogger:
    """Logs per-agent execution details to the agent_logs collection.

    Each agent gets one document that is progressively updated
    as the agent executes (start → tavily calls → llm calls → complete/error).
    """

    def __init__(self, analysis_id: str):
        self.analysis_id = analysis_id
        self._collection = get_agent_logs_collection()

    def log_agent_start(self, agent_name: str) -> None:
        """Log that an agent has started execution."""
        doc = {
            "analysis_id": self.analysis_id,
            "agent_name": agent_name,
            "status": "started",
            "started_at": datetime.now(timezone.utc),
            "completed_at": None,
            "duration_ms": None,
            "output_summary": None,
            "tavily_calls": [],
            "llm_calls": [],
            "error": None,
            "metadata": {},
        }
        self._collection.insert_one(doc)

    def log_tavily_call(
        self,
        agent_name: str,
        method: str,
        query_or_url: str,
        response_time_ms: int = 0,
        credits: int = 0,
        result_count: int = 0,
        request_args: str = "",
        response_preview: str = "",
    ) -> None:
        """Append a Tavily API call record to the agent's log."""
        call = {
            "method": method,
            "query_or_url": query_or_url,
            "response_time_ms": response_time_ms,
            "credits": credits,
            "result_count": result_count,
            "request_args": request_args,
            "response_preview": response_preview,
            "timestamp": datetime.now(timezone.utc),
        }
        self._collection.update_one(
            {
                "analysis_id": self.analysis_id,
                "agent_name": agent_name,
            },
            {"$push": {"tavily_calls": call}},
        )

    def log_llm_call(
        self,
        agent_name: str,
        purpose: str,
        model: str = "",
        input_tokens: int = 0,
        output_tokens: int = 0,
        response_time_ms: int = 0,
        prompt: str = "",
        response_text: str = "",
    ) -> None:
        """Append an LLM call record to the agent's log."""
        call = {
            "purpose": purpose,
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "response_time_ms": response_time_ms,
            "prompt": prompt,
            "response_text": response_text,
            "timestamp": datetime.now(timezone.utc),
        }
        self._collection.update_one(
            {
                "analysis_id": self.analysis_id,
                "agent_name": agent_name,
            },
            {"$push": {"llm_calls": call}},
        )

    def log_agent_complete(
        self,
        agent_name: str,
        output_summary: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Mark an agent as completed with a summary."""
        now = datetime.now(timezone.utc)
        # Calculate duration from started_at
        doc = self._collection.find_one(
            {
                "analysis_id": self.analysis_id,
                "agent_name": agent_name,
            }
        )
        duration_ms = None
        if doc and doc.get("started_at"):
            started = doc["started_at"]
            # MongoDB returns naive datetimes; make tz-aware for subtraction
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            delta = now - started
            duration_ms = int(delta.total_seconds() * 1000)

        update: dict[str, Any] = {
            "status": "completed",
            "completed_at": now,
            "duration_ms": duration_ms,
            "output_summary": output_summary,
        }
        if metadata:
            update["metadata"] = metadata

        self._collection.update_one(
            {
                "analysis_id": self.analysis_id,
                "agent_name": agent_name,
            },
            {"$set": update},
        )

    def log_agent_error(self, agent_name: str, error: str) -> None:
        """Mark an agent as failed with an error message."""
        now = datetime.now(timezone.utc)
        doc = self._collection.find_one(
            {
                "analysis_id": self.analysis_id,
                "agent_name": agent_name,
            }
        )
        duration_ms = None
        if doc and doc.get("started_at"):
            started = doc["started_at"]
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            delta = now - started
            duration_ms = int(delta.total_seconds() * 1000)

        self._collection.update_one(
            {
                "analysis_id": self.analysis_id,
                "agent_name": agent_name,
            },
            {
                "$set": {
                    "status": "failed",
                    "completed_at": now,
                    "duration_ms": duration_ms,
                    "error": error,
                }
            },
        )

    def get_logs(self) -> list[dict]:
        """Get all agent logs for this analysis, sorted by start time."""
        cursor = self._collection.find(
            {"analysis_id": self.analysis_id}
        ).sort("started_at", 1)
        logs = []
        for doc in cursor:
            doc["_id"] = str(doc["_id"])
            logs.append(doc)
        return logs
