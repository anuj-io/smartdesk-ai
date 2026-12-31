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
