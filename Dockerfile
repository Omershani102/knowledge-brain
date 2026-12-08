# Stage 1: build the screens (React) into plain files. Node is needed only here; it is not in the
# final image, which takes just the built web/dist (D-33).
FROM node:22-slim AS web
WORKDIR /web
# The lock file first, in its own layer: a code change doesn't reinstall the packages.
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

# Stage 2: the Python app, which also serves the built screens.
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

# The built screens, where settings.web_dist_path ("web/dist") looks for them.
COPY --from=web /web/dist ./web/dist

CMD ["uv", "run", "--no-sync", "python", "-m", "knowledge_brain.app.main"]
