# The agent for LiveKit Cloud. It brings its own small Postgres, which starts empty with every container: the public
# demo keeps no call for longer than that. Point KIST_DATABASE_URL somewhere else to keep them.
FROM python:3.13-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends postgresql ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
RUN uv sync --frozen --no-dev
COPY deploy/start.sh /app/start.sh

RUN useradd --create-home app && mkdir -p /app/.data && chown -R app /app/.data /var/run/postgresql
USER app
ENV KIST_LIVEKIT=cloud KIST_DATABASE_URL=postgresql://app@127.0.0.1:5432/kist
CMD ["/app/start.sh"]
