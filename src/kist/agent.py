"""The voice agent: LiveKit is the ears and the mouth, `Conversation` decides what is said.

    python -m kist.agent dev

LiveKit carries the audio, hears when the caller starts and stops, and cuts the agent off when they speak
over it. It never sees the loan, the rules or the tools.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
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

from kist.call import Call, CallNotAllowed
from kist.config import livekit_server, setting
from kist.conversation import Conversation, split_sentences
from kist.model import Luna
from kist.speech import RATE, Mouth, make_mouth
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

    def hears(self, text: str, final: bool) -> None:
        if final:
            self.finals, self.partial = f"{self.finals} {text}".strip(), ""
            self.conversation.prepare(self.finals)
        else:
            self.partial = text

    def pauses(self) -> None:
        """The caller has gone quiet. They may go on, but the model can start thinking."""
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
    """Speech to text for the call. Deepgram's and Sarvam's models both follow Hindi and English in one sentence."""
    name = setting("EARS", "sarvam" if os.environ.get("SARVAM_API_KEY") else "deepgram")
    if name == "sarvam":
        return sarvam.STTRealtime(
            model="saaras:v4",
            language="hi-IN" if language == "hi" else "en-IN",
            mode="codemix",
            stream_type="fast",
            endpointing=setting("SARVAM_ENDPOINTING", "vad"),
            vad_min_silence_ms=200,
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
    luna = Luna()
    conversation, mouth = Conversation(call, luna), make_mouth()
    warm = asyncio.create_task(luna.warm_up())
    agent = Asha(conversation, mouth, requested=order.get("requested", True))
    session: AgentSession = AgentSession(
        stt=ears(call.language),
        llm=_NoModel(),
        tts=_NoVoice(),
        vad=ctx.proc.userdata["vad"],
        turn_handling={
            "turn_detection": inference.TurnDetector(version="v1-mini"),
            "endpointing": {"min_delay": 0.3, "max_delay": float(setting("MAX_WAIT", "2.0"))},
            "interruption": {"mode": "vad", "min_duration": 0.4},
            # A reply can write to the database, so none is started until the caller has really finished.
            "preemptive_generation": {"enabled": False},
        },
    )

    @session.on("user_input_transcribed")
    def transcribed(event: UserInputTranscribedEvent) -> None:
        agent.hears(event.transcript, event.is_final)

    @session.on("user_state_changed")
    def state(event: UserStateChangedEvent) -> None:
        if event.old_state == "speaking" and event.new_state == "listening":
            agent.pauses()

    async def note(kind: str, **data: Any) -> None:
        await call.log(kind, **data)
        await ctx.room.local_participant.send_text(json.dumps({"kind": kind, **data}, ensure_ascii=False), topic="kist")

    tasks: set[asyncio.Task[None]] = set()

    def later(coroutine: Any) -> None:
        task = asyncio.create_task(coroutine)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    @session.on("conversation_item_added")
    def item_added(event: ConversationItemAddedEvent) -> None:
        item = event.item
        if item.type != "message":
            return
        timing = {
            k: round(v * 1000)
            for k, v in dict(item.metrics or {}).items()
            if k.endswith(("delay", "ttft", "ttfb", "latency", "ttfs"))
        }
        if timing:
            early = {"early": conversation.turns[-1].early} if item.role == "assistant" and conversation.turns else {}
            later(note("timing", role=item.role, **timing, **early))

    def played(event: Any) -> None:
        if event.interrupted:
            heard = mouth.heard(event.playback_position)
            conversation.interrupted(heard)
            later(note("interrupted", heard=heard, after_ms=round(event.playback_position * 1000)))
        elif agent.hang_up:
            ctx.shutdown("the call is finished")

    async def closed(reason: str) -> None:
        warm.cancel()
        await call.finish("hung_up")
        await asyncio.gather(*tasks, return_exceptions=True)
        await store.close()

    ctx.add_shutdown_callback(closed)
    try:
        await session.start(agent, room=ctx.room)
    except CallNotAllowed as e:
        log.warning("%s", e)
        ctx.shutdown("outside calling hours")
        return
    if session.output.audio:
        session.output.audio.on("playback_finished", played)
    await asyncio.sleep(MAX_CALL_SECONDS)
    log.info("call %s reached its time limit at %s", call.id, time.strftime("%H:%M"))
    ctx.shutdown("time limit")


if __name__ == "__main__":
    cli.run_app(server)
