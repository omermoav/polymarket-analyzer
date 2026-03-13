"""Post-filtering functions for Tavily search results."""

from __future__ import annotations

from polymarket_analyzer.utils.helpers import extract_domain


def filter_by_score(results: list[dict], min_score: float = 0.5) -> list[dict]:
    """Keep only results with a relevance score above the threshold."""
    return [r for r in results if r.get("score", 0) >= min_score]


def deduplicate_by_url(results: list[dict]) -> list[dict]:
    """Remove duplicate results by URL, keeping the first occurrence."""
    seen: set[str] = set()
    deduped = []
    for r in results:
        url = r.get("url", "")
        if url and url not in seen:
            seen.add(url)
            deduped.append(r)
    return deduped


def deduplicate_by_domain(
    results: list[dict], max_per_domain: int = 3
) -> list[dict]:
    """Limit results to max_per_domain per domain for source diversity."""
    domain_counts: dict[str, int] = {}
    filtered = []
    for r in results:
        domain = extract_domain(r.get("url", ""))
        if not domain:
            filtered.append(r)
            continue
        count = domain_counts.get(domain, 0)
        if count < max_per_domain:
            domain_counts[domain] = count + 1
            filtered.append(r)
    return filtered
