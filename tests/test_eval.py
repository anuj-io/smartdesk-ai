import json

import pytest

from smartdesk import eval as runner
from smartdesk.index import load_records
from smartdesk.state import Domain


def test_dataset_covers_every_bucket_and_verdict():
    records = {r.id: r for r in load_records()}
    cases = runner.read_cases(runner.DEFAULT_CASES, records)
    assert {case.bucket for case in cases} == {"paraphrase", "near_miss", "chain", "boundary"}
    questions = {record.question.casefold() for record in records.values()}
    for case in cases:
        if case.bucket == "paraphrase":
            assert all(turn.question.casefold() not in questions for turn in case.turns)
    probes = [turn for case in cases for turn in case.turns if turn.grade]
    for label in ("relevant", "ambiguous", "irrelevant"):
        assert sum(turn.grade == label for turn in probes) >= 3


def test_unknown_citation_is_a_dataset_error(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text(runner.DEFAULT_CASES.read_text().splitlines()[0])
    with pytest.raises(ValueError, match="Unknown policy"):
        runner.read_cases(path, {})


class Ranked:
    def __init__(self, *records):
        self.records = records

    def search(self, query, domain, *, limit):
        return self.records[:limit]


def test_reciprocal_rank_fusion_and_retrieval_scoring():
    it, other, third = [r for r in load_records() if r.domain == Domain.IT][:3]
    hr = next(r for r in load_records() if r.domain == Domain.HR)
    engine = runner.Fusion(Ranked(it, other), Ranked(hr, other, third))
    assert engine.search("test", Domain.IT) == [other, it, third]
    case = runner.Case(id="demo", bucket="paraphrase", turns=[
        runner.Turn(question="test", domain=Domain.IT, sources=[it.id], action="answer"),
        runner.Turn(question="miss", domain=Domain.IT, sources=["IT-020"], action="answer"),
    ])
    result = runner.retrieval_scores([case], engine)
    assert result["recall_at_3"] == 0.5
    assert result["mrr_at_3"] == 0.25


def test_offline_cli_ignores_credentials_and_preserves_chains(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-secret")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(runner, "configured_model", lambda _: pytest.fail("Unexpected provider"))
    dest = tmp_path / "report"
    runner.main(["--output", str(dest), "--bucket", "chain"])
    report = json.loads(dest.with_suffix(".json").read_text())
    assert report["metadata"]["mode"] == "offline"
    assert report["metadata"]["model_calls"] == 0
    assert report["metadata"]["turns"] > report["metadata"]["cases"]
    assert "test-secret" not in json.dumps(report)
    assert "Recall@3" in dest.with_suffix(".md").read_text()
    assert all("notice" not in item for item in report["turns"])


def test_live_runner_requires_explicit_endpoint(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "")
    with pytest.raises(SystemExit) as exc:
        runner.main(["--live"])
    assert exc.value.code == 2
