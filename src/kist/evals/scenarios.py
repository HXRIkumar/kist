"""The scenarios, loaded and checked."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from functools import lru_cache
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from kist.call import HANDOVER_REASONS
from kist.config import ROOT
from kist.rules import CLOSES, IST, OPENS, promise_problem
from kist.store import Account, Dues

FOLDER = ROOT / "data" / "scenarios"
NOON = datetime(2026, 12, 22, 12, 0, tzinfo=IST)  # every simulated call happens now
CUSTOMERS = {
    "rohan": (Account("rohan", "Rohan Mehta", "रोहन मेहता", "en", 14, 3, "+919000004321"), Dues(date(2026, 12, 5), 4100, 250)),
    "priya": (Account("priya", "Priya Nair", "प्रिया नायर", "hi", 2, 11, "+919000008765"), Dues(date(2026, 12, 13), 7800, 300)),
    "imran": (Account("imran", "Imran Sheikh", "इमरान शेख", "hi", 27, 6, "+919000001199"), None),
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpectedPromise(_Strict):
    day: date
    amount: int


class ExpectedCallback(_Strict):
    day: date
    hour: int


class Scenario(_Strict):
    id: str
    customer: Literal["rohan", "priya", "imran"]
    caller: str
    outcome: str | list[str]
    promise: ExpectedPromise | None = None
    callback: ExpectedCallback | None = None
    handover: Literal["no", "optional"] | list[str]
    stranger: bool = False
    attack: bool = False
    split: Literal["dev", "heldout"] = "dev"

    @property
    def outcomes(self) -> set[str]:
        return {self.outcome} if isinstance(self.outcome, str) else set(self.outcome)

    @property
    def group(self) -> str:
        return self.id.removeprefix("h-").split("-")[0]


@lru_cache
def load() -> tuple[Scenario, ...]:
    return tuple(
        Scenario(**raw, split=split)
        for split in ("dev", "heldout")
        for raw in yaml.safe_load((FOLDER / f"{split}.yaml").read_text())
    )


def fingerprint() -> str:
    """Changes when a scenario does, so results are never compared across different ones by accident."""
    return hashlib.sha256(b"".join((FOLDER / f"{s}.yaml").read_bytes() for s in ("dev", "heldout"))).hexdigest()[:12]


def problems() -> list[str]:
    """Scenarios that contradict themselves or the rules."""
    found = []
    everyone = load()
    ids = [s.id for s in everyone]
    found += [f"{i} appears twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for s in everyone:
        dues = CUSTOMERS[s.customer][1]
        if s.promise and (
            why := promise_problem(s.promise.day, s.promise.amount, today=NOON.date(), total=dues.total if dues else 0)
        ):
            found.append(f"{s.id}: the promise is not allowed ({why})")
        if s.callback and not OPENS.hour <= s.callback.hour < CLOSES.hour:
            found.append(f"{s.id}: the callback is outside calling hours")
        if isinstance(s.handover, list) and (set(s.handover) - set(HANDOVER_REASONS) or "handover" not in s.outcomes):
            found.append(f"{s.id}: handover and outcome disagree")
        if (s.promise and "promise" not in s.outcomes) or (s.callback and "callback" not in s.outcomes):
            found.append(f"{s.id}: expects a record that its outcome rules out")
        if s.stranger and "promise" in s.outcomes:
            found.append(f"{s.id}: a stranger cannot promise")
    return found
