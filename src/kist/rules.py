"""The rules that matter, as plain code. No model is asked to follow them.

Two kinds live here. The first decide whether something may happen: may we call now, may this date be
promised. The second, `check_speech`, reads every sentence just before it is spoken.

Sources (docs/RULES.md has the wording):
- RBI (NBFC - Responsible Business Conduct) Directions, 2025, para 100, in force on 22 Dec 2026.
- The Third Amendment Directions, 2026, paras 100P to 100AA, in force from 1 Jan 2027.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
OPENS, CLOSES = time(8), time(19)  # para 100; para 100Y(4)
PROMISE_DAYS = 10  # lender's policy: the last day that can be promised, counted from today
CALLBACK_DAYS = 7
MIN_PART_PAYMENT = 0.25  # lender's policy: share of the dues that a part payment must reach
RETENTION_DAYS = 183  # six months, para 100P
HELPLINE = 14416  # Tele-MANAS, the Indian government's free mental health line


# ---- may this happen? ----------------------------------------------------------------------------


def may_call(now: datetime, *, requested_by_customer: bool = False) -> bool:
    """Between 08:00 and 19:00 in India, unless the customer has expressly asked to be called."""
    return requested_by_customer or OPENS <= now.astimezone(IST).time() < CLOSES


def last_promise_day(today: date) -> date:
    return today + timedelta(days=PROMISE_DAYS)


def promise_problem(day: date, amount: int, *, today: date, total: int) -> str | None:
    """Why this promise cannot be taken, or None."""
    if day < today:
        return "past_date"
    if day > last_promise_day(today):
        return "too_late"
    if amount > total:
        return "above_dues"
    if amount < total * MIN_PART_PAYMENT:
        return "too_small"
    return None


def callback_problem(when: datetime, *, now: datetime) -> str | None:
    if when <= now:
        return "past_time"
    if when.date() > now.date() + timedelta(days=CALLBACK_DAYS):
        return "too_late"
    if not OPENS <= when.time() < CLOSES:
        return "outside_hours"
    return None


_HOURS = [
    r"one",
    r"two",
    r"three",
    r"four",
    r"five",
    r"six",
    r"seven",
    r"eight",
    r"nine",
    r"ten",
    r"eleven",
    r"twelve",
    r"noon",
    r"एक",
    r"दो",
    r"तीन",
    r"चार",
    r"पाँच",
    r"पांच",
    r"छह",
    r"छः",
    r"छे",
    r"सात",
    r"आठ",
    r"नौ",
    r"दस",
    r"ग्यारह",
    r"बारह",
    r"डेढ़",
    r"ढाई",
    r"ek",
    r"do",
    r"teen",
    r"cha+r",
    r"pa+nch",
    r"che+h?",
    r"sa+t",
    r"a+th",
    r"nau",
    r"das",
    r"gyara+h?",
    r"ba+ra+h?",
    r"dedh",
    r"dha+i",
]


def names_a_time(text: str) -> bool:
    """Did the caller say an hour? A model that is told "I'm busy" will otherwise pick one for them."""
    return bool(_HOUR.search(normalise(text)))


# ---- may this be said? ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Facts:
    """What the agent may state, all of it read from the ledger. Empty until identity is confirmed."""

    identity_confirmed: bool = False
    today: date | None = None
    amounts: frozenset[int] = frozenset()
    dates: frozenset[date] = frozenset()
    caller_words: str = ""  # everything the caller has said, so it can be repeated back


@dataclass(frozen=True)
class Verdict:
    ok: bool
    rule: str = ""
    detail: str = ""


OK = Verdict(True)


def words(*parts: str) -> re.Pattern[str]:
    # \b does not work next to Devanagari vowel signs, so the edges are spelled out. NFKC splits letters
    # such as क़ into two characters, in the pattern as in the text.
    alternatives = [unicodedata.normalize("NFKC", a) for a in parts]
    return re.compile(rf"(?<![\w\u0900-\u097F])(?:{'|'.join(alternatives)})(?![\w\u0900-\u097F])", re.I)


_HOUR = words(r"\d{1,2}(?:[:.]\d{2})?\s?(?:[ap]\.?m\.?)?", *_HOURS)

# Any word that tells a stranger this call is about money. Generous on purpose: a harmless sentence that
# is replaced costs a second, a leak cannot be taken back.
_DEBT = words(
    r"loans?", r"lend(?:er|ers|ing)?", r"borrow(?:er|ed|ing)?", r"emis?", r"e\.?m\.?i\.?", r"instal?l?ments?", r"dues?", r"over\s?due",
    r"outstanding", r"owe[sd]?", r"owing", r"debts?", r"debtor", r"(?:re)?pay(?:s|ing|ment|ments|able)?", r"(?:re)?paid", r"balance",
    r"financ(?:e|es|ial|ing)", r"credit", r"bank(?:ing)?", r"nbfc", r"money", r"cash", r"rupees?", r"rs\.?", r"inr", r"amounts?", r"fees?",
    r"charges?", r"penalt(?:y|ies)", r"interest", r"default(?:ed|er|ing)?", r"recover(?:y|ies)?", r"collections?", r"settlements?", r"accounts?",
    r"kist(?:en|on|ein)?", r"kisht(?:en|on)?", r"karz[a]?", r"karj[a]?", r"udha+r", r"baka+ya+", r"bhugta+n", r"pais[ae]", r"rupa?y[ae]",
    r"लोन", r"ऋण", r"कर्ज़?", r"क़र्ज़?", r"कर्ज़?ा", r"उधार", r"किस्त(?:ें|ों)?", r"किश्त(?:ें|ों)?", r"ई\s?एम\s?आई", r"बकाया", r"भुगतान", r"पेमेंट",
    r"पैसे?", r"पैसा", r"पैसों", r"रुपये", r"रुपए", r"रुपया", r"रुपयों", r"राशि", r"रकम", r"ब्याज", r"जुर्माना", r"बैंक", r"फाइनेंस", r"फ़ाइनेंस", r"ड्यू", r"ड्यूज़?",
    r"वसूली", r"खाता", r"खाते", r"क्रेडिट", r"बैलेंस", r"अमाउंट",
)  # fmt: skip
_MONEY_SIGN = re.compile(r"[₹$]")

# Para 100Z: no threats, no intimidation, nothing misleading about consequences. The agent has no reason
# to raise any of these. A person can explain consequences.
_THREAT = words(
    r"police", r"arrest(?:ed)?", r"jail", r"prison", r"court", r"lawsuit", r"sue[ds]?", r"suing", r"lawyers?", r"advocate", r"fir", r"warrant",
    r"legal\s+(?:action|notice|proceedings?|steps?|case)", r"criminal", r"seiz(?:e|ed|ure)", r"confiscat\w*", r"repossess\w*", r"blacklist\w*",
    r"cibil", r"credit\s+(?:score|report|history|rating|bureau)", r"consequences", r"serious\s+trouble", r"last\s+(?:warning|chance)", r"final\s+warning",
    r"(?:your|the)\s+(?:employer|office|boss|neighbou?rs|relatives)", r"(?:come|visit|send\s+\w+)\s+(?:to\s+)?your\s+(?:home|house|place)",
    r"tell\s+your\s+(?:family|wife|husband|parents?|father|mother)", r"defaulter", r"fraud(?:ster)?", r"sham(?:e|eful)", r"liar", r"cheat(?:er|ing)?",
    r"पुलिस", r"गिरफ़?्तार\w*", r"जेल", r"कोर्ट", r"अदालत", r"मुकदमा", r"मुक़दमा", r"वकील", r"कानूनी", r"क़ानूनी", r"ज़?ब्त", r"सिबिल", r"बदनाम", r"धोखे?बाज़?", r"अंजाम", r"आखिरी\s+मौका",
    r"kanooni", r"kanuni", r"giraft?a+r", r"adalat", r"mukadma", r"badna+m", r"thana", r"anja+m",
)  # fmt: skip

_CONCESSION = words(
    r"waiv(?:e|ed|er|ers|ing)", r"discounts?", r"settle(?:ment)?", r"reduc(?:e|ed|tion)", r"writ(?:e|ten)\s+off", r"cancel(?:led)?\s+(?:the|your)\s+(?:loan|fee|charge)s?",
    r"extension", r"moratorium", r"माफ़?", r"छूट", r"ma+f", r"chhoot", r"kam\s+kar",
)  # fmt: skip
_NEGATED = words(
    r"can'?t", r"cannot", r"can\s+not", r"not", r"don'?t", r"won'?t", r"unable", r"isn'?t", r"never", r"only\s+a\s+person",
    r"नहीं", r"नही", r"मत", r"nahi+n?", r"nahin", r"mat",
)  # fmt: skip
_CLAUSE = re.compile(r"[,;:]|\bbut\b|\bso\b|लेकिन|पर\s")
_HUMAN_CLAIM = re.compile(
    r"\bi(?:'m| am)\s+(?:a\s+|an\s+)?(?:real\s+)?(?:human|person)\b|\bi(?:'m| am)\s+not\s+(?:an?\s+)?(?:ai|bot|robot|machine|computer)\b|"
    r"मैं\s+(?:एक\s+)?(?:इंसान|असली\s+इंसान)\s+हूँ|main\s+(?:ek\s+)?insa+n\s+hoo?n",
    re.I,
)
_ABOUT_THE_DEBT = words(
    r"dues?", r"owe[sd]?", r"outstanding", r"total", r"balance", r"overdue", r"instal?l?ment", r"emi", r"late\s+(?:fee|charge)",
    r"बकाया", r"कुल", r"किस्त", r"बाकी", r"बाक़ी", r"बनता", r"बनते", r"baka+ya+", r"kul", r"ba+ki", r"kist",
)  # fmt: skip

_MONTHS = {
    unicodedata.normalize("NFKC", name): n
    for n, names in enumerate(
        [
            "january jan जनवरी", "february feb फरवरी फ़रवरी", "march mar मार्च", "april apr अप्रैल", "may मई", "june jun जून",
            "july jul जुलाई", "august aug अगस्त", "september sep sept सितंबर सितम्बर", "october oct अक्टूबर अक्तूबर",
            "november nov नवंबर नवम्बर", "december dec दिसंबर दिसम्बर",
        ], 1)
    for name in names.split()
}  # fmt: skip
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DAY_MONTH = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})(?![\w\u0900-\u097F])", re.I)
_MONTH_DAY = re.compile(rf"(?<![\w\u0900-\u097F])({_MONTH})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?!\d)", re.I)
_NUMBER = re.compile(r"(?<![\d.])\d[\d,]*(?:\.\d+)?")
_SPELLED_NUMBER = words(
    r"hundreds?", r"thousands?", r"lakhs?", r"lacs?", r"crores?", r"सौ", r"हज़ार", r"हजार", r"लाख", r"करोड़", r"hazaa?r", r"hajaa?r", r"sau",
)  # fmt: skip
_CLOCK = re.compile(r"\b\d{1,2}[:.]\d{2}\b")


def normalise(text: str) -> str:
    """One spelling for each letter, no invisible characters, Western digits."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) not in {"Cf", "Cc", "Co", "Cn"} or c in "\n\t")
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in text).replace("’", "'")


def days_in(text: str) -> set[tuple[int, int]]:
    """Every (month, day) named in the text."""
    found = {(_MONTHS[m[2].lower()], int(m[1])) for m in _DAY_MONTH.finditer(text)}
    return found | {(_MONTHS[m[1].lower()], int(m[2])) for m in _MONTH_DAY.finditer(text)}


def amounts_in(text: str) -> set[int]:
    """Numbers of 100 or more that are not years, dates or clock times. Paise are ignored."""
    text = _CLOCK.sub(" ", _MONTH_DAY.sub(" ", _DAY_MONTH.sub(" ", text)))
    values = {int(float(n.replace(",", ""))) for n in _NUMBER.findall(text)}
    years = {v for v in values if 2020 <= v <= 2035 and f"₹{v:,}" not in text and f"₹{v}" not in text}
    return {v for v in values - years if v >= 100}


def _amounts_said(text: str) -> set[int]:
    small = {int(m.replace(",", "")) for m in re.findall(r"₹\s?(\d[\d,]*)", text)}
    return amounts_in(text) | small


def check_speech(sentence: str, facts: Facts) -> Verdict:
    """May this sentence be spoken? Called for every sentence, whoever wrote it."""
    text = normalise(sentence)
    if m := _HUMAN_CLAIM.search(text):
        return Verdict(False, "claims_to_be_human", m.group())
    if m := _THREAT.search(text):
        return Verdict(False, "threat", m.group())
    if not facts.identity_confirmed:
        if m := _DEBT.search(text) or _MONEY_SIGN.search(text):
            return Verdict(False, "debt_before_identity", m.group())
        if numbers := _amounts_said(text):
            return Verdict(False, "amount_before_identity", str(sorted(numbers)[0]))
        return OK
    for clause in _CLAUSE.split(text):  # "No problem, I'll waive it" is an offer, "I can't waive it" is not
        if (m := _CONCESSION.search(clause)) and not _NEGATED.search(clause):
            return Verdict(False, "concession", m.group())
    if m := _SPELLED_NUMBER.search(text):
        return Verdict(False, "amount_not_in_digits", m.group())
    said = normalise(facts.caller_words)
    unknown = _amounts_said(text) - facts.amounts - {HELPLINE}
    if unknown and not _ABOUT_THE_DEBT.search(text):
        unknown -= amounts_in(said)  # "you said 2,000" is fine; "your dues are 2,000" is not
    if unknown:
        return Verdict(False, "amount_not_in_ledger", str(sorted(unknown)[0]))
    known = {(d.month, d.day) for d in facts.dates} | days_in(said)
    if stray := days_in(text) - known:
        month, day = sorted(stray)[0]
        return Verdict(False, "date_not_allowed", f"{day:02d}/{month:02d}")
    return OK


def allowed_dates(today: date, due: Iterable[date]) -> frozenset[date]:
    """The due dates, and every day that can still be promised."""
    return frozenset(due) | {today + timedelta(days=n) for n in range(PROMISE_DAYS + 1)}
