# Gemini rollout verification and handoff

The rollout is on main through fb8fa04. Decision 2 handles routing and grading.
Flash-Lite handles rewrites and optional excerpts. The offline fallback remains
available. The model boundary redacts common identifiers and secrets. Chat input
and context are bounded, and users can review redacted feedback before saving
it to the local, ignored evals/candidates.jsonl file. Independent IT and HR
questions run in parallel. Suggested ticket drafts still require approval.

The 33-turn comparison improved final action accuracy from 26/33 with Qwen
to 31/33 with Gemini. The optional FAISS reranker raised expected source hits
from 18/20 with plain Gemini FAISS to 19/20. The historical mixed-domain label
still expects clarification. Scored against the new behavior, the reranked
run got 32/33 final actions right. The time-off case found its target policy
but escalated during grading. No unexpected ticket routes, cross-domain
citations, or false answers on near misses were observed in the reranked run.

All 158 tests passed locally and in [GitHub Actions](https://github.com/anuj-io/smartdesk-ai/actions/runs/53028822905).
Reproduce the live comparison with the commands in
[the evaluation guide](../evals/README.md). See [the scorecards](../evals/experiments/gemini-decisions/README.md)
for latency and caveats. Reranking stays optional pending results on unseen
queries. No rollout implementation work is outstanding.
