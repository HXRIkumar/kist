"""The web server: tickets into calls, the call records, and the CRM with its webhook.

    uvicorn kist.server:app --port 8000

The lender and the CRM share this process to keep the demo to one command. They still only talk through the
signed webhook, over HTTP.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from kist.config import ROOT, setting
from kist.people import PEOPLE, seed
from kist.rooms import ticket
from kist.rules import IST, may_call
from kist.spend import Ledger, LimitReached
from kist.store import Store
from kist.webhook import HEADER, keep_delivering, receive, secret

CALLS_PER_DAY = int(setting("CALLS_PER_DAY", "40"))
WEB = ROOT / "web" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.store = store = await Store.open()
    await store.migrate()
    await seed(store, datetime.now(IST).date())
    url = setting("CRM_URL", f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/crm/webhook")
    sender = asyncio.create_task(keep_delivering(store, url, secret()))
    yield
    sender.cancel()
    with suppress(asyncio.CancelledError):
        await sender
    await store.close()


app = FastAPI(title="kist", lifespan=lifespan, docs_url=None, redoc_url=None)


class NewCall(BaseModel):
    account: str


async def _why_not(store: Store) -> str | None:
    """Why no live call can start now, or None."""
    try:
        Ledger().check("openai")
    except LimitReached:
        return "The budget for live calls is used up. The recorded calls still play."
    today = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    (row,) = await store.rows("SELECT count(*) AS n FROM lender.calls WHERE started_at >= %s AND NOT simulated", today)
    return "Today's live calls are used up. Come back tomorrow, or play a recorded one." if row["n"] >= CALLS_PER_DAY else None


@app.get("/api/status")
async def status(request: Request) -> dict[str, Any]:
    now = datetime.now(IST)
    return {"why_not": await _why_not(request.app.state.store), "inside_hours": may_call(now), "time_in_india": f"{now:%H:%M}"}


@app.post("/api/calls")
async def new_call(body: NewCall, request: Request) -> dict[str, str]:
    if body.account not in PEOPLE:
        raise HTTPException(404, "No such customer")
    if reason := await _why_not(request.app.state.store):
        raise HTTPException(503, reason)
    # Pressing "answer" is the customer asking for this call, so it may happen outside calling hours: para 100Y(4).
    url, room, token = ticket(body.account, requested=True)
    return {"url": url, "room": room, "token": token}


@app.get("/api/calls")
async def calls(request: Request) -> list[dict]:
    return await request.app.state.store.rows(
        "SELECT c.id, a.name, c.started_at, c.ended_at, c.identity, c.outcome, c.simulated FROM lender.calls c JOIN lender.accounts a ON a.id = c.account_id"
        " WHERE c.ended_at IS NOT NULL AND EXISTS (SELECT 1 FROM lender.spans s WHERE s.call_id = c.id) ORDER BY c.started_at DESC LIMIT 30"
    )


@app.get("/api/calls/{call_id}")
async def call(call_id: UUID, request: Request) -> dict:
    store: Store = request.app.state.store
    rows = await store.rows(
        "SELECT c.id, a.name, c.started_at, c.ended_at, c.identity, c.outcome, c.simulated, c.requested, c.retain_until FROM lender.calls c"
        " JOIN lender.accounts a ON a.id = c.account_id WHERE c.id = %s",
        call_id,
    )
    if not rows:
        raise HTTPException(404, "No such call")
    events = await store.rows("SELECT at, kind, data FROM lender.call_events WHERE call_id = %s ORDER BY seq", call_id)
    spans = await store.rows(
        "SELECT name, started_at, ended_at, attributes FROM lender.spans WHERE call_id = %s AND name <> 'call' ORDER BY started_at",
        call_id,
    )
    return {**rows[0], "events": events, "spans": spans}


@app.get("/api/crm")
async def crm(request: Request) -> dict:
    store: Store = request.app.state.store
    return {
        "contacts": await store.rows("SELECT * FROM crm.contacts ORDER BY last_call_at DESC LIMIT 50"),
        "cases": await store.rows(
            "SELECT * FROM crm.cases WHERE closed_at IS NULL ORDER BY urgent DESC, opened_at DESC LIMIT 50"
        ),
        "waiting": (await store.rows("SELECT count(*) AS n FROM lender.outbox WHERE delivered_at IS NULL"))[0]["n"],
    }


@app.post("/crm/webhook")
async def webhook(request: Request) -> JSONResponse:
    code, answer = await receive(request.app.state.store, await request.body(), request.headers.get(HEADER, ""), secret())
    return JSONResponse(answer, code)


if WEB.exists():
    app.mount("/", StaticFiles(directory=WEB, html=True))
