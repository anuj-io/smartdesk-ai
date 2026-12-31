"""Seed or verify a fictional local ticket and its rolling SQL backup.

Set SMARTDESK_DB_PATH to the database used by the application. For a
recreation check, pass the ID printed by seed to verify with --ticket-id.
"""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

from smartdesk.state import Domain, Settings, TicketDraft
from smartdesk.tickets import TicketDecision, TicketError, TicketService


OWNER = "recovery-demo@example.invalid"
OTHER_OWNER = "other-recovery-demo@example.invalid"
THREAD = "demo-recovery-v1"
TITLE = "Fictional recovery demo VPN request"
DRAFT = TicketDraft(
    employee_email=OWNER,
    summary=TITLE,
    description="The fictional demo VPN needs a configuration review.",
    domain=Domain.IT,
)


def check_database(path: Path, expected_id: int | None) -> int:
    """Check database integrity and the ticket through the local service."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite integrity check failed.")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("SQLite foreign key check failed.")

    # Explicit empty settings ensure this script never contacts GitHub.
    service = TicketService(path, Settings())
    matches = [ticket for ticket in service.list_tickets(OWNER) if ticket["title"] == TITLE]
    if len(matches) != 1:
        raise RuntimeError("Expected exactly one fictional demo ticket for the owner.")
    ticket = matches[0]
    number = ticket["number"]
    if not isinstance(number, int) or number <= 0 or (expected_id is not None and number != expected_id):
        raise RuntimeError("Ticket ID did not match.")
    if ticket["status"] != "open" or service.detail(OWNER, number) != ticket:
        raise RuntimeError("Ticket status or owner lookup did not match.")
    try:
        service.detail(OTHER_OWNER, number)
    except TicketError:
        pass
    else:
        raise RuntimeError("A different owner could access the demo ticket.")

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("""
            SELECT e.email, s.number, s.status, a.status, r.state, r.number
            FROM ticket_links l
            JOIN ticket_employees e ON e.employee_id = l.employee_id
            JOIN simulated_tickets s ON s.number = l.number AND s.request_id = l.request_id
            JOIN ticket_requests r ON r.request_id = l.request_id
                AND r.employee_id = l.employee_id AND r.backend = l.backend
            JOIN ticket_snapshots a ON a.backend = l.backend AND a.number = l.number
            WHERE l.backend = 'local' AND l.number = ?
        """, (number,)).fetchone()
    if row != (OWNER, number, "open", "open", "complete", number):
        raise RuntimeError("Ticket ownership, journal or snapshot did not match.")
    return number


def verify(path: Path, expected_id: int | None = None) -> int:
    backup = path.with_suffix(path.suffix + ".sql")
    if not path.is_file() or not backup.is_file():
        raise RuntimeError("Database or rolling SQL backup is missing.")
    number = check_database(path, expected_id)
    with tempfile.TemporaryDirectory(prefix="smartdesk-recovery-") as directory:
        restored = Path(directory) / "restored.sqlite"
        with closing(sqlite3.connect(restored)) as db:
            db.executescript(backup.read_text(encoding="utf-8"))
        check_database(restored, number)
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seed", "verify"))
    parser.add_argument("--ticket-id", type=int, help="Expected ID from seed (verify only)")
    args = parser.parse_args()
    if args.ticket_id is not None and (args.mode != "verify" or args.ticket_id <= 0):
        parser.error("--ticket-id must be positive and used with verify")
    location = os.environ.get("SMARTDESK_DB_PATH", "").strip()
    if not location:
        parser.error("SMARTDESK_DB_PATH must be set")
    path = Path(location)
    try:
        if args.mode == "seed":
            service = TicketService(path, Settings())
            service.submit(THREAD, DRAFT)
            issue = service.decide(THREAD, TicketDecision.APPROVE)
            number = verify(path, issue["number"])
        else:
            number = verify(path, args.ticket_id)
    except RuntimeError as error:
        print(f"Recovery check failed: {error}", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, ValueError, KeyError):
        print("Recovery check failed: database or ticket operation failed.", file=sys.stderr)
        return 1
    print(json.dumps({"mode": args.mode, "ticket_id": number, "status": "open"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
