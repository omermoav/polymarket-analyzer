"""MongoDB connection and CRUD helpers using pymongo."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from polymarket_analyzer.config import get_settings

logger = logging.getLogger(__name__)

_client: MongoClient | None = None
_db: Database | None = None


def get_db() -> Database:
    """Get the MongoDB database instance. Creates connection if needed."""
    global _client, _db
    if _db is None:
        settings = get_settings()
        _client = MongoClient(settings.mongodb_uri)
        _db = _client[settings.mongodb_database]
        logger.info(f"Connected to MongoDB: {settings.mongodb_database}")
    return _db


def close_db() -> None:
    """Close the MongoDB connection."""
    global _client, _db
    if _client is not None:
        _client.close()
        _client = None
        _db = None
        logger.info("MongoDB connection closed")


def get_analyses_collection() -> Collection:
    """Get the analyses collection."""
    return get_db()["analyses"]


def get_agent_logs_collection() -> Collection:
    """Get the agent_logs collection."""
    return get_db()["agent_logs"]


def get_users_collection() -> Collection:
    """Get the users collection."""
    return get_db()["users"]


# --- CRUD Operations ---


def get_or_create_user(email: str) -> dict:
    """Get existing user or create a new one. Returns user document."""
    users = get_users_collection()
    user = users.find_one({"email": email})
    if user:
        users.update_one(
            {"email": email},
            {"$set": {"last_login": datetime.now(timezone.utc)}},
        )
        user["last_login"] = datetime.now(timezone.utc)
        return user

    doc = {
        "email": email,
        "created_at": datetime.now(timezone.utc),
        "last_login": datetime.now(timezone.utc),
    }
    users.insert_one(doc)
    return doc


def create_analysis(polymarket_url: str, analysis_id: str, user_email: str = "") -> dict:
    """Create a new analysis document. Returns the created document."""
    doc = {
        "_id": analysis_id,
        "polymarket_url": polymarket_url,
        "user_email": user_email,
        "status": "running",
        "created_at": datetime.now(timezone.utc),
        "completed_at": None,
        "execution_time_ms": None,
        # Agent outputs (populated as pipeline runs)
        "slug": None,
        "market_data": None,
        "classification": None,
        "articles": [],
        "deep_sources": [],
        "cross_platform": [],
        "evidence_inventory": None,
        "assessment": None,
        "report": None,
        "sources": None,
        # Metadata
        "errors": [],
        "tavily_usage": [],
        "llm_usage": [],
        # Research API comparison (populated separately)
        "tavily_research_result": None,
        "tavily_research_sources": None,
        "tavily_research_time_ms": None,
        # LLM judge comparison (populated separately)
        "llm_judge_result": None,
    }
    get_analyses_collection().insert_one(doc)
    return doc


def complete_analysis(
    analysis_id: str, result: dict, execution_time_ms: int
) -> None:
    """Mark an analysis as completed with results."""
    update = {
        "$set": {
            "status": "completed",
            "completed_at": datetime.now(timezone.utc),
            "execution_time_ms": execution_time_ms,
            "slug": result.get("slug"),
            "market_data": result.get("market_data"),
            "classification": result.get("classification"),
            "articles": result.get("articles", []),
            "deep_sources": result.get("deep_sources", []),
            "cross_platform": result.get("cross_platform", []),
            "evidence_inventory": result.get("evidence_inventory"),
            "assessment": result.get("assessment"),
            "report": result.get("report"),
            "sources": result.get("sources"),
            "errors": result.get("errors", []),
            "tavily_usage": result.get("tavily_usage", []),
            "llm_usage": result.get("llm_usage", []),
        }
    }
    get_analyses_collection().update_one({"_id": analysis_id}, update)


def fail_analysis(analysis_id: str, error: str) -> None:
    """Mark an analysis as failed."""
    get_analyses_collection().update_one(
        {"_id": analysis_id},
        {
            "$set": {
                "status": "failed",
                "completed_at": datetime.now(timezone.utc),
            },
            "$push": {"errors": error},
        },
    )


def get_analysis(analysis_id: str) -> dict | None:
    """Fetch a single analysis by ID."""
    return get_analyses_collection().find_one({"_id": analysis_id})


def list_analyses(limit: int = 20, skip: int = 0, user_email: str = "") -> list[dict]:
    """List analyses sorted by creation date (newest first), optionally filtered by user."""
    query: dict[str, Any] = {}
    if user_email:
        query["user_email"] = user_email
    cursor = (
        get_analyses_collection()
        .find(query, {"report": 0, "polymarket_page_content": 0})
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
    )
    return list(cursor)


def update_judge_result(analysis_id: str, judge_result: dict) -> None:
    """Update analysis with LLM judge comparison result."""
    get_analyses_collection().update_one(
        {"_id": analysis_id},
        {"$set": {"llm_judge_result": judge_result}},
    )


def update_research_comparison(
    analysis_id: str,
    research_result: str | None,
    research_sources: list[dict] | None,
    research_time_ms: int | None,
) -> None:
    """Update analysis with Tavily Research API comparison data."""
    get_analyses_collection().update_one(
        {"_id": analysis_id},
        {
            "$set": {
                "tavily_research_result": research_result,
                "tavily_research_sources": research_sources,
                "tavily_research_time_ms": research_time_ms,
            }
        },
    )
