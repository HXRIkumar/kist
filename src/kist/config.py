"""Settings, read from the environment and `.env`."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / ".data"
load_dotenv(ROOT / ".env")


def setting(name: str, default: str) -> str:
    return os.environ.get(f"KIST_{name}") or default


def database_url() -> str:
    return setting("DATABASE_URL", "postgresql://kist@127.0.0.1:5544/kist")
