"""UI tests use a fake router and ticket service. No network or credentials."""
from pathlib import Path
from uuid import UUID

from streamlit.testing.v1 import AppTest
import pytest

from smartdesk import ui
from smartdesk.state import Domain
from smartdesk.tickets import TicketDecision

APP = Path(__file__).resolve().parents[1] / "app.py"


class FakeTickets:
    def __init__(self):
        self.drafts = {}
        self.issues = []
        self.writes = 0
        self.failure = False

    def pending(self, thread_id):
        return self.drafts.get(thread_id)

    def submit(self, thread_id, draft):
        self.drafts[thread_id] = draft
        return {}

    def decide(self, thread_id, decision):
        draft = self.drafts.pop(thread_id)
        if decision == TicketDecision.APPROVE:
            if self.failure:
                self.drafts[thread_id] = draft
                raise RuntimeError("sensitive failure details")
            self.writes += 1
            issue = {
                "number": self.writes, "title": draft.summary,
                "url": f"https://example.com/issues/{self.writes}",
                "status": "open", "labels": [draft.domain.value],
                "comment": "Received",
            }
            self.issues.append((draft.employee_email, issue))
            return issue
        return {}

    def list_tickets(self, email):
        return [issue for owner, issue in self.issues if owner == email]

    def detail(self, email, number):
        return next(issue for owner, issue in self.issues if owner == email and issue["number"] == number)


@pytest.fixture
def ui_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SMARTDESK_DB_PATH", str(tmp_path / "test.sqlite"))
    tickets = FakeTickets()
    monkeypatch.setattr(ui, "ticket_service", lambda: tickets)

    def route(messages, kind):
        prompt = messages[-1]["content"]
        actions = {
            "create": "create", "track": "track", "flickering": "escalate",
            "Create an IT support ticket": "create", "Track my tickets": "track",
        }
        return {"notice": "A policy answer." if prompt == "policy" else "How can I help?",
                "action": actions.get(prompt, "answer"), "domain": Domain.IT}

    monkeypatch.setattr(ui, "route_message", route)
    return tickets


def start_app():
    app = AppTest.from_file(APP, default_timeout=15).run()
    assert not app.exception
    return app


def send(app, prompt):
    app.chat_input[0].set_value(prompt).run()
    assert not app.exception


def button(app, label):
    return next(item for item in app.button if item.label == label)


def text_input(app, label):
    return next(item for item in app.text_input if item.label == label)


def text_area(app, label):
    return next(item for item in app.text_area if item.label == label)


def fill_draft(app, email="demo@example.com"):
    text_input(app, "Employee email").set_value(email)
    text_input(app, "Summary").set_value("VPN access")
    text_area(app, "Description").set_value("The demo account cannot connect.")
    button(app, "Review draft").click().run()
    assert not app.exception


def test_chat_refresh_new_conversation_and_private_state(ui_env):
    app = start_app()
    conversation_id = app.query_params["conversation"]
    assert UUID(conversation_id).version == 4
    send(app, "policy")
    app.run()
    assert [item.name for item in app.chat_message] == ["user", "assistant"]
    refreshed = AppTest.from_file(APP, default_timeout=15)
    refreshed.query_params["conversation"] = conversation_id
    refreshed.run()
    assert not refreshed.exception
    assert refreshed.chat_message[1].markdown[0].value == "A policy answer."
    button(refreshed, "New conversation").click().run()
    assert refreshed.query_params["conversation"] != conversation_id
    assert len(refreshed.chat_message) == 0


def test_edit_cancel_and_escalation_do_not_write(ui_env):
    app = start_app()
    send(app, "flickering")
    button(app, "Prepare ticket").click().run()
    assert text_area(app, "Description").value == "flickering"
    fill_draft(app)
    button(app, "Edit").click().run()
    assert text_input(app, "Summary").value == "VPN access"
    button(app, "Review draft").click().run()
    button(app, "Cancel").click().run()
    assert ui_env.writes == 0
    assert not app.exception


def test_approve_refresh_and_track(ui_env):
    app = start_app()
    send(app, "create")
    fill_draft(app)
    conversation_id = app.query_params["conversation"]
    refreshed = AppTest.from_file(APP, default_timeout=15)
    refreshed.query_params["conversation"] = conversation_id
    refreshed.run()
    button(refreshed, "Approve").click().run()
    refreshed.run()
    assert ui_env.writes == 1
    assert any("Ticket #1 was created" in item.markdown[0].value for item in refreshed.chat_message)
    send(refreshed, "track")
    text_input(refreshed, "Employee email").set_value("demo@example.com")
    button(refreshed, "Find tickets").click().run()
    button(refreshed, "View status").click().run()
    assert any("Ticket #1" in item.value for item in refreshed.markdown)
    assert not refreshed.exception


def test_failure_does_not_claim_success_and_can_retry(ui_env):
    app = start_app()
    send(app, "create")
    fill_draft(app)
    ui_env.failure = True
    button(app, "Approve").click().run()
    assert ui_env.writes == 0
    assert app.error
    assert "sensitive failure details" not in str([item.value for item in app.error])
    ui_env.failure = False
    button(app, "Approve").click().run()
    assert ui_env.writes == 1
    assert not app.exception


def test_invalid_link_and_unavailable_router_are_safe(ui_env, monkeypatch):
    app = AppTest.from_file(APP, default_timeout=15)
    app.query_params["conversation"] = "../../bad"
    app.run()
    assert UUID(app.query_params["conversation"]).version == 4

    def fail(*args):
        raise RuntimeError("secret")

    monkeypatch.setattr(ui, "route_message", fail)
    send(app, "policy")
    assert "couldn’t process" in app.chat_message[-1].markdown[0].value
    assert "secret" not in app.chat_message[-1].markdown[0].value


def test_tracking_empty_and_owner_isolation(ui_env):
    app = start_app()
    send(app, "create")
    fill_draft(app, "owner@example.com")
    button(app, "Approve").click().run()
    send(app, "track")
    text_input(app, "Employee email").set_value("other@example.com")
    button(app, "Find tickets").click().run()
    assert any("No tickets found" in item.value for item in app.info)
    assert not app.exception


def test_quick_start_and_selected_ticket_survive_return(ui_env):
    app = start_app()
    button(app, "Create a ticket").click().run()
    fill_draft(app)
    button(app, "Approve").click().run()
    send(app, "create")
    fill_draft(app)
    button(app, "Approve").click().run()
    send(app, "track")
    text_input(app, "Employee email").set_value("demo@example.com")
    button(app, "Find tickets").click().run()
    ticket_select = next(item for item in app.selectbox if item.label == "Ticket")
    ticket_select.select(2).run()
    button(app, "View status").click().run()
    button(app, "Back to chat").click().run()
    send(app, "track")
    button(app, "Find tickets").click().run()
    ticket_select = next(item for item in app.selectbox if item.label == "Ticket")
    assert ticket_select.value == 2
    assert not app.exception


def test_feedback_requires_review_and_saves_redacted_candidate(ui_env, tmp_path, monkeypatch):
    import json
    from smartdesk import feedback

    path = tmp_path / "candidates.jsonl"
    monkeypatch.setattr(feedback, "CANDIDATES_PATH", path)
    app = start_app()
    send(app, "VPN stopped working. Contact me at alex@example.com.")
    assert not path.exists()
    assert "alex@example.com" not in text_area(app, "Question").value
    button(app, "Save feedback").click().run()
    assert not app.exception
    assert json.loads(path.read_text()) == {
        "question": "VPN stopped working. Contact me at [REDACTED_EMAIL].",
        "response": "How can I help?",
        "feedback": "did_not_answer",
    }


def test_chat_limit_applies_before_router_and_survives_refresh(ui_env, monkeypatch):
    from smartdesk import input_limits

    monkeypatch.setattr(input_limits, "MAX_REQUESTS_PER_MINUTE", 1)
    app = start_app()
    send(app, "policy")
    url_id = app.query_params["conversation"]
    fresh = AppTest.from_file(APP, default_timeout=15)
    fresh.query_params["conversation"] = url_id
    fresh.run()
    send(fresh, "policy")
    assert any("chat limit" in item.value for item in fresh.warning)
    assert [item.name for item in fresh.chat_message] == ["user", "assistant"]
