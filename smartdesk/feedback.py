"""Local, reviewable collection of evaluation candidates."""

import json
import os
from pathlib import Path

from smartdesk.input_limits import MAX_CHAT_CHARS
from smartdesk.privacy import scrub_text


CANDIDATES_PATH = Path(__file__).resolve().parents[1] / "evals" / "candidates.jsonl"


def feedback_text(value: str, limit: int = MAX_CHAT_CHARS) -> str:
    # Redact before capping so a clipped identifier is also removed.
    return scrub_text(value).strip()[:limit]


def record_candidate(path: Path, question: str, response: str) -> None:
    question = feedback_text(question)
    if not question:
        raise ValueError("A candidate needs a question for review.")
    record = {"question": question, "response": feedback_text(response, 2 * MAX_CHAT_CHARS),
              "feedback": "did_not_answer"}
    path.parent.mkdir(parents=True, exist_ok=True)
    # Append one record at a time, even with concurrent Streamlit sessions.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        line = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
        if os.write(fd, line) != len(line):
            raise OSError("Could not save complete candidate.")
    finally:
        os.close(fd)
