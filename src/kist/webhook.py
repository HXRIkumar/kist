"""Getting a call's result to the CRM, exactly once in effect.

The sender may crash after the CRM has the event but before it knows that. So it sends again, and the CRM
ignores an id it has seen. At least once on the wire, once in the records.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import date, datetime

import httpx
from psycopg.types.json import Jsonb

from kist.config import DATA, setting
from kist.store import Store

log = logging.getLogger("kist.webhook")
HEADER = "Kist-Signature"
MAX_AGE = 300  # seconds an event stays valid, so a recorded request cannot be replayed later
LEASE = 30  # seconds a sender has before another may try the same event
LONGEST_WAIT = 3600


def secret() -> bytes:
    """From the environment, or made up once for this machine."""
    if given := setting("WEBHOOK_SECRET", ""):
        return given.encode()
    path = DATA / "webhook.secret"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600)
        path.write_text(secrets.token_hex(32))
    return path.read_text().encode()


def sign(body: bytes, key: bytes, at: int | None = None) -> str:
    at = at or int(time.time())
    return f"t={at},v1={hmac.new(key, f'{at}.'.encode() + body, hashlib.sha256).hexdigest()}"


def signature_problem(body: bytes, header: str, key: bytes, now: float | None = None) -> str | None:
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        at, given = int(parts["t"]), parts["v1"]
    except (KeyError, ValueError):
        return "malformed signature"
    if not hmac.compare_digest(sign(body, key, at).split("v1=")[1], given):
        return "wrong signature"
    if abs((now or time.time()) - at) > MAX_AGE:
        return "too old"
    return None


# ---- the lender's side ------------------------------------------------------------------------------


async def deliver(store: Store, client: httpx.AsyncClient, url: str, key: bytes) -> int:
    """Send what is waiting. Returns how many were accepted."""
    async with store.pool.connection() as conn:
        # Claim first, send after: no lock is held while waiting for the network. If this process dies, the
        # claim runs out and another sender takes over.
        rows = await (
            await conn.execute(
                "UPDATE lender.outbox SET attempts = attempts + 1, next_try_at = now() + make_interval(secs => %s) WHERE id IN ("
                " SELECT id FROM lender.outbox WHERE delivered_at IS NULL AND next_try_at <= now() ORDER BY created_at LIMIT 20 FOR UPDATE SKIP LOCKED"
                ") RETURNING id, kind, payload, attempts",
                (LEASE,),
            )
        ).fetchall()
    accepted = 0
    for row in rows:
        body = json.dumps({"id": str(row["id"]), "kind": row["kind"], "data": row["payload"]}, ensure_ascii=False).encode()
        error = None
        try:
            answer = await client.post(url, content=body, headers={HEADER: sign(body, key), "Content-Type": "application/json"})
            if answer.status_code >= 300:
                error = f"HTTP {answer.status_code}"
        except httpx.HTTPError as e:
            error = type(e).__name__
        async with store.pool.connection() as conn:
            if error is None:
                accepted += 1
                await conn.execute("UPDATE lender.outbox SET delivered_at = now(), last_error = NULL WHERE id = %s", (row["id"],))
            else:
                wait = min(LONGEST_WAIT, 2 ** row["attempts"])
                await conn.execute(
                    "UPDATE lender.outbox SET last_error = %s, next_try_at = now() + make_interval(secs => %s) WHERE id = %s",
                    (error, wait, row["id"]),
                )
                log.warning("CRM did not take %s (%s). Next try in %s s", row["id"], error, wait)
    return accepted


async def keep_delivering(store: Store, url: str, key: bytes, every: float = 1.0) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        while True:
            try:
                await deliver(store, client, url, key)
            except Exception:  # the database may be restarting; the events are safe in it
                log.exception("delivery round failed")
            await asyncio.sleep(every)


# ---- the CRM's side ---------------------------------------------------------------------------------

_NEXT = {
    "promise": "Check for the payment on {pay_on}",
    "callback": "Call again on {call_at}",
    "handover": "A person calls them",
    "third_party": "Try the customer again another day",
    "wrong_number": "Correct the phone number",
    "identity_failed": "Reach them another way",
    "link_sent": "Check for a payment",
}


async def receive(store: Store, body: bytes, signature: str, key: bytes) -> tuple[int, dict]:
    """Status code and answer for one webhook request."""
    if problem := signature_problem(body, signature, key):
        return 401, {"error": problem}
    try:
        event = json.loads(body)
        event_id, kind, data = event["id"], event["kind"], event["data"]
    except (ValueError, KeyError, TypeError):
        return 400, {"error": "not an event"}
    async with store.pool.connection() as conn:
        new = await conn.execute(
            "INSERT INTO crm.events (id, kind, payload) VALUES (%s, %s, %s) ON CONFLICT (id) DO NOTHING",
            (event_id, kind, Jsonb(data)),
        )
        if new.rowcount and kind == "call.ended":  # in the same transaction, so an event is never half applied
            result = data.get("result") or {}
            pay_on = f"{date.fromisoformat(result['pay_on']):%-d %B}" if "pay_on" in result else ""
            call_at = f"{datetime.fromisoformat(result['call_at']):%-d %B at %H:%M}" if "call_at" in result else ""
            action = _NEXT.get(data["outcome"], "Try again another day").format(pay_on=pay_on, call_at=call_at)
            await conn.execute(
                "INSERT INTO crm.contacts (account_id, name, calls, last_outcome, last_call_at, next_action) VALUES (%s, %s, 1, %s, %s, %s)"
                " ON CONFLICT (account_id) DO UPDATE SET calls = crm.contacts.calls + 1, last_outcome = excluded.last_outcome,"
                " last_call_at = excluded.last_call_at, next_action = excluded.next_action",
                (data["account_id"], data["name"], data["outcome"], data["ended_at"], action),
            )
            if case := data.get("handover"):
                await conn.execute(
                    "INSERT INTO crm.cases (call_id, account_id, name, reason, urgent, summary) VALUES (%s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (call_id) DO NOTHING",
                    (data["call_id"], data["account_id"], data["name"], case["reason"], case["urgent"], case["summary"]),
                )
    return 200, {"duplicate": not new.rowcount}
