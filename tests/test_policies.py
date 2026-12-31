import json
from pathlib import Path

from smartdesk.retrieval import KnowledgeRecord
from smartdesk.state import Domain


def test_policy_inventory():
    ids, questions = set(), set()
    for domain in Domain:
        path = Path(__file__).resolve().parents[1] / "data" / f"{domain.lower()}.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) >= 20
        for line in lines:
            policy = KnowledgeRecord(**json.loads(line))
            assert policy.domain == domain
            assert policy.id.startswith(f"{domain}-")
            assert policy.id not in ids
            assert policy.question.casefold() not in questions
            ids.add(policy.id)
            questions.add(policy.question.casefold())
            assert "flicker" not in line.lower()
