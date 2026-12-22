"""How well, and how soon, two live speech models hear Hinglish.

    python -m kist.evals.hearing listen --count 120     # needs the keys; about two minutes
    python -m kist.evals.hearing score                  # from the stored transcripts, no key

Real people, not synthetic voices: the adult test part of HiACC (Singh et al., 2025, CC BY 4.0,
https://zenodo.org/records/15551669), only utterances that mix both scripts. Each one is sent at normal speed over
the same live connection a call uses, followed by silence.

Hinglish has no fixed spelling. "Payment" and "पेमेंट" are the same word, and which one a model writes says
nothing about how well it heard. So two rates are given: the plain word error rate, and one where a word also
counts as right if it is the same word in the other script. That is decided by one rule for every model: the
consonants sound the same. It is close in spirit to the T-WER of Diwan et al. (Interspeech 2021).
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import random
import re
import time
from pathlib import Path

import numpy as np

from kist.config import DATA, ROOT
from kist.rules import normalise
from kist.speech import DEEPGRAM_EARS_USD, SARVAM_EARS_INR
from kist.spend import Ledger

SOURCE = DATA / "hiacc" / "adult_test.parquet"
TRANSCRIPTS = ROOT / "data" / "hearing"
RESULT = ROOT / "results" / "hearing.json"
RATE = 16_000

# ---- the same word in either script --------------------------------------------------------------------

_DEVANAGARI = dict(
    zip(
        "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहंँ",
        "k k g g n c c j j n t t d d n t t d d n p f b b m y r l v s s s h n n".split(),
        strict=True,
    )
)
_LATIN = [("sch", "sk"), ("ght", "t"), ("qu", "kv"), ("tion", "sn"), ("sh", "s"), ("ch", "c"), ("ph", "f"), ("th", "t"), ("gh", "g"), ("ck", "k"), ("q", "k"), ("x", "ks"), ("z", "j"), ("w", "v"), ("dge", "j")]  # fmt: skip


def words_of(text: str) -> list[str]:
    text = normalise(text).lower().replace("'", "")
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = text.replace("\u093c", "").replace("\u0901", "\u0902")  # ज़्यादा and ज्यादा, हाँ and हां: both spellings are common
    return re.sub(r"[^\w\u0900-\u0963\u0966-\u097F]+", " ", text).split()


def consonants(word: str) -> str:
    """How a word sounds without its vowels, in either script: payment and पेमेंट are both pmnt."""
    if re.search(r"[\u0900-\u097F]", word):
        sounds = "".join(_DEVANAGARI.get(c, "") for c in word)
    else:
        sounds = re.sub(r"(?<!g)g(?=[ei])", "j", re.sub(r"c(?=[eiy])", "s", word))
        for a, b in _LATIN:
            sounds = sounds.replace(a, b)
        sounds = re.sub(r"c(?!h)", "k", sounds) if "ch" not in word else sounds
        sounds = re.sub(r"[aeiou0-9_]", "", sounds)
    sounds = sounds.replace("y", "").replace("h", "") or sounds
    return re.sub(r"(.)\1+", r"\1", sounds)


def same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    crossing = bool(re.search(r"[\u0900-\u097F]", a)) != bool(re.search(r"[\u0900-\u097F]", b))
    return crossing and len(consonants(a)) >= 2 and consonants(a) == consonants(b)


def errors(reference: list[str], heard: list[str], either_script: bool) -> int:
    """Fewest substitutions, insertions and deletions."""
    row = list(range(len(heard) + 1))
    for i, want in enumerate(reference, 1):
        previous, row[0] = row[0], i
        for j, got in enumerate(heard, 1):
            right = same_word(want, got) if either_script else want == got
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (not right))
    return row[-1]


# ---- listening -------------------------------------------------------------------------------------------


def load(count: int) -> list[dict]:
    import pyarrow.parquet as pq
    import soundfile

    if not SOURCE.exists():
        raise SystemExit(f"Put the HiACC adult test part at {SOURCE}. docs/HEARING.md says where to get it.")
    rows = [
        r
        for r in pq.read_table(SOURCE).to_pylist()
        if re.search(r"[\u0900-\u097F]{2}", r["transcription"]) and re.search(r"[A-Za-z]{2}", r["transcription"])
    ]
    rows = random.Random(0).sample(sorted(rows, key=lambda r: r["id"]), min(count, len(rows)))
    for r in rows:
        samples, rate = soundfile.read(io.BytesIO(r["audio"]["bytes"]), dtype="float32", always_2d=True)
        mono = samples.mean(axis=1)
        if rate != RATE:
            mono = np.interp(np.arange(0, len(mono), rate / RATE), np.arange(len(mono)), mono)
        r["pcm"] = (mono.clip(-1, 1) * 32767).astype(np.int16)
    return rows


def _engines() -> dict:
    from livekit.plugins import deepgram, sarvam

    return {
        "sarvam-saaras-v4": lambda: sarvam.STTRealtime(
            model="saaras:v4", language="hi-IN", mode="codemix", stream_type="fast", vad_min_silence_ms=200
        ),
        "deepgram-nova-3-multi": lambda: deepgram.STT(model="nova-3", language="multi", endpointing_ms=100),
    }


async def hear(engine: object, pcm: np.ndarray) -> tuple[str, float | None]:
    """The transcript, and how long after the last loud sample its final part arrived."""
    from livekit import rtc
    from livekit.agents import stt

    loud = np.flatnonzero(np.abs(pcm.astype(int)) > 600)
    speech_end = (loud[-1] if len(loud) else len(pcm)) / RATE
    padded = np.concatenate([pcm, np.zeros(int(1.5 * RATE), dtype=np.int16)])
    step = RATE // 50
    finals: list[tuple[float, str]] = []
    async with engine.stream() as stream:
        started = time.perf_counter()

        async def speak() -> None:
            for n, i in enumerate(range(0, len(padded) - step, step)):
                await asyncio.sleep(max(0.0, started + n * 0.02 - time.perf_counter()))
                stream.push_frame(rtc.AudioFrame(padded[i : i + step].tobytes(), RATE, 1, step))
            stream.end_input()

        speaking = asyncio.create_task(speak())
        async for event in stream:
            if event.type == stt.SpeechEventType.FINAL_TRANSCRIPT and event.alternatives and event.alternatives[0].text.strip():
                finals.append((time.perf_counter() - started, event.alternatives[0].text.strip()))
        await speaking
    after = [at - speech_end for at, _ in finals if at > speech_end]
    return " ".join(text for _, text in finals), (after[0] if after else None)


async def listen(count: int) -> None:
    from livekit.agents.utils import http_context

    rows, ledger = load(count), Ledger()
    seconds = sum(len(r["pcm"]) / RATE for r in rows)
    print(f"{len(rows)} utterances, {seconds / 60:.1f} minutes")
    TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
    async with http_context.open():
        for name, make in _engines().items():
            path = TRANSCRIPTS / f"{name}.jsonl"
            done = {json.loads(line)["id"] for line in path.read_text().splitlines()} if path.exists() else set()
            waiting = [r for r in rows if r["id"] not in done]
            if name.startswith("sarvam"):
                ledger.check("sarvam")
            gate, engine = asyncio.Semaphore(8), make()

            async def one(
                r: dict, gate: asyncio.Semaphore = gate, engine: object = engine, name: str = name, path: Path = path
            ) -> None:
                async with gate:
                    try:
                        text, delay = await asyncio.wait_for(hear(engine, r["pcm"]), 60)
                    except Exception as e:
                        print(f"{name} {r['id']}: {type(e).__name__}")
                        return
                    row = {
                        "id": r["id"],
                        "reference": r["transcription"],
                        "heard": text,
                        "final_after_s": delay and round(delay, 3),
                        "seconds": round(len(r["pcm"]) / RATE, 2),
                    }
                    with path.open("a") as f:
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    if name.startswith("sarvam"):
                        ledger.add("sarvam", (len(r["pcm"]) / RATE + 1.5) * SARVAM_EARS_INR, "hearing test")

            await asyncio.gather(*[one(r) for r in waiting])


def score() -> dict:
    out: dict = {"set": "HiACC adult test, utterances in both scripts", "speakers": "real people", "models": {}}
    files = {
        p.stem: {r["id"]: r for r in map(json.loads, p.read_text().splitlines())} for p in sorted(TRANSCRIPTS.glob("*.jsonl"))
    }
    shared = sorted(set.intersection(*[set(rows) for rows in files.values()]))  # the same utterances for everybody
    out["utterances"] = len(shared)
    for name, rows in files.items():
        plain, either, lengths, delays = [], [], [], []
        for i in shared:
            want, got = words_of(rows[i]["reference"]), words_of(rows[i]["heard"])
            plain.append(errors(want, got, False))
            either.append(errors(want, got, True))
            lengths.append(len(want))
            if rows[i]["final_after_s"] is not None:
                delays.append(rows[i]["final_after_s"])
        out["models"][name] = {
            "wer": _rate(plain, lengths),
            "wer_either_script": _rate(either, lengths),
            "final_after_ms": {
                "p50": round(1000 * float(np.percentile(delays, 50))),
                "p95": round(1000 * float(np.percentile(delays, 95))),
                "n": len(delays),
            },
        }
    out["words"] = int(sum(lengths))
    out["price_per_minute"] = {
        "sarvam-saaras-v4": f"₹{SARVAM_EARS_INR * 60:.2f}",
        "deepgram-nova-3-multi": f"${DEEPGRAM_EARS_USD * 60:.4f}",
    }
    return out


def _rate(wrong: list[int], lengths: list[int]) -> dict:
    """Errors over words, with an interval from resampling whole utterances."""
    wrong_a, lengths_a = np.array(wrong), np.array(lengths)
    picks = np.random.default_rng(0).integers(0, len(wrong), size=(4000, len(wrong)))
    low, high = np.percentile(wrong_a[picks].sum(axis=1) / lengths_a[picks].sum(axis=1), [2.5, 97.5])
    return {"value": float(wrong_a.sum() / lengths_a.sum()), "low": float(low), "high": float(high)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["listen", "score"])
    parser.add_argument("--count", type=int, default=246)
    args = parser.parse_args()
    if args.what == "listen":
        asyncio.run(listen(args.count))
    result = score()
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
