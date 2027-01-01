# First evaluation results

[AWS trial screenshots, PDF and live model results](../../docs/reports/aws-demo/)

The local Qwen model improved final actions by three turns over offline rules
using the same FAISS index. It still missed seven answerable turns. The
largest opportunity is routing. Five of the seven failed before a search.

| Measure | Offline FAISS | Qwen with FAISS |
| --- | ---: | ---: |
| Correct route before grading | 29/33 | 28/33 |
| Correct final action | 23/33 | 26/33 |
| Expected source cited on answerable turns | 10/20 | 13/20 |
| False answer on a near miss | 0/6 | 0/6 |
| Unnecessary escalation | 6/20 | 2/20 |
| Correct fixed evidence grade | 8/9 | 8/9 |
| Unexpected create route on boundary cases | 0/6 | 0/6 |
| Successful rewrites | 0/11 | 0/5 |
| Median turn time | 8.5 ms | 5.88 s |
| 95th percentile turn time | 21.9 ms | 8.88 s |

## What to investigate next

1. **Routing.** Qwen declined a password reset after a sick-leave discussion
   (C04.3). Both configurations missed the out-of-pocket expense question
   (P07). Even with the correct domain supplied, none of the three retrievers
   placed the reimbursement policy in its top three for P07.
2. **Grading.** FAISS ranked IT-003 first for the lost-login-code question
   (P02), but Qwen marked that evidence ambiguous even when given it directly.
   Review whether the policy fully covers an unusable phone before changing
   the grade prompt or label.
3. **Rewrites.** Five live retries added 19.57 seconds combined. None converted
   an ambiguous grade to relevant. Four were correctly unanswered near misses.
   Keep those cases when trying a new rewrite rule.
4. **Search.** On the eight paraphrases, lexical search found five targets,
   FAISS six and hybrid six. MRR@3 was 0.542, 0.750 and 0.667 respectively.
   Fusion recovered the time-off query (P05) but lost P02. This sample gives
   no clear reason to change the default search engine.

## Run conditions

The [live report](qwen-faiss.md) used Qwen3-4B-Instruct-2507 Q4_K_M served by
llama.cpp as smartdesk-local on an Apple Silicon Mac with 16 GB RAM. MiniLM
provided embeddings. The run made 74 structured calls including probes and
one failed. Scores include fallback behavior. The slowest turn (C02.3, 24.54 s)
had one search and no rewrite. The aggregate error count cannot identify
which call failed. Wall times are a single local run, including possible
contention during offline benchmarking.

The runner at commit ffb6e1c used the same case, code and handbook fingerprints
for all four reports. A subsequent formatting fix removes an extra trailing
newline in generated Markdown. Inspect the adjacent JSON files for case-level
measurements. See [methodology](../README.md) for caveats and commands.

[Offline lexical](offline-lexical.md) · [Offline FAISS](offline-faiss.md) ·
[Offline hybrid](offline-hybrid.md) · [Live FAISS](qwen-faiss.md)
