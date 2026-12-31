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

Pass a recent message window ending with the current user request. The
Streamlit app passes up to 12 messages, keeping the full chat locally. The result
preserves the supplied `messages` and includes `notice`, `action` and
`domain`. The caller adds the notice to its conversation history. Actions are
`answer`, `clarify`, `decline`, `escalate`, `create` and `track`. The domain is
`Domain.IT`, `Domain.HR` or `None`. The graph handles policy answers and ticket
intents. A `create` action starts a draft workflow in the caller. Issue writes
run in a separate ticket graph after approval.

## Retrieval and grading

The router distinguishes policy questions, unclear requests, unrelated requests
and ticket intents. Follow-ups can use the preceding user turns for context.
For a policy question, the graph searches only the selected domain and discards
any results from the other domain. It reviews the original question against the
retrieved passages. A relevant verdict must name valid retrieved source IDs.
Answers use the selected passages and include their IDs and source names.
Lexical, FAISS and Reranked FAISS are available in the app. See
[the reranking experiment](retrieval-next.md) for candidate counts and results.

An ambiguous verdict triggers one query rewrite and another search in the same
domain. An irrelevant verdict, an empty result, a search failure or a second
ambiguous verdict leads to an escalation offer. An offer never creates a ticket.
The caller must collect and obtain approval for a draft before any external
write. The graph can also return `create` after a direct request or acceptance
of its offer in a later turn.

Two explicit, independent questions in different departments can be split and
processed concurrently. Each gets its own search, verdict and citation checks.
The combined response uses department labels. If one branch lacks support,
the response identifies that gap and offers a separate ticket request.

## Model configuration

The Gemini integration sends routing and grading to Decision 2. Citation
choices are built from retrieved source IDs. Flash-Lite handles rewrites and
optional excerpts through Gemini's OpenAI-compatible endpoint. SmartDesk
validates excerpts against the source text and uses the full cited passage
when excerpt generation fails.

Generic OpenAI-compatible endpoints still use structured tool calls. See the
[README configuration](../README.md#semantic-search-and-model-setup) for keys
and model settings. Tests can inject a model through
`build_supervisor(retriever, settings, model=...)`. It must implement
LangChain's `with_structured_output` interface.

Model-bound messages are scrubbed for common identifiers and secret patterns.
Free-form personal details may still need manual redaction.

Without a configured model, the supervisor uses deterministic intent rules,
subject matching and a contextual query rewrite. This offline mode is
conservative and can offer escalation for paraphrases it cannot verify. A
model grading failure is treated as ambiguous and cannot produce an answer
without a successful review. Model calls have a timeout and no automatic
retries. Failures do not expose provider errors or credentials to chat.

## Checks

Run the credential-free checks from the repository root.

```sh
uv run --locked python -m pytest tests/test_supervisor.py tests/test_mixed.py tests/test_gemini_model.py tests/test_privacy.py -q
```

The tests use fictional records, scripted model responses and a mocked HTTP
transport for ChatOpenAI. They do not verify a live model endpoint or create
GitHub issues.
