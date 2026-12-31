"""Checkpointed ticket approval, creation and employee-owned tracking."""

import json
import re
from enum import StrEnum
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

import sqlite3
from smartdesk.backup import archive, cached_issue, export_sql
from smartdesk.github import ServiceOffline, GitHubClient, IssueRejected, TicketError
from smartdesk.state import Domain, Settings, TicketDraft
from smartdesk.storage import (
    checkpoint_database,
    employee_id_for,
    initialize_ticket_store,
    link_ticket,
    open_database,
    owned_numbers,
    owns_ticket,
    set_request_state,
    ticket_operation,
    ticket_request,
)

__all__ = ["TicketDecision", "TicketDraft", "TicketError", "TicketService"]


class TicketDecision(StrEnum):
    APPROVE = "approve"
    EDIT = "edit"
    CANCEL = "cancel"


class _TicketState(TypedDict, total=False):
    draft: dict
    request_id: str
    backend: str
    decision: str
    result: dict


def _normalize_email(email: str) -> str:
    if not isinstance(email, str):
        raise TicketError("Enter a valid employee email.")
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise TicketError("Enter a valid employee email.")
    return email


def _draft_data(draft: TicketDraft) -> dict:
    if not isinstance(draft, TicketDraft):
        raise TicketError("Enter a ticket draft before requesting approval.")
    email = _normalize_email(draft.employee_email)
    if not isinstance(draft.summary, str) or not isinstance(draft.description, str):
        raise TicketError("Enter a summary and description.")
    summary, description = draft.summary.strip(), draft.description.strip()
    if not summary or len(summary) > 256 or not description:
        raise TicketError("Enter a summary of up to 256 characters and a description.")
    try:
        domain = Domain(draft.domain) if draft.domain else None
    except ValueError:
        raise TicketError("Choose IT or HR for the ticket.") from None
    if domain is None:
        words = set(re.findall(r"\b\w+\b", f"{summary} {description}".lower()))
        domain = Domain.HR if words & {
            "hr", "payroll", "leave", "vacation", "benefits", "salary", "holiday"
        } else Domain.IT
    return {
        "employee_email": email,
        "summary": summary,
        "description": description,
        "domain": domain.value,
    }


def _as_draft(data: dict) -> TicketDraft:
    return TicketDraft(
        employee_email=data["employee_email"],
        summary=data["summary"],
        description=data["description"],
        domain=Domain(data["domain"]),
    )


def _approval_node(state: _TicketState) -> dict:
    from langgraph.types import interrupt

    decision = interrupt({"draft": state["draft"]})
    if decision not in tuple(item.value for item in TicketDecision):
        raise TicketError("Choose approve, edit or cancel.")
    return {"decision": decision}


class TicketService:
    """A persistent approval workflow and ownership-scoped ticket reader."""

    def __init__(self, db_path: Path, settings: Settings):
        self.db_path = Path(db_path)
        self.settings = settings
        repo = settings.github_repository.strip()
        self.backend = f"github:{repo.lower()}" if repo else "local"
        initialize_ticket_store(self.db_path)

    def _graph(self, saver):
        from langgraph.graph import END, START, StateGraph

        graph = StateGraph(_TicketState)
        graph.add_node("approval", _approval_node)
        graph.add_node("create_issue", self._create_issue)
        graph.add_edge(START, "approval")
        graph.add_conditional_edges(
            "approval",
            lambda state: state["decision"],
            {"approve": "create_issue", "edit": END, "cancel": END},
        )
        graph.add_edge("create_issue", END)
        return graph.compile(checkpointer=saver)

    @staticmethod
    def _config(thread_id: str) -> dict:
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise TicketError("A conversation ID is required.")
        return {"configurable": {"thread_id": f"smartdesk-tickets:{thread_id}"}}

    def submit(self, thread_id: str, draft: TicketDraft) -> dict:
        """Pause for approval. Repeated submissions of the same draft are safe."""
        config = self._config(thread_id)
        data = _draft_data(draft)
        try:
            with ticket_operation(self.db_path), checkpoint_database(self.db_path) as saver:
                graph = self._graph(saver)
                snapshot = graph.get_state(config)
                if snapshot.next:
                    if snapshot.next == ("approval",) and snapshot.values.get("draft") == data:
                        return {}
                    raise TicketError("Resolve the current ticket before submitting another draft.")
                if (
                    snapshot.values.get("decision") == "approve"
                    and snapshot.values.get("draft") == data
                    and snapshot.values.get("backend") == self.backend
                ):
                    return {}
                graph.invoke(
                    {
                        "draft": data,
                        "request_id": uuid4().hex,
                        "backend": self.backend,
                        "decision": "",
                        "result": {},
                    },
                    config,
                )
                return {}
        except TicketError:
            raise
        except Exception:
            raise TicketError("The ticket draft could not be saved. Try again later.") from None

    def pending(self, thread_id: str) -> TicketDraft | None:
        """Return the draft waiting for review or an approved creation retry."""
        config = self._config(thread_id)
        try:
            with ticket_operation(self.db_path), checkpoint_database(self.db_path) as saver:
                snapshot = self._graph(saver).get_state(config)
                if snapshot.next in (("approval",), ("create_issue",)):
                    return _as_draft(snapshot.values["draft"])
                return None
        except TicketError:
            raise
        except Exception:
            raise TicketError("The ticket draft could not be loaded. Try again later.") from None

    def decide(self, thread_id: str, decision: TicketDecision) -> dict:
        """Resume the saved interrupt. Approval is the sole route to issue creation."""
        from langgraph.types import Command

        config = self._config(thread_id)
        try:
            decision = TicketDecision(decision)
        except (TypeError, ValueError):
            raise TicketError("Choose approve, edit or cancel.") from None
        try:
            with ticket_operation(self.db_path), checkpoint_database(self.db_path) as saver:
                graph = self._graph(saver)
                snapshot = graph.get_state(config)
                state = snapshot.values
                if snapshot.next == ("approval",):
                    if decision == TicketDecision.APPROVE and state.get("backend") != self.backend:
                        raise TicketError("The ticket destination changed. Edit and review the draft again.")
                    result = graph.invoke(Command(resume=decision.value), config)
                elif snapshot.next == ("create_issue",):
                    if decision != TicketDecision.APPROVE:
                        raise TicketError("Approval was already recorded. Check creation before continuing.")
                    result = graph.invoke(None, config)
                elif not snapshot.next and state.get("decision") == decision.value:
                    result = state
                else:
                    raise TicketError("There is no ticket waiting for that decision.")
                if decision == TicketDecision.EDIT:
                    return {"draft": _as_draft(result["draft"])}
                if decision == TicketDecision.CANCEL:
                    return {}
                issue = dict(result.get("result", {}))
                try:
                    export_sql(self.db_path)
                except (OSError, sqlite3.Error, ValueError):
                    issue["backup_warning"] = True
                return issue
        except TicketError:
            raise
        except Exception:
            raise TicketError("Ticket processing could not be completed. Check again later.") from None

    def _create_issue(self, state: _TicketState) -> dict:
        if state.get("decision") != TicketDecision.APPROVE or state.get("backend") != self.backend:
            raise TicketError("Ticket creation requires approval for this destination.")
        draft = state["draft"]
        request_id = state["request_id"]
        employee_id = employee_id_for(self.db_path, draft["employee_email"], create=True)
        if employee_id is None:
            raise TicketError("The employee identity could not be saved.")
        request = ticket_request(self.db_path, request_id, self.backend, employee_id)
        labels = [draft["domain"], f"employee_id:{employee_id}"]
        marker = f"<!-- smartdesk-request:{request_id} -->"
        body = f"{draft['description']}\n\n{marker}"
        if request["state"] == "complete":
            number = request["number"]
        elif self.backend == "local":
            with open_database(self.db_path) as connection:
                connection.execute(
                    "INSERT OR IGNORE INTO simulated_tickets (request_id, title, body, labels) VALUES (?, ?, ?, ?)",
                    (request_id, draft["summary"], body, json.dumps(labels)),
                )
                number = connection.execute(
                    "SELECT number FROM simulated_tickets WHERE request_id = ?", (request_id,)
                ).fetchone()["number"]
            self._link(request_id, number, employee_id, draft, labels)
        else:
            with GitHubClient(self.settings) as github:
                if request["state"] == "creating":
                    found = github.find_request(marker)
                    if found is None:
                        raise TicketError(
                            "Creation is still unconfirmed. Check again or contact the ticket administrator."
                        )
                    number = found.get("number")
                else:
                    github.ensure_labels(labels)
                    # Persist intent before the non-idempotent POST.
                    set_request_state(self.db_path, request_id, "creating")
                    try:
                        issue = github.create_issue(draft["summary"], body, labels)
                    except IssueRejected:
                        set_request_state(self.db_path, request_id, "ready")
                        raise
                    number = issue.get("number")
                if not isinstance(number, int) or number <= 0:
                    raise TicketError("Issue creation could not be confirmed. Check again before retrying.")
                self._link(request_id, number, employee_id, draft, labels)
        return {"result": self._detail_for(employee_id, number)}

    def _link(self, request_id, number, employee_id, draft, labels):
        repo = self.settings.github_repository.strip()
        url = f"https://github.com/{repo}/issues/{number}" if repo else f"local://tickets/{number}"
        issue = dict(number=number, title=draft["summary"], status="open", labels=labels,
                     comment="", url=url)
        link_ticket(self.db_path, request_id, self.backend, number, employee_id,
                    draft=_as_draft(draft), issue=issue)

    def _detail_for(self, employee_id: str, number: int) -> dict:
        if not owns_ticket(self.db_path, self.backend, employee_id, number):
            raise TicketError("Ticket not found for this employee.")
        if self.backend == "local":
            with open_database(self.db_path) as connection:
                row = connection.execute(
                    "SELECT * FROM simulated_tickets WHERE number = ?", (number,)
                ).fetchone()
            if row is None:
                raise TicketError("Ticket not found for this employee.")
            return {
                "number": number,
                "title": row["title"],
                "url": f"local://tickets/{number}",
                "status": row["status"],
                "labels": json.loads(row["labels"]),
                "comment": row["comment"],
            }
        try:
            with GitHubClient(self.settings) as github:
                issue = github.issue_detail(number)
        except ServiceOffline:
            with open_database(self.db_path) as connection:
                saved = cached_issue(connection, self.backend, number, employee_id)
            if saved:
                return saved
            raise
        if f"employee_id:{employee_id}" not in issue["labels"]:
            raise TicketError("Ticket ownership could not be verified.")
        if issue["number"] != number:
            raise TicketError("Unexpected ticket number.")
        with open_database(self.db_path) as connection:
            previous = cached_issue(connection, self.backend, number, employee_id)
            archive(connection, self.backend, issue)
        if previous and any(previous.get(k) != v for k, v in issue.items()):
            try:
                export_sql(self.db_path)
            except (OSError, sqlite3.Error, ValueError):
                issue["backup_warning"] = True
        return issue

    def list_tickets(self, email: str) -> list[dict]:
        """List only locally linked issues for the normalized employee email."""
        email = _normalize_email(email)
        try:
            employee_id = employee_id_for(self.db_path, email)
            if employee_id is None:
                return []
            return [
                self._detail_for(employee_id, number)
                for number in owned_numbers(self.db_path, self.backend, employee_id)
            ]
        except TicketError:
            raise
        except Exception:
            raise TicketError("Tickets could not be loaded. Try again later.") from None

    def detail(self, email: str, number: int) -> dict:
        """Read an issue only after checking its local ownership mapping."""
        email = _normalize_email(email)
        if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
            raise TicketError("Enter a valid ticket number.")
        try:
            employee_id = employee_id_for(self.db_path, email)
            if employee_id is None:
                raise TicketError("Ticket not found for this employee.")
            return self._detail_for(employee_id, number)
        except TicketError:
            raise
        except Exception:
            raise TicketError("The ticket could not be loaded. Try again later.") from None
