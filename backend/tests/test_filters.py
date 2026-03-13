"""Tests for post-filtering functions."""

from polymarket_analyzer.utils.filters import (
    deduplicate_by_domain,
    deduplicate_by_url,
    filter_by_score,
)


SAMPLE_RESULTS = [
    {"url": "https://example.com/1", "score": 0.9, "title": "High"},
    {"url": "https://example.com/2", "score": 0.7, "title": "Medium"},
    {"url": "https://other.com/1", "score": 0.3, "title": "Low"},
    {"url": "https://other.com/2", "score": 0.6, "title": "Mid"},
    {"url": "https://third.com/1", "score": 0.5, "title": "Threshold"},
]


class TestFilterByScore:
    def test_default_threshold(self):
        filtered = filter_by_score(SAMPLE_RESULTS)
        assert len(filtered) == 4
        assert all(r["score"] >= 0.5 for r in filtered)

    def test_custom_threshold(self):
        filtered = filter_by_score(SAMPLE_RESULTS, min_score=0.7)
        assert len(filtered) == 2
        assert filtered[0]["title"] == "High"
        assert filtered[1]["title"] == "Medium"

    def test_zero_threshold_keeps_all(self):
        filtered = filter_by_score(SAMPLE_RESULTS, min_score=0.0)
        assert len(filtered) == 5

    def test_high_threshold_filters_all(self):
        filtered = filter_by_score(SAMPLE_RESULTS, min_score=0.95)
        assert len(filtered) == 0

    def test_empty_list(self):
        assert filter_by_score([]) == []

    def test_missing_score_field(self):
        results = [{"url": "https://x.com", "title": "No score"}]
        filtered = filter_by_score(results, min_score=0.5)
        assert len(filtered) == 0


class TestDeduplicateByUrl:
    def test_removes_duplicates(self):
        results = [
            {"url": "https://example.com/1", "title": "First"},
            {"url": "https://example.com/1", "title": "Duplicate"},
            {"url": "https://example.com/2", "title": "Second"},
        ]
        deduped = deduplicate_by_url(results)
        assert len(deduped) == 2
        assert deduped[0]["title"] == "First"
        assert deduped[1]["title"] == "Second"

    def test_keeps_order(self):
        results = [
            {"url": "https://b.com", "title": "B"},
            {"url": "https://a.com", "title": "A"},
            {"url": "https://c.com", "title": "C"},
        ]
        deduped = deduplicate_by_url(results)
        assert [r["title"] for r in deduped] == ["B", "A", "C"]

    def test_empty_list(self):
        assert deduplicate_by_url([]) == []

    def test_skips_empty_url(self):
        results = [
            {"url": "", "title": "Empty1"},
            {"url": "", "title": "Empty2"},
            {"url": "https://x.com", "title": "Real"},
        ]
        deduped = deduplicate_by_url(results)
        # Empty URLs are skipped (not added to seen set)
        assert len(deduped) == 1
        assert deduped[0]["title"] == "Real"


class TestDeduplicateByDomain:
    def test_limits_per_domain(self):
        results = [
            {"url": "https://example.com/1"},
            {"url": "https://example.com/2"},
            {"url": "https://example.com/3"},
            {"url": "https://example.com/4"},  # Should be cut
            {"url": "https://other.com/1"},
        ]
        deduped = deduplicate_by_domain(results, max_per_domain=3)
        assert len(deduped) == 4
        example_count = sum(
            1 for r in deduped if "example.com" in r["url"]
        )
        assert example_count == 3

    def test_custom_limit(self):
        results = [
            {"url": "https://example.com/1"},
            {"url": "https://example.com/2"},
            {"url": "https://example.com/3"},
        ]
        deduped = deduplicate_by_domain(results, max_per_domain=1)
        assert len(deduped) == 1

    def test_different_domains_unaffected(self):
        results = [
            {"url": "https://a.com/1"},
            {"url": "https://b.com/1"},
            {"url": "https://c.com/1"},
        ]
        deduped = deduplicate_by_domain(results, max_per_domain=1)
        assert len(deduped) == 3

    def test_empty_list(self):
        assert deduplicate_by_domain([]) == []

    def test_empty_url_kept(self):
        results = [{"url": "", "title": "No URL"}]
        deduped = deduplicate_by_domain(results)
        assert len(deduped) == 1
