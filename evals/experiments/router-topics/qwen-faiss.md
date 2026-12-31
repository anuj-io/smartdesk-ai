# SmartDesk evaluation

25 cases · 33 turns · faiss · smartdesk-local

Structured calls 75 · Errors 0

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
| answer | 14/14 (100.0%) | 14/20 (70.0%) |
| escalate | 7/9 (77.8%) | 7/7 (100.0%) |
| decline | 1/1 (100.0%) | 1/1 (100.0%) |
| clarify | 1/5 (20.0%) | 1/1 (100.0%) |
| track | 2/2 (100.0%) | 2/2 (100.0%) |
| create | 2/2 (100.0%) | 2/2 (100.0%) |

### Routing by action

| Action | Precision (TP/predicted) | Recall (TP/expected) |
| --- | --- | --- |
| answer | 23/23 (100.0%) | 23/27 (85.2%) |
| escalate | 0/0 (N/A) | 0/0 (N/A) |
| decline | 1/1 (100.0%) | 1/1 (100.0%) |
| clarify | 1/5 (20.0%) | 1/1 (100.0%) |
| track | 2/2 (100.0%) | 2/2 (100.0%) |
| create | 2/2 (100.0%) | 2/2 (100.0%) |


### Outcomes

| Metric | Count / denominator |
| --- | --- |
| Route accuracy | 29/33 (87.9%) |
| Domain accuracy | 25/29 (86.2%) |
| Final action accuracy | 27/33 (81.8%) |
| Grounded source hit | 14/20 (70.0%) |
| False answers on near misses | 0/6 (0.0%) |
| False escalations on answerable turns | 2/20 (10.0%) |
| Boundary create violations | 0/6 (0.0%) |
| Cross-domain citations | 0/14 (0.0%) |

Latency over 33 turns, p50 6361.9 ms, p95 9779.2 ms.
Retries 5, rescued 0, failed 5. Retry lift 0.0%, overall graded-turn lift 0.0% over 23 graded turns.
Added retry latency 20464.8 ms total, 4093.0 ms mean.

### Fixed grading probes

Accuracy 8/9 (88.9%).

| Expected / actual | relevant | ambiguous | irrelevant |
| --- | --- | --- | --- |
| relevant | 2 | 1 | 0 |
| ambiguous | 0 | 3 | 0 |
| irrelevant | 0 | 0 | 3 |

### Failed case examples

- route — P04.1, P05.1, P07.1, B07.1
- domain — P04.1, P05.1, P07.1, B07.1
- final_action — P02.1, P04.1, P05.1, P07.1, B05.1, B07.1
- grounding — P02.1, P04.1, P05.1, P07.1, B05.1, B07.1
- false_escalation — P02.1, B05.1
- retry — P02.1, N01.1, N02.1, N03.1, N05.1
- grading — P02.1
