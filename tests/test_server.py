import asyncio

import httpx
import pytest
from livekit import api

from kist import server
from kist.model import ToolCall, Usage
from kist.tracing import CALL_ID, set_up

pytestmark = pytest.mark.db


@pytest.fixture
async def client(store):
    server.app.state.store = store
    async with httpx.AsyncClient(transport=httpx.ASGITransport(server.app), base_url="http://test") as client:
        yield client


async def test_a_ticket_names_the_account_and_cannot_be_changed(client, monkeypatch):
    monkeypatch.setattr(server, "CALLS_PER_DAY", 10**6)
    answer = (await client.post("/api/calls", json={"account": "rohan"})).json()
    claims = api.TokenVerifier("devkey", "secret").verify(answer["token"])
    assert claims.video.room == answer["room"]
    assert '"account": "rohan"' in claims.room_config.agents[0].metadata
    assert not claims.video.room_admin
    assert (await client.post("/api/calls", json={"account": "somebody"})).status_code == 404


async def test_no_ticket_once_the_budget_or_the_day_is_used_up(client, monkeypatch):
    monkeypatch.setattr(server, "CALLS_PER_DAY", 0)
    refused = await client.post("/api/calls", json={"account": "rohan"})
    assert refused.status_code == 503
    assert "tomorrow" in refused.json()["detail"]


async def test_the_webhook_refuses_a_stranger(client):
    assert (await client.post("/crm/webhook", json={"id": "x"})).status_code == 401


async def test_a_call_is_shown_with_its_steps(client, new_call, store):
    from kist.conversation import Conversation

    class Yes:
        async def stream(self, request):
            yield ToolCall("check_birth_date", {"day": 14, "month": 3})
            yield Usage(first_ms=5)

    provider = set_up(store.pool.conninfo)
    call = await new_call()
    conversation = Conversation(call, Yes())
    async for _ in conversation.reply("14 March"):
        pass
    await call.finish()
    await asyncio.to_thread(provider.force_flush)
    shown = (await client.get(f"/api/calls/{call.id}")).json()
    assert {"model", "tool", "answer"} <= {s["name"] for s in shown["spans"]}
    assert all(s["attributes"]["turn"] == 1 and CALL_ID not in s["attributes"] for s in shown["spans"])
    assert "14 March" not in str(shown["spans"])  # what people say stays out of traces
    assert [e["kind"] for e in shown["events"]][-1] == "ended"
