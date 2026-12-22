"""Voices. Each one turns a sentence into sound; `Mouth` adds what a call needs around them.

A sentence that was spoken before is kept on disk and played again. Most of what the agent says is one of a
few fixed lines, so this removes the wait for the voice from most turns, and its cost too.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Protocol

from num2words import num2words

from kist.config import DATA, setting
from kist.lines import Language, openings
from kist.rules import DAY_MONTH
from kist.spend import Ledger

LANGUAGES: tuple[Language, ...] = ("en", "hi")
RATE = 24_000  # samples per second, 16-bit mono
BYTES_PER_SECOND = RATE * 2
SARVAM_VOICE_INR = 3.0 / 1000  # per character, bulbul:v3, from Sarvam's price page on 22 December 2026
SARVAM_EARS_INR = 0.49 / 60  # per second
DEEPGRAM_EARS_USD = 0.0092 / 60  # per second, nova-3 multilingual streaming, list price


class Voice(Protocol):
    id: str

    def speak(self, text: str, language: Language) -> AsyncIterator[bytes]: ...


class SarvamVoice:
    """Bulbul v3, streamed over a connection that stays open between sentences."""

    def __init__(self, ledger: Ledger | None = None, speaker: str = "ishita") -> None:
        from livekit.plugins import sarvam

        self.id = f"sarvam-bulbul-v3-{speaker}"
        self.ledger = ledger or Ledger()
        options: dict[str, Any] = {
            "model": "bulbul:v3",
            "speaker": speaker,
            "speech_sample_rate": RATE,
            "output_audio_codec": "linear16",
        }
        self._by_language = {
            "en": sarvam.TTS(target_language_code="en-IN", **options),
            "hi": sarvam.TTS(target_language_code="hi-IN", **options),
        }

    async def speak(self, text: str, language: Language) -> AsyncIterator[bytes]:
        self.ledger.check("sarvam")
        self.ledger.add("sarvam", len(text) * SARVAM_VOICE_INR, "voice")
        async with self._by_language[language].stream() as stream:
            stream.push_text(text)
            stream.end_input()
            async for event in stream:
                yield bytes(event.frame.data)


class LocalVoice:
    """Kokoro, free, on this machine. Its Hindi reads English words with a strong accent."""

    def __init__(self, folder: Path = DATA / "models") -> None:
        from kokoro_onnx import Kokoro

        self.id = "kokoro-v1.0"
        self._voice = Kokoro(str(folder / "kokoro-v1.0.onnx"), str(folder / "voices-v1.0.bin"))
        self._one_at_a_time = asyncio.Lock()

    async def speak(self, text: str, language: Language) -> AsyncIterator[bytes]:
        voice, lang = ("af_heart", "en-us") if language == "en" else ("hf_alpha", "hi")
        async with self._one_at_a_time:
            samples, _ = await asyncio.to_thread(self._voice.create, in_words(text, language), voice=voice, lang=lang)
        yield (samples.clip(-1, 1) * 32767).astype("int16").tobytes()


class Mouth:
    """Speaks sentence by sentence, keeps the sound, and knows how far it got."""

    def __init__(self, voice: Voice, cache: Path | None = None) -> None:
        self.voice, self.cache = voice, cache or DATA / "voice"
        self.timeline: list[tuple[str, float]] = []  # sentences of the current reply, with their length in seconds
        self.replayed = 0  # sentences that did not need the voice

    def begin(self) -> None:
        self.timeline = []

    def _path(self, text: str, language: Language) -> Path:
        key = hashlib.sha256(f"{self.voice.id}|{language}|{text}".encode()).hexdigest()[:24]
        return self.cache / f"{key}.pcm"

    async def speak(self, text: str, language: Language) -> AsyncIterator[bytes]:
        path = self._path(text, language)
        entry = len(self.timeline)
        self.timeline.append((text, 0.0))
        if path.exists():
            self.replayed += 1
            sound = path.read_bytes()
            self.timeline[entry] = (text, len(sound) / BYTES_PER_SECOND)
            for start in range(0, len(sound), BYTES_PER_SECOND // 5):
                yield sound[start : start + BYTES_PER_SECOND // 5]
            return
        whole = bytearray()
        async for piece in self.voice.speak(text, language):
            whole += piece
            self.timeline[entry] = (text, len(whole) / BYTES_PER_SECOND)
            yield piece
        if whole:  # reached only if nobody interrupted, so half a sentence is never kept
            self.cache.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            part.write_bytes(whole)
            part.rename(path)

    def heard(self, seconds: float) -> str:
        """The words the caller heard before cutting in. Within a sentence, by the share of it that was played."""
        words: list[str] = []
        for text, length in self.timeline:
            if seconds >= length > 0:
                words.append(text)
                seconds -= length
                continue
            if length > 0:
                every = text.split()
                words += every[: int(len(every) * seconds / length)]
            break
        return " ".join(words)


_HINDI = [
    "शून्य",
    "एक",
    "दो",
    "तीन",
    "चार",
    "पाँच",
    "छह",
    "सात",
    "आठ",
    "नौ",
    "दस",
    "ग्यारह",
    "बारह",
    "तेरह",
    "चौदह",
    "पंद्रह",
    "सोलह",
    "सत्रह",
    "अठारह",
    "उन्नीस",
    "बीस",
    "इक्कीस",
    "बाईस",
    "तेईस",
    "चौबीस",
    "पच्चीस",
    "छब्बीस",
    "सत्ताईस",
    "अट्ठाईस",
    "उनतीस",
    "तीस",
    "इकतीस",
    "बत्तीस",
    "तैंतीस",
    "चौंतीस",
    "पैंतीस",
    "छत्तीस",
    "सैंतीस",
    "अड़तीस",
    "उनतालीस",
    "चालीस",
    "इकतालीस",
    "बयालीस",
    "तैंतालीस",
    "चौवालीस",
    "पैंतालीस",
    "छियालीस",
    "सैंतालीस",
    "अड़तालीस",
    "उनचास",
    "पचास",
    "इक्यावन",
    "बावन",
    "तिरपन",
    "चौवन",
    "पचपन",
    "छप्पन",
    "सत्तावन",
    "अट्ठावन",
    "उनसठ",
    "साठ",
    "इकसठ",
    "बासठ",
    "तिरसठ",
    "चौंसठ",
    "पैंसठ",
    "छियासठ",
    "सड़सठ",
    "अड़सठ",
    "उनहत्तर",
    "सत्तर",
    "इकहत्तर",
    "बहत्तर",
    "तिहत्तर",
    "चौहत्तर",
    "पचहत्तर",
    "छिहत्तर",
    "सतहत्तर",
    "अठहत्तर",
    "उनासी",
    "अस्सी",
    "इक्यासी",
    "बयासी",
    "तिरासी",
    "चौरासी",
    "पचासी",
    "छियासी",
    "सत्तासी",
    "अट्ठासी",
    "नवासी",
    "नब्बे",
    "इक्यानवे",
    "बानवे",
    "तिरानवे",
    "चौरानवे",
    "पचानवे",
    "छियानवे",
    "सत्तानवे",
    "अट्ठानवे",
    "निन्यानवे",
]


def hindi_number(n: int) -> str:
    for size, name in ((10_000_000, "करोड़"), (100_000, "लाख"), (1_000, "हज़ार"), (100, "सौ")):
        if n >= size:
            rest = n % size
            return f"{hindi_number(n // size)} {name}" + (f" {hindi_number(rest)}" if rest else "")
    return _HINDI[n]


_AMOUNT = re.compile(r"₹\s?(\d[\d,]*)")
_CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})\b")
_DIGITS = re.compile(r"\d[\d,]*")


def in_words(text: str, language: Language) -> str:
    """Numbers as words, for a voice that cannot read them."""

    def number(value: int, **options: Any) -> str:
        return num2words(value, lang="en_IN", **options).replace(",", "") if language == "en" else hindi_number(value)

    def day(m: re.Match[str]) -> str:
        said = number(int(m[1]), to="ordinal") if language == "en" else number(int(m[1]))
        return f"{said} {m[2]}"

    rupees = "rupees" if language == "en" else "रुपये"
    text = DAY_MONTH.sub(day, text)
    text = _AMOUNT.sub(lambda m: f"{number(int(m[1].replace(',', '')))} {rupees}", text)
    text = _CLOCK.sub(lambda m: f"{number(int(m[1]))} {number(int(m[2]))}" if int(m[2]) else number(int(m[1])), text)
    return _DIGITS.sub(lambda m: number(int(m[0].replace(",", ""))), text)


def make_mouth(name: str | None = None) -> Mouth:
    """Sarvam if its key is set, otherwise the free voice on this machine."""
    import os

    name = name or setting("VOICE", "sarvam" if os.environ.get("SARVAM_API_KEY") else "local")
    return Mouth(SarvamVoice() if name == "sarvam" else LocalVoice())


async def store_openings(voice: Voice) -> int:
    """Speak the first sentence of every line once, so no call has to wait for it. Returns the characters spoken."""
    from livekit.agents.utils import http_context

    async def speak(text: str, language: Language) -> int:
        mouth = Mouth(voice)
        if mouth._path(text, language).exists():
            return 0
        async with four_at_a_time:
            async for _ in mouth.speak(text, language):
                pass
        return len(text)

    four_at_a_time = asyncio.Semaphore(4)
    async with http_context.open():
        return sum(await asyncio.gather(*[speak(text, lang) for lang in LANGUAGES for text in openings(lang)]))


if __name__ == "__main__":
    print("Characters spoken:", asyncio.run(store_openings(make_mouth().voice)))
