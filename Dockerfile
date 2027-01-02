FROM docker.io/library/python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH \
    CHINE_CACHE=/data/cache

WORKDIR /app
# Dependencies first (cached layer), from the lock file
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ src/
RUN uv sync --frozen --no-dev

WORKDIR /exports
# The arguments of `docker compose run --rm chine <args>` go to chine
ENTRYPOINT ["chine"]
CMD ["--help"]
