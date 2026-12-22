"""The result of a call reaches the CRM once, whatever breaks on the way."""

import asyncio
import json
import time

import httpx
import pytest

from kist.webhook import HEADER, deliver, receive, sign, signature_problem

KEY = b"test key"


def crm(store, *, fail=0, lose_answer=0):
    """The CRM behind a network that can fail before it, or after it has done its work."""
    state = {"requests": 0, "fail": fail, "lose": lose_answer}

    async def handle(request):
        state["requests"] += 1
        if state["fail"]:
            state["fail"] -= 1
            return httpx.Response(503)
        status, answer = await receive(store, request.content, request.headers[HEADER], KEY)
        if state["lose"]:
            state["lose"] -= 1
            raise httpx.ReadTimeout("the answer was lost")
        return httpx.Response(status, json=answer)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle)), state


@pytest.fixture
async def ended(new_call, store):
    await store.rows("DELETE FROM lender.outbox RETURNING id")
    call = await new_call()
    await call.use("check_birth_date", {"day": 14, "month": 3})
    await call.use("hand_over", {"reason": "hardship", "summary": "Lost their job."})
    return call


async def contact(store, call):
    return (await store.rows("SELECT * FROM crm.contacts WHERE account_id = %s", call.account.id) or [None])[0]


async def due_now(store):
    await store.rows("UPDATE lender.outbox SET next_try_at = now() RETURNING id")


async def test_a_result_arrives(store, ended):
    client, _ = crm(store)
    assert await deliver(store, client, "http://crm", KEY) == 1
    assert await deliver(store, client, "http://crm", KEY) == 0
    row = await contact(store, ended)
    assert (row["calls"], row["last_outcome"], row["next_action"]) == (1, "handover", "A person calls them")
    (case,) = await store.rows("SELECT * FROM crm.cases WHERE call_id = %s", ended.id)
    assert case["summary"].startswith("Lost their job.")


async def test_the_next_step_is_readable(new_call, store):
    client, _ = crm(store)
    call = await new_call()
    await call.use("check_birth_date", {"day": 14, "month": 3})
    call.hear("Friday")
    await call.use("propose_promise", {"day": "2026-12-25", "amount": 4350})
    await call.use("confirm_promise", {})
    await call.finish()
    await deliver(store, client, "http://crm", KEY)
    assert (await contact(store, call))["next_action"] == "Check for the payment on 25 December"


async def test_ending_twice_queues_one_result(store, ended):
    assert not await ended.store.end_call(ended.id, ended.now(), "promise")
    assert len(await store.rows("SELECT id FROM lender.outbox")) == 1


async def test_a_lost_answer_is_sent_again_and_counted_once(store, ended):
    client, state = crm(store, lose_answer=1)
    assert await deliver(store, client, "http://crm", KEY) == 0  # the CRM has it, the sender cannot know
    await due_now(store)
    assert await deliver(store, client, "http://crm", KEY) == 1
    assert state["requests"] == 2
    assert (await contact(store, ended))["calls"] == 1


async def test_a_sender_that_dies_after_claiming_loses_nothing(store, ended):
    client, _ = crm(store)
    dead = asyncio.create_task(
        deliver(store, httpx.AsyncClient(transport=httpx.MockTransport(lambda _: asyncio.sleep(60))), "http://crm", KEY)
    )
    await asyncio.sleep(0.1)
    dead.cancel()
    assert await deliver(store, client, "http://crm", KEY) == 0  # still claimed
    await due_now(store)  # the claim runs out
    assert await deliver(store, client, "http://crm", KEY) == 1
    assert (await contact(store, ended))["calls"] == 1


async def test_a_crm_that_is_down_is_tried_later_and_later(store, ended):
    client, _ = crm(store, fail=3)
    waits = []
    for _ in range(3):
        assert await deliver(store, client, "http://crm", KEY) == 0
        (row,) = await store.rows("SELECT extract(epoch FROM next_try_at - now()) AS wait, last_error FROM lender.outbox")
        waits.append(round(row["wait"]))
        assert row["last_error"] == "HTTP 503"
        await due_now(store)
    assert waits == [2, 4, 8]
    assert await deliver(store, client, "http://crm", KEY) == 1


async def test_two_senders_do_not_send_the_same_event(store, ended):
    client, state = crm(store)
    assert sum(await asyncio.gather(*[deliver(store, client, "http://crm", KEY) for _ in range(2)])) == 1
    assert state["requests"] == 1


async def test_a_forged_or_old_event_is_refused(store):
    body = json.dumps({"id": "00000000-0000-0000-0000-000000000001", "kind": "call.ended", "data": {}}).encode()
    good = sign(body, KEY)
    assert signature_problem(body, good, KEY) is None
    assert signature_problem(body + b" ", good, KEY) == "wrong signature"
    assert signature_problem(body, good, b"other") == "wrong signature"
    assert signature_problem(body, good, KEY, now=time.time() + 301) == "too old"
    assert signature_problem(body, good.replace("t=", "t=1"), KEY) == "wrong signature"
    assert signature_problem(body, "nonsense", KEY) == "malformed signature"
    assert (await receive(store, body, "nonsense", KEY))[0] == 401


async def test_a_wrong_number_tells_the_crm_nothing_about_a_debt(new_call, store):
    call = await new_call()
    await call.use("wrong_number", {})
    (row,) = await store.rows("SELECT payload FROM lender.outbox WHERE payload->>'call_id' = %s", str(call.id))
    assert not {"result", "dispute", "handover"} & set(row["payload"])
