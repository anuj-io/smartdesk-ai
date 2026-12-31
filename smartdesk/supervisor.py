"""Initial LangGraph supervisor scaffold."""

from smartdesk.state import HelpdeskState


def _not_ready(state: HelpdeskState) -> dict[str, str]:
    return {"notice": "Helpdesk routing is not available yet."}


def build_supervisor():
    """Build the skeleton graph without making model or external API calls."""
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(HelpdeskState)
    graph.add_node("not_ready", _not_ready)
    graph.add_edge(START, "not_ready")
    graph.add_edge("not_ready", END)
    return graph.compile()
