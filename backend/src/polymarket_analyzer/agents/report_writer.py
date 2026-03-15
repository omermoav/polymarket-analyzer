"""Agent 5: Report Writer — Generate a polished markdown intelligence report.

Steps:
1. Build context sections from all state data
2. Single gpt-4o-mini call (temp=0.4, max_tokens=4000, text mode)
3. Fallback: template-based report without LLM
"""

from __future__ import annotations

import json
import logging
import re

from polymarket_analyzer.clients.openai_client import get_openai
from polymarket_analyzer.config import get_settings
from polymarket_analyzer.state import PipelineState
from polymarket_analyzer.utils.helpers import (
    format_articles_context,
    format_deep_sources_context,
    format_sources_by_type,
    make_llm_usage,
)

logger = logging.getLogger(__name__)


def _build_source_index(state: dict) -> dict[int, dict]:
    """Build numbered source index mapping from pipeline state.

    Returns {number: {"title": ..., "url": ...}} using same limits as the report
    Source Index (15 articles, 10 deep_sources, 5 cross_platform).
    """
    articles = state.get("articles", [])
    deep_sources = state.get("deep_sources", [])
    cross_platform = state.get("cross_platform", [])

    index: dict[int, dict] = {}
    idx = 1
    for article in articles[:15]:
        url = article.get("url", "")
        if url:
            index[idx] = {"title": article.get("title", "Untitled"), "url": url}
            idx += 1
    for ds in deep_sources[:10]:
        url = ds.get("url", "")
        if url:
            note = ds.get("relevance_note", "") or url
            index[idx] = {"title": note[:80], "url": url}
            idx += 1
    for cp in cross_platform[:5]:
        url = cp.get("url", "")
        if url:
            note = cp.get("relevance_note", "") or url
            index[idx] = {"title": note[:80], "url": url}
            idx += 1
    return index


def _fix_source_references(report: str, source_index: dict[int, dict]) -> str:
    """Ensure all inline-cited [N] references appear in the Sources section.

    The LLM sometimes cites sources like [6], [7] in the report body but
    omits them from the ## Sources section. This post-processes the report
    to append any missing entries from the source index.
    """
    # Split into body and Sources section
    parts = re.split(r"^## Sources\s*$", report, maxsplit=1, flags=re.MULTILINE)
    if len(parts) < 2:
        return report

    body = parts[0]
    sources_section = parts[1]

    # Find all [N] citations in body (not in Sources section)
    cited = set(int(m) for m in re.findall(r"\[(\d+)\]", body))
    # Find all [N] already listed in Sources section.
    # Match both [N] format and N. numbered-list format (LLM sometimes uses either)
    listed = set(int(m) for m in re.findall(r"\[(\d+)\]", sources_section))
    listed.update(int(m) for m in re.findall(r"^\*{0,2}(\d+)[\.\)]\*{0,2}\s", sources_section, re.MULTILINE))

    missing = cited - listed
    if not missing:
        return report

    # Also extract URLs already present to avoid duplicate URLs
    existing_urls = set(re.findall(r"\]\((https?://[^\)]+)\)", sources_section))

    # Build lines for missing sources
    additions = []
    for n in sorted(missing):
        if n in source_index:
            s = source_index[n]
            if s["url"] not in existing_urls:
                additions.append(f"**[{n}]** [{s['title']}]({s['url']})")

    if not additions:
        return report

    # Insert missing sources before the disclaimer (--- line)
    disclaimer_match = re.search(r"\n---\s*\n", sources_section)
    if disclaimer_match:
        insert_pos = disclaimer_match.start()
        sources_section = (
            sources_section[:insert_pos].rstrip()
            + "\n"
            + "\n".join(additions)
            + "\n"
            + sources_section[insert_pos:]
        )
    else:
        sources_section = sources_section.rstrip() + "\n" + "\n".join(additions) + "\n"

    return body + "## Sources" + sources_section


def _build_report_context(state: dict) -> str:
    """Build a structured context string from all pipeline state."""
    market_data = state.get("market_data", {})
    classification = state.get("classification", {})
    articles = state.get("articles", [])
    deep_sources = state.get("deep_sources", [])
    cross_platform = state.get("cross_platform", [])
    evidence_inventory = state.get("evidence_inventory", {})
    assessment = state.get("assessment", {})

    parts = []

    # Market Data
    parts.append(f"""## Market Data
Question: {market_data.get("question", "Unknown")}
Description: {market_data.get("description", "")[:500]}
Outcomes: {json.dumps(market_data.get("outcomes", []))}
Market Probability: {market_data.get("probability", 0):.1%}
Volume: ${market_data.get("volume", 0):,.0f}
End Date: {market_data.get("end_date", "Unknown")}
Category: {classification.get("category", "unknown")}""")

    # Assessment
    parts.append(f"""## Probability Assessment
System Estimate: {assessment.get("probability", 0):.1%}
Confidence: {assessment.get("confidence", "unknown")}
Reasoning: {assessment.get("reasoning", "No reasoning available.")}
Bull Case: {json.dumps(assessment.get("key_factors", {}).get("bull_case", []))}
Bear Case: {json.dumps(assessment.get("key_factors", {}).get("bear_case", []))}
Market Probability: {assessment.get("market_probability", 0):.1%}
Divergence: {assessment.get("divergence_explanation", "")}""")

    # Source Index — numbered list for inline citations (placed early so it
    # is never lost to context truncation; the LLM must see all sources)
    source_index = _build_source_index(state)
    if source_index:
        source_lines = [f"[{n}] {s['title']} — {s['url']}" for n, s in source_index.items()]
        parts.append("## Source Index (CITE THESE)\n" + "\n".join(source_lines))

    # Evidence
    parts.append(f"""## Evidence Inventory
Verified Facts: {json.dumps(evidence_inventory.get("verified_facts", []), indent=1)[:3000]}
Unverified Signals: {json.dumps(evidence_inventory.get("unverified_signals", []), indent=1)[:2000]}
Contradictions: {json.dumps(evidence_inventory.get("contradictions", []), indent=1)[:1500]}""")

    # Articles
    parts.append(f"## News Articles ({len(articles)} found)")
    parts.append(format_articles_context(articles[:10]))

    # Deep Sources + Cross-platform
    all_deep = deep_sources + cross_platform
    parts.append(f"## Deep Sources ({len(deep_sources)} found) + Cross-Platform ({len(cross_platform)} found)")
    parts.append(format_deep_sources_context(all_deep[:10]))

    return "\n\n".join(parts)


def _generate_report_llm(context: str, question: str) -> tuple[str, list[dict]]:
    """Generate the report via LLM call.

    Returns (report_markdown, llm_usage_records).
    """
    import time as _time

    settings = get_settings()
    client = get_openai()

    prompt = f"""You are an intelligence analyst writing a prediction market research report.

Based on the following research data, write a comprehensive markdown report.

RESEARCH DATA:
{context[:32000]}

Write the report with these exact sections:

# {{Market Question}}

## Executive Summary
2-3 sentence overview with the headline probability verdict.

## Market Data
Key market metrics in a clean format.

## Probability Assessment
- **System Estimate:** X% (confidence: high/medium/low)
- **Market Probability:** Y%
- Detailed reasoning
- If divergence exists, explain why
- Bull case factors (bulleted)
- Bear case factors (bulleted)

## Evidence Base
### Verified Facts
Bulleted list with source attribution.
### Unverified Signals
Bulleted list.
### Contradictions
Any conflicting information.

## Cross-Platform Comparison
How other prediction markets price this question (if data available).

## Risk Factors
Key uncertainties and what could change the outcome.

## Sources
Numbered list of ALL cited sources. Use the numbers from the Source Index.
Format each as: **[N]** [Title](URL)

---
*Disclaimer: This analysis is for informational purposes only and does not constitute financial or investment advice.*

Requirements:
- Use markdown formatting (headers, bullets, bold)
- Cite sources from the Source Index using inline citations [1], [2], etc. Every factual claim, data point, or piece of evidence MUST have at least one inline citation. Only cite sources that genuinely support the claim — do not force citations.
- The Sources section MUST list every source you cited inline, using the exact format: **[N]** [Title](URL)
- Be specific and cite evidence
- Keep it concise but comprehensive
- Market question: {question}"""

    t0 = _time.time()
    response = client.chat.completions.create(
        model=settings.openai_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        max_tokens=4000,
    )
    elapsed = int((_time.time() - t0) * 1000)
    response_text = response.choices[0].message.content
    usage = [make_llm_usage(
        "report_writer", "report_generation", response, elapsed,
        prompt=prompt, response_text=response_text,
    )]
    return response_text, usage


def _generate_report_template(state: dict) -> str:
    """Fallback: template-based report without LLM."""
    market_data = state.get("market_data", {})
    assessment = state.get("assessment", {})
    evidence = state.get("evidence_inventory", {})
    articles = state.get("articles", [])
    deep_sources = state.get("deep_sources", [])
    cross_platform = state.get("cross_platform", [])

    question = market_data.get("question", "Unknown Market")
    probability = assessment.get("probability", 0)
    confidence = assessment.get("confidence", "low")
    market_prob = assessment.get("market_probability", 0)
    reasoning = assessment.get("reasoning", "No analysis available.")

    bull_case = assessment.get("key_factors", {}).get("bull_case", [])
    bear_case = assessment.get("key_factors", {}).get("bear_case", [])

    verified = evidence.get("verified_facts", [])
    signals = evidence.get("unverified_signals", [])
    contradictions = evidence.get("contradictions", [])

    sections = []

    sections.append(f"# {question}\n")

    sections.append(f"""## Executive Summary

Analysis of this prediction market based on {len(articles)} news articles and {len(deep_sources)} deep sources. System probability estimate: **{probability:.0%}** (confidence: {confidence}).\n""")

    sections.append(f"""## Market Data

- **Question:** {question}
- **Market Probability:** {market_prob:.0%}
- **Volume:** ${market_data.get("volume", 0):,.0f}
- **End Date:** {market_data.get("end_date", "Unknown")}\n""")

    sections.append(f"""## Probability Assessment

- **System Estimate:** {probability:.0%} (confidence: {confidence})
- **Market Probability:** {market_prob:.0%}

{reasoning}\n""")

    if bull_case:
        sections.append("**Bull Case:**")
        for factor in bull_case:
            sections.append(f"- {factor}")
        sections.append("")

    if bear_case:
        sections.append("**Bear Case:**")
        for factor in bear_case:
            sections.append(f"- {factor}")
        sections.append("")

    divergence = assessment.get("divergence_explanation", "")
    if divergence:
        sections.append(f"**Divergence from Market:** {divergence}\n")

    sections.append("## Evidence Base\n")

    if verified:
        sections.append("### Verified Facts")
        for fact in verified[:10]:
            sections.append(f"- {fact.get('fact', str(fact))} — *{fact.get('source', 'unknown')}*")
        sections.append("")

    if signals:
        sections.append("### Unverified Signals")
        for sig in signals[:5]:
            sections.append(f"- {sig.get('signal', str(sig))}")
        sections.append("")

    if contradictions:
        sections.append("### Contradictions")
        for c in contradictions[:5]:
            sections.append(f"- {c.get('claim_a', '')} vs. {c.get('claim_b', '')}")
        sections.append("")

    if cross_platform:
        sections.append("## Cross-Platform Comparison\n")
        for cp in cross_platform[:5]:
            sections.append(f"- [{cp.get('url', '')}]({cp.get('url', '')})")
        sections.append("")

    sections.append("## Sources\n")
    source_num = 1
    if articles:
        sections.append("**News:**")
        for a in articles[:10]:
            title = a.get("title", "Untitled")
            url = a.get("url", "")
            sections.append(f"**[{source_num}]** [{title}]({url})")
            source_num += 1
        sections.append("")
    if deep_sources:
        sections.append("**Deep Sources:**")
        for ds in deep_sources[:10]:
            url = ds.get("url", "")
            note = ds.get("relevance_note", "") or url
            sections.append(f"**[{source_num}]** [{note[:80]}]({url})")
            source_num += 1
        sections.append("")

    sections.append("---")
    sections.append("*Disclaimer: This analysis is for informational purposes only and does not constitute financial or investment advice.*")

    return "\n".join(sections)


async def report_writer_agent(state: PipelineState) -> dict:
    """Report Writer agent node function for LangGraph."""
    try:
        market_data = state.get("market_data", {})
        question = market_data.get("question", "")
        articles = state.get("articles", [])
        deep_sources = state.get("deep_sources", [])

        # Build context for LLM
        context = _build_report_context(state)

        # Generate report via LLM
        source_index = _build_source_index(state)
        llm_usage: list[dict] = []
        try:
            report, report_llm = _generate_report_llm(context, question)
            llm_usage.extend(report_llm)
            # Fix missing source references: append any [N] cited in body
            # but missing from the ## Sources section
            report = _fix_source_references(report, source_index)
        except Exception as e:
            logger.warning(f"LLM report generation failed: {e}, using template")
            report = _generate_report_template(state)

        # Build sources index
        cross_platform = state.get("cross_platform", [])
        sources = format_sources_by_type(articles, deep_sources, cross_platform)

        return {
            "report": report,
            "sources": sources,
            "errors": [],
            "tavily_usage": [],
            "llm_usage": llm_usage,
        }

    except Exception as e:
        logger.exception("Report writer agent failed")
        # Last resort: minimal template
        try:
            report = _generate_report_template(state)
        except Exception:
            report = "# Report Generation Failed\n\nAn error occurred during report generation."

        return {
            "report": report,
            "sources": {},
            "errors": [f"Report writer error: {str(e)}"],
            "tavily_usage": [],
            "llm_usage": [],
        }
