import json

import httpx
import pytest

from smartdesk.model import (AnswerExcerpt, GradeDecision, RewriteDecision, RouteDecision,
                             configured_model, structured_call, uses_gemini)
from smartdesk.state import Settings


@pytest.mark.parametrize("schema,result", [
    (RouteDecision, {"action": "answer", "domain": "IT"}),
    (RewriteDecision, {"query": "reset password"}),
    (AnswerExcerpt, {"excerpt": "Reset password."}),
    (GradeDecision, {"verdict": "relevant"}),
])
def test_structured_bedrock(monkeypatch, schema, result):
    monkeypatch.setenv("LLM_PROVIDER", "bedrock")
    monkeypatch.setenv("GEMINI_API_KEY", "unused")
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "mock-token")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid")
    settings = Settings.from_env()
    assert not uses_gemini(settings) and "mock-token" not in repr(settings)

    def post(url, *, content, headers, timeout):
        assert url == "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1/chat/completions"
        assert headers["Authorization"] == "Bearer mock-token"
        body = json.loads(content)
        assert body["tool_choice"]["function"]["name"] == schema.__name__
        assert b"alex@example.com" not in content
        assert body["messages"][1]["role"] == "user"
        call = {"function": {"name": schema.__name__, "arguments": json.dumps(result)}}
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"tool_calls": [call]}}]})

    monkeypatch.setattr(httpx, "post", post)
    assert structured_call(configured_model(settings), schema, "system", "alex@example.com") == schema(**result)


def test_offline_and_invalid_region():
    assert configured_model(Settings(provider="offline", gemini_api_key="unused")) is None
    with pytest.raises(ValueError):
        configured_model(Settings(provider="bedrock", aws_region="example.org/"))


def test_session_signing(monkeypatch):
    pytest.importorskip("boto3")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "fictional")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "fictional")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "temporary")
    client = configured_model(Settings(provider="bedrock"))
    headers = client._headers(b"{}")
    assert "/us-east-1/bedrock/aws4_request" in headers["Authorization"]
    assert headers["X-Amz-Security-Token"] == "temporary"


@pytest.mark.parametrize("calls", [[], [{"function": {"name": "Wrong", "arguments": "{}"}}]])
def test_invalid_tool_rejected(monkeypatch, calls):
    def post(url, **kwargs):
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"tool_calls": calls}}]})

    monkeypatch.setattr(httpx, "post", post)
    client = configured_model(Settings(provider="bedrock", bedrock_token="fictional"))
    with pytest.raises(ValueError, match="Unexpected Bedrock"):
        structured_call(client, RouteDecision, "system", "question")
