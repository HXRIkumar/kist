"""The language model, streamed. Anything with a `stream` method like this one can take its place in tests."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from openai import AsyncOpenAI, OpenAIError

from kist.config import setting
from kist.spend import Ledger

# US dollars per million tokens, from OpenAI's model page on 22 December 2026.
PRICES = {"gpt-6-luna": {"input": 0.10, "cached": 0.01, "cache_write": 0.125, "output": 0.50}}
FAST_TIER = 2.0  # what the faster service tier multiplies the price by
CACHEABLE_CHARS = 4_500  # about 1,024 tokens, the shortest prefix the provider caches


class ModelFailed(RuntimeError):
    """The model could not be reached, or sent nothing usable."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    first_ms: float = 0.0  # until the first word or tool name arrived
    total_ms: float = 0.0


@dataclass
class Request:
    role: str
    instructions: str  # the part that never changes comes first, so it can be cached
    context: str = ""  # today's facts
    messages: list[dict[str, str]] = field(default_factory=list)
    tools: list[dict] = field(default_factory=list)
    max_output_tokens: int = 160
    temperature: float = 0.0


class Model(Protocol):
    def stream(self, request: Request) -> AsyncIterator[str | ToolCall | Usage]: ...


class Luna:
    """GPT-6 Luna through the Responses API. Reasoning is off: a caller is waiting."""

    def __init__(self, ledger: Ledger | None = None, *, name: str = "gpt-6-luna", tier: str | None = None) -> None:
        self.name, self.ledger = name, ledger or Ledger()
        self.tier = tier or setting("SERVICE_TIER", "default")
        self._client = AsyncOpenAI(timeout=15, max_retries=1)

    async def stream(self, request: Request) -> AsyncIterator[str | ToolCall | Usage]:
        """One quick retry, but only while nothing has been passed on: half a reply cannot be taken back."""
        for attempt in range(2):
            started = False
            try:
                async for part in self._once(request):
                    started = True
                    yield part
                return
            except ModelFailed:
                if started or attempt:
                    raise

    async def _once(self, request: Request) -> AsyncIterator[str | ToolCall | Usage]:
        self.ledger.check("openai")
        started, first = time.perf_counter(), 0.0
        static: dict[str, Any] = {"type": "input_text", "text": request.instructions}
        if len(request.instructions) + len(json.dumps(request.tools)) >= CACHEABLE_CHARS:
            static["prompt_cache_breakpoint"] = {"mode": "explicit"}
        content = [static] + ([{"type": "input_text", "text": request.context}] if request.context else [])
        payload: dict[str, Any] = {
            "model": self.name,
            "input": [{"role": "developer", "content": content}, *request.messages],
            "reasoning": {"effort": "none"},
            "temperature": request.temperature,
            "max_output_tokens": request.max_output_tokens,
            "prompt_cache_options": {"mode": "explicit"},
            "service_tier": self.tier,
            "store": False,
        }
        if request.tools:
            payload |= {"tools": request.tools, "parallel_tool_calls": False}
        try:
            async for event in await self._client.responses.create(**payload, stream=True):
                if event.type == "response.output_text.delta":
                    first = first or time.perf_counter()
                    yield event.delta
                elif event.type == "response.output_item.added" and event.item.type == "function_call":
                    first = first or time.perf_counter()
                elif event.type == "response.output_item.done" and event.item.type == "function_call":
                    try:
                        yield ToolCall(event.item.name, json.loads(event.item.arguments or "{}"))
                    except ValueError:
                        yield ToolCall(event.item.name, {})
                elif event.type in {"response.completed", "response.incomplete"}:
                    yield self._price(request, event.response.usage, started, first)
                elif event.type in {"response.failed", "error"}:
                    raise ModelFailed(event.type)
        except OpenAIError as e:
            raise ModelFailed(f"{type(e).__name__} {getattr(e, 'code', None) or ''}".strip()) from e

    def _price(self, request: Request, usage: Any, started: float, first: float) -> Usage:
        details, p = usage.input_tokens_details, PRICES[self.name]
        cached, written = details.cached_tokens or 0, getattr(details, "cache_write_tokens", 0) or 0
        fresh = usage.input_tokens - cached - written
        cost = (fresh * p["input"] + cached * p["cached"] + written * p["cache_write"] + usage.output_tokens * p["output"]) / 1e6
        cost *= FAST_TIER if self.tier in {"fast", "priority"} else 1
        self.ledger.add("openai", cost, request.role)
        now = time.perf_counter()
        return Usage(
            usage.input_tokens, cached, usage.output_tokens, cost, ((first or now) - started) * 1000, (now - started) * 1000
        )
