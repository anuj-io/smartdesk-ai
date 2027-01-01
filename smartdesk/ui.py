"""Streamlit helpdesk UI and local, refresh-safe conversation state."""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
import json
import os
from pathlib import Path
import sqlite3
from urllib.parse import urlparse
from uuid import UUID, uuid4

from smartdesk.draft_context import suggest_draft
from smartdesk.input_limits import MAX_CHAT_CHARS, bounded_history, reserve_request
from smartdesk.model import has_configured_model
from smartdesk.state import Domain, Settings, TicketDraft
from smartdesk.storage import DEFAULT_DATABASE


_SEARCH_MODES = ["Lexical", "FAISS", "Reranked FAISS"]


def database_path() -> Path:
    """Keep local conversation state alongside ticket checkpoints."""
    return Path(os.environ.get("SMARTDESK_DB_PATH", str(DEFAULT_DATABASE)))


def empty_conversation() -> dict:
    search = os.getenv("SMARTDESK_SEARCH", "Lexical")
    return {
        "messages": [],
        "email": "",
        "mode": "chat",
        "draft": {},
        "selected": None,
        "tickets": [],
        "feedback": None,
        "retriever": search if search in _SEARCH_MODES else "Lexical",
    }


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=15)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS ui_conversations "
        "(id TEXT PRIMARY KEY, state TEXT NOT NULL)"
    )
    return connection


def load_conversation(path: Path, conversation_id: str) -> dict | None:
    connection = _connect(path)
    try:
        row = connection.execute(
            "SELECT state FROM ui_conversations WHERE id = ?", (conversation_id,)
        ).fetchone()
        if row is None:
            return None
        state = empty_conversation()
        state.update(json.loads(row[0]))
        return state
    finally:
        connection.close()


def save_conversation(path: Path, conversation_id: str, state: dict) -> None:
    connection = _connect(path)
    try:
        with connection:
            connection.execute(
                "INSERT INTO ui_conversations (id, state) VALUES (?, ?) "
                "ON CONFLICT(id) DO UPDATE SET state = excluded.state",
                (conversation_id, json.dumps(state)),
            )
    finally:
        connection.close()


def open_conversation(path: Path, requested: str | None) -> tuple[str, dict]:
    """Only resume known random IDs. Unknown or malformed links start fresh."""
    if requested:
        try:
            parsed = UUID(requested)
            if parsed.version == 4 and str(parsed) == requested:
                state = load_conversation(path, requested)
                if state is not None:
                    return requested, state
        except (ValueError, AttributeError):
            pass
    conversation_id = str(uuid4())
    state = empty_conversation()
    save_conversation(path, conversation_id, state)
    return conversation_id, state


def draft_from_dict(values: dict) -> TicketDraft:
    domain = values.get("domain")
    return TicketDraft(
        employee_email=values.get("employee_email", ""),
        summary=values.get("summary", ""),
        description=values.get("description", ""),
        domain=Domain(domain) if domain in (Domain.IT, Domain.HR) else None,
    )


@lru_cache(maxsize=3)
def make_retriever(kind: str):
    if kind == "FAISS":
        from smartdesk.index import load_index

        return load_index()
    if kind == "Reranked FAISS":
        from smartdesk.rerank import RerankedRetriever

        return RerankedRetriever(make_retriever("FAISS"), make_retriever("Lexical"))
    from smartdesk.index import LocalRetriever

    return LocalRetriever()


def route_message(messages: list[dict], kind: str) -> dict:
    from smartdesk.supervisor import build_supervisor

    try:
        retriever = make_retriever(kind)
    except Exception:
        if kind in {"FAISS", "Reranked FAISS"}:
            raise RetrievalUnavailable from None
        raise
    graph = build_supervisor(retriever, Settings.from_env())
    return graph.invoke({"messages": messages})


class RetrievalUnavailable(Exception):
    """The optional local index could not be loaded."""


def failure_message(error: Exception, fallback: str) -> str:
    """Only display messages explicitly marked safe by the ticket service."""
    try:
        from smartdesk.github import TicketError
    except ImportError:
        return fallback
    return str(error) if isinstance(error, TicketError) else fallback


def ticket_service():
    from smartdesk.tickets import TicketService

    return TicketService(database_path(), Settings.from_env())


def add_notice(state: dict, message: str) -> None:
    state["messages"].append({"role": "assistant", "content": message})


def handle_message(state: dict, prompt: str) -> None:
    """Route one new message. No ticket is created by routing."""
    state["feedback"] = None
    state["messages"].append({"role": "user", "content": prompt})
    try:
        result = route_message(bounded_history(state["messages"]), state["retriever"])
        notice = result.get("notice") or "Could you clarify your request?"
        action = result.get("action", "clarify")
        add_notice(state, str(notice))
        if action in ("answer", "escalate", "clarify", "decline"):
            state["feedback"] = {"question_index": len(state["messages"]) - 2, "saved": False}
        domain = result.get("domain")
        if action == "create" or (action == "escalate" and domain in (Domain.IT, Domain.HR)):
            state["draft"] = asdict(suggest_draft(
                bounded_history(state["messages"]),
                email=state["email"], domain=Domain(domain) if domain else None,
            ))
            state["mode"] = "compose" if action == "create" else "offer"
        elif action == "track":
            state["mode"] = "track"
    except RetrievalUnavailable:
        add_notice(state, "FAISS could not be loaded. Build the local index or switch to Lexical in the sidebar.")
    except Exception:
        add_notice(state, "I couldn’t process that request. Please try again.")


def render_feedback(state: dict, conversation_id: str, path: Path) -> None:
    import streamlit as st
    from smartdesk.feedback import CANDIDATES_PATH, feedback_text, record_candidate

    feedback = state.get("feedback")
    if not feedback:
        return
    if feedback["saved"]:
        st.caption("Feedback saved for review.")
        return
    index = feedback["question_index"]
    messages = state["messages"]
    with st.expander("Didn't answer my question"):
        st.caption("Review the redacted text before saving it as a local evaluation candidate.")
        with st.form(f"feedback_{conversation_id}_{index}"):
            question = st.text_area("Question", value=feedback_text(messages[index]["content"]),
                                    max_chars=MAX_CHAT_CHARS)
            response = st.text_area("Answer", value=feedback_text(messages[index + 1]["content"], 2 * MAX_CHAT_CHARS),
                                    max_chars=2 * MAX_CHAT_CHARS)
            send = st.form_submit_button("Save feedback")
        if send:
            try:
                record_candidate(CANDIDATES_PATH, question, response)
            except (OSError, ValueError):
                st.error("Feedback could not be saved. Check the question and try again.")
                return
            feedback["saved"] = True
            save_conversation(path, conversation_id, state)
            st.rerun()


def safe_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    return value if parsed.scheme in ("https", "http") and parsed.netloc else None


def issue_from_result(result: dict) -> dict:
    if isinstance(result.get("issue"), dict):
        return result["issue"]
    return result


def issue_notice(issue: dict) -> str:
    number = issue.get("number")
    if not number:
        return "Your decision was saved. Check ticket tracking for the latest status."
    url = safe_url(issue.get("url"))
    return f"Ticket #{number} was created." + (f" [Open ticket]({url})" if url else "")


def render_app() -> None:
    import streamlit as st

    path = database_path()
    requested = st.query_params.get("conversation")
    conversation_id, state = open_conversation(path, requested)
    if requested != conversation_id:
        st.query_params["conversation"] = conversation_id

    def save_and_rerun() -> None:
        save_conversation(path, conversation_id, state)
        st.rerun()

    def submit_chat(prompt: str) -> None:
        if not prompt.strip():
            return
        if len(prompt) > MAX_CHAT_CHARS:
            st.warning(f"Keep each message under {MAX_CHAT_CHARS + 1:,} characters.")
            return
        try:
            admitted = reserve_request(path, conversation_id)
        except sqlite3.Error:
            st.error("Chat is temporarily unavailable. Try again.")
            return
        if not admitted:
            st.warning("This conversation has reached its chat limit. Try again in a minute.")
            return
        handle_message(state, prompt)
        save_and_rerun()

    st.title("SmartDesk AI")
    st.caption("IT and HR helpdesk · Policy answers, support tickets and updates")

    with st.sidebar:
        st.header("Workspace")
        settings = Settings.from_env()
        st.caption("Private GitHub tickets" if settings.github_repository else "Local demo · Tickets stay in SQLite")
        if settings.provider == "bedrock":
            st.caption("Amazon Bedrock selected · Offline fallback enabled")
        elif settings.provider not in {"auto", "offline"}:
            st.warning("Unknown LLM_PROVIDER. Using offline policy search.")
        else:
            st.caption("Model-assisted answers" if has_configured_model(settings) else "Offline policy search")
        if st.button("New conversation", use_container_width=True):
            new_id, _ = open_conversation(path, None)
            st.query_params["conversation"] = new_id
            st.rerun()
        kind = st.selectbox(
            "Knowledge search", _SEARCH_MODES,
            index=_SEARCH_MODES.index(state["retriever"]),
            key=f"retriever_{conversation_id}",
            help="FAISS modes need a local index. Reranked FAISS reorders ten candidates before evidence review.",
        )
        if kind != state["retriever"]:
            state["retriever"] = kind
            save_conversation(path, conversation_id, state)
        st.caption("Conversation links restore this local session. Keep the link private.")
        st.caption("Use fictional employee details for the demo.")

    # A checkpoint may have been saved just before the UI state was saved.
    if state["mode"] == "chat":
        try:
            pending = ticket_service().pending(conversation_id)
            if pending is not None:
                state["draft"] = asdict(pending)
                state["mode"] = "preview"
                save_conversation(path, conversation_id, state)
        except Exception:
            pass

    if not state["messages"]:
        st.info("Ask an IT or HR policy question, request a ticket, or check an existing ticket.")
        st.caption("Try a question or start a ticket")
        examples = (
            ("VPN setup", "How do I configure the company VPN?"),
            ("Annual leave", "How do I request annual leave?"),
            ("Create a ticket", "Create an IT support ticket"),
            ("Track tickets", "Track my tickets"),
        )
        for offset in (0, 2):
            for column, (label, question) in zip(st.columns(2), examples[offset:offset + 2]):
                if column.button(label, key=f"example_{label}", use_container_width=True):
                    submit_chat(question)
    for message in state["messages"]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    render_feedback(state, conversation_id, path)

    mode = state["mode"]
    if mode == "offer":
        st.subheader("Need more help?")
        st.write("The available policies don’t cover this question. You can prepare a support ticket.")
        left, right = st.columns(2)
        if left.button("Prepare ticket", key="offer_prepare"):
            state["mode"] = "compose"
            save_and_rerun()
        if right.button("No thanks", key="offer_cancel"):
            state["mode"] = "chat"
            state["draft"] = {}
            add_notice(state, "No ticket was created.")
            save_and_rerun()
    elif mode == "compose":
        st.subheader("Prepare a ticket")
        draft = draft_from_dict(state["draft"])
        with st.form("ticket_compose"):
            email = st.text_input("Employee email", value=draft.employee_email)
            summary = st.text_input("Summary", value=draft.summary, max_chars=200)
            description = st.text_area("Description", value=draft.description, height=140)
            domain = st.selectbox("Department", [Domain.IT.value, Domain.HR.value],
                                  index=1 if draft.domain == Domain.HR else 0)
            submitted = st.form_submit_button("Review draft")
        if submitted:
            state["draft"] = asdict(TicketDraft(email.strip(), summary.strip(), description.strip(), Domain(domain)))
            state["email"] = email.strip().lower()
            save_conversation(path, conversation_id, state)
            if not _valid_email(email) or not summary.strip() or not description.strip():
                st.error("Enter a valid email, summary and description.")
            else:
                try:
                    ticket_service().submit(conversation_id, draft_from_dict(state["draft"]))
                    state["mode"] = "preview"
                    save_and_rerun()
                except Exception as error:
                    st.error(failure_message(error, "The draft couldn’t be saved. Please try again."))
        if st.button("Cancel draft", key="compose_cancel"):
            state["mode"] = "chat"
            state["draft"] = {}
            add_notice(state, "The draft was cancelled.")
            save_and_rerun()
    elif mode == "preview":
        st.subheader("Review ticket")
        draft = draft_from_dict(state["draft"])
        st.write("**Employee**")
        st.text(draft.employee_email)
        st.write("**Department**")
        st.text(str(draft.domain or "IT"))
        st.write("**Summary**")
        st.text(draft.summary)
        st.write("**Description**")
        st.text(draft.description)
        st.caption("A ticket is created only after you approve this draft.")
        approve, edit, cancel = st.columns(3)
        from smartdesk.tickets import TicketDecision

        decision = None
        if approve.button("Approve", key="ticket_approve"):
            decision = TicketDecision.APPROVE
        elif edit.button("Edit", key="ticket_edit"):
            decision = TicketDecision.EDIT
        elif cancel.button("Cancel", key="ticket_cancel"):
            decision = TicketDecision.CANCEL
        if decision is not None:
            try:
                result = ticket_service().decide(conversation_id, decision)
                if decision == TicketDecision.EDIT:
                    state["mode"] = "compose"
                elif decision == TicketDecision.CANCEL:
                    state["mode"] = "chat"
                    state["draft"] = {}
                    add_notice(state, "The draft was cancelled.")
                else:
                    state["mode"] = "chat"
                    state["draft"] = {}
                    add_notice(state, issue_notice(issue_from_result(result)))
                    if result.get("backup_warning"):
                        add_notice(state, "Ticket saved to SQLite. SQL export failed. Check disk space and run the backup command.")
                save_and_rerun()
            except Exception as error:
                st.error(failure_message(error, "The decision couldn’t be completed. Please retry or check ticket tracking."))
    elif mode in ("track", "results"):
        st.subheader("Track tickets")
        with st.form("ticket_lookup"):
            email = st.text_input("Employee email", value=state["email"], key="lookup_email")
            lookup = st.form_submit_button("Find tickets")
        if lookup:
            if not _valid_email(email):
                st.error("Enter a valid employee email.")
            else:
                try:
                    tickets = ticket_service().list_tickets(email.strip())
                    normalized_email = email.strip().lower()
                    if state["email"].lower() != normalized_email or not any(
                        item.get("number") == state["selected"] for item in tickets
                    ):
                        state["selected"] = None
                    state["email"] = normalized_email
                    state["tickets"] = tickets
                    state["mode"] = "results"
                    save_and_rerun()
                except Exception as error:
                    st.error(failure_message(error, "Tickets couldn’t be loaded. Please try again."))
        if mode == "results":
            tickets = state["tickets"]
            if not tickets:
                st.info("No tickets found for this email.")
            else:
                numbers = [item["number"] for item in tickets if "number" in item]
                if numbers:
                    titles = {item["number"]: item.get("title", "") for item in tickets if "number" in item}
                    selected = st.selectbox(
                        "Ticket", numbers,
                        index=numbers.index(state["selected"]) if state["selected"] in numbers else 0,
                        format_func=lambda number: f"#{number} · {titles[number]}",
                        key=f"ticket_select_{conversation_id}",
                    )
                    if st.button("View status", key="view_status"):
                        state["selected"] = selected
                        save_conversation(path, conversation_id, state)
                    if state["selected"] is not None:
                        try:
                            detail = ticket_service().detail(state["email"], state["selected"])
                            render_issue(detail)
                        except Exception as error:
                            st.error(failure_message(error, "Ticket details couldn’t be loaded or access was denied."))
        if st.button("Back to chat", key="track_back"):
            state["mode"] = "chat"
            state["tickets"] = []
            save_and_rerun()

    prompt = st.chat_input("Ask an IT or HR question", max_chars=MAX_CHAT_CHARS, disabled=mode != "chat")
    if prompt and mode == "chat":
        submit_chat(prompt)


def _valid_email(value: str) -> bool:
    parts = value.strip().split("@")
    return len(parts) == 2 and bool(parts[0]) and "." in parts[1] and " " not in value


def render_issue(issue: dict) -> None:
    import streamlit as st

    st.markdown(f"**Ticket #{issue.get('number', '—')} · {issue.get('title', '')}**")
    if issue.get("backup_warning"):
        st.warning("SQLite is up to date. SQL export failed. Check disk space and run the backup command.")
    if issue.get("cached_at"):
        st.warning(f"GitHub is unavailable. Showing the last saved status from {issue['cached_at']}.")
    st.write(f"Status: {issue.get('status', 'unknown')}")
    labels = [x for x in issue.get("labels") or [] if "employee_id:" not in str(x)]
    if labels:
        st.write("Labels: " + ", ".join(str(label.get("name", "")) if isinstance(label, dict) else str(label) for label in labels))
    comment = issue.get("comment")
    if comment:
        st.write("Latest comment")
        st.text(str(comment.get("body", "") if isinstance(comment, dict) else comment))
    url = safe_url(issue.get("url"))
    if url:
        st.link_button("Open ticket", url)
