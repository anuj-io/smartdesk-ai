"""Bound work submitted to the chat model and retriever."""

from pathlib import Path
import time

from smartdesk.storage import open_database


MAX_CHAT_CHARS = 2000
MAX_CONTEXT_MESSAGES = 12
MAX_REQUESTS_PER_MINUTE = 10


def bounded_history(messages: list[dict]) -> list[dict]:
    """Preserve the latest request, with bounded context for older sessions."""
    history = messages[-MAX_CONTEXT_MESSAGES:]
    return [
        {"role": message["role"], "content": message["content"][:MAX_CHAT_CHARS]}
        for message in history
    ]


def reserve_request(path: Path, conversation_id: str) -> bool:
    """Use a shared sliding window so reruns and refreshes keep the same quota."""
    now = time.time()
    cutoff = now - 60
    with open_database(path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS ui_request_times (
                conversation_id TEXT NOT NULL,
                submitted_at REAL NOT NULL
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS ui_request_times_by_conversation
            ON ui_request_times (conversation_id, submitted_at)
        """)
        # Acquire the write lock before counting to avoid simultaneous admissions.
        connection.execute("DELETE FROM ui_request_times WHERE submitted_at <= ?", (cutoff,))
        total = connection.execute(
            "SELECT COUNT(*) FROM ui_request_times WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()[0]
        if total >= MAX_REQUESTS_PER_MINUTE:
            return False
        connection.execute("INSERT INTO ui_request_times VALUES (?, ?)", (conversation_id, now))
    return True
