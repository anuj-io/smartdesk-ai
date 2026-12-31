# Gemini Decisions and Flash-Lite with FAISS

The original local Qwen baseline and the Gemini run used the same 33 turns,
handbook and FAISS index. The Gemini run includes the topic catalog prompt
experiment. See the [Qwen catalog-only run](../router-topics/qwen-faiss.md)
for the intermediate result of 27/33 correct final actions.

| Metric | Before | After |
|---|---:|---:|
| route accuracy | 28/33 | 33/33 |
| domain accuracy | 25/29 | 29/29 |
| final action accuracy | 26/33 | 31/33 |
| grounded source hit | 13/20 | 18/20 |
| false answers on near misses | 0/6 | 0/6 |
| false escalations on answerable | 2/20 | 2/20 |
| boundary create violations | 0/6 | 0/6 |
| cross domain citations | 0/13 | 0/18 |
| p50 ms | 5881.1 | 1099.1 |
| p95 ms | 8879.2 | 4414.2 |

**Improved** P02.1, P04.1, C04.3, B05.1, B07.1

**Regressed** None

P05.1 and P07.1 routed to HR. Their expected sources, HR-001 and HR-016,
were absent from the retrieved passages. Both requests escalated. All nine
fixed grading probes passed. Four rewrites rescued zero turns.

Decision 2 handled 33 route and 40 grade calls including the fixed probes.
Flash-Lite handled four rewrites and five excerpt calls. One excerpt failed,
so the app returned the complete cited policy. The other calls succeeded.

[Full scorecard](gemini-faiss.md) · [Turn data](gemini-faiss.json)
