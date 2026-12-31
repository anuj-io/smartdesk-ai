"""Interfaces for domain-specific knowledge retrieval."""

from dataclasses import dataclass
from typing import Protocol

from smartdesk.state import Domain


@dataclass(frozen=True)
class KnowledgeRecord:
    id: str
    domain: Domain
    topic: str
    question: str
    answer: str
    source: str

    def __post_init__(self) -> None:
        for name in ("id", "topic", "question", "answer", "source"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} must not be empty")


class Retriever(Protocol):
    def search(self, query: str, domain: Domain, *, limit: int = 3) -> list[KnowledgeRecord]:
        """Return matching records from the requested domain only."""
        ...
