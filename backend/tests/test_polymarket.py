"""Tests for the Polymarket API client (parse_all_markets, parse_market_data)."""

from __future__ import annotations

import json

from polymarket_analyzer.clients.polymarket import (
    _is_active_market,
    parse_all_markets,
    parse_market_data,
)


# --- Fixtures ---

MOCK_SINGLE_MARKET_EVENT = {
    "slug": "will-it-rain",
    "title": "Will it rain tomorrow?",
    "description": "Weather market",
    "endDate": "2025-01-01",
    "markets": [
        {
            "id": "m-001",
            "question": "Will it rain tomorrow in NYC?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.60", "0.40"]),
            "volume": "250000",
            "endDate": "2025-01-01",
            "resolutionSource": "https://weather.gov",
            "conditionId": "cond-001",
            "active": True,
            "closed": False,
        }
    ],
}

MOCK_MULTI_MARKET_EVENT = {
    "slug": "presidential-election-2024",
    "title": "2024 Presidential Election",
    "description": "Who will win?",
    "endDate": "2024-11-05",
    "markets": [
        {
            "id": "m-100",
            "question": "Will candidate A win?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.55", "0.45"]),
            "volume": "5000000",
            "endDate": "2024-11-05",
            "resolutionSource": "https://apnews.com/election",
            "conditionId": "cond-100",
            "active": True,
            "closed": False,
        },
        {
            "id": "m-200",
            "question": "Will candidate B win?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.40", "0.60"]),
            "volume": "3000000",
            "endDate": "2024-11-05",
            "resolutionSource": "https://apnews.com/election",
            "conditionId": "cond-200",
            "active": True,
            "closed": False,
        },
        {
            "id": "m-300",
            "question": "Will candidate C win?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.05", "0.95"]),
            "volume": "100000",
            "endDate": "2024-11-05",
            "resolutionSource": "",
            "conditionId": "cond-300",
            "active": True,
            "closed": False,
        },
    ],
}

MOCK_EVENT_STRING_MARKETS = {
    "slug": "test-event",
    "title": "Test",
    "markets": json.dumps([
        {
            "id": "m-str",
            "question": "Test question?",
            "outcomes": ["Yes", "No"],
            "outcomePrices": ["0.70", "0.30"],
            "volume": "1000",
            "active": True,
            "closed": False,
        }
    ]),
}

MOCK_EVENT_EMPTY_MARKETS = {
    "slug": "empty-event",
    "title": "Empty",
    "markets": [],
}

# Simulates the Fed Chair event: real markets + placeholder slots (active=False)
MOCK_EVENT_WITH_PLACEHOLDERS = {
    "slug": "fed-chair",
    "title": "Who will be confirmed as Fed Chair?",
    "endDate": "2026-10-31",
    "markets": [
        {
            "id": "m-real-1",
            "question": "Will Kevin Warsh be confirmed as Fed Chair?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.95", "0.05"]),
            "volume": "1628126",
            "active": True,
            "closed": False,
        },
        {
            "id": "m-real-2",
            "question": "Will Judy Shelton be confirmed as Fed Chair?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.02", "0.98"]),
            "volume": "3731884",
            "active": True,
            "closed": False,
        },
        {
            "id": "m-another-outcome",
            "question": "Will another outcome occur?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.00", "1.00"]),
            "volume": "0",
            "active": False,
            "closed": False,
        },
        {
            "id": "m-placeholder-b",
            "question": "Will Person B be confirmed as Fed Chair?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.00", "1.00"]),
            "volume": "0",
            "active": False,
            "closed": False,
        },
        {
            "id": "m-placeholder-c",
            "question": "Will Person C be confirmed as Fed Chair?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.00", "1.00"]),
            "volume": "0",
            "active": False,
            "closed": False,
        },
        {
            "id": "m-placeholder-d",
            "question": "Will Person D be confirmed as Fed Chair?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.00", "1.00"]),
            "volume": "0",
            "active": False,
            "closed": False,
        },
    ],
}

# Simulates the WBC event: active markets + resolved (closed) + inactive placeholders
MOCK_EVENT_WITH_RESOLVED = {
    "slug": "wbc-winner-2026",
    "title": "WBC Winner 2026",
    "endDate": "2026-03-17",
    "markets": [
        {
            "id": "m-usa",
            "question": "Will USA win the 2026 World Baseball Classic?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.37", "0.63"]),
            "volume": "352000",
            "active": True,
            "closed": False,
        },
        {
            "id": "m-japan",
            "question": "Will Japan win the 2026 World Baseball Classic?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.19", "0.81"]),
            "volume": "612000",
            "active": True,
            "closed": False,
        },
        {
            "id": "m-canada",
            "question": "Will Canada win the 2026 World Baseball Classic?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.00", "1.00"]),
            "volume": "347567",
            "active": True,
            "closed": True,
        },
        {
            "id": "m-colombia",
            "question": "Will Colombia win the 2026 World Baseball Classic?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.00", "1.00"]),
            "volume": "0",
            "active": True,
            "closed": True,
        },
        {
            "id": "m-another-team",
            "question": "Will another team win the 2026 World Baseball Classic?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.00", "1.00"]),
            "volume": "0",
            "active": False,
            "closed": False,
        },
        {
            "id": "m-team-a",
            "question": "Will team A win the 2026 World Baseball Classic?",
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.00", "1.00"]),
            "volume": "0",
            "active": False,
            "closed": False,
        },
    ],
}


# --- _is_active_market ---


class TestIsActiveMarket:
    def test_active_open_market(self):
        assert _is_active_market({"active": True, "closed": False})

    def test_inactive_market(self):
        """Placeholder slots have active=False — should not be considered active."""
        assert not _is_active_market({"active": False, "closed": False})

    def test_closed_market(self):
        """Resolved markets (closed=True) are excluded even if active=True."""
        assert not _is_active_market({"active": True, "closed": True})

    def test_inactive_and_closed(self):
        assert not _is_active_market({"active": False, "closed": True})

    def test_missing_active_field(self):
        """Markets without an active field are treated as inactive."""
        assert not _is_active_market({"closed": False})

    def test_missing_closed_field(self):
        """Markets without a closed field are treated as not closed."""
        assert _is_active_market({"active": True})

    def test_missing_both_fields(self):
        """Markets missing both fields are treated as inactive."""
        assert not _is_active_market({})

    def test_none_values(self):
        assert not _is_active_market({"active": None, "closed": None})


# --- parse_all_markets ---


class TestParseAllMarkets:
    def test_single_market(self):
        result = parse_all_markets(MOCK_SINGLE_MARKET_EVENT)
        assert len(result) == 1
        m = result[0]
        assert m["market_id"] == "m-001"
        assert m["question"] == "Will it rain tomorrow in NYC?"
        assert m["probability"] == 0.60
        assert m["volume"] == 250000.0
        assert m["outcomes"] == ["Yes", "No"]
        assert m["end_date"] == "2025-01-01"

    def test_multi_market(self):
        result = parse_all_markets(MOCK_MULTI_MARKET_EVENT)
        assert len(result) == 3
        assert result[0]["market_id"] == "m-100"
        assert result[1]["market_id"] == "m-200"
        assert result[2]["market_id"] == "m-300"
        assert result[0]["probability"] == 0.55
        assert result[1]["probability"] == 0.40
        assert result[2]["probability"] == 0.05

    def test_string_encoded_markets(self):
        result = parse_all_markets(MOCK_EVENT_STRING_MARKETS)
        assert len(result) == 1
        assert result[0]["market_id"] == "m-str"
        assert result[0]["probability"] == 0.70

    def test_empty_markets(self):
        result = parse_all_markets(MOCK_EVENT_EMPTY_MARKETS)
        assert result == []

    def test_volume_formatting(self):
        result = parse_all_markets(MOCK_MULTI_MARKET_EVENT)
        assert result[0]["volume"] == 5000000.0
        assert result[2]["volume"] == 100000.0

    def test_filters_placeholder_markets(self):
        """Placeholder markets (active=False) should be excluded."""
        result = parse_all_markets(MOCK_EVENT_WITH_PLACEHOLDERS)
        # Only the 2 real (active=True) markets survive
        assert len(result) == 2
        ids = [m["market_id"] for m in result]
        assert "m-real-1" in ids
        assert "m-real-2" in ids
        assert "m-another-outcome" not in ids
        assert "m-placeholder-b" not in ids
        assert "m-placeholder-c" not in ids
        assert "m-placeholder-d" not in ids

    def test_filters_resolved_markets(self):
        """Resolved (closed=True) and inactive (active=False) markets excluded."""
        result = parse_all_markets(MOCK_EVENT_WITH_RESOLVED)
        ids = [m["market_id"] for m in result]
        # USA and Japan are active + not closed — kept
        assert "m-usa" in ids
        assert "m-japan" in ids
        # Canada and Colombia are closed — filtered out
        assert "m-canada" not in ids
        assert "m-colombia" not in ids
        # "another team" and "team A" are inactive — filtered out
        assert "m-another-team" not in ids
        assert "m-team-a" not in ids
        assert len(result) == 2


# --- parse_market_data ---


class TestParseMarketData:
    def test_default_picks_first(self):
        result = parse_market_data(MOCK_MULTI_MARKET_EVENT)
        assert result["question"] == "Will candidate A win?"
        assert result["market_id"] == "m-100"
        assert result["probability"] == 0.55

    def test_select_by_market_id(self):
        result = parse_market_data(MOCK_MULTI_MARKET_EVENT, market_id="m-200")
        assert result["question"] == "Will candidate B win?"
        assert result["market_id"] == "m-200"
        assert result["probability"] == 0.40

    def test_select_third_market(self):
        result = parse_market_data(MOCK_MULTI_MARKET_EVENT, market_id="m-300")
        assert result["question"] == "Will candidate C win?"
        assert result["probability"] == 0.05

    def test_nonexistent_market_id_falls_back(self):
        result = parse_market_data(MOCK_MULTI_MARKET_EVENT, market_id="m-999")
        # Falls back to first market
        assert result["market_id"] == "m-100"

    def test_none_market_id(self):
        result = parse_market_data(MOCK_MULTI_MARKET_EVENT, market_id=None)
        assert result["market_id"] == "m-100"

    def test_single_market_event(self):
        result = parse_market_data(MOCK_SINGLE_MARKET_EVENT)
        assert result["question"] == "Will it rain tomorrow in NYC?"
        assert result["resolution_source_url"] == "https://weather.gov"
        assert result["polymarket_url"] == "https://polymarket.com/event/will-it-rain"

    def test_empty_markets_event(self):
        result = parse_market_data(MOCK_EVENT_EMPTY_MARKETS)
        assert result["question"] == "Empty"  # Falls back to event title
        assert result["market_id"] == ""

    def test_string_encoded_markets(self):
        result = parse_market_data(MOCK_EVENT_STRING_MARKETS)
        assert result["market_id"] == "m-str"
        assert result["probability"] == 0.70
