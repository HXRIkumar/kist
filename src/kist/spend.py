"""What has been spent, in a file, so the limits hold across processes and restarts."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from kist.config import DATA, setting

# Each provider in its own currency: US dollars for OpenAI, rupees of free credit for Sarvam.
LIMITS = {"openai": float(setting("OPENAI_LIMIT_USD", "0.50")), "sarvam": float(setting("SARVAM_LIMIT_INR", "95"))}


class LimitReached(RuntimeError):
    """The spending limit is reached. Nothing was sent."""


class Ledger:
    def __init__(self, path: Path | None = None, limits: dict[str, float] | None = None) -> None:
        self.path = path or DATA / "spend.jsonl"
        self.limits = limits or LIMITS

    def spent(self, provider: str) -> float:
        if not self.path.exists():
            return 0.0
        with self.path.open() as f:
            return sum(row["cost"] for row in map(json.loads, f) if row["provider"] == provider)

    def check(self, provider: str) -> None:
        spent = self.spent(provider)
        if spent >= self.limits[provider]:
            raise LimitReached(f"{provider}: {spent:.4f} of {self.limits[provider]:.2f} is spent.")

    def add(self, provider: str, cost: float, what: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        row = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "provider": provider, "cost": round(cost, 8), "what": what}
        with self.path.open("a") as f:
            f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    ledger = Ledger()
    for provider, limit in ledger.limits.items():
        print(f"{provider:8s} {ledger.spent(provider):9.4f} of {limit:.2f}")
