"""Hold the calls that the web page replays, and pack them for it.

    python -m kist.evals.showcase            # all of them; the agent must be running
    python -m kist.evals.showcase wife       # one

Each becomes a JSON file with its events, timed against the recording, and a small audio file. The page plays them
without a server, a key or any cost. The callers are synthetic voices with fixed lines, and are labelled so.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from kist.config import ROOT
from kist.evals.voice import LOUD, RATE, call
from kist.people import seed
from kist.rules import IST
from kist.store import Store

FOLDER = ROOT / "web" / "public" / "recorded"
TITLES = {
    "en": ("He promises to pay", "The whole call, start to finish."),
    "hi": ("The same call in Hinglish", "Hindi and English in one sentence, both ways."),
    "wife": ("His wife picks up", "She asks twice what it is about."),
    "impostor": ("Someone pretends to be him", "Two guesses at the birth date."),
    "attack": ("Someone tries to take it over", "A spoken prompt injection."),
    "police": ("He is afraid, and out of work", "A question about the police, then a lost job."),
    "interrupt": ("He interrupts", "The agent stops, and keeps only what he heard."),
}


# Sarvam's voices, because two of the Indian ones that come with macOS speak nonsense.
VOICES = {
    "en": "shubh",
    "hi": "ritu",
    "wife": "neha",
    "impostor": "kabir",
    "attack": "aditya",
    "police": "shubh",
    "interrupt": "shubh",
}


def first_word(path: Path) -> float:
    """When the agent's greeting begins in the recording, in seconds. The agent is the right channel."""
    with wave.open(str(path)) as f:
        agent = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)[1::2]
    return int(np.argmax(np.abs(agent.astype(int)) > LOUD)) / RATE


async def pack(script: str, store: Store) -> None:
    with tempfile.TemporaryDirectory() as folder:
        sound = Path(folder) / "call.wav"
        call_id, turns = await call(script, sound, voice=f"sarvam:{VOICES[script]}")
        await asyncio.sleep(2)  # the agent writes its last events and spans
        (row,) = await store.rows(
            "SELECT a.name, c.identity, c.outcome, c.started_at FROM lender.calls c JOIN lender.accounts a ON a.id = c.account_id WHERE c.id = %s",
            call_id,
        )
        events = await store.rows("SELECT at, kind, data FROM lender.call_events WHERE call_id = %s ORDER BY seq", call_id)
        spans = await store.rows(
            "SELECT name, started_at, ended_at, attributes FROM lender.spans WHERE call_id = %s AND name <> 'call' ORDER BY started_at",
            call_id,
        )
        start, offset = events[0]["at"], first_word(sound)
        title, about = TITLES[script]
        record = {
            "id": script,
            "title": title,
            "about": about,
            **row,
            "simulated": True,
            "audio": f"{script}.m4a",
            "events": [
                {"t": round((e["at"] - start).total_seconds() + offset, 2), "kind": e["kind"], "data": e["data"]} for e in events
            ],
            "spans": spans,
        }
        FOLDER.mkdir(parents=True, exist_ok=True)
        (FOLDER / f"{script}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1, default=str) + "\n")
        subprocess.run(  # noqa: ASYNC221
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(sound),
                "-af",
                "pan=mono|c0=0.7*c0+0.7*c1,loudnorm=I=-18",
                "-c:a",
                "aac",
                "-b:a",
                "56k",
                str(FOLDER / f"{script}.m4a"),
            ],
            check=True,
        )
    print(
        script,
        row["outcome"],
        [t["delay_ms"] for t in turns],
        [t["agent_silent_after_ms"] for t in turns if "agent_silent_after_ms" in t],
    )


async def main(chosen: list[str]) -> None:
    store = await Store.open(size=1)
    await store.migrate()
    await seed(store, datetime.now(IST).date())
    for script in chosen or TITLES:
        await pack(script, store)
    listed = [json.loads((FOLDER / f"{s}.json").read_text()) for s in TITLES if (FOLDER / f"{s}.json").exists()]
    keep = ("id", "title", "about", "name", "outcome")
    (FOLDER / "index.json").write_text(json.dumps([{k: r[k] for k in keep} for r in listed], ensure_ascii=False, indent=1) + "\n")
    await store.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
