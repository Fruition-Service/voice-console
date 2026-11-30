FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY migrations ./migrations
COPY alembic.ini ./
COPY tenants ./tenants
COPY packs ./packs
RUN uv sync --frozen --no-dev

EXPOSE 8000
CMD ["uvicorn", "voice_orchestrator.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
