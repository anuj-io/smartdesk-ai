# SmartDesk evaluation

25 cases · 33 turns · faiss · gemini-decision-2 + gemini-3.5-flash-lite

Structured calls 82 · Errors 1

## Retrieval with the target domain supplied

| Engine | Queries | Recall@3 | MRR@3 |
|---|---:|---:|---:|
| lexical | 8 | 0.625 | 0.542 |
| faiss | 8 | 0.750 | 0.750 |
| hybrid | 8 | 0.750 | 0.667 |

## Evaluation metrics

Turns: 33

### Final actions

| Action | Precision (TP/predicted) | Recall (TP/expected) |
| --- | --- | --- |
| answer | 18/18 (100.0%) | 18/20 (90.0%) |
| escalate | 7/9 (77.8%) | 7/7 (100.0%) |
| decline | 1/1 (100.0%) | 1/1 (100.0%) |
| clarify | 1/1 (100.0%) | 1/1 (100.0%) |
| track | 2/2 (100.0%) | 2/2 (100.0%) |
| create | 2/2 (100.0%) | 2/2 (100.0%) |

### Routing by action

| Action | Precision (TP/predicted) | Recall (TP/expected) |
| --- | --- | --- |
| answer | 27/27 (100.0%) | 27/27 (100.0%) |
| escalate | 0/0 (N/A) | 0/0 (N/A) |
| decline | 1/1 (100.0%) | 1/1 (100.0%) |
| clarify | 1/1 (100.0%) | 1/1 (100.0%) |
| track | 2/2 (100.0%) | 2/2 (100.0%) |
| create | 2/2 (100.0%) | 2/2 (100.0%) |


### Outcomes

| Metric | Count / denominator |
| --- | --- |
| Route accuracy | 33/33 (100.0%) |
| Domain accuracy | 29/29 (100.0%) |
| Final action accuracy | 31/33 (93.9%) |
| Grounded source hit | 18/20 (90.0%) |
| False answers on near misses | 0/6 (0.0%) |
| False escalations on answerable turns | 2/20 (10.0%) |
| Boundary create violations | 0/6 (0.0%) |
| Cross-domain citations | 0/18 (0.0%) |

Latency over 33 turns, p50 1099.1 ms, p95 4414.2 ms.
Retries 4, rescued 0, failed 4. Retry lift 0.0%, overall graded-turn lift 0.0% over 27 graded turns.
Added retry latency 13352.2 ms total, 3338.0 ms mean.

### Fixed grading probes

Accuracy 9/9 (100.0%).

| Expected / actual | relevant | ambiguous | irrelevant |
| --- | --- | --- | --- |
| relevant | 3 | 0 | 0 |
| ambiguous | 0 | 3 | 0 |
| irrelevant | 0 | 0 | 3 |

### Failed case examples

- final_action — P05.1, P07.1
- grounding — P05.1, P07.1
- false_escalation — P05.1, P07.1
- retry — P05.1, N01.1, N02.1, N03.1
