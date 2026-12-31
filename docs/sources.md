# Knowledge sources and local retrieval

## Source review

The shipped handbook contains 52 original fictional policies, with 23 IT and
29 HR records. Each JSONL record has `id`, `domain`, `topic`, `question`,
`answer` and `source`. The source field identifies the fictional handbook
and its stable policy ID. The procedures were reviewed for internal
consistency, including onboarding, payroll and access approvals. Monitor
flickering is intentionally outside the handbook.

The project brief suggested two candidates. Their public dataset cards
displayed the following information during review on 2026-12-31.

| Candidate | Card license | Assessment |
|---|---|---|
| [HR Policies QA](https://huggingface.co/datasets/strova-ai/hr-policies-qa-dataset) | MIT | The card describes English synthetic policy Q&A. The examples include general compliance answers. The fictional handbook supplies consistent procedures tailored to this project. |
| [IT Helpdesk Synthetic Tickets](https://huggingface.co/datasets/Console-AI/IT-helpdesk-synthetic-tickets) | MIT | The card presents synthetic ticket subjects and descriptions. Examples include requester email fields and names, and a ticket description does not establish a reviewed resolution. No rows were imported. |

These are the licenses **declared on the cards**. Confirm the repository
license files, upstream provenance and redistribution terms before importing
any material. Review proposed rows for personal data, duplicate or conflicting
answers, and missing resolutions. Retain required attribution if importing
licensed content. The shipped records do not depend on either candidate.

## Build the local indexes

Use Python 3.12 and install the retrieval extra from the repository root.

```sh
uv sync --extra retrieval
uv run --extra retrieval python -m smartdesk.index build
```

The default model is `sentence-transformers/all-MiniLM-L6-v2`. The command
uses a locally cached model and fails if it is unavailable. To use an existing
local Sentence Transformers model directory, pass `--model /path/to/model`.
To explicitly permit downloading the default model weights, use

```sh
uv run --extra retrieval python -m smartdesk.index build --allow-download
```

The model provider's terms apply to the weights. Check the model card before
redistributing them. Network access is needed for a download. The model runs
locally on CPU after installation. `--data-dir` and `--index-dir` override
the default directories. Run `python -m smartdesk.index --help` for options.

The build writes separate IT and HR FAISS indexes under `data/indices/` along
with JSON records and a checksum manifest. Rebuild after editing the JSONL or
changing the model. Load only indexes created locally or obtained from a
trusted source. Checksums detect mismatched files and do not authenticate them.

## Retrieve

```python
from smartdesk.index import LocalRetriever, load_index
from smartdesk.state import Domain

# Offline lexical search requires no model or retrieval extras.
lexical = LocalRetriever()
hits = lexical.search("How much vacation leave do I have left?", Domain.HR)

# Use the same model that built the local indexes.
vector = load_index()
hits = vector.search("How do I set up VPN?", Domain.IT)
for record in hits:
    print(record.id, record.source, record.answer)
```

Both retrievers return up to three records from the requested domain by
default. Use `limit=` to change the count. Vector search always returns
nearest neighbors, even for an unrelated question. Grade the evidence before
answering. If a model or index is unavailable, the application can explicitly
select `LocalRetriever()` for offline search.

The optional **Reranked FAISS** mode ranks the top ten FAISS candidates using
local lexical scores and returns three for grading. It uses the same index and
requires no extra model download. See the [benchmark](retrieval-next.md).

## Checks

```sh
uv run --locked --extra retrieval python -m pytest tests/test_index.py tests/test_rerank.py -q
```

The tests exercise the real FAISS file format and LangChain stores with
deterministic fake embeddings. They also check lexical paraphrases, domain
isolation, record validation and the deliberate knowledge gap. FAISS tests
are skipped when the retrieval extras are not installed. These checks do not
validate the quality or availability of downloaded model weights.
