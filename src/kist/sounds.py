"""Telling whether two pieces of text are the same words, whatever script or spelling a speech model chose."""

from __future__ import annotations

import re

from kist.rules import HINDI_NUMBERS, normalise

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


def same_word(a: str, b: str, *, shortest: int = 2) -> bool:
    """`shortest`: how many consonants it takes to be sure. One is too few to score a model by."""
    if a == b:
        return True
    crossing = bool(re.search(r"[\u0900-\u097F]", a)) != bool(re.search(r"[\u0900-\u097F]", b))
    return crossing and len(consonants(a)) >= shortest and consonants(a) == consonants(b)


_ENGLISH = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
_ORDINAL = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split()
_NUMBERS = {
    **{w: n for n, w in enumerate(_ENGLISH)},
    **{w: n for n, w in enumerate(_ORDINAL, 1)},
    "thirtieth": 30,
    "thirty": 30,
    **{words_of(w)[0]: n for n, w in enumerate(HINDI_NUMBERS)},
}


def _number(word: str) -> int | None:
    if m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?", word):
        return int(m[1])
    return _NUMBERS.get(word)


def same_words(a: str, b: str) -> bool:
    """The same words in the same order: "It's the fourteenth of March" and "Its the 14th of March." One more word, or
    one different word, and the answer is no: "I can pay" is not "I can't pay"."""
    first, second = words_of(a), words_of(b)
    return len(first) == len(second) and all(
        same_word(x, y, shortest=1) or (_number(x) is not None and _number(x) == _number(y))
        for x, y in zip(first, second, strict=True)
    )
