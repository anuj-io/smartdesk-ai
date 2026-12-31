"""Offline draft suggestions use only the relevant user text."""

import pytest

from smartdesk.draft_context import suggest_draft
from smartdesk.state import Domain, TicketDraft


def user(text):
    return {"role": "user", "content": text}


def assistant(text):
    return {"role": "assistant", "content": text}


def test_acceptance_uses_last_problem_and_never_assistant_text():
    messages = [
        user("How do I request annual leave?"),
        assistant("Annual leave policy."),
        user("My VPN disconnects every minute. Restarting did not help."),
        assistant("Would you like me to help create a support ticket? Contact fake@example.invalid."),
        user("Yes please!"),
    ]
    draft = suggest_draft(messages, email="demo@example.invalid", domain=Domain.IT)
    assert draft == TicketDraft(
        "demo@example.invalid", "My VPN disconnects every minute",
        "My VPN disconnects every minute. Restarting did not help.", Domain.IT,
    )


@pytest.mark.parametrize("user_request, expected", [
    ("Please create a ticket about my broken monitor.", "my broken monitor."),
    ("Can you open an HR ticket for my missing payslip?", "my missing payslip?"),
    ("I need a ticket because payroll is incorrect.", "payroll is incorrect."),
    ("Create a ticket for me about VPN access.", "VPN access."),
    ("My printer is broken, please create a ticket.", "My printer is broken"),
    ("Please create a ticket: my laptop won't start.", "my laptop won't start."),
])
def test_current_request_topic_wins(user_request, expected):
    draft = suggest_draft([user("My password is expired."), assistant("Old answer"), user(user_request)])
    assert draft.description == expected
    assert draft.employee_email == ""
    assert draft.domain is None


@pytest.mark.parametrize("boilerplate", [
    "Yes.", "Yes, please!", "Sure, go ahead.", "Go ahead", "Please create a ticket.",
    "Can you please create a support ticket?", "I need to create a ticket.",
    "Create a ticket for me please.", "Create a ticket for this.", "Create a ticket for this issue.",
])
def test_boilerplate_uses_previous_problem(boilerplate):
    draft = suggest_draft([user("My monitor keeps flickering."), assistant("An answer"), user(boilerplate)])
    assert draft.description == "My monitor keeps flickering."


def test_no_identity_or_assistant_text_is_inferred():
    messages = [assistant("Employee is fictional@example.invalid. The VPN is broken."), user("Yes please")]
    assert suggest_draft(messages) == TicketDraft()
    assert suggest_draft([user("My email is demo@example.invalid and my VPN is broken.")]).employee_email == ""


def test_unrelated_latest_turn_blocks_older_problem():
    messages = [user("My VPN is broken."), assistant("An answer"),
                user("What is the weather in London?"), assistant("An answer"), user("Create a ticket.")]
    assert suggest_draft(messages) == TicketDraft()


def test_generic_followup_does_not_replace_problem():
    messages = [user("How do I request annual leave?"), assistant("An answer"),
                user("How far in advance?"), assistant("An answer"), user("Yes please")]
    assert suggest_draft(messages, domain=Domain.HR).description == "How do I request annual leave?"


def test_long_summary_is_bounded_and_description_preserved():
    problem = "My laptop " + "keeps restarting " * 20 + "after login."
    draft = suggest_draft([user(problem)])
    assert len(draft.summary) <= 100
    assert draft.description == problem
