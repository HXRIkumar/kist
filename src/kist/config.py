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


def livekit_server() -> tuple[str, str, str]:
    """Address, key and secret: the server on this machine, unless KIST_LIVEKIT=cloud. The local key is public."""
    if setting("LIVEKIT", "local") != "cloud":
        # LiveKit's own command line reads these names too, and would sign in to the cloud with what is in .env.
        os.environ.update(LIVEKIT_URL="ws://127.0.0.1:7880", LIVEKIT_API_KEY="devkey", LIVEKIT_API_SECRET="secret")
    return os.environ["LIVEKIT_URL"], os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"]
