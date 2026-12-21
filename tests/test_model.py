from types import SimpleNamespace as N

import pytest
from openai import APIError

from kist.model import Luna, ModelFailed, Request, ToolCall, Usage
from kist.spend import Ledger, LimitReached


def event(type_, **fields):
    return N(type=type_, **fields)


DONE = event(
    "response.completed", response=N(usage=N(input_tokens=1000, output_tokens=100, input_tokens_details=N(cached_tokens=0)))
)


@pytest.fixture
def luna(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-key")
    model = Luna(Ledger(tmp_path / "spend.jsonl", {"openai": 0.0003}))
    model.scripts, model.sent = [], []

    async def create(**payload):
        model.sent.append(payload)

        async def events():
            for item in model.scripts.pop(0):
                if isinstance(item, Exception):
                    raise item
                yield item

        return events()

    model._client = N(responses=N(create=create))
    return model


async def collect(model):
    return [p async for p in model.stream(Request("agent", "Be kind."))]


def failure():
    return APIError("busy", request=None, body=None)


async def test_words_tools_and_price(luna):
    call = N(type="function_call", name="end_call", arguments="{}")
    luna.scripts = [[event("response.output_text.delta", delta="Bye."), event("response.output_item.done", item=call), DONE]]
    words, tool, usage = await collect(luna)
    assert (words, tool) == ("Bye.", ToolCall("end_call", {}))
    assert isinstance(usage, Usage)
    assert usage.cost_usd == pytest.approx(0.00015)
    assert luna.ledger.spent("openai") == pytest.approx(0.00015)


async def test_nothing_is_sent_once_the_limit_is_reached(luna):
    luna.scripts = [[DONE], [DONE], [DONE]]
    await collect(luna)
    await collect(luna)
    with pytest.raises(LimitReached):
        await collect(luna)
    assert len(luna.sent) == 2


async def test_one_retry_if_nothing_was_passed_on(luna):
    luna.scripts = [[failure()], [event("response.output_text.delta", delta="Hello."), DONE]]
    assert (await collect(luna))[0] == "Hello."
    luna.scripts = [[failure()], [failure()]]
    with pytest.raises(ModelFailed):
        await collect(luna)


async def test_no_retry_once_words_are_out(luna):
    luna.scripts = [[event("response.output_text.delta", delta="Hel"), failure()], [DONE]]
    with pytest.raises(ModelFailed):
        await collect(luna)
    assert len(luna.scripts) == 1
