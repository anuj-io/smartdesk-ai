"""Structured OpenAI-compatible model access for routing and evidence review."""

from typing import Literal, TypeVar

from pydantic import BaseModel, Field

from smartdesk.grading import Verdict
from smartdesk.state import Domain, Settings

Action = Literal["answer", "clarify", "decline", "escalate", "create", "track"]


class RouteDecision(BaseModel):
    action: Action
    domain: Domain | None = None


class GradeDecision(BaseModel):
    verdict: Verdict
    answer: str = ''
    source_ids: list[str] = Field(default_factory=list)


class RewriteDecision(BaseModel):
    query: str


Schema = TypeVar("Schema", bound=BaseModel)


def configured_model(settings: Settings):
    """Return no model when credentials are absent, allowing offline operation."""
    if not settings.llm_model or not settings.llm_api_key:
        return None
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url or None,
        temperature=0,
        timeout=20,
        max_retries=0,
    )


def structured_call(model, schema: type[Schema], system: str, content: str) -> Schema:
    """Validate structured responses, including responses from injected test models."""
    result = model.with_structured_output(schema, method="function_calling").invoke(
        [("system", system), ("human", content)]
    )
    return schema.model_validate(result)
