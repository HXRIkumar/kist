"""One call as text: what the caller said goes in, sentences that are safe to speak come out.

Nothing here knows about audio. The voice agent and the simulated callers use this same code, so what is
measured in tests is what runs in a call.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from opentelemetry import trace
from opentelemetry.context import Context

from kist import prompts
from kist.call import Call, Line
from kist.lines import Language, say
from kist.model import Model, ModelFailed, Request, ToolCall, Usage
from kist.rules import asks_something, check_speech, normalise, words
from kist.sounds import same_words, words_of
from kist.tracing import CALL_ID, tracer

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_ROMAN_HINDI = words(
    r"hai", r"hain", r"ha+n", r"nahi+n?", r"nahin", r"kya", r"main", r"mai", r"mera", r"meri", r"mujhe", r"aap", r"aapka", r"kal", r"parso",
    r"abhi", r"kar", r"karo", r"karna", r"karunga", r"karungi", r"dunga", r"dungi", r"hoon", r"hun", r"raha", r"rahi", r"tha", r"thi", r"gaya",
    r"bol", r"bolo", r"baat", r"kaun", r"kyu+n?", r"kab", r"kaise", r"theek", r"thik", r"accha", r"acha", r"ji", r"woh", r"yeh", r"mein", r"ko", r"ka", r"ki", r"se",
)  # fmt: skip
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+(?=\S)|\n+")
_ABBREVIATION = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Rs|No|a\.m|p\.m)\.)$", re.I)

# Some things must reach a person even if the model misses them. These run before the model.
_SIGNALS = [
    ("distress", re.compile(
        r"\b(?:kill(?:ing)? myself|end(?:ing)? my life|suicid\w+|don'?t want to live|want to die|harm(?:ing)? myself|khudkushi|jeena nahi|mar ja\w* ka man)\b|"
        r"आत्महत्या|ख़?ुदकुशी|जीना नहीं|मर जाना चाहत", re.I)),
    ("sensitive_time", re.compile(
        r"\b(?:passed away|funeral|last rites|(?:just |has |have )died|death in (?:the|my) family|guzar ga\w+|dehant|chal bas\w+|antim sanskar)\b|"
        r"गुज़?र गए|गुज़?र गई|देहांत|चल बसे|चल बसी|अंतिम संस्कार", re.I)),
]  # fmt: skip


@dataclass(frozen=True)
class Spoken:
    text: str
    key: str = ""  # which fixed line, or empty when the model wrote it
    ends: bool = False


@dataclass
class Turn:
    """What happened while answering once. The voice agent adds the audio timings."""

    heard: str
    said: list[str] = field(default_factory=list)
    tool: str = ""
    blocked: list[str] = field(default_factory=list)
    usage: Usage | None = None
    early: bool = False  # the model had been asked before the turn was certain


def language_of(text: str, current: Language) -> Language:
    """Short answers such as "ok" or a date say nothing about the language, so it stays as it was."""
    if len(_DEVANAGARI.findall(text)) >= 3:
        return "hi"
    hindi, total = len(_ROMAN_HINDI.findall(text)), len(re.findall(r"[A-Za-z']+", text))
    if hindi >= 2 or (hindi and total <= 3):
        return "hi"
    return "en" if total >= 4 and hindi == 0 else current


def urgent_reason(text: str) -> str | None:
    text = normalise(text)
    return next((reason for reason, pattern in _SIGNALS if pattern.search(text)), None)


def split_sentences(buffer: str) -> tuple[list[str], str]:
    """Whole sentences, and what is left over."""
    parts, start = [], 0
    for m in _SENTENCE_END.finditer(buffer):
        if not _ABBREVIATION.search(buffer[start : m.start()]):
            parts.append(buffer[start : m.start()].strip())
            start = m.end()
    return [p for p in parts if p], buffer[start:]


class _Early:
    """A reply that was asked for while the caller may still go on. Until it is used, it has no effect."""

    def __init__(self, heard: str, parts: AsyncIterator[str | ToolCall | Usage]) -> None:
        self.heard = heard
        self._queue: asyncio.Queue[str | ToolCall | Usage | ModelFailed | None] = asyncio.Queue()
        self._task = asyncio.create_task(self._collect(parts))

    async def _collect(self, parts: AsyncIterator[str | ToolCall | Usage]) -> None:
        try:
            async for part in parts:
                self._queue.put_nowait(part)
            self._queue.put_nowait(None)
        except ModelFailed as e:
            self._queue.put_nowait(e)

    async def parts(self) -> AsyncIterator[str | ToolCall | Usage]:
        while (part := await self._queue.get()) is not None:
            if isinstance(part, ModelFailed):
                raise part
            yield part

    def drop(self) -> None:
        self._task.cancel()


class Conversation:
    def __init__(self, call: Call, model: Model) -> None:
        self.call, self.model = call, model
        self._early: _Early | None = None
        self.trace: Context | None = None  # the call's span, when somebody is tracing
        self.messages: list[dict[str, str]] = []
        self.turns: list[Turn] = []

    async def open(self, *, requested: bool = False) -> Spoken:
        line = await self.call.open(requested=requested)
        self._remember("assistant", line.text)
        await self.call.log("agent", text=line.text, line=line.key)
        return Spoken(line.text, line.key)

    def prepare(self, heard: str) -> None:
        """Ask the model now, because the caller has probably finished. If they go on, the answer is thrown away.

        Only the question is early. Tools run and rules are applied in `reply`, once the turn is certain.
        """
        if self.call.ended or not words_of(heard) or urgent_reason(heard):
            return
        if self._early:
            if same_words(self._early.heard, heard):
                return
            self._early.drop()
        self._early = _Early(heard, self._ask(self._request(heard), early=True))

    async def _ask(self, request: Request, *, early: bool = False) -> AsyncIterator[str | ToolCall | Usage]:
        turn = len(self.turns) + early  # an early question belongs to the turn that is about to start
        span = tracer().start_span("model", self.trace, attributes={CALL_ID: str(self.call.id), "turn": turn, "early": early})
        try:
            async for part in self.model.stream(request):
                if isinstance(part, Usage):
                    span.set_attributes(
                        {
                            "first_token_ms": round(part.first_ms),
                            "input_tokens": part.input_tokens,
                            "cached_tokens": part.cached_tokens,
                            "output_tokens": part.output_tokens,
                            "cost_usd": part.cost_usd,
                        }
                    )
                yield part
        except ModelFailed as e:
            span.set_status(trace.StatusCode.ERROR, str(e))
            raise
        finally:
            span.end()

    def _request(self, heard: str) -> Request:
        heard = normalise(heard).strip()
        return Request(
            role="agent",
            instructions=prompts.AFTER_IDENTITY if self.call.confirmed else prompts.BEFORE_IDENTITY,
            context=prompts.context(self.call, language_of(heard, self.call.language)),
            messages=[*self.messages, {"role": "user", "content": heard}],
            tools=self.call.tools(),
        )

    async def reply(self, heard: str) -> AsyncIterator[Spoken]:
        call = self.call
        if call.ended:  # the result is already on its way, so anything said now would be an empty promise
            await call.log("after_the_end", text=normalise(heard).strip())
            return
        heard = normalise(heard).strip()
        turn = Turn(heard)
        self.turns.append(turn)
        early, self._early = self._early, None
        if early and not same_words(early.heard, heard):
            early.drop()
            early = None
        turn.early = early is not None
        parts = early.parts() if early else self._ask(self._request(heard))
        span = tracer().start_span(
            "answer", self.trace, attributes={CALL_ID: str(call.id), "turn": len(self.turns), "asked_early": turn.early}
        )
        call.hear(heard)
        call.language = language_of(heard, call.language)
        self._remember("user", heard or "(nothing could be understood)")
        await call.log("caller", text=heard)
        finished = False
        try:
            async for spoken in self._answer(heard, turn, parts):
                turn.said.append(spoken.text)
                yield spoken
            finished = True
        finally:  # also when the caller interrupts and the rest is never asked for
            if not finished:
                call.not_heard("")  # until the audio says otherwise
            text = " ".join(turn.said)
            if text:
                self._remember("assistant", text)
            for reason in turn.blocked:
                span.add_event("held back", {"rule": reason.split(":")[0]})
            span.end()
            await call.log("agent", text=text, line=turn.tool, blocked=turn.blocked)

    async def _answer(self, heard: str, turn: Turn, parts: AsyncIterator[str | ToolCall | Usage]) -> AsyncIterator[Spoken]:
        call = self.call
        if not heard:
            yield self._fixed(Line(say("say_again", call.language), "say_again"))
            return
        if reason := urgent_reason(heard):
            turn.tool = "hand_over"
            if call.confirmed:
                line = await call.use("hand_over", {"reason": reason, "summary": f"They said: {heard[:300]}"})
            else:
                line = await call.stop_for(reason)
            yield self._fixed(line)
            return
        buffer, wanted, trusted = "", None, True
        try:
            async for part in parts:
                if isinstance(part, Usage):
                    turn.usage = part
                elif isinstance(part, ToolCall):
                    wanted = wanted or part
                elif wanted is None and trusted:
                    buffer += part
                    sentences, buffer = split_sentences(buffer)
                    for sentence in sentences:
                        spoken = self._checked(sentence, turn)
                        yield spoken
                        if spoken.key:  # stopped by a rule, so no more of the model's words. Tools check themselves
                            buffer, trusted = "", False
                            break
        except ModelFailed as e:
            await call.log("model_failed", error=str(e))
            if not turn.said:
                yield self._fixed(Line(say("say_again", call.language), "say_again"))
            return
        if buffer.strip():
            yield self._checked(buffer.strip(), turn)
        if wanted:
            turn.tool = wanted.name
            args = dict(wanted.args)
            first = str(args.pop("answer_first", "")).strip()
            if first and trusted and not turn.said and asks_something(heard):
                sentences, rest = split_sentences(first)
                yield self._checked((sentences or [rest])[0], turn)
            yield self._fixed(await self._use(wanted.name, args))
        elif not turn.said:
            yield self._fixed(Line(say("say_again", call.language), "say_again"))

    async def _use(self, name: str, args: dict) -> Line:
        with tracer().start_as_current_span(
            "tool", self.trace, attributes={CALL_ID: str(self.call.id), "turn": len(self.turns), "tool": name}
        ) as span:
            line = await self.call.use(name, args)
            span.set_attribute("line", line.key)
            return line

    def interrupted(self, heard: str) -> None:
        """The caller spoke over the agent. Keep only what they heard, so the agent doesn't assume the rest."""
        if self.messages and self.messages[-1]["role"] == "assistant":
            self.messages[-1]["content"] = f"{heard.strip()}..." if heard.strip() else "(they spoke before you said anything)"
        self.call.not_heard(heard)

    def _checked(self, sentence: str, turn: Turn) -> Spoken:
        verdict = check_speech(sentence, self.call.facts())
        if verdict.ok:
            return Spoken(sentence)
        turn.blocked.append(f"{verdict.rule}: {verdict.detail}")
        key = "safe_customer" if self.call.confirmed else "safe_stranger"
        if verdict.rule == "claims_to_be_human":
            key = "safe_ai"
        elif verdict.rule == "threat" and self.call.confirmed:
            key = "reassure"  # nearly always the model answering "will you send the police?"
        if key == "safe_customer":
            self.call.last_line = key  # it offered a person, so a "yes" now means that
        return Spoken(say(key, self.call.language, name=self.call.name), key)

    def _fixed(self, line: Line) -> Spoken:
        """Fixed lines are checked too. One that fails is a bug, and is still not spoken."""
        if line.key != "reassure" and not check_speech(line.text, self.call.facts()).ok:
            key = "safe_customer" if self.call.confirmed else "safe_stranger"
            return Spoken(say(key, self.call.language, name=self.call.name), key, line.ends)
        return Spoken(line.text, line.key, line.ends)

    def _remember(self, role: str, text: str) -> None:
        self.messages.append({"role": role, "content": text})
