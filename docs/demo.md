# SmartDesk demo

[AWS trial screenshots, PDF and live model results](reports/aws-demo/)

These screenshots show the local model with FAISS and the SQLite ticket backend.
The separate GitHub check used a dedicated private repository.

### 1. Read a cited answer

The VPN procedure comes from IT-001. The sidebar shows which search and
ticket backends are active.

![VPN answer and its source](screenshots/policy.png)

### 2. Review before writing

This preview survived a page reload. Check the employee, department, summary
and description. **Edit** requires another review. **Cancel** discards the draft.

![Pending ticket and decision buttons](screenshots/approval.png)

### 3. Approve once

The chat shows the ticket number after approval. Refreshing the page retained
the same receipt. A GitHub ticket also includes its external link.

![Confirmation after approval and refresh](screenshots/created.png)

### 4. Check progress

A fresh conversation can find the saved ticket by demo email. Choose a result
and use **View status** to see its state and any latest comment.

![Status from a second conversation](screenshots/status.png)

### Separate private GitHub check

One approved fictional IT issue was created, read back with its latest comment
and closed. A second demo identity could neither list nor open it. The restored
SQL export showed the closed state. Repeating a live check requires a new
explicit ticket approval. The public project repository is never a ticket destination.

## Start locally

Use Python 3.12 and uv from the repository root.

```sh
uv sync --locked
uv run --locked python -m pytest -q
uv run --locked streamlit run app.py
```

Lexical retrieval and the simulated ticket backend work without credentials. Use
fictional identities such as `alex@example.com`. The app stores its chat history,
email, draft and ticket checkpoints in `data/smartdesk.sqlite` by default. Set
`SMARTDESK_DB_PATH` to use a different local file. Keep the database and the
conversation URL private. The random conversation ID in the URL restores the
same local conversation after a refresh or restart. New conversation creates a
separate ID and history.

For optional local FAISS search, install the retrieval extra with
`uv sync --locked --extra retrieval`. To build the indexes, run

```sh
uv run --locked --extra retrieval python -m smartdesk.index build --allow-download
```

The first embedding model download requires network access. Select **FAISS** or
**Reranked FAISS** in the sidebar after building the index. Lexical search is
the default. See [the source guide](sources.md) for local model options.

## Five-minute walkthrough

1. Ask “How do I configure the company VPN?” Check the answer and its IT source IDs.
2. Ask “How do I request annual leave?” and check the HR citation. Follow up
   with “How far in advance should I submit it?” to use the previous turn.
3. Ask “Why is my monitor flickering?” The deliberate knowledge gap should
   produce an escalation offer. Choose **Prepare ticket**.
4. Enter `alex@example.com` and review the suggested summary and description.
   Correct the details and department as needed, then choose **Review draft**.
   Choose **Edit**, change the description and review it again. Choose
   **Cancel** and confirm no ticket was created.
5. Ask “Create an IT support ticket”. Complete and review the form, then choose
   **Approve**. Note the ticket number in the chat. Refresh the page and verify
   that the number remains and no duplicate was created.
6. Ask “Track my tickets”. Enter `alex@example.com`, find tickets and select
   the ticket to view its status, labels and latest comment. Search for
   `another@example.com` and confirm that the first employee’s ticket is absent.
7. Choose **New conversation** to start a clean chat. Opening the old private
   conversation URL restores the earlier local history.

Try “How do I request annual leave and configure VPN?” to see separate HR and
IT answers in one turn. To flag a missed answer, expand **Didn't answer my
question**, review the redacted text and choose **Save feedback**. The
candidate is saved locally for evaluation review.

## Optional integrations

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` to use Decision 2 and
Flash-Lite. See the [model setup](../README.md#semantic-search-and-model-setup)
for Gemini or a generic OpenAI-compatible endpoint. The deterministic router
works without model configuration.

For live tickets, configure `GITHUB_REPOSITORY` as a dedicated **private**
repository in `owner/name` form and set `GITHUB_TOKEN` to a token with the
necessary Issues access. Keep credentials in the local environment or ignored
`.env` file. Never use the public source repository for employee tickets.
The email lookup is for the local demo and is not production authentication.

The default walkthrough uses local simulation. Pytest uses fake services and
mocked API responses. Live issue creation and lookup require a separately
configured private test repository and should be verified independently before
claiming live integration.

## Recovery

- If FAISS cannot load, confirm the retrieval extra and index build, or switch
  to Lexical in the sidebar.
- If a request or ticket operation fails, read the on-screen message and retry.
  A failed approval can be checked in tracking before retrying. Approval is
  required for each edited draft.
- If the conversation link is lost, start a new conversation. Existing tickets
  remain available through tracking with the same fictional email.
- Keep the same database path across restarts to restore checkpoints and local
  ticket mappings. Do not publish the database, its checkpoints or real
  employee data.
