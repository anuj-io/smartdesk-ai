"""Local ticket snapshots and a portable, consistent SQL backup of the helpdesk."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from smartdesk.state import TicketDraft


def archive(connection: sqlite3.Connection, backend: str, issue: dict,
            draft: TicketDraft | None = None) -> None:
    """Run inside the same transaction that establishes ticket ownership."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS ticket_snapshots (
            backend TEXT NOT NULL, number INTEGER NOT NULL,
            summary TEXT NOT NULL, description TEXT NOT NULL, domain TEXT NOT NULL,
            title TEXT NOT NULL, status TEXT NOT NULL, labels TEXT NOT NULL,
            comment TEXT NOT NULL, url TEXT NOT NULL, saved_at TEXT NOT NULL,
            PRIMARY KEY (backend, number),
            FOREIGN KEY (backend, number) REFERENCES ticket_links(backend, number)
        )
    """)
    values = (issue["title"], issue["status"], json.dumps(issue["labels"]),
              issue["comment"], issue["url"], datetime.now(timezone.utc).isoformat())
    key = (backend, issue["number"])
    if draft is not None:
        connection.execute("""
            INSERT OR IGNORE INTO ticket_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, (*key, draft.summary, draft.description, str(draft.domain), *values))
    connection.execute("""
        UPDATE ticket_snapshots SET title=?, status=?, labels=?, comment=?, url=?, saved_at=?
        WHERE backend=? AND number=?
    """, (*values, *key))


def cached_issue(connection: sqlite3.Connection, backend: str, number: int,
                 employee_id: str) -> dict | None:
    if not connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ticket_snapshots'"
    ).fetchone():
        return None
    row = connection.execute("""
        SELECT number, title, status, labels, comment, url, saved_at AS cached_at
        FROM ticket_snapshots JOIN ticket_links USING (backend,number)
        WHERE backend=? AND number=? AND employee_id=?
    """, (backend, number, employee_id)).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["labels"] = json.loads(result["labels"])
    return result


def export_sql(db: Path, target: Path | None = None) -> Path:
    """SQLite's online backup API captures committed rows, including WAL contents."""
    target = target or db.with_suffix(db.suffix + ".sql")
    if target.resolve() == db.resolve() or target.suffix != ".sql":
        raise ValueError("Choose a separate .sql file.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(":memory:")) as copy:
        source.backup(copy)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                         suffix=".sql.tmp", delete=False) as out:
            temp = Path(out.name)
            try:
                for line in copy.iterdump():
                    out.write(line + "\n")
                out.flush()
                os.fsync(out.fileno())
            except BaseException:
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(os.getenv("SMARTDESK_DB_PATH", "data/smartdesk.sqlite")))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    print(export_sql(args.db, args.output))
