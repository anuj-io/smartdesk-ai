FROM ghcr.io/astral-sh/uv:0.11.0 AS uv

FROM python:3.12-slim-bookworm AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SMARTDESK_SEARCH=Lexical \
    SMARTDESK_DB_PATH=/state/smartdesk.sqlite \
    HOME=/state
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin smartdesk \
    && mkdir -p /state /app/evals \
    && chown 10001:10001 /state \
    && ln -s /state/candidates.jsonl /app/evals/candidates.jsonl
COPY --from=build /app/.venv /app/.venv
COPY app.py ./
COPY smartdesk/ ./smartdesk/
COPY data/it.jsonl data/hr.jsonl ./data/
COPY .streamlit/config.toml ./.streamlit/config.toml
USER 10001:10001
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3).read()"]
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--browser.gatherUsageStats=false"]
