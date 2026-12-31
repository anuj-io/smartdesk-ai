"""Shared state and domain types for the helpdesk."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TypedDict


class Domain(StrEnum):
    IT = "IT"
    HR = "HR"


class ChatMessage(TypedDict):
    role: str
    content: str


@dataclass(frozen=True)
class TicketDraft:
    employee_email: str = ""
    summary: str = ""
    description: str = ""
    domain: Domain | None = None


class HelpdeskState(TypedDict, total=False):
    thread_id: str
    messages: list[ChatMessage]
    domain: Domain | None
    draft: TicketDraft | None
    notice: str


@dataclass(frozen=True)
class Settings:
    """Configuration values. Secrets are excluded from the representation."""

    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str = field(default="", repr=False)
    github_token: str = field(default="", repr=False)
    github_repository: str = ""
    gemini_api_key: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "Settings":
        import os

        return cls(
            llm_base_url=os.getenv("LLM_BASE_URL", ""),
            llm_model=os.getenv("LLM_MODEL", ""),
            llm_api_key=os.getenv("LLM_API_KEY", ""),
            github_token=os.getenv("GITHUB_TOKEN", ""),
            github_repository=os.getenv("GITHUB_REPOSITORY", ""),
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        )
