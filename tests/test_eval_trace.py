"""Evaluation traces use real supervisor nodes with fictional policies."""

from smartdesk.eval_trace import probe_grade, run_turn
from smartdesk.model import GradeDecision, RouteDecision, RewriteDecision
from smartdesk.retrieval import KnowledgeRecord
from smartdesk.state import Domain, Settings
from smartdesk.supervisor import build_supervisor


VPN = KnowledgeRecord(
    "IT-001", Domain.IT, "VPN", "How do I configure VPN?",
    "Install the fictional VPN client.", "Fictional VPN policy",
)


class Search:
    def __init__(self, *results):
        self.results = iter(results)
        self.calls = []

    def search(self, query, domain, *, limit=3):
        self.calls.append((query, domain, limit))
        return next(self.results)


class ScriptedModel:
    def __init__(self, **responses):
        self.responses = {name: iter(values) for name, values in responses.items()}
        self.calls = []

    def with_structured_output(self, schema, *, method):
        assert method == "function_calling"
        owner = self

        class Structured:
            def invoke(self, messages):
                owner.calls.append(schema)
                return next(owner.responses[schema.__name__])

        return Structured()


def user(text):
    return {"role": "user", "content": text}


def test_answer_trace_uses_actual_nodes_and_citations():
    search = Search([VPN])
    graph = build_supervisor(search, Settings())
    trace = run_turn(graph, [user("How do I configure VPN?")])
    assert trace.keys() == {
        "route", "action", "domain", "notice", "citations", "retrieved",
        "verdicts", "latency_ms", "retry_ms",
    }
    assert (trace["route"], trace["action"], trace["domain"]) == ("answer", "answer", "IT")
    assert trace["citations"] == ["IT-001"]
    assert trace["retrieved"] == [["IT-001"]]
    assert trace["verdicts"] == ["relevant"]
    assert VPN.answer in trace["notice"]
    assert trace["latency_ms"] >= 0 and trace["retry_ms"] == 0
    assert len(search.calls) == 1


def test_retry_trace_keeps_initial_route_and_both_attempts():
    model = ScriptedModel(
        RouteDecision=[{"action": "answer", "domain": "IT"}],
        GradeDecision=[
            {"verdict": "ambiguous"},
            {"verdict": "relevant", "source_ids": ["IT-001"]},
        ],
        RewriteDecision=[{"query": "VPN client configuration"}],
    )
    search = Search([VPN], [VPN])
    trace = run_turn(build_supervisor(search, Settings(), model=model), [user("How do I configure VPN?")])
    assert (trace["route"], trace["action"]) == ("answer", "answer")
    assert trace["retrieved"] == [["IT-001"], ["IT-001"]]
    assert trace["verdicts"] == ["ambiguous", "relevant"]
    assert trace["citations"] == ["IT-001"]
    assert 0 <= trace["retry_ms"] <= trace["latency_ms"]
    assert search.calls[0][0] != search.calls[1][0]


def test_escalation_and_non_search_routes():
    trace = run_turn(build_supervisor(Search([]), Settings()), [user("How do I configure VPN?")])
    assert (trace["route"], trace["action"], trace["domain"]) == ("answer", "escalate", "IT")
    assert trace["retrieved"] == [[]] and trace["verdicts"] == ["irrelevant"]
    assert trace["citations"] == []
    search = Search()
    trace = run_turn(build_supervisor(search, Settings()), [user("Tell me a joke")])
    assert (trace["route"], trace["action"], trace["domain"]) == ("decline", "decline", None)
    assert trace["retrieved"] == trace["verdicts"] == trace["citations"] == []
    assert trace["retry_ms"] == 0 and search.calls == []


def test_probe_uses_production_offline_grade():
    assert probe_grade("How do I configure VPN?", [VPN]) == "relevant"
    assert probe_grade("How do I configure VPN?", []) == "irrelevant"


def test_probe_validates_model_sources_without_routing():
    model = ScriptedModel(GradeDecision=[
        {"verdict": "relevant", "source_ids": ["IT-999"]},
        {"verdict": "relevant", "source_ids": ["IT-001"]},
    ])
    assert probe_grade("How do I configure VPN?", [VPN], model) == "ambiguous"
    assert probe_grade("How do I configure VPN?", [VPN], model) == "relevant"
    assert model.calls == [GradeDecision, GradeDecision]
