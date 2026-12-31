"""Cross-component checks using the packaged policies and the offline supervisor."""

import pytest

from smartdesk.index import LocalRetriever
from smartdesk.state import Domain, Settings
from smartdesk.supervisor import build_supervisor


@pytest.fixture(scope="module")
def graph():
    return build_supervisor(LocalRetriever(), Settings())


def ask(graph, question, history=()):
    messages = [*history, {"role": "user", "content": question}]
    result = graph.invoke({"messages": messages})
    return result, [*messages, {"role": "assistant", "content": result["notice"]}]


def test_leave_followup_keeps_its_policy(graph):
    first, history = ask(graph, "How many days of sick leave do I get?")
    assert first["action"] == "answer"
    followup, _ = ask(graph, "How do I apply for it?", history)
    assert followup["domain"] == Domain.HR
    assert followup["action"] == "answer"
    matches = LocalRetriever().search("sick leave", Domain.HR)
    assert any(r.id in first["notice"] and r.id in followup["notice"] for r in matches)


def test_it_evidence_and_domain_switch(graph):
    _, history = ask(graph, "When is payday?")
    result, _ = ask(graph, "How do I configure VPN?", history)
    assert result["domain"] == Domain.IT
    assert result["action"] == "answer"
    records = LocalRetriever().search("VPN", Domain.IT)
    assert any(r.id in result["notice"] and "vpn" in r.question.lower() for r in records)


@pytest.mark.parametrize("query, expected", [
    ("My external monitor is flickering", "escalate"),
    ("Check the status of my tickets", "track"),
    ("Please create a support ticket", "create"),
    ("Who won the football match?", "decline"),
])
def test_conversation_intent(graph, query, expected):
    result, _ = ask(graph, query)
    assert result["action"] == expected


def test_every_handbook_question_cites_its_own_policy(graph):
    from smartdesk.index import load_records

    for record in load_records():
        result, _ = ask(graph, record.question)
        assert result["domain"] == record.domain, record.id
        assert f"[{record.id}]" in result["notice"], record.id
