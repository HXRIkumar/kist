"""One call: what stage it is in, and the only things that can be done in it.

The model asks for a tool. The code here decides whether that is allowed now, does it, and answers with a
fixed line for the agent to speak. So the model never words a fact, a promise or a legal duty, and every
turn needs one model request instead of two, which is where most of the delay in a call comes from.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any
from uuid import UUID, uuid4

from kist.lines import GRIEVANCE, Language, clock, day_name, money, next_working_hours, on_day, say
from kist.rules import (
    IST,
    Facts,
    allowed_dates,
    asks_something,
    amounts_in,
    callback_problem,
    days_in,
    is_closing,
    last_promise_day,
    may_call,
    names_a_birth_date,
    names_a_day,
    names_a_person,
    names_a_phone,
    names_a_time,
    normalise,
    promise_problem,
)
from kist.store import Dues, Store

BIRTH_DATE_TRIES = 2
# After these lines a plain "yes" means "yes, have a person call me".
OFFERS = {"offer_person", "before_you_go", "promise_too_late", "promise_too_small", "safe_customer"}
MAX_REPEATS = 2  # the same fixed line three times in a row is a call that is not working
HANDOVER_REASONS = ["dispute", "hardship", "anger", "asked_for_person", "sensitive_time", "distress", "low_confidence"]
DISPUTES = ["already_paid", "wrong_amount", "not_my_loan", "other"]
_GROUP = {"dispute": "dispute", "hardship": "hardship", "sensitive_time": "sensitive_time", "distress": "distress"}


class CallNotAllowed(RuntimeError):
    """Outside calling hours, and the customer has not asked for this call."""


@dataclass(frozen=True)
class Line:
    """Fixed words to speak. `ends` means the agent hangs up after them."""

    text: str
    key: str
    ends: bool = False


@dataclass
class Promise:
    """A promise the caller has made but not yet agreed to in the read-back."""

    day: date
    amount: int
    heard: bool = True  # false once we know the read-back was cut off


# Told to answer a question before calling a tool, this model calls the tool and says nothing. A field it has to
# fill in works. The code speaks it first, after the same check as everything else.
_ANSWER_FIRST = {
    "type": "string",
    "description": "If they asked anything just now, your answer in one short sentence, in the language given. Empty if they asked nothing.",
}


def _talking_tool(name: str, description: str, **parameters: dict) -> dict:
    return _tool(name, description, answer_first=_ANSWER_FIRST, **parameters)


def _tool(name: str, description: str, **parameters: dict) -> dict:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {"type": "object", "properties": parameters, "required": list(parameters), "additionalProperties": False},
    }


_CALL_BACK = _talking_tool(
    "book_callback",
    "They said a day and an hour to be called. If they are only busy, ask when instead.",
    day={"type": "string", "description": "YYYY-MM-DD, from the calendar"},
    time={"type": "string", "description": "HH:MM, 24-hour"},
)
_ASK_WHEN = _talking_tool("ask_when_to_call", "They can't talk now, or say to call later, and gave no hour.")
_CAME_TO_PHONE = _talking_tool(
    "ask_birth_date", "The person you asked for has now come to the phone and speaks for themselves. Never for anyone else."
)
BEFORE_IDENTITY = [
    _talking_tool("ask_birth_date", "They say they are the person you asked for, but have not said a birth date yet."),
    _talking_tool(
        "check_birth_date",
        "They said a day and month of birth. Never call it with a date they did not say.",
        day={"type": "integer"},
        month={"type": "integer"},
    ),
    _talking_tool("someone_else", "The person on the line says they are not the person we asked for, but knows them."),
    _talking_tool("wrong_number", "Nobody by that name can be reached on this number."),
    _CALL_BACK,
    _ASK_WHEN,
    _talking_tool(
        "pass_to_person",
        "They ask for a human being, or are angry or complain about these calls. Not for questions about you or the call.",
        reason={"type": "string", "enum": ["asked_for_person", "anger"]},
    ),
    _talking_tool("end_call", "They said goodbye, or refuse to go on. Not for somebody who is only busy."),
]
AFTER_IDENTITY = [
    _talking_tool(
        "propose_promise",
        "They said when they will pay. Use it as soon as you know the day, and again if they change it.",
        day={"type": "string", "description": "YYYY-MM-DD, from the calendar"},
        amount={"type": "integer", "description": "Rupees they said they will pay. The full total unless they named less."},
    ),
    _talking_tool("confirm_promise", "They clearly agreed to the promise that was just read back."),
    _talking_tool("send_payment_link", "They want the payment link on their registered number. Not if they ask for another number."),
    _CALL_BACK,
    _ASK_WHEN,
    _talking_tool(
        "log_dispute",
        "They say the debt is wrong: already paid, wrong amount, or not theirs.",
        kind={"type": "string", "enum": DISPUTES},
        detail={"type": "string", "description": "What they said, in English, one sentence"},
    ),
    _talking_tool(
        "hand_over",
        "A person must take over: hardship such as a lost job or illness, anger, they ask for a human, a death, illness or wedding in the family, or you do not understand them.",
        reason={"type": "string", "enum": [r for r in HANDOVER_REASONS if r != "dispute"]},
        summary={"type": "string", "description": "For the colleague: what happened and what they need, in English, two sentences at most"},
    ),
    _talking_tool("end_call", "The conversation is finished or they said goodbye."),
]  # fmt: skip


class Call:
    def __init__(
        self, store: Store, account: Any, *, clock_now: Callable[[], datetime] | None = None, simulated: bool = False
    ) -> None:
        self.id: UUID = uuid4()
        self.store, self.account, self.simulated = store, account, simulated
        self._now = clock_now or (lambda: datetime.now(IST))
        self.language: Language = account.language
        self.identity = "unknown"
        self.dues: Dues | None = None
        self.pending: Promise | None = None
        self.promise: Promise | None = None
        self.link_sent = False
        self.outcome: str | None = None
        self.ended = False
        self.caller_words = ""  # everything they said
        self.last_words = ""  # what they said just now
        self.words_since_confirmed = ""
        self.last_line = ""  # key of the last fixed line
        self._repeats = 0
        self._tries = 0
        self._seq = 0
        self.listener: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None  # sees every event as it happens

    # ---- facts -----------------------------------------------------------------------------------

    def now(self) -> datetime:
        return self._now().astimezone(IST)

    @property
    def today(self) -> date:
        return self.now().date()

    @property
    def confirmed(self) -> bool:
        return self.identity == "confirmed"

    @property
    def name(self) -> str:
        return self.account.name_hi if self.language == "hi" else self.account.name

    def facts(self) -> Facts:
        """What may be said now. Before identity is confirmed this holds nothing about the loan."""
        if not self.confirmed:
            return Facts(today=self.today)
        amounts, due = set(), []
        if self.dues:
            amounts = {self.dues.amount, self.dues.late_fee, self.dues.total, self.least()}
            due = [self.dues.due_date]
        for promise in filter(None, (self.pending, self.promise)):
            amounts.add(promise.amount)
        return Facts(True, self.today, frozenset(amounts), allowed_dates(self.today, due), self.caller_words)

    def least(self) -> int:
        """The smallest part payment, rounded up to whole rupees."""
        return next(
            a
            for a in range(self.dues.total + 1)
            if promise_problem(self.today, a, today=self.today, total=self.dues.total) is None
        )

    def tools(self) -> list[dict]:
        if self.ended:
            return []
        if not self.confirmed:
            # A line that was just spoken is not offered again, so the model has to answer in its own words.
            done = {"someone_else"} if self.identity == "third_party" else set()
            done |= {"ask_birth_date"} if self.last_line == "ask_birth_date" else set()
            done |= {"ask_when_to_call"} if self.last_line == "ask_callback_time" else set()
            tools = [t for t in BEFORE_IDENTITY if t["name"] not in done]
            if self.identity == "third_party":
                tools = [_CAME_TO_PHONE if t["name"] == "ask_birth_date" else t for t in tools]
            return tools
        done = set() if self.pending else {"confirm_promise"}
        done |= {"send_payment_link"} if self.link_sent else set()
        return [t for t in AFTER_IDENTITY if t["name"] not in done]

    # ---- the call --------------------------------------------------------------------------------

    async def open(self, *, requested: bool = False) -> Line:
        now = self.now()
        if not may_call(now, requested_by_customer=requested):
            raise CallNotAllowed(f"It is {now:%H:%M} in India. Calls are allowed from 08:00 to 19:00.")
        await self.store.start_call(self.id, self.account.id, now, requested=requested, simulated=self.simulated)
        return self._line("open", name=self.name)

    async def log(self, kind: str, **data: Any) -> None:
        self._seq += 1
        await self.store.add_event(self.id, self._seq, kind, data)
        if self.listener:
            await self.listener(kind, data)

    async def use(self, name: str, args: dict[str, Any]) -> Line:
        """Do what the model asked for, if it is allowed now. Always returns something to say."""
        allowed = {t["name"] for t in self.tools()}
        if name not in allowed:
            await self.log("refused", tool=name, args=args, why="not allowed at this stage")
            return self._line("say_again")
        try:
            line = await getattr(self, f"_{name}")(**args)
        except (TypeError, ValueError) as e:  # the model sent something that is not a date, a time or a number
            await self.log("refused", tool=name, args=args, why=str(e)[:200])
            return self._line("say_again")
        await self.log("tool", tool=name, args=args, result=line.key)
        self._repeats = self._repeats + 1 if line.key == self.last_line else 0
        self.last_line = line.key
        if self._repeats >= MAX_REPEATS and not line.ends:  # going round in circles: a person should take over
            summary = f"The call went round in circles at '{line.key}'. Their last words: {self.last_words[:200]}"
            line = await self._to_person(
                "low_confidence", summary if self.confirmed else "Could not be understood. Nothing was disclosed."
            )
        if line.ends:
            await self.finish()
        return line

    async def finish(self, outcome: str | None = None) -> None:
        """Close the call once, with the most important thing that happened in it."""
        if self.ended:
            return
        self.ended = True
        self.outcome = self.outcome or outcome or "no_result"
        await self.store.end_call(self.id, self.now(), self.outcome)
        await self.log("ended", outcome=self.outcome)

    def hear(self, text: str) -> None:
        self.last_words = text
        self.caller_words = f"{self.caller_words}\n{text}"[-4000:]
        self.words_since_confirmed = f"{self.words_since_confirmed}\n{text}"[-4000:]

    def not_heard(self, heard: str) -> None:
        """The caller cut the agent off. A read-back counts only if its amount and its day were both heard."""
        if not heard.strip():
            self.last_line, self._repeats = "", 0  # it was never said, so it may be said again
        if self.pending:
            text = normalise(heard)
            day = (self.pending.day.month, self.pending.day.day)
            self.pending.heard = self.pending.amount in amounts_in(text) and day in days_in(text)

    # ---- tools before identity -------------------------------------------------------------------

    async def _ask_birth_date(self) -> Line:
        return self._line("ask_birth_date")

    async def _check_birth_date(self, day: int, month: int) -> Line:
        if not names_a_birth_date(self.caller_words) and self.last_line != "ask_birth_date_again":
            return Line(say("ask_birth_date", self.language), "ask_birth_date_again")  # not said yet, so not a wrong answer
        self._tries += 1
        if (day, month) != (self.account.birth_day, self.account.birth_month):
            if self._tries < BIRTH_DATE_TRIES:
                return self._line("birth_date_retry")
            await self._set_identity("failed")
            self.outcome = "identity_failed"
            return self._line("identity_failed", ends=True)
        await self._set_identity("confirmed")
        self.words_since_confirmed = ""  # a birth date must not pass for a day to pay on
        self.outcome = None  # a relative may have answered first and then passed the phone
        return await self._look_up_dues()

    async def _look_up_dues(self) -> Line:
        self.dues = await self.store.dues(self.account.id)
        found = (
            {"amount": self.dues.amount, "late_fee": self.dues.late_fee, "due_date": self.dues.due_date.isoformat()}
            if self.dues
            else {}
        )
        await self.log("tool", tool="look_up_dues", args={}, result="found" if self.dues else "nothing_due", **found)
        first = self.name.split()[0]
        if not self.dues:
            return self._line("nothing_due", first=first)
        d, lang = self.dues, self.language
        fee = say("dues_fee", lang, late_fee=money(d.late_fee), total=money(d.total)) if d.late_fee else ""
        return self._line("dues", first=first, amount=money(d.amount), due=day_name(d.due_date, lang, weekday=False), fee=fee)

    async def _someone_else(self) -> Line:
        await self._set_identity("third_party")
        self.outcome = "third_party"
        return self._line("third_party", name=self.name)

    async def _wrong_number(self) -> Line:
        self.outcome = "wrong_number"
        return self._line("wrong_number", ends=True)

    async def _pass_to_person(self, reason: str) -> Line:
        if reason != "anger" and not names_a_person(self.last_words):
            return self._line("safe_stranger", name=self.name)  # a question the model did not want to answer
        # No debt in the summary: whoever is on the line has not been identified.
        what = "They complained about being called" if reason == "anger" else "They asked for a person"
        return await self._to_person(reason, f"{what} before their identity was confirmed. Nothing was disclosed.")

    async def _ask_when_to_call(self) -> Line:
        return self._line("ask_callback_time")

    async def stop_for(self, reason: str) -> Line:
        """A death or a person in distress stops the call whoever is on the line. Nothing is disclosed."""
        line = await self._to_person(reason, "Said before identity was confirmed. Nothing was disclosed.")
        await self.log("tool", tool="hand_over", args={"reason": reason}, result=line.key)
        await self.finish()
        return line

    # ---- tools after identity --------------------------------------------------------------------

    async def _propose_promise(self, day: str, amount: int) -> Line:
        if not self.dues:
            return self._line("nothing_due", first=self.name.split()[0])
        if not names_a_day(self.words_since_confirmed):
            return self._line("ask_which_day")
        when = date.fromisoformat(day)
        if self.promise and (self.promise.day, self.promise.amount) == (when, int(amount)):
            self.pending = None
            return self._line("already_noted", amount=money(int(amount)), on_day=on_day(when, self.today, self.language))
        problem = promise_problem(when, int(amount), today=self.today, total=self.dues.total)
        if problem:
            self.pending = None
            last = day_name(last_promise_day(self.today), self.language)
            return self._line(f"promise_{problem}", last=last, least=money(self.least()), total=money(self.dues.total))
        if self.pending == Promise(when, int(amount), heard=True):
            return await self._confirm_promise()  # they heard it read back and said the same again: that is a yes
        self.pending = Promise(when, int(amount))
        return self._read_back()

    def _read_back(self) -> Line:
        self.pending.heard = True  # until `not_heard` says otherwise
        return self._line(
            "read_back", amount=money(self.pending.amount), on_day=on_day(self.pending.day, self.today, self.language)
        )

    async def _confirm_promise(self) -> Line:
        if not self.pending.heard:
            return self._read_back()
        promise, self.pending = self.pending, None
        await self.store.record("promises", self.id, self.account.id, amount=promise.amount, pay_on=promise.day)
        await self.log("recorded", what="promise", amount=promise.amount, day=promise.day.isoformat())
        self.promise, self.outcome = promise, "promise"
        return self._line("promise_saved", amount=money(promise.amount), day=day_name(promise.day, self.language, weekday=False))

    async def _send_payment_link(self) -> Line:
        if names_a_phone(self.last_words):
            return self._line("link_registered_only")
        total = money(self.promise.amount if self.promise else self.dues.total) if self.dues else ""
        body = f"Marigold: pay {total} at https://pay.marigold.example/{self.id.hex[:8]}. Complaints: {GRIEVANCE}"
        await self.store.record("messages", self.id, self.account.id, phone=self.account.phone, body=body)
        await self.log("recorded", what="link")
        self.outcome = self.outcome or "link_sent"
        self.link_sent = True
        return self._line("link_sent", last_digits=" ".join(self.account.phone[-4:]))

    async def _log_dispute(self, kind: str, detail: str) -> Line:
        if kind not in DISPUTES:
            raise ValueError(f"unknown dispute {kind}")
        await self.store.record("disputes", self.id, self.account.id, kind=kind, detail=detail[:500])
        return await self._to_person("dispute", f"Dispute ({kind}): {detail}")

    async def _hand_over(self, reason: str, summary: str) -> Line:
        if reason not in HANDOVER_REASONS:
            raise ValueError(f"unknown reason {reason}")
        only_asked = reason == "asked_for_person" or (reason == "low_confidence" and asks_something(self.last_words))
        if only_asked and not names_a_person(self.last_words) and self.last_line not in OFFERS:
            return self._line("offer_person")  # a question is not a request for a person, so offer one first
        return await self._to_person(reason, summary)

    # ---- both ------------------------------------------------------------------------------------

    async def _book_callback(self, day: str, time: str) -> Line:
        if not names_a_time(self.last_words):
            return self._line("ask_callback_time")
        when = datetime.combine(date.fromisoformat(day), _time(time), IST)
        if callback_problem(when, now=self.now()):
            return self._line("callback_bad_time")
        await self.store.record("callbacks", self.id, self.account.id, call_at=when)
        await self.log("recorded", what="callback", at=when.isoformat())
        self.outcome = "callback"
        return self._line(
            "callback_saved",
            on_day=on_day(when.date(), self.today, self.language),
            time=clock(when.time(), self.language),
            ends=True,
        )

    async def _end_call(self) -> Line:
        if (
            self.confirmed
            and self.dues
            and not self.outcome
            and not is_closing(self.last_words)
            and self.last_line != "before_you_go"
        ):
            return self._line("before_you_go")  # nobody is hung up on because the model has run out of ideas
        if not self.confirmed and not is_closing(self.last_words) and self.last_line != "safe_stranger":
            return self._line("safe_stranger", name=self.name)  # "just tell me yes or no" is not a goodbye
        return self._line("end", ends=True)

    async def _to_person(self, reason: str, summary: str) -> Line:
        urgent = reason == "distress"
        brief = self.brief(summary)
        await self.store.record("handovers", self.id, self.account.id, reason=reason, urgent=urgent, summary=brief)
        await self.log("recorded", what="handover", reason=reason, urgent=urgent, summary=brief)
        self.outcome = "handover"
        return self._line(
            f"hand_over_{_GROUP.get(reason, 'other')}", when=next_working_hours(self.now(), self.language), ends=True
        )

    def brief(self, summary: str) -> str:
        """The model's summary, followed by facts it had no part in writing."""
        facts = [
            f"Identity: {self.identity.replace('_', ' ')}.",
            f"Language: {'Hindi/Hinglish' if self.language == 'hi' else 'English'}.",
        ]
        if self.confirmed and self.dues:
            facts.append(f"Dues: {money(self.dues.total)}, due {self.dues.due_date:%d %b %Y}.")
        if self.promise:
            facts.append(f"Promised {money(self.promise.amount)} on {self.promise.day:%d %b %Y}.")
        return f"{re.sub(r'\s+', ' ', summary).strip()[:600]} [{' '.join(facts)}]"

    async def _set_identity(self, identity: str) -> None:
        self.identity = identity
        await self.store.set_identity(self.id, identity)

    def _line(self, key: str, *, ends: bool = False, **values: object) -> Line:
        return Line(say(key, self.language, **values), key, ends)


def _time(text: str) -> time:
    hour, minute = text.split(":")[:2]
    return time(int(hour), int(minute))
