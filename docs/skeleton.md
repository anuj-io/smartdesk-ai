# Project skeleton

The Streamlit entry point opens a chat and invokes a credential-free LangGraph scaffold. Routing, retrieval, grading, ticket creation and tracking are reserved for later milestones. The scaffold cannot answer policy questions or create issues.

## Local setup

Use Python 3.12 with uv.

```sh
uv sync
uv run pytest
uv run streamlit run app.py
```

The retrieval dependencies are optional until indexing is implemented. Install them with `uv sync --extra retrieval`.

Copy `.env.example` to `.env` when configuring an integration. The example lists the model endpoint, model name, API key, GitHub token and repository. The skeleton does not require these values. Do not commit credentials.

## Local artifacts

SQLite files default to `data/smartdesk.sqlite`. The repository ignore rules cover local environment files, virtual environments, SQLite files and generated indices. Keep real employee data and checkpoints local.
