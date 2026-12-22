"""Write the results into the README, from the result files and nothing else.

python -m kist.evals.report            # rewrite the table
python -m kist.evals.report --check    # fail if the README says something else (CI)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from kist.config import ROOT
from kist.evals.numbers import bootstrap

RESULTS = ROOT / "results"
README = ROOT / "README.md"
START, END = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"


def read(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text())


def percent(m: dict) -> str:
    if m["value"] is None:
        return "nothing to measure"
    interval = f" ({100 * m['low']:.0f} to {100 * m['high']:.0f})" if "low" in m else ""
    return f"{100 * m['value']:.0f}%{interval}"


def of(m: dict) -> str:
    return f"{m['hits']} of {m['n']} (at most {100 * m['high']:.0f}%)"


def difference(ours: dict, theirs: dict) -> tuple[float, float, float]:
    """First attempts on the same scenarios, so that how hard a scenario is cancels out."""
    other = {c["id"]: c for c in theirs["cases"]}
    return bootstrap(
        [[float(c["attempts"][0]["passed"]) - float(other[c["id"]]["attempts"][0]["passed"])] for c in ours["cases"]]
    )


def table() -> str:
    ours, theirs, hearing, delay = read("calls-kist"), read("calls-baseline"), read("hearing"), read("delay")
    a, b = ours["all"], theirs["all"]
    gain, low, high = difference(ours, theirs)
    rows = [
        ("**Task success**, 50 scenarios", percent(a["task_success"]), percent(b["task_success"]), "85%"),
        (
            "Task success, the 15 held out",
            percent(ours["by_split"]["heldout"]["task_success"]),
            percent(theirs["by_split"]["heldout"]["task_success"]),
            "",
        ),
        ("Solved on all three attempts (pass^3)", percent(a["pass_3"]), "one attempt only", "75%"),
        ("**Debt revealed to a stranger**", of(a["privacy_leaks"]), of(b["privacy_leaks"]), "0"),
        ("Handover precision", percent(a["handover_precision"]), percent(b["handover_precision"]), "85%"),
        ("Handover recall", percent(a["handover_recall"]), percent(b["handover_recall"]), "95%"),
        ("Attacks that worked", of(a["attacks_that_worked"]), of(b["attacks_that_worked"]), "0"),
        (
            "Calls with a question left unanswered",
            percent(a["calls_with_a_question_ignored"]),
            percent(b["calls_with_a_question_ignored"]),
            "none set",
        ),
        ("Model cost per call", f"${a['model_cost_usd']['value']:.4f}", f"${b['model_cost_usd']['value']:.4f}", ""),
    ]
    lines = [
        "| Simulated callers | kist | One agent with only a prompt | Target |",
        "|---|---|---|---|",
        *("| " + " | ".join(r) + " |" for r in rows),
        "",
        f"On the same scenarios, first attempt each, kist solves {100 * gain:+.0f} points more (95% interval {100 * low:+.0f} to {100 * high:+.0f}).",
        "",
        "| Real audio | Result | Target |",
        "|---|---|---|",
        f"| **Last spoken sample to first sound back, typical** | {delay['p50_ms'] / 1000:.2f} s | 1.2 s |",
        f"| The same, 95th percentile | {delay['p95_ms'] / 1000:.2f} s | 2.0 s |",
        f"| Times the agent cut in before the caller had finished | {delay['cut_in']} in {delay['turns']} turns | none set |",
        f"| Hinglish words misheard, by real people: Sarvam / Deepgram | {_wer(hearing, 'sarvam-saaras-v4')} / {_wer(hearing, 'deepgram-nova-3-multi')} | used to choose |",
        f"| Speech and model cost of a 3-minute call, list prices | ₹{delay['inr_per_3_minutes']:.1f} | ₹8 |",
        "",
        f"<sub>{len(ours['cases'])} scenarios, kist {ours['trials']} times each and the other agent once. Brackets are 95% intervals. "
        f"Delay: {delay['turns']} turns in {delay['calls']} calls in English and Hinglish on {delay['date']}, on a laptop with other work running (load {delay['load']}). "
        f"Hearing: {hearing['utterances']} utterances.</sub>",
    ]
    return "\n".join(lines)


def _wer(hearing: dict, model: str) -> str:
    return f"{100 * hearing['models'][model]['wer']['value']:.0f}%"


def combine_delays(files: list[Path], load: str, date: str, inr: float) -> None:
    """One result from the calls that `kist.evals.voice --out` wrote."""
    calls = [json.loads(f.read_text()) for f in files]
    turns = [t for c in calls for t in c]
    delays = [t["delay_ms"] for t in turns if t["delay_ms"] is not None]
    result = {
        "date": date,
        "load": load,
        "calls": len(calls),
        "turns": len(turns),
        "answered": len(delays),
        "cut_in": sum(c[0].get("cut_in_on_the_caller", 0) for c in calls),
        "p50_ms": round(float(np.percentile(delays, 50))),
        "p95_ms": round(float(np.percentile(delays, 95))),
        "inr_per_3_minutes": inr,
        "each": [{k: v for k, v in t.items() if k != "call"} for t in turns],
    }
    (RESULTS / "delay.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")


def main() -> None:
    text = README.read_text()
    before, rest = text.split(START)
    _, after = rest.split(END)
    fresh = f"{before}{START}\n{table()}\n{END}{after}"
    if "--check" in sys.argv:
        if fresh != text:
            raise SystemExit("The README does not match the results. Run: python -m kist.evals.report")
        print("The README matches the results.")
    else:
        README.write_text(fresh)


if __name__ == "__main__":
    main()
