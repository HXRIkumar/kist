"""The voice agent: LiveKit is the ears and the mouth, `Conversation` decides what is said.

    python -m kist.agent dev

LiveKit carries the audio, hears when the caller starts and stops, and cuts the agent off when they speak
over it. It never sees the loan, the rules or the tools.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any

from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ConversationItemAddedEvent,
    JobContext,
    JobProcess,
    ModelSettings,
    UserInputTranscribedEvent,
    UserStateChangedEvent,
    cli,
    inference,
    llm,
    tts,
)
from livekit.plugins import deepgram, sarvam, silero
from opentelemetry import trace

from kist import tracing
from kist.call import Call, CallNotAllowed
from kist.config import livekit_server, setting
from kist.conversation import Conversation, split_sentences
from kist.model import Luna
from kist.speech import RATE, Mouth, make_mouth
from kist.spend import Ledger, LimitReached
from kist.store import Store

log = logging.getLogger("kist")
AGENT_NAME = "kist"
MAX_CALL_SECONDS = int(setting("MAX_CALL_SECONDS", "300"))


class _NoModel(llm.LLM):
    """LiveKit wants a model before it asks for replies. Ours lives in `Conversation`."""

    def chat(self, **_: Any) -> Any:
        raise NotImplementedError


class _NoVoice(tts.TTS):
    """The same for a voice. Ours lives in `Mouth`."""

    def __init__(self) -> None:
        super().__init__(capabilities=tts.TTSCapabilities(streaming=True), sample_rate=RATE, num_channels=1)

    def synthesize(self, *_: Any, **__: Any) -> Any:
        raise NotImplementedError


class Asha(Agent):
    def __init__(self, conversation: Conversation, mouth: Mouth, *, requested: bool) -> None:
        super().__init__(instructions="See kist.prompts.")
        self.conversation, self.mouth, self.requested = conversation, mouth, requested
        self.hang_up = False
        self.finals, self.partial = "", ""  # what this turn sounds like so far
        self.quiet = False

    def hears(self, text: str, final: bool) -> None:
        if final:
            self.finals, self.partial = f"{self.finals} {text}".strip(), ""
            self.conversation.prepare(self.finals)
        else:
            self.partial = text
            if self.quiet:  # the last words of a sentence arrive after it has ended
                self.pauses()

    def pauses(self) -> None:
        """The caller has gone quiet. They may go on, but the model can start thinking."""
        self.quiet = True
        self.conversation.prepare(f"{self.finals} {self.partial}".strip())

    async def on_enter(self) -> None:
        spoken = await self.conversation.open(requested=self.requested)
        self.session.say(spoken.text)

    async def llm_node(
        self, chat_ctx: llm.ChatContext, tools: list[llm.Tool], model_settings: ModelSettings
    ) -> AsyncIterator[str]:
        self.finals, self.partial = "", ""
        said = [m for m in chat_ctx.items if m.type == "message" and m.role == "user"]
        async for spoken in self.conversation.reply(said[-1].text_content or "" if said else ""):
            self.hang_up = self.hang_up or spoken.ends
            yield spoken.text + "\n"

    async def tts_node(self, text: AsyncIterable[str], model_settings: ModelSettings) -> AsyncIterator[rtc.AudioFrame]:
        self.mouth.begin()
        self.mouth.labels = {tracing.CALL_ID: str(self.conversation.call.id), "turn": len(self.conversation.turns)}
        buffer = ""
        async for piece in text:
            buffer += piece
            sentences, buffer = split_sentences(buffer)
            for sentence in sentences:
                async for frame in self._sound(sentence):
                    yield frame
        if buffer.strip():
            async for frame in self._sound(buffer.strip()):
                yield frame

    async def _sound(self, sentence: str) -> AsyncIterator[rtc.AudioFrame]:
        async for pcm in self.mouth.speak(sentence, self.conversation.call.language):
            yield rtc.AudioFrame(pcm, RATE, 1, len(pcm) // 2)


def ears(language: str) -> Any:
    """Speech to text for the call. Both models follow Hindi and English in one sentence; Sarvam makes half the mistakes.
    Without its key, or once its credit is used up, Deepgram listens."""
    has_credit = bool(os.environ.get("SARVAM_API_KEY"))
    try:
        Ledger().check("sarvam")
    except LimitReached:
        has_credit = False
    name = setting("EARS", "sarvam" if has_credit else "deepgram")
    if name == "sarvam":
        return sarvam.STTRealtime(
            model="saaras:v4",
            language="hi-IN" if language == "hi" else "en-IN",
            mode="codemix",
            stream_type="fast",
            endpointing=setting("SARVAM_ENDPOINTING", "vad"),
            vad_min_silence_ms=100,  # its final text comes about 180 ms sooner than with 200
        )
    return deepgram.STT(model="nova-3", language="multi", endpointing_ms=100)


def prewarm(process: JobProcess) -> None:
    process.userdata["vad"] = silero.VAD.load(min_silence_duration=0.25)


# One agent on one machine: refusing calls because something else keeps the processor busy helps nobody.
server = AgentServer(
    **dict(zip(("ws_url", "api_key", "api_secret"), livekit_server(), strict=True)),
    setup_fnc=prewarm,
    num_idle_processes=1,
    load_fnc=lambda: 0.0,
    initialize_process_timeout=60,
)


@server.rtc_session(agent_name=AGENT_NAME)
async def answer(ctx: JobContext) -> None:
    order = json.loads(ctx.job.metadata or "{}")
    store = await Store.open(size=2)
    call = Call(store, await store.account(order["account"]), simulated=order.get("simulated", False))
    luna = Luna()  # OpenAI's faster tier was no faster here, and its prompt cache was empty: docs/DELAY.md
    conversation, mouth = Conversation(call, luna), make_mouth()
    warm = asyncio.create_task(luna.warm_up())
    provider = tracing.set_up()
    span = tracing.tracer().start_span("call", attributes={tracing.CALL_ID: str(call.id), "account": call.account.id})
    conversation.trace = mouth.trace = trace.set_span_in_context(span)
    agent = Asha(conversation, mouth, requested=order.get("requested", True))
    session: AgentSession = AgentSession(
        stt=ears(call.language),
        llm=_NoModel(),
        tts=_NoVoice(),
        vad=ctx.proc.userdata["vad"],
        turn_handling={
            "turn_detection": inference.TurnDetector(version="v1-mini"),
            "endpointing": {"min_delay": 0.45, "max_delay": float(setting("MAX_WAIT", "1.2"))},
            "interruption": {"mode": "vad", "min_duration": 0.4},
            # LiveKit's own early generation would run tools. `Conversation.prepare` only asks.
            "preemptive_generation": {"enabled": False},
        },
    )

    async def show(kind: str, data: dict[str, Any]) -> None:
        """Pass each event to the browser as it happens. Before identity is confirmed none of them holds the loan."""
        body = json.dumps({"kind": kind, **data}, ensure_ascii=False, default=str)
        with contextlib.suppress(Exception):  # the caller may have left; their call record is already saved
            await ctx.room.local_participant.send_text(body, topic="kist")

    call.listener = show
    limit: asyncio.TimerHandle | None = None
    tasks: set[asyncio.Task[None]] = set()

    def later(coroutine: Any) -> None:
        task = asyncio.create_task(coroutine)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    @session.on("user_input_transcribed")
    def transcribed(event: UserInputTranscribedEvent) -> None:
        agent.hears(event.transcript, event.is_final)

    @session.on("user_state_changed")
    def state(event: UserStateChangedEvent) -> None:
        if event.old_state == "speaking" and event.new_state == "listening":
            agent.pauses()
        elif event.new_state == "speaking":
            agent.quiet = False

    waited: dict[str, float] = {}  # how the caller's last turn went, until the reply to it has started

    @session.on("conversation_item_added")
    def item_added(event: ConversationItemAddedEvent) -> None:
        item = event.item
        if item.type != "message" or not item.metrics:
            return
        m, turn = dict(item.metrics), len(conversation.turns)
        if item.role == "user" and "stopped_speaking_at" in m:
            waited.clear()
            waited.update(m)
        elif item.role == "assistant" and "e2e_latency" in m and waited:
            stopped, heard, sure = (
                waited["stopped_speaking_at"],
                waited.get("transcription_delay", 0.0),
                waited.get("end_of_turn_delay", 0.0),
            )
            began, answered = m["e2e_latency"], m.get("llm_node_ttft", 0.0)
            steps = {
                "heard": heard,
                "sure": max(0.0, sure - heard),
                "thought": answered,
                "voice": max(0.0, began - sure - answered),
            }
            for name, start, end in (
                ("listen", 0.0, heard),
                ("wait for the end of the turn", heard, sure),
                ("silence", 0.0, began),
            ):
                step = tracing.tracer().start_span(
                    name,
                    conversation.trace,
                    start_time=_ns(stopped + start),
                    attributes={tracing.CALL_ID: str(call.id), "turn": turn},
                )
                step.end(_ns(stopped + max(start, end)))
            early = bool(conversation.turns and conversation.turns[-1].early)
            later(
                call.log(
                    "timing",
                    turn=turn,
                    early=early,
                    silence_ms=round(began * 1000),
                    **{f"{k}_ms": round(v * 1000) for k, v in steps.items()},
                )
            )

    def played(event: Any) -> None:
        if event.interrupted:
            heard = mouth.heard(event.playback_position)
            conversation.interrupted(heard)
            later(call.log("interrupted", heard=heard, after_ms=round(event.playback_position * 1000)))
        if agent.hang_up:  # also when they speak over the goodbye
            ctx.shutdown("the call is finished")

    @session.on("close")
    def session_closed(_: object) -> None:
        ctx.shutdown("the caller left")  # otherwise the record would stay open until the time limit

    async def closed(reason: str) -> None:
        if limit:
            limit.cancel()
        warm.cancel()
        await call.finish("hung_up")
        await asyncio.gather(*tasks, return_exceptions=True)
        span.set_attribute("outcome", call.outcome or "")
        span.end()
        await asyncio.to_thread(provider.force_flush, 3000)
        await store.close()

    ctx.add_shutdown_callback(closed)
    try:
        await session.start(agent, room=ctx.room)
    except CallNotAllowed as e:
        log.warning("%s", e)
        ctx.shutdown("outside calling hours")
        return
    await show("started", {"call_id": str(call.id)})  # only now is the agent in the room
    if session.output.audio:
        session.output.audio.on("playback_finished", played)
    # On a timer, not by waiting here: a shutdown first waits for this function to return.
    limit = asyncio.get_running_loop().call_later(MAX_CALL_SECONDS, ctx.shutdown, "time limit")


def _ns(seconds: float) -> int:
    return int(seconds * 1e9)


if __name__ == "__main__":
    cli.run_app(server)
