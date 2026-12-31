# Optional local reranking

The Gemini report routed P05 and P07 to HR correctly. Neither target was
in the first three FAISS results. P05 retrieved offboarding, sick leave and
casual leave. P07 retrieved pay statements, payroll correction and pay
schedule. The expected policies were available deeper in the same index.

| Case | Target | FAISS rank | Covered at 3 | At 10 | At 20 | Reranked rank |
| --- | --- | ---: | --- | --- | --- | ---: |
| P05 | HR-001 | 7 | No | Yes | Yes | 3 |
| P07 | HR-016 | 4 | No | Yes | Yes | 1 |

The index manifest fingerprint was
`e645efc13fe7933ee043b78012d036d5777d4d24cbadc461bd8ba0789c79be87`,
matching the Gemini report. The benchmark used the existing local MiniLM
weights and reproduced all eight reported paraphrase top-three lists.

## Results and limitations

Across eight paraphrases, FAISS candidate recall was 6/8 at 3 and 8/8 at
both 10 and 20. Reranking ten candidates raised recall@3 from 6/8 to 8/8
and MRR@3 from 0.750 to 0.833. P02 moved from rank 1 to rank 3, and P05
still placed casual and sick leave ahead of annual leave. The question
does not specify a leave type, so the expected annual-leave label warrants
careful evidence review.

The six near-miss queries also changed their evidence ordering. N01 gained
annual leave in the first three results, while N05 and N06 gained other
related policies. This benchmark does not grade those passages or measure
false answers. Keep the existing evidence grader and test near misses with
the intended model before enabling reranking in an application.

Warm median search times were 5.85 ms for FAISS and 6.63 ms for reranking
across 42 searches each, including embedding and index lookup. The
[live comparison](../evals/experiments/gemini-decisions/README.md) records
the end-to-end results.

## Reproduce

Use the existing local MiniLM weights and domain indexes. If the index is
missing, build it from the cached weights with
`HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python -m smartdesk.index build`.
The benchmark loads weights with downloads disabled.

```sh
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  uv run --locked --extra retrieval python -m smartdesk.rerank \
  --index-dir data/indices --candidate-k 10 --repeat 3
```

The JSON output includes per-case ranks, coverage at 3/10/20, both top-three
lists, near-miss evidence and median warm search times. The benchmark uses
the labeled domain to isolate retrieval. The case and handbook files and
index manifest are unchanged. Code fingerprints change when code changes.
The result is a small regression check, and unseen queries are needed to
estimate general performance.

## Opt in

```python
from smartdesk.index import load_index
from smartdesk.rerank import RerankedRetriever

retriever = RerankedRetriever(load_index(), candidate_k=10)
```

The wrapper searches the requested domain, then combines a FAISS rank
prior with normalized local BM25 scores. A small phrase glossary expands
the lexical query only. Results remain limited to the semantic candidate
pool. A requested limit above the configured pool size expands the pool
to that limit. Choose **Reranked FAISS** in the app or pass `--engine reranked` to the evaluation runner.

Run the credential-free checks with

```sh
PYTHONPATH=. python -m pytest tests/test_index.py tests/test_rerank.py -q
```

The FAISS integration tests use deterministic fake embeddings. They cover
the local wrapper and domain isolation, and do not validate live grading.
