#!/usr/bin/env bash
# What CI checks, in one command. Run before every commit.
set -euo pipefail
cd "$(dirname "$0")/.."
uv run ruff check --quiet .
uv run ruff format --check --quiet .
uv run pytest
