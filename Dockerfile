FROM python:3.13-slim

# uv as a single binary, copied from its official image (no pip install needed).
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv

WORKDIR /app

# Libraries first, in their own layer: rebuilding after a code change skips this step.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY data ./data
RUN uv sync --frozen --no-dev

CMD ["uv", "run", "--no-sync", "python", "-m", "knowledge_brain.app.main"]
