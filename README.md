# SmartDesk AI

Ask an IT or HR question, review the cited policy, or prepare and track a support
ticket in the same Streamlit chat. Each ticket requires explicit approval.
The demo uses a fictional handbook with 23 IT and 29 HR policies.

[AWS results and screenshots](docs/reports/aws-demo/) · [Annotated demo](docs/demo.md) · [Knowledge sources](docs/sources.md) · [Ticket recovery](docs/tickets.md) · [Agent handoffs](changelog/)

## Run locally

Install [uv](https://docs.astral.sh/uv/) and run these commands in the project root.

```sh
uv python install 3.12
uv sync --locked
uv run --locked streamlit run app.py
```

Open [localhost:8501](http://localhost:8501). Try “How do I request annual leave?”
and “How far in advance?” The default app uses lexical search and saves approved
tickets in local SQLite. No credentials are needed. Ask about a flickering monitor
to see what happens when the handbook has no answer.

## Semantic search and model setup

```sh
uv sync --locked --extra retrieval
uv run --locked --extra retrieval python -m smartdesk.index build --allow-download
uv run --locked --extra retrieval streamlit run app.py
```

Choose **FAISS** or **Reranked FAISS** in the sidebar. The first build downloads all-MiniLM-L6-v2.
Rebuild after changing [the handbook](data/README.md) and restart Streamlit to
refresh the cached index. Each procedure stays in one record. Index files and
model weights are local and excluded from the repository.

For integration settings, copy `.env.example` to `.env` and restart the app.
Environment variables override the file.

| Setting | Use |
| --- | --- |
| `GEMINI_API_KEY` | Gemini key shared by the Decisions and OpenAI-compatible APIs. |
| `LLM_BASE_URL` | OpenAI-compatible endpoint supporting structured tool calls. Use `http://127.0.0.1:18081/v1` for the local example or `https://generativelanguage.googleapis.com/v1beta/openai/` for Gemini. |
| `LLM_MODEL` | Model ID for a generic OpenAI-compatible endpoint. The Gemini integration selects its own models. |
| `LLM_API_KEY` | Provider key or an alternative to `GEMINI_API_KEY` when the Gemini endpoint is configured. For the local example, use `local`. |
| `GITHUB_REPOSITORY` | Dedicated private `owner/repo` with Issues enabled. Leave blank for local tickets. |
| `GITHUB_TOKEN` | Token scoped to that repository with metadata read and Issues read/write permission. |
| `SMARTDESK_SEARCH` | Initial search mode for new conversations, `Lexical`, `FAISS` or `Reranked FAISS`. |
| `SMARTDESK_DB_PATH` | SQLite location, default `data/smartdesk.sqlite`. |

To use Gemini, set `GEMINI_API_KEY` in `.env` and leave the generic model
settings blank. If you set `LLM_BASE_URL` to the Gemini OpenAI-compatible URL,
you can use either `GEMINI_API_KEY` or `LLM_API_KEY`. When both are present
SmartDesk uses `GEMINI_API_KEY` for both Gemini services. The app uses
`gemini-decision-2` for routing, grading and citation selection, and
`gemini-3.5-flash-lite` for rewrites and excerpts. Without a key, the app
uses offline rules. The [Decisions API](https://aistudio.google.com/docs/decisions-api)
and [OpenAI compatibility](https://aistudio.google.com/docs/openai) guides
describe the two endpoints.

The local demo was tested on an Apple Silicon Mac with 16 GB RAM using
[Qwen3-4B-Instruct-2507 Q4_K_M](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF)
and llama.cpp. Run this in another terminal with the downloaded GGUF file.
Set the base URL above and use `smartdesk-local` as the model ID.

```sh
llama-server -m /path/to/Qwen3-4B-Instruct-2507-Q4_K_M.gguf --host 127.0.0.1 --port 18081 -c 8192 -np 1 -a smartdesk-local
```

An external model receives chat context and retrieved policy text. Use fictional
employees. A conversation URL restores local state and email is only a demo
identifier. A production deployment would need authenticated identities and
access control.

Keep `.env` local. GitHub Actions runs the offline test suite and scorecard.
An Actions workflow that runs live evaluations can read `GEMINI_API_KEY`
from a [repository secret](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets).
For an interactive Streamlit deployment, set the key in the app host's secrets
and use persistent storage if the SQLite database must survive restarts.

## Evaluation

Gemini produced the correct final action on **30 of 33 turns**. Bedrock
GPT-OSS 20B scored 28/33 and 27/33 across two runs. Qwen3-4B scored 26/33.
Both Bedrock runs passed the near-miss, ticket boundary and citation checks.
See the [live comparison and limitations](evals/baseline/bedrock.md) or
[inspect the AWS trial screenshots and PDF](docs/reports/aws-demo/).

The [evaluation guide](evals/README.md) explains how to measure retrieval,
routing, citations, retries and latency across 33 turns. Run the following
command for an offline scorecard. GitHub Actions also includes it in the job
summary. Live model calls require an explicit `--live` flag.

```sh
uv run --locked python -m smartdesk.eval
```

Read the [first evaluation findings](evals/baseline/README.md) and compare the [lexical](evals/baseline/offline-lexical.md),
[FAISS](evals/baseline/offline-faiss.md) and
[experimental hybrid](evals/baseline/offline-hybrid.md) scores. See the
[Gemini comparison and reranking experiment](evals/experiments/gemini-decisions/README.md)
for the later live results.

The chat accepts up to 2,000 characters per message and 10 requests per minute
per conversation. The model sees up to 12 recent messages. The full conversation
stays available locally. The model boundary redacts common emails, phone
numbers, IPs, identifiers and secret patterns. Names, addresses and other
free-form personal details may still be present, so use fictional data.

Independent IT and HR questions in one message can run in parallel with
separate citations. Suggested tickets use the employee's recent description
and still require review and approval. Use **Didn't answer my question** to
review a redacted candidate for the local evaluation queue.

## Storage and checks

SQLite stores checkpoints, employee mappings, drafts and ticket snapshots. A
successful approval writes a full SQL export beside the database. Reading a
changed GitHub ticket updates its snapshot and export. See [backup and restore](docs/tickets.md#sqlite-backup-and-restore)
for the restore procedure. GitHub status is fetched on demand.

```sh
uv run --locked --extra retrieval python -m pytest -q
uv run --locked python -m smartdesk.backup --output backups/manual.sql
```

Run the backup command after the database exists. Tests use isolated temporary
databases and mocked network responses. The [demo guide](docs/demo.md) covers
recovery and the separate live integration check.

## Architecture

The [supervisor](docs/routing.md) uses recent conversation context to choose an
intent. Each policy question retrieves up to three passages for grading.
Reranked FAISS selects those three from ten candidates. Two independent IT and
HR questions can run in parallel, with each branch limited to its own domain.
Only retrieved source IDs can appear as citations.
The ticket graph pauses before writes. A durable request ID allows a lost
response to be reconciled without blindly repeating the GitHub POST.

```mermaid
flowchart TD
    UI[Streamlit chat] --> S[LangGraph supervisor]
    S -->|IT question| IT[IT retrieval and grading]
    S -->|HR question| HR[HR retrieval and grading]
    S -->|Independent IT and HR questions| P[Parallel branches]
    P --> IT
    P --> HR
    S -->|Create or track| T[Ticket agent]
    S -->|Unclear intent| Q[Ask for clarification]
    IT --> G{Grade retrieved evidence}
    HR --> G
    G -->|Relevant| A[Answer with source IDs]
    G -->|Ambiguous on first attempt| R[Rewrite once and search same domain]
    R --> G
    G -->|Irrelevant or retry exhausted| E[Offer escalation]
    E -->|Single domain and accepted| T
    T -->|Create| D[Suggest editable details and preview]
    D --> H{Checkpoint and interrupt}
    H -->|Approve| W[Create private GitHub issue or local ticket]
    W --> B[Save ownership and snapshot in SQLite]
    B --> X[Export private SQL backup]
    H -->|Edit| D
    H -->|Cancel| C[Discard draft]
    T -->|Track| L[Check owner and fetch status]
    L -->|Changed| B
```

## Implementation status

- [x] **1.** Python 3.12 environment, package and credential-free fixtures
- [x] **2.** Reviewed fictional IT and HR handbook
- [x] **3.** Lexical search and separate FAISS indexes
- [x] **4.** Contextual supervisor, evidence grading, citations and bounded retry
- [x] **5.** Approval, editing, cancellation and duplicate prevention
- [x] **6.** Employee-scoped tracking and SQL backup
- [x] **7.** Streamlit conversation recovery and failure handling
- [x] **8.** Demo screenshots, documentation and clean-clone validation

This is an AI-assisted reference implementation. See [the handoff log](changelog/)
for implementation history and the test scope of each increment.

The [original project plan](https://github.com/anuj-io/smartdesk-ai/blob/07de9bd/README.md)
records the initial acceptance scenarios and course references.

## Private container demo

The [EC2 trial report](docs/reports/aws-demo/SmartDesk-AWS.pdf) shows the
offline demo and ticket recovery after a reboot. The later Bedrock benchmark
ran separately in CloudShell.

Build with `docker build -t smartdesk:ci .` and run
`bash scripts/container-smoke.sh` to check health, recreation, fictional
ticket ownership and SQL restore in a disposable volume. To keep demo data
between runs, use a separate named volume.

```sh
docker run --rm -p 127.0.0.1:8501:8501 -v smartdesk-state:/state smartdesk:ci
```

Open http://127.0.0.1:8501 locally. The image defaults to offline lexical
search. Keep the port private and use fictional data only. The rolling SQL
export lives alongside SQLite in /state. A volume alone cannot protect
against host loss.

## Amazon Bedrock

Set `LLM_PROVIDER=bedrock` to use the same Bedrock model for routing, grading,
rewrites and excerpts. The default is `BEDROCK_MODEL=openai.gpt-oss-20b-1:0`.
Use an AWS session with permission to invoke that model or set
`AWS_BEARER_TOKEN_BEDROCK` privately. The region defaults to us-east-1.
This mode ignores Gemini and generic endpoint settings. Return to
`LLM_PROVIDER=auto` for previous behavior or use `offline` to disable cloud calls.

```sh
export LLM_PROVIDER=bedrock AWS_REGION=us-east-1
uv run --locked --extra bedrock streamlit run app.py
# With the FAISS indexes built, run the fictional suite. Live calls incur fees.
uv run --locked --extra bedrock --extra retrieval python -m smartdesk.eval --live --engine faiss --output evals/runs/bedrock
python evals/compare.py evals/baseline/qwen-faiss.json evals/runs/bedrock.json
```

The [Bedrock Chat Completions endpoint](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-chat-completions.html)
must support forced tools. The standard Docker image can use a runtime bearer token.
Install the bedrock extra for AWS session signing. Keep credentials out of images and Git.
