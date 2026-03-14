"""Tests for the Report Writer agent with mocked API responses."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from polymarket_analyzer.agents.report_writer import (
    _build_report_context,
    _generate_report_llm,
    _generate_report_template,
    report_writer_agent,
)


# --- Fixtures ---


def _base_state() -> dict:
    return {
        "polymarket_url": "https://polymarket.com/event/test",
        "market_data": {
            "question": "Will X happen by 2026?",
            "description": "A test market about X happening.",
            "outcomes": ["Yes", "No"],
            "probability": 0.65,
            "volume": 1500000,
            "end_date": "2026-06-01",
        },
        "classification": {"category": "politics"},
        "articles": [
            {
                "title": "News Article",
                "url": "https://news.com/1",
                "content": "Article content about X...",
                "source": "news.com",
                "score": 0.9,
            },
            {
                "title": "Second Article",
                "url": "https://news.com/2",
                "content": "More content about X...",
                "source": "news.com",
                "score": 0.85,
            },
        ],
        "deep_sources": [
            {
                "url": "https://official.gov/data",
                "content": "Official data about X...",
                "source_type": "resolution_source",
                "relevance_note": "Resolution authority",
            },
        ],
        "cross_platform": [
            {
                "url": "https://metaculus.com/q/1",
                "content": "Community: 60%",
                "source_type": "cross_platform",
                "relevance_note": "Cross-platform",
            },
        ],
        "evidence_inventory": {
            "verified_facts": [
                {"fact": "GDP grew 3.2%", "source": "https://bls.gov/gdp"},
            ],
            "unverified_signals": [
                {"signal": "Insider reports positive", "source": "social media"},
            ],
            "contradictions": [],
        },
        "assessment": {
            "probability": 0.72,
            "confidence": "medium",
            "reasoning": "Evidence suggests moderate likelihood.",
            "key_factors": {
                "bull_case": ["Strong GDP growth"],
                "bear_case": ["Inflation concerns"],
            },
            "market_probability": 0.65,
            "divergence_explanation": "System estimates higher due to GDP data.",
        },
    }


# --- _build_report_context ---


class TestBuildReportContext:
    def test_includes_market_data(self):
        state = _base_state()
        context = _build_report_context(state)
        assert "Will X happen by 2026?" in context
        assert "65.0%" in context
        assert "$1,500,000" in context
        assert "politics" in context

    def test_includes_assessment(self):
        state = _base_state()
        context = _build_report_context(state)
        assert "72.0%" in context
        assert "medium" in context
        assert "Strong GDP growth" in context
        assert "Inflation concerns" in context

    def test_includes_evidence(self):
        state = _base_state()
        context = _build_report_context(state)
        assert "GDP grew 3.2%" in context
        assert "Insider reports positive" in context

    def test_includes_articles(self):
        state = _base_state()
        context = _build_report_context(state)
        assert "News Article" in context
        assert "2 found" in context

    def test_includes_deep_sources(self):
        state = _base_state()
        context = _build_report_context(state)
        assert "official.gov" in context
        assert "metaculus.com" in context

    def test_empty_state(self):
        context = _build_report_context({})
        assert "Unknown" in context
        assert "No articles found" in context

    def test_truncates_long_description(self):
        state = _base_state()
        state["market_data"]["description"] = "A" * 1000
        context = _build_report_context(state)
        # Description should be truncated to 500 chars
        assert "A" * 500 in context
        assert "A" * 501 not in context

    def test_includes_source_index(self):
        state = _base_state()
        context = _build_report_context(state)
        assert "## Source Index" in context
        # Articles numbered first
        assert "[1] News Article" in context
        assert "[2] Second Article" in context
        # Deep sources numbered after articles
        assert "[3] Resolution authority" in context
        # Cross-platform numbered after deep sources
        assert "[4] Cross-platform" in context

    def test_source_index_empty_state(self):
        context = _build_report_context({})
        assert "Source Index" not in context


# --- _generate_report_llm ---


class TestGenerateReportLLM:
    @patch("polymarket_analyzer.agents.report_writer.get_openai")
    @patch("polymarket_analyzer.agents.report_writer.get_settings")
    def test_successful_generation(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [
            MagicMock(message=MagicMock(content="# Report\n\n## Executive Summary\nTest report."))
        ]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        result, llm_usage = _generate_report_llm("context data", "Will X happen?")
        assert "Report" in result
        assert "Executive Summary" in result
        assert len(llm_usage) == 1
        assert llm_usage[0]["purpose"] == "report_generation"
        # Verify prompt/response are captured
        assert "Will X happen?" in llm_usage[0]["prompt"]
        assert "Executive Summary" in llm_usage[0]["response_text"]

    @patch("polymarket_analyzer.agents.report_writer.get_openai")
    @patch("polymarket_analyzer.agents.report_writer.get_settings")
    def test_passes_question(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="Report"))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        _report, _usage = _generate_report_llm("context", "Will BTC hit 100k?")
        call_args = mock_client.chat.completions.create.call_args
        prompt = call_args[1]["messages"][0]["content"]
        assert "Will BTC hit 100k?" in prompt

    @patch("polymarket_analyzer.agents.report_writer.get_openai")
    @patch("polymarket_analyzer.agents.report_writer.get_settings")
    def test_uses_text_mode(self, mock_settings, mock_openai):
        """Report writer should NOT use JSON mode — it outputs markdown."""
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="Report"))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        _report, _usage = _generate_report_llm("ctx", "Q?")
        call_args = mock_client.chat.completions.create.call_args
        # Should NOT have response_format set to json_object
        assert "response_format" not in call_args[1]

    @patch("polymarket_analyzer.agents.report_writer.get_openai")
    @patch("polymarket_analyzer.agents.report_writer.get_settings")
    def test_raises_on_failure(self, mock_settings, mock_openai):
        mock_settings.return_value = MagicMock(openai_model="gpt-4o-mini")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("LLM error")
        mock_openai.return_value = mock_client

        with pytest.raises(Exception, match="LLM error"):
            _generate_report_llm("ctx", "Q?")


# --- _generate_report_template ---


class TestGenerateReportTemplate:
    def test_includes_question_as_title(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert report.startswith("# Will X happen by 2026?")

    def test_includes_executive_summary(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "## Executive Summary" in report
        assert "2 news articles" in report
        assert "1 deep sources" in report
        assert "72%" in report

    def test_includes_market_data_section(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "## Market Data" in report
        assert "$1,500,000" in report
        assert "2026-06-01" in report

    def test_includes_probability_assessment(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "## Probability Assessment" in report
        assert "72%" in report  # system estimate
        assert "65%" in report  # market probability
        assert "medium" in report  # confidence

    def test_includes_bull_bear_cases(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "Strong GDP growth" in report
        assert "Inflation concerns" in report
        assert "Bull Case" in report
        assert "Bear Case" in report

    def test_includes_divergence_explanation(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "Divergence from Market" in report
        assert "GDP data" in report

    def test_includes_verified_facts(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "Verified Facts" in report
        assert "GDP grew 3.2%" in report

    def test_includes_unverified_signals(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "Unverified Signals" in report
        assert "Insider reports positive" in report

    def test_includes_cross_platform(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "Cross-Platform" in report
        assert "metaculus.com" in report

    def test_includes_sources(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "## Sources" in report
        assert "News Article" in report
        assert "official.gov" in report

    def test_sources_are_numbered(self):
        state = _base_state()
        report = _generate_report_template(state)
        # News articles numbered 1, 2
        assert "**[1]**" in report
        assert "**[2]**" in report
        # Deep sources continue numbering from 3
        assert "**[3]**" in report

    def test_includes_disclaimer(self):
        state = _base_state()
        report = _generate_report_template(state)
        assert "Disclaimer" in report
        assert "not constitute financial" in report

    def test_handles_empty_state(self):
        report = _generate_report_template({})
        assert "# Unknown Market" in report
        assert "Disclaimer" in report

    def test_no_bull_case_skips_section(self):
        state = _base_state()
        state["assessment"]["key_factors"] = {}
        report = _generate_report_template(state)
        assert "Bull Case" not in report
        assert "Bear Case" not in report

    def test_no_contradictions_skips_section(self):
        state = _base_state()
        report = _generate_report_template(state)
        # No contradictions in base state
        assert "Contradictions" not in report

    def test_contradictions_rendered(self):
        state = _base_state()
        state["evidence_inventory"]["contradictions"] = [
            {"claim_a": "X will happen", "claim_b": "X won't happen", "sources": "A vs B"},
        ]
        report = _generate_report_template(state)
        assert "Contradictions" in report
        assert "X will happen" in report
        assert "X won't happen" in report

    def test_no_divergence_skips_section(self):
        state = _base_state()
        state["assessment"]["divergence_explanation"] = ""
        report = _generate_report_template(state)
        assert "Divergence from Market" not in report


# --- report_writer_agent ---


class TestReportWriterAgent:
    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.report_writer._generate_report_llm")
    async def test_full_pipeline(self, mock_llm):
        mock_llm.return_value = (
            "# Test Report\n\nGenerated report content.",
            [{"agent": "report_writer", "purpose": "report_generation"}],
        )

        result = await report_writer_agent(_base_state())
        assert "Test Report" in result["report"]
        assert result["errors"] == []
        assert result["tavily_usage"] == []
        assert len(result["llm_usage"]) == 1
        assert "news" in result["sources"]

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.report_writer._generate_report_llm")
    async def test_sources_grouped_by_type(self, mock_llm):
        mock_llm.return_value = ("# Report", [])

        result = await report_writer_agent(_base_state())
        sources = result["sources"]
        assert "https://news.com/1" in sources["news"]
        assert "https://news.com/2" in sources["news"]
        assert "https://official.gov/data" in sources["deep_sources"]

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.report_writer._generate_report_llm")
    async def test_llm_failure_uses_template(self, mock_llm):
        """When LLM fails, report should fall back to template."""
        mock_llm.side_effect = Exception("LLM unavailable")

        result = await report_writer_agent(_base_state())
        # Template generates report from raw data
        assert "Will X happen by 2026?" in result["report"]
        assert "Executive Summary" in result["report"]
        assert result["errors"] == []  # Template fallback is graceful, not an error
        assert result["llm_usage"] == []  # No LLM usage on failure

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.report_writer.format_sources_by_type")
    @patch("polymarket_analyzer.agents.report_writer._generate_report_llm")
    async def test_total_failure_returns_error(self, mock_llm, mock_sources):
        """When both LLM and sources formatting fail, return error."""
        mock_llm.side_effect = Exception("LLM down")
        mock_sources.side_effect = Exception("Sources formatting error")

        result = await report_writer_agent(_base_state())
        # Should still produce a template report from the outer except
        assert "report" in result
        assert len(result["errors"]) > 0

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.report_writer._generate_report_llm")
    async def test_empty_articles(self, mock_llm):
        mock_llm.return_value = ("# Report", [])
        state = _base_state()
        state["articles"] = []
        state["deep_sources"] = []

        result = await report_writer_agent(state)
        assert result["sources"]["news"] == []
        assert result["sources"]["deep_sources"] == []

    @pytest.mark.asyncio
    @patch("polymarket_analyzer.agents.report_writer._generate_report_llm")
    async def test_context_passed_to_llm(self, mock_llm):
        """Verify _build_report_context output is passed to LLM."""
        mock_llm.return_value = ("# Report", [])

        await report_writer_agent(_base_state())
        mock_llm.assert_called_once()
        context_arg = mock_llm.call_args[0][0]
        question_arg = mock_llm.call_args[0][1]
        assert "Will X happen by 2026?" in context_arg
        assert question_arg == "Will X happen by 2026?"
