import json

import httpx
import pytest

from smartdesk import model
from smartdesk.grading import Verdict
from smartdesk.state import Domain, Settings


def test_gemini_dispatches_closed_decisions_and_text_separately(monkeypatch):
    calls = []
    key = "test-gemini-key"

    class Flash:
        def with_structured_output(self, schema, *, method):
            from langchain_core.runnables import RunnableLambda

            calls.append(schema)
            assert method == "function_calling"
            return RunnableLambda(lambda _: {"query": "company VPN"} if schema is model.RewriteDecision
                                  else {"excerpt": "Use the approved VPN client."})

    def chat(name, token, url):
        assert (name, token, url) == (model.GEMINI_TEXT_MODEL, key, model.GEMINI_OPENAI_URL)
        return Flash()

    def post(url, *, headers, json, timeout):
        assert url == model.GEMINI_DECISIONS_URL
        assert headers == {"x-goog-api-key": key}
        assert json["model"] == "gemini-decision-2"
        assert timeout == 20
        questions = json["questions"]
        if "route" in questions:
            assert "VPN" in json["input"]
            assert "latest turn" in questions["route"]["instructions"]
            choices = {"route": "answer_it"}
        else:
            assert all("type" in question for question in questions.values())
            choices = {"grade": "relevant", "citations": "sources_1"}
        return httpx.Response(200, json={"answers": {
            name: {"choice": choice} for name, choice in choices.items()
        }}, request=httpx.Request("POST", url))

    monkeypatch.setattr(model, "_chat_model", chat)
    monkeypatch.setattr(model.httpx, "post", post)
    settings = Settings(llm_base_url=model.GEMINI_OPENAI_URL, llm_api_key="other",
                        gemini_api_key=key)
    client = model.configured_model(settings)
    assert key not in repr(settings)
    assert model.structured_call(client, model.RouteDecision, "Route the latest turn", "VPN").domain == Domain.IT
    content = json.dumps({"question": "VPN?", "passages": [{"id": "IT-001"}]})
    grade = model.structured_call(client, model.GradeDecision, "Grade", content)
    assert grade.verdict == Verdict.RELEVANT
    assert grade.source_ids == ["IT-001"]
    assert grade.answer == ""
    assert model.structured_call(client, model.RewriteDecision, "Rewrite", "VPN?").query == "company VPN"
    assert model.structured_call(client, model.AnswerExcerpt, "Extract", "VPN?").excerpt
    assert calls == [model.RewriteDecision, model.AnswerExcerpt]


def test_gemini_key_does_not_activate_other_endpoints():
    assert model.configured_model(Settings(
        llm_base_url="https://example.invalid/v1", gemini_api_key="test-key"
    )) is None
    assert model.configured_model(Settings(llm_base_url=model.GEMINI_OPENAI_URL)) is None


def test_unrecognized_decision_cannot_supply_a_citation(monkeypatch):
    monkeypatch.setattr(model, "_chat_model", lambda *args: object())
    client = model.GeminiModel("test-key")

    def reply(url, **kwargs):
        return httpx.Response(200, request=httpx.Request("POST", url), json={"answers": {
            "grade": {"choice": "relevant"}, "citations": {"choice": "HR-999"},
        }})

    monkeypatch.setattr(model.httpx, "post", reply)
    with pytest.raises(ValueError, match="unknown decision"):
        model.structured_call(client, model.GradeDecision, "Grade",
                              '{"question":"VPN","passages":[{"id":"IT-001"}]}')
