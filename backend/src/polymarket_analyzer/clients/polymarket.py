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


def parse_market_data(event: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized market data from a Gamma API event response.

    Handles JSON-encoded fields that Polymarket sometimes returns as strings.
    """
    markets = event.get("markets", [])

    # Parse JSON-encoded fields if needed
    if isinstance(markets, str):
        markets = json.loads(markets)

    # Use the first market (most events have one primary market)
    market = markets[0] if markets else {}

    # Parse outcomes and prices
    outcomes = market.get("outcomes", [])
    if isinstance(outcomes, str):
        outcomes = json.loads(outcomes)

    outcome_prices = market.get("outcomePrices", [])
    if isinstance(outcome_prices, str):
        outcome_prices = json.loads(outcome_prices)

    # Primary probability is the price of the first outcome ("Yes")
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
