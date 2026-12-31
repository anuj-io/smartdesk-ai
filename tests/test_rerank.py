"""Local reranking checks using fixed candidates, without model downloads."""

from types import SimpleNamespace

import pytest

from smartdesk.index import LocalRetriever, load_records
from smartdesk.rerank import RerankedRetriever, _lexical_query, benchmark
from smartdesk.state import Domain


class FixedRetriever:
    def __init__(self, records):
        self.records = records
        self.calls = []

    def search(self, query, domain, *, limit=3):
        self.calls.append((query, domain, limit))
        return self.records[:limit]


def test_expansions_are_local_and_keep_original_query():
    query = "How do I book time off?"
    assert _lexical_query(query) == query + " leave request"
    assert _lexical_query("I want my money back") == "I want my money back reimbursement"
    assert _lexical_query("VPN setup") == "VPN setup"


def test_fixed_candidates_promote_expense_and_include_leave():
    records = {record.id: record for record in load_records()}
    semantic = FixedRetriever([records[key] for key in (
        "HR-005", "HR-007", "HR-004", "HR-016", "HR-006"
    )])
    reranked = RerankedRetriever(semantic)
    hits = reranked.search(
        "I paid for a client dinner out of pocket. How do I get my money back?", Domain.HR
    )
    assert hits[0].id == "HR-016"
    assert semantic.calls[-1][2] == 10
    semantic.records = [records[key] for key in (
        "HR-020", "HR-002", "HR-029", "HR-009", "HR-010", "HR-008", "HR-001"
    )]
    hits = reranked.search("I'm burnt out, how do I book time off?", Domain.HR)
    assert "HR-001" in [record.id for record in hits]


def test_domain_filter_deduplication_and_semantic_fallback():
    records = {record.id: record for record in load_records()}
    semantic = FixedRetriever([
        records["IT-001"], records["HR-004"], records["HR-004"], records["HR-001"]
    ])
    reranked = RerankedRetriever(semantic, candidate_k=4)
    assert [r.id for r in reranked.search("zzzzunmatched", Domain.HR)] == ["HR-004", "HR-001"]
    assert semantic.calls[-1][2] == 4
    reranked.search("zzzzunmatched", Domain.HR, limit=8)
    assert semantic.calls[-1][2] == 8
    calls = len(semantic.calls)
    assert reranked.search(" ", Domain.HR) == []
    assert reranked.search("leave", Domain.HR, limit=0) == []
    assert len(semantic.calls) == calls
    with pytest.raises(ValueError):
        reranked.search("leave", "UNKNOWN")
    with pytest.raises(ValueError):
        RerankedRetriever(semantic, candidate_k=0)


def test_benchmark_reports_coverage_and_does_not_grade_near_misses():
    records = {record.id: record for record in load_records()}
    semantic = FixedRetriever([records[key] for key in ("HR-005", "HR-007", "HR-004", "HR-016")])
    reranked = RerankedRetriever(semantic, LocalRetriever(), candidate_k=4)
    turn = SimpleNamespace(
        question="I need my money back", domain=Domain.HR, sources=["HR-016"], evidence=None
    )
    cases = [
        SimpleNamespace(id="P", bucket="paraphrase", turns=[turn]),
        SimpleNamespace(id="N", bucket="near_miss", turns=[turn]),
    ]
    result = benchmark(cases, reranked, repeat=1)
    assert result["candidate_recall"] == {"3": 0, "10": 1, "20": 1}
    assert result["semantic_recall_at_3"] == 0
    assert result["reranked_recall_at_3"] == 1
    assert result["paraphrases_by_case"][0]["semantic_rank"] == 4
    assert result["near_misses"][0]["id"] == "N.1"
    assert result["timings"]["semantic"]["searches"] == 2
    assert result["timings"]["reranked"]["median_ms"] >= 0
    with pytest.raises(ValueError):
        benchmark(cases, reranked, repeat=0)
