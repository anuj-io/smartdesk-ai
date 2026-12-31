"""Observe the supervisor's actual execution for evaluation."""

import re
from time import perf_counter

from smartdesk.retrieval import KnowledgeRecord
from smartdesk.state import Settings
from smartdesk.supervisor import build_supervisor


_CITATION = re.compile(r"^Source: \[([^\]]+)\]", re.MULTILINE)


def run_turn(graph, messages: list[dict]) -> dict:
    """Collect node updates from a compiled supervisor for one chat turn.

    Latency includes the whole stream. Retry time includes the rewrite and
    everything after it, and is zero when no rewrite occurs.
    """
    route = action = notice = ""
    domain = None
    retrieved: list[list[str]] = []
    verdicts: list[str] = []
    parts = None
    retry_start = None
    start = previous = perf_counter()
    for update in graph.stream({"messages": messages}, stream_mode="updates"):
        now = perf_counter()
        for node, state in update.items():
            if node == "route":
                route = state["action"]
                domain = str(state["domain"]) if state.get("domain") is not None else None
            if "action" in state:
                action = state["action"]
            if "notice" in state:
                notice = state["notice"]
            if node == "search":
                retrieved.append([record.id for record in state["records"]])
            elif node == "grade":
                verdicts.append(str(state["grade"].verdict))
            elif node == "mixed":
                parts = []
                for part in state["part_traces"]:
                    retrieved.extend(part["retrieved"])
                    verdicts.extend(part["verdicts"])
                    parts.append({
                        "domain": str(part["domain"]), "action": part["action"],
                        "retrieved": part["retrieved"], "verdicts": part["verdicts"],
                        "citations": _CITATION.findall(part["notice"]),
                    })
            elif node == "rewrite" and retry_start is None:
                retry_start = previous
        previous = now
    end = perf_counter()
    result = {
        "route": route,
        "action": action,
        "domain": domain,
        "notice": notice,
        "citations": _CITATION.findall(notice),
        "retrieved": retrieved,
        "verdicts": verdicts,
        "latency_ms": (end - start) * 1000,
        "retry_ms": (end - retry_start) * 1000 if retry_start is not None else 0.0,
    }
    if parts is not None:
        result["parts"] = parts
    return result


def probe_grade(question: str, records: list[KnowledgeRecord], model=None) -> str:
    """Run the production grade node directly, without routing or retrieval."""
    # The grade node uses only the supplied state. Invoking it preserves the
    # production model prompt, fallback behavior and source validation.
    graph = build_supervisor(None, Settings(), model=model)
    result = graph.nodes["grade"].invoke(
        {
            "question": question,
            "messages": [{"role": "user", "content": question}],
            "records": records,
        }
    )
    return str(result["grade"].verdict)
