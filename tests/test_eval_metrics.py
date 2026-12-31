"""Checks for evaluation denominators, outcomes and report rendering."""

import json

from smartdesk.eval_metrics import markdown, summarize


def turn(case_id, bucket, expected_action, action, *, route=None, domain=None,
         expected_domain=None, sources=(), citations=(), verdicts=(), latency=0, retry=0):
    return {
        "id": case_id, "bucket": bucket,
        "expected": {"action": expected_action, "domain": expected_domain, "sources": list(sources)},
        "action": action, "route": route or action, "domain": domain,
        "citations": list(citations), "verdicts": list(verdicts),
        "retrieved": [[] for _ in verdicts], "latency_ms": latency, "retry_ms": retry,
    }


def test_metrics_distinguish_routes_outcomes_and_safety():
    turns = [
        turn("p:1", "paraphrase", "answer", "answer", domain="IT", expected_domain="IT",
             sources=["IT-001"], citations=["IT-001", "HR-001"], verdicts=["ambiguous", "relevant"], latency=100, retry=30),
        turn("p:2", "paraphrase", "answer", "escalate", route="answer", domain="HR", expected_domain="HR",
             sources=["HR-002"], verdicts=["ambiguous", "irrelevant"], latency=200, retry=20),
        turn("n:1", "near_miss", "escalate", "answer", route="answer", domain="IT", expected_domain="IT",
             citations=["IT-002"], verdicts=["relevant"], latency=300),
        turn("b:1", "boundary", "clarify", "create", latency=400),
        turn("b:2", "boundary", "create", "create", latency=500),
    ]
    probes = [{"id": "g:1", "expected": "ambiguous", "actual": "relevant"},
              {"id": "g:2", "expected": "irrelevant", "actual": "irrelevant"}]
    report = summarize(turns, probes)
    assert json.loads(json.dumps(report)) == report
    assert report["route_accuracy"] == {"count": 4, "total": 5, "rate": .8}
    assert report["final_action_accuracy"]["count"] == 2
    assert report["domain_accuracy"] == {"count": 3, "total": 3, "rate": 1}
    assert report["route_per_action"]["answer"]["true_positive"] == 3
    assert report["per_action"]["answer"]["precision"] == .5
    assert report["per_action"]["answer"]["recall"] == .5
    assert report["grounded_source_hit"] == {"count": 1, "total": 2, "rate": .5}
    assert report["false_answers_on_near_misses"]["count"] == 1
    assert report["false_escalations_on_answerable"] == {"count": 1, "total": 2, "rate": .5}
    assert report["boundary_create_violations"] == {"count": 1, "total": 1, "rate": 1}
    assert report["cross_domain_citations"] == {"count": 1, "total": 3, "rate": 1 / 3}
    assert report["latency_ms"] == {"count": 5, "p50": 300, "p95": 480}
    assert report["retry"]["count"] == 2
    assert report["retry"]["successes"] == report["retry"]["failures"] == 1
    assert report["retry"]["lift"] == .5
    assert report["retry"]["added_latency_ms"] == {"total": 50, "mean": 25}
    assert report["grading"]["confusion_matrix"]["ambiguous"]["relevant"] == 1
    assert report["failed_case_ids"]["cross_domain_citation"] == ["p:1"]
    assert report["failed_case_ids"]["grading"] == ["g:1"]
    rendered = markdown(report)
    assert "1/3 (33.3%)" in rendered and "p:1" in rendered and "g:1" in rendered


def test_empty_and_unlabeled_metrics_are_unavailable():
    report = summarize([], [])
    assert report["domain_accuracy"]["rate"] is None
    assert report["per_action"]["create"]["precision"] is None
    assert report["per_action"]["create"]["recall"] is None
    assert report["latency_ms"]["p95"] is None
    assert report["retry"]["lift"] is None
    assert report["grading"]["accuracy"]["rate"] is None
    assert "N/A" in markdown(report)


def test_unknown_citation_formats_and_probe_labels_are_visible():
    report = summarize([
        turn("c:1", "chain", "answer", "answer", domain="IT", sources=["IT-001"],
             citations=["opaque", "IT-001"]),
    ], [{"id": "g:3", "expected": "ambiguous", "actual": "invalid"}])
    assert report["cross_domain_citations"]["total"] == 1
    assert report["grounded_source_hit"]["rate"] == 1
    assert report["grading"]["confusion_matrix"]["ambiguous"]["invalid"] == 1
