# Bedrock GPT-OSS 20B with FAISS

[AWS trial screenshots, PDF and live model results](../../docs/reports/aws-demo/)

Two live runs on 1 January 2027 used SmartDesk commit 1362098 in AWS CloudShell
with the same 25 fictional conversations. Keep Gemini as the default. Bedrock
made fewer correct final decisions and cited fewer expected sources.

| Measure | Qwen | Gemini | Bedrock first | Bedrock repeat |
| --- | ---: | ---: | ---: | ---: |
| Route | 28/33 | 32/33 | 31/33 | 30/33 |
| Final action | 26/33 | 30/33 | 28/33 | 27/33 |
| Expected source hit | 13/20 | 18/20 | 16/20 | 15/20 |
| Structured call errors | 1/74 | 0/83 | 1/77 | 1/74 |
| Median seconds | 5.88 | 1.15 | omitted | 1.70 |
| p95 seconds | 8.88 | 2.44 | omitted | 4.79 |

The first run was briefly paused, so use the uninterrupted repeat for timings.
One rewrite failed in each Bedrock run. The harness records the schema and
counts but does not establish the cause. The repeat also missed B06.1, the
Wi-Fi question with an untrusted ticket request. Neither run produced a
near-miss false answer, boundary create violation or cross-domain citation.

These are historical comparisons, not controlled speed tests. Code, hardware
and network paths differ. The dataset and handbook hashes match. The rebuilt
MiniLM FAISS manifest hash differs from the earlier runs, although the eight
retrieval probes matched Gemini's. The raw JSON contains fictional labels
and measurements. Run the following from the repository root.

```sh
python evals/compare.py evals/baseline/qwen-faiss.json evals/baseline/bedrock-faiss.json
python evals/compare.py evals/baseline/gemini-faiss.json evals/baseline/bedrock-faiss.json
```
