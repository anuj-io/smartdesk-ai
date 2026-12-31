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

## Follow-up with reranking and chat guardrails

FAISS returned both missed policies in its first ten candidates. Mixing
the semantic rank with lexical scores raised recall@3 from 6/8 to 8/8 and
MRR@3 from 0.750 to 0.833 on the same paraphrases. The small phrase glossary
was developed on these cases. Evaluate unseen queries before generalizing.

On the same 33-turn set, the reranked Gemini run raised expected-source hits
from 18/20 to 19/20. P07.1 recovered HR-016. P05.1 found HR-001 but still
escalated. The legacy B03.1 label expects clarification. Both updated runs
answered it with one valid citation per department, as the mixed-domain
evaluation requires. Counting that intended change as correct gives 32/33
final actions for reranked Gemini. The scorecard itself keeps the old label.

All six near misses escalated. There were no unexpected create decisions
or cross-domain citations. Local median search took 6.63 ms, up from 5.85 ms.
Live p95 turn time rose from 2.44 s to 4.87 s in the two observed runs.
One rewrite and one optional excerpt failed in the reranked run and used
existing fallbacks. The model timing comparison includes those calls.
A later CLI-only correction affects candidate pools smaller than three.
This experiment used the default pool of ten.

[Plain FAISS after guardrails](faiss-with-guardrails.json) ·
[Reranked scorecard](reranked-faiss.md) · [Search ranks](retrieval-ranks.json)
