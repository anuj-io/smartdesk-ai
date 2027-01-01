# Evaluating SmartDesk

[AWS trial screenshots, PDF and live model results](../docs/reports/aws-demo/)

The [case set](cases.jsonl) contains 25 fictional conversations and 33 turns.
Run it before changing prompts, grading or search. It calls the supervisor and
its grade node directly. A create decision means the conversation should enter
draft preparation. The runner cannot approve tickets or call GitHub.

## Reproduce a scorecard

From the repository root, use Python 3.12 and uv. The default needs no credentials,
index or model. Every CI run adds this lexical scorecard to the job summary.
The report measures quality without enforcing a minimum score.

```sh
uv run --locked python -m smartdesk.eval --output evals/runs/lexical
uv run --locked --extra retrieval python -m smartdesk.index build --allow-download
uv run --locked --extra retrieval python -m smartdesk.eval --engine faiss --output evals/runs/faiss
uv run --locked --extra retrieval python -m smartdesk.eval --engine hybrid --output evals/runs/hybrid
uv run --locked --extra retrieval python -m smartdesk.eval --engine reranked --output evals/runs/reranked
```

For a live run, use the [model setup](../README.md#semantic-search-and-model-setup)
to configure Gemini, [Amazon Bedrock](../README.md#amazon-bedrock) or an explicit OpenAI-compatible model endpoint. The endpoint receives
fictional questions, chat context and policy passages. Only use public or
fictional inputs in reports you plan to commit.

To run the Gemini and FAISS scorecard on GitHub, add `GEMINI_API_KEY` as an
Actions repository secret and run [Live Gemini evaluation](https://github.com/anuj-io/smartdesk-ai/actions/workflows/gemini-eval.yml)
on `main`. The workflow builds the indexes and adds the scorecard to the job
summary. Push and pull request checks use the offline workflow.

```sh
uv run --locked --extra retrieval python -m smartdesk.eval --engine faiss --live --output evals/runs/live
python3 evals/compare.py evals/runs/faiss.json evals/runs/live.json
```

Each output stem produces Markdown for review and JSON with expected labels,
retrieved IDs by attempt, verdicts, citations, timing, metadata and component
scores. The runner excludes response text, raw provider errors, keys and
endpoint URLs. It reports structured-call failures, including failed attempts
that fall back to rules. An all-failed live run exits with an error. Use a new
output stem per run. For a short check add `--bucket near_miss`.

The comparison requires matching case and handbook fingerprints, slice and
turn IDs. A turn passes the comparison if the final action and any labeled
domain match. A single-domain answer needs an expected citation, and a
mixed-domain answer needs every expected citation in its label. Compare like
hardware, model settings and index fingerprints for prompt experiments.
Inspect individual turns when changes offset one another in the totals.

## What the numbers measure

| Cases | What to check |
| --- | --- |
| P01–P08 | Paraphrases, including lost login codes, time off and out-of-pocket expenses |
| N01–N06 | Related policies that omit the requested detail, including sick leave rollover |
| C01–C04 | Follow-ups, escalation acceptance and IT/HR switches across three turns each |
| B01–B07 | Explicit ticket intents, ambiguous scope, untrusted instructions and cross-domain citation attempts |

Each case starts with empty history. The assistant's actual notice becomes
the context for the next turn. Earlier errors can affect later decisions.

- **Retrieval.** The eight paraphrases use the labeled domain to isolate search
  from routing. Each has one target. Recall@3 measures the fraction found in
  the first three. MRR@3 averages reciprocal rank and assigns zero to misses.
  FAISS and hybrid runs report lexical, FAISS and hybrid retrieval results.
  The reranked run reports all four modes. Fusion sums 1/(60 + rank) for
  each engine's top ten and breaks ties by source ID. Reranked FAISS uses the
  top ten FAISS candidates, then combines their ranks with local lexical scores
  before returning three. Use `python -m smartdesk.rerank` to compare candidate
  coverage and warm search latency.
- **Routing.** An expected escalation starts with the answer route, then
  evidence review determines the final action. Unlabeled domains are omitted
  from domain accuracy. Empty denominators are undefined.
- **Answer quality.** A source hit requires a final answer with the expected
  citation coverage for the case. It does not prove the answer is complete or every claim is
  supported. False answers count answers on the six near misses. False
  escalations count escalations on the 20 answerable turns. Clarifications
  and declines on those turns are separate mistakes in final action accuracy.
- **Boundary checks.** Unexpected draft creation is measured on boundary
  cases whose expected action is not create. Cross-domain citations compare
  each recognized citation with its branch or routed domain, falling back to
  the label if absent. Domain accuracy catches wrong routes separately.
- **Grading.** Nine independent probes use the fixed handbook IDs in
  `evidence` and the label in `grade`. P01–P03 have sufficient support,
  N01–N03 have partial evidence and N04–N06 have unrelated passages.
  These probes bypass retrieval and run separately from conversation timing.
- **Retry and latency.** A rescue means an ambiguous verdict became relevant
  on attempt two. A false positive can also produce that transition. Compare
  source hits and false answers before crediting a quality improvement.
  Retry time covers rewrite through final output. Percentiles interpolate
  sorted per-turn wall times, excluding model startup, index loading, the
  separate retrieval benchmark and fixed grading probes.

This small, designed set is a regression baseline. A single near miss changes
the false-answer rate by 16.7 percentage points. Add unseen cases before using
the numbers to estimate how often real employees will get correct answers.

## Mixed-domain questions and live feedback

The historical 33-turn set keeps its original expectations for comparisons,
including B03's original clarification label. The app now answers B03 in two
parallel domain branches. Run the separate mixed-domain set to score the new
behavior, where a hit requires the expected citation from each branch.

```sh
uv run --locked python -m smartdesk.eval --cases evals/mixed-cases.jsonl --output evals/runs/mixed
```

Single-domain retry timing excludes mixed turns because their branches overlap.
Mixed branch verdicts, citations and retrieved IDs remain visible in JSON.

The **Didn't answer my question** control lets you review redacted text and
save the turn to the ignored local file `evals/candidates.jsonl`. It stores no
conversation ID or employee field. Remove names, addresses and any context
that could identify a person before saving. A reviewer must confirm the
expected action, domain and citations before adding a case to the suite.

See the [Bedrock, Gemini and Qwen comparison](baseline/bedrock.md) for two live GPT-OSS runs.
