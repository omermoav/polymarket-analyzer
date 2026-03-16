"""WebSocket endpoint for real-time pipeline progress."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from polymarket_analyzer.db.mongodb import get_analysis
from polymarket_analyzer.db.pipeline_logger import PipelineLogger

logger = logging.getLogger(__name__)

ws_router = APIRouter()

# Agent execution order for progress tracking
AGENT_ORDER = [
    "market_data",
    "researcher",
    "deep_source",
    "analyst",
    "enrichment",
    "report_writer",
]


def _build_progress(analysis_id: str) -> dict:
    """Build a progress snapshot from the analysis document and agent logs."""
    doc = get_analysis(analysis_id)
    if not doc:
        return {"status": "not_found", "agents": {}}

    status = doc.get("status", "unknown")

    # Build agent status from logs
    pipeline_logger = PipelineLogger(analysis_id)
    logs = pipeline_logger.get_logs()

    agents = {}
    for agent_name in AGENT_ORDER:
        agent_log = next(
            (l for l in logs if l.get("agent_name") == agent_name), None
        )
        if agent_log:
            agents[agent_name] = {
                "status": agent_log.get("status", "unknown"),
                "duration_ms": agent_log.get("duration_ms"),
                "output_summary": agent_log.get("output_summary"),
                "error": agent_log.get("error"),
            }
        elif agent_name == "enrichment":
            # Enrichment is conditional — only include when it actually runs
            continue
        else:
            agents[agent_name] = {"status": "pending"}

    return {
        "status": status,
        "agents": agents,
        "execution_time_ms": doc.get("execution_time_ms"),
    }


@ws_router.websocket("/ws/analysis/{analysis_id}")
async def analysis_progress(websocket: WebSocket, analysis_id: str):
    """Stream real-time pipeline progress via WebSocket.

    Polls MongoDB every 1.5s and pushes updates until analysis is completed/failed.
    """
    await websocket.accept()

    try:
        last_status = None
        while True:
            progress = _build_progress(analysis_id)
            current_status = json.dumps(progress, default=str)

            # Only send if state changed
            if current_status != last_status:
                await websocket.send_json(progress)
                last_status = current_status

            # Stop polling when pipeline is done
            if progress["status"] in ("completed", "failed", "not_found"):
                break

            await asyncio.sleep(1.5)

        # Give client time to process the final message before closing
        await asyncio.sleep(1.0)

    except WebSocketDisconnect:
        logger.debug(f"WebSocket disconnected for analysis {analysis_id}")
    except Exception as e:
        logger.warning(f"WebSocket error for {analysis_id}: {e}")
        try:
            await websocket.close()
        except Exception:
            pass
