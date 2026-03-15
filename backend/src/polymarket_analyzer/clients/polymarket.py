"""Polymarket API client for fetching market data.

Uses the Gamma API (public, no auth required) and CLOB API for market data.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

GAMMA_API_BASE = "https://gamma-api.polymarket.com"


async def fetch_event(slug: str) -> dict[str, Any] | None:
    """Fetch event data from Polymarket Gamma API by slug.

    Returns the first event matching the slug, or None if not found.
    """
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(
            f"{GAMMA_API_BASE}/events",
            params={"slug": slug},
        )
        response.raise_for_status()
        events = response.json()

    if not events:
        return None

    return events[0] if isinstance(events, list) else events


def _parse_markets_list(event: dict[str, Any]) -> list[dict]:
    """Parse the markets array from an event, handling JSON-encoded strings."""
    markets = event.get("markets", [])
    if isinstance(markets, str):
        markets = json.loads(markets)
    return markets


def _parse_single_market(market: dict, event: dict[str, Any]) -> dict[str, Any]:
    """Parse a single market dict into normalized market data."""
    outcomes = market.get("outcomes", [])
    if isinstance(outcomes, str):
        outcomes = json.loads(outcomes)

    outcome_prices = market.get("outcomePrices", [])
    if isinstance(outcome_prices, str):
        outcome_prices = json.loads(outcome_prices)

    probability = float(outcome_prices[0]) if outcome_prices else 0.0

    return {
        "question": market.get("question", event.get("title", "")),
        "description": event.get("description", market.get("description", "")),
        "outcomes": outcomes,
        "probability": probability,
        "volume": float(market.get("volume", 0)),
        "end_date": market.get("endDate", event.get("endDate", "")),
        "resolution_source_url": market.get("resolutionSource", ""),
        "polymarket_url": f"https://polymarket.com/event/{event.get('slug', '')}",
        "market_id": market.get("id", ""),
        "condition_id": market.get("conditionId", ""),
    }


def _is_active_market(market: dict) -> bool:
    """Return True only for markets the Polymarket UI considers live.

    The Gamma API ``active`` field is the authoritative signal:
    - ``active=True``  → real, tradeable market shown in the UI
    - ``active=False`` → placeholder slot ("Person B", "team A", "another
      outcome", …) or otherwise hidden market

    The ``closed`` field indicates a resolved/settled market.  We keep
    only markets that are active AND not closed.
    """
    return bool(market.get("active")) and not bool(market.get("closed"))


def parse_all_markets(event: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a summary of every *live* market in an event for the selection UI.

    Uses the Gamma API ``active`` / ``closed`` fields to match the
    Polymarket UI exactly — only markets with ``active=True`` and
    ``closed=False`` are included.

    Each item contains: market_id, question, probability, volume, outcomes, end_date.
    """
    markets = _parse_markets_list(event)
    summaries: list[dict[str, Any]] = []

    for m in markets:
        if not _is_active_market(m):
            continue

        outcomes = m.get("outcomes", [])
        if isinstance(outcomes, str):
            outcomes = json.loads(outcomes)

        outcome_prices = m.get("outcomePrices", [])
        if isinstance(outcome_prices, str):
            outcome_prices = json.loads(outcome_prices)

        probability = float(outcome_prices[0]) if outcome_prices else 0.0

        summaries.append({
            "market_id": m.get("id", ""),
            "question": m.get("question", ""),
            "probability": probability,
            "volume": float(m.get("volume", 0)),
            "outcomes": outcomes,
            "end_date": m.get("endDate", event.get("endDate", "")),
        })

    return summaries


def parse_market_data(
    event: dict[str, Any], market_id: str | None = None
) -> dict[str, Any]:
    """Extract normalized market data from a Gamma API event response.

    If *market_id* is provided, selects the matching market; otherwise
    falls back to the first market in the event.
    """
    markets = _parse_markets_list(event)

    # Select market by id or fall back to first
    market: dict = {}
    if market_id:
        for m in markets:
            if m.get("id") == market_id:
                market = m
                break
    if not market:
        market = markets[0] if markets else {}

    return _parse_single_market(market, event)
