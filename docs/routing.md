# Supervisor and corrective retrieval

The supervisor is a compiled LangGraph graph. Supply a domain-aware retriever
implementing `search(query, domain, *, limit=3)` and a `Settings` instance.

```python
from smartdesk.state import Settings
from smartdesk.supervisor import build_supervisor

graph = build_supervisor(retriever, Settings.from_env())
result = graph.invoke({
    "messages": [{"role": "user", "content": "How do I configure VPN?"}]
})
print(result["notice"])
```

Pass the full conversation on each invocation, ending with the current user
message. The result preserves `messages` and includes `notice`, `action` and
`domain`. The caller adds the notice to its conversation history. Actions are
`answer`, `clarify`, `decline`, `escalate`, `create` and `track`. The domain is
`Domain.IT`, `Domain.HR` or `None`. The graph only routes requests. A `create`
action starts a draft workflow in the caller and never writes an issue.

## Retrieval and grading

The router distinguishes policy questions, unclear requests, unrelated requests
and ticket intents. Follow-ups can use the preceding user turns for context.
For a policy question, the graph searches only the selected domain and discards
any results from the other domain. It reviews the original question against the
retrieved passages. A relevant verdict must name valid retrieved source IDs.
Answers use the selected passages and include their IDs and source names.

An ambiguous verdict triggers one query rewrite and another search in the same
domain. An irrelevant verdict, an empty result, a search failure or a second
ambiguous verdict leads to an escalation offer. An offer never creates a ticket.
The caller must collect and obtain approval for a draft before any external
write. The graph can also return `create` after a direct request or acceptance
of its offer in a later turn.

## Model configuration

Set `LLM_MODEL`, `LLM_API_KEY` and optionally `LLM_BASE_URL` to use an
OpenAI-compatible ChatOpenAI endpoint that supports tool calling. Calls use
structured schemas for routing, grading and rewriting. A model can also be
injected with `build_supervisor(retriever, settings, model=...)` for testing.
The injected model must implement LangChain's `with_structured_output` interface.

Without a configured model, the supervisor uses deterministic intent rules,
subject matching and a contextual query rewrite. This offline mode is
conservative and can offer escalation for paraphrases it cannot verify. A
model grading failure is treated as ambiguous and cannot produce an answer
without a successful review. Model calls have a timeout and no automatic
retries. Failures do not expose provider errors or credentials to chat.

## Checks

Run the credential-free checks from the repository root.

```sh
PYTHONPATH=. python -m pytest tests/test_supervisor.py tests/test_skeleton.py -q
```

The tests use fictional records, scripted model responses and a mocked HTTP
transport for ChatOpenAI. They do not verify a live model endpoint or create
GitHub issues.
