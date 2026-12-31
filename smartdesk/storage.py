"""Local SQLite connection management."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sqlite3

DEFAULT_DATABASE = Path("data/smartdesk.sqlite")


@contextmanager
def open_database(path: Path = DEFAULT_DATABASE) -> Iterator[sqlite3.Connection]:
    """Commit on success, roll back on error, and always close the connection."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


@contextmanager
def ticket_operation(path: Path) -> Iterator[None]:
    """Serialize ticket workflow operations across processes using a separate DB."""
    path.parent.mkdir(parents=True, exist_ok=True)
    guard = sqlite3.connect(str(path) + "-guard", timeout=120)
    try:
        guard.execute("BEGIN IMMEDIATE")
        yield
    finally:
        guard.rollback()
        guard.close()


@contextmanager
def checkpoint_database(path: Path):
    """Open a checkpoint connection for the lifetime of one graph invocation."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False, timeout=30)
    try:
        yield SqliteSaver(connection)
    finally:
        connection.close()


def initialize_ticket_store(path: Path) -> None:
    """Create ownership, creation journal and offline issue tables."""
    with open_database(path) as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS ticket_employees (
                employee_id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS ticket_requests (
                request_id TEXT PRIMARY KEY,
                backend TEXT NOT NULL,
                employee_id TEXT NOT NULL REFERENCES ticket_employees(employee_id),
                state TEXT NOT NULL,
                number INTEGER
            );
            CREATE TABLE IF NOT EXISTS ticket_links (
                backend TEXT NOT NULL,
                number INTEGER NOT NULL,
                employee_id TEXT NOT NULL REFERENCES ticket_employees(employee_id),
                request_id TEXT NOT NULL UNIQUE REFERENCES ticket_requests(request_id),
                PRIMARY KEY (backend, number)
            );
            CREATE TABLE IF NOT EXISTS simulated_tickets (
                number INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                labels TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                comment TEXT NOT NULL DEFAULT ''
            );
        """)


def employee_id_for(path: Path, email: str, *, create: bool = False) -> str | None:
    """Resolve a normalized email to an opaque ID."""
    from uuid import uuid4

    with open_database(path) as connection:
        if create:
            connection.execute(
                "INSERT OR IGNORE INTO ticket_employees (employee_id, email) VALUES (?, ?)",
                (uuid4().hex, email),
            )
        row = connection.execute(
            "SELECT employee_id FROM ticket_employees WHERE email = ?", (email,)
        ).fetchone()
        return row["employee_id"] if row else None


def ticket_request(path: Path, request_id: str, backend: str, employee_id: str) -> dict:
    """Register or read the durable creation journal entry."""
    with open_database(path) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO ticket_requests VALUES (?, ?, ?, 'ready', NULL)",
            (request_id, backend, employee_id),
        )
        row = connection.execute(
            "SELECT * FROM ticket_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
        if row["backend"] != backend or row["employee_id"] != employee_id:
            raise ValueError("Ticket request does not match its original owner or backend.")
        return dict(row)


def set_request_state(path: Path, request_id: str, state: str) -> None:
    with open_database(path) as connection:
        connection.execute(
            "UPDATE ticket_requests SET state = ? WHERE request_id = ?", (state, request_id)
        )


def link_ticket(path: Path, request_id: str, backend: str, number: int, employee_id: str, *, draft, issue) -> None:
    """Record the issue and its owner atomically with the completed journal entry."""
    with open_database(path) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO ticket_links VALUES (?, ?, ?, ?)",
            (backend, number, employee_id, request_id),
        )
        row = connection.execute(
            "SELECT employee_id, request_id FROM ticket_links WHERE backend = ? AND number = ?",
            (backend, number),
        ).fetchone()
        if not row or row["employee_id"] != employee_id or row["request_id"] != request_id:
            raise ValueError("Ticket ownership could not be verified.")
        from smartdesk.backup import archive
        archive(connection, backend, issue, draft)
        connection.execute(
            "UPDATE ticket_requests SET state = 'complete', number = ? WHERE request_id = ?",
            (number, request_id),
        )


def owned_numbers(path: Path, backend: str, employee_id: str) -> list[int]:
    with open_database(path) as connection:
        return [
            row["number"]
            for row in connection.execute(
                "SELECT number FROM ticket_links WHERE backend = ? AND employee_id = ? ORDER BY number DESC",
                (backend, employee_id),
            )
        ]


def owns_ticket(path: Path, backend: str, employee_id: str, number: int) -> bool:
    with open_database(path) as connection:
        return connection.execute(
            "SELECT 1 FROM ticket_links WHERE backend = ? AND employee_id = ? AND number = ?",
            (backend, employee_id, number),
        ).fetchone() is not None
