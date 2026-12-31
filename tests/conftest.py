"""Credential-free fixtures shared by tests."""

import pytest

from smartdesk.retrieval import KnowledgeRecord
from smartdesk.state import Domain


@pytest.fixture
def sample_record() -> KnowledgeRecord:
    return KnowledgeRecord(
        id="IT-TEST-001",
        domain=Domain.IT,
        topic="test access",
        question="How do I request test access?",
        answer="Ask the test administrator.",
        source="Fictional test policy",
    )
