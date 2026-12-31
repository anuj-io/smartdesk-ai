from dataclasses import replace
import sqlite3

import pytest

from smartdesk.grading import EvidenceGrade, Verdict
from smartdesk.retrieval import KnowledgeRecord
from smartdesk.state import Domain, Settings, TicketDraft
from smartdesk.storage import open_database
from smartdesk.supervisor import build_supervisor
from smartdesk.tickets import TicketDecision


def test_record_fixture(sample_record: KnowledgeRecord) -> None:
    assert sample_record.domain == Domain.IT
    with pytest.raises(ValueError, match="source"):
        replace(sample_record, source=" ")


def test_settings_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    settings = Settings.from_env()
    assert settings.llm_api_key == "test-key"
    assert settings.github_token == "test-token"
    assert "test-key" not in repr(settings)
    assert "test-token" not in repr(settings)


def test_ticket_and_grade_defaults() -> None:
    assert TicketDraft().domain is None
    assert TicketDecision("cancel") is TicketDecision.CANCEL
    assert EvidenceGrade(Verdict.AMBIGUOUS, "Insufficient context").source_ids == ()


def test_database_commits_and_rolls_back(tmp_path) -> None:
    path = tmp_path / "nested" / "test.sqlite"
    with open_database(path) as connection:
        connection.execute("CREATE TABLE example (value TEXT)")
        connection.execute("INSERT INTO example VALUES (?)", ("saved",))
    with pytest.raises(RuntimeError):
        with open_database(path) as connection:
            connection.execute("INSERT INTO example VALUES (?)", ("discarded",))
            raise RuntimeError("rollback")
    with open_database(path) as connection:
        assert [row["value"] for row in connection.execute("SELECT value FROM example")] == ["saved"]
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


def test_supervisor_clarifies_empty_conversation() -> None:
    from unittest.mock import Mock

    retriever = Mock()
    result = build_supervisor(retriever, Settings()).invoke({"messages": []})
    assert result["messages"] == []
    assert result["action"] == "clarify"
    assert result["domain"] is None
    retriever.search.assert_not_called()
