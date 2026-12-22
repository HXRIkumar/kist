"""The lender's records in Postgres. Every method is one transaction."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from kist.config import database_url
from kist.rules import RETENTION_DAYS

SCHEMA = Path(__file__).with_name("schema.sql")

_QUEUE_RESULT = """
INSERT INTO lender.outbox (id, kind, payload)
SELECT %(event)s, 'call.ended', jsonb_strip_nulls(jsonb_build_object(
    'call_id', c.id, 'account_id', a.id, 'name', a.name, 'started_at', c.started_at, 'ended_at', c.ended_at,
    'identity', c.identity, 'outcome', c.outcome, 'simulated', c.simulated,
    'result', CASE
        WHEN c.outcome = 'promise' THEN (SELECT jsonb_build_object('amount', amount, 'pay_on', pay_on) FROM lender.promises WHERE call_id = c.id)
        WHEN c.outcome = 'callback' THEN (SELECT jsonb_build_object('call_at', to_char(call_at AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI')) FROM lender.callbacks WHERE call_id = c.id)
    END,
    'dispute', (SELECT jsonb_build_object('kind', kind, 'detail', detail) FROM lender.disputes WHERE call_id = c.id),
    'handover', (SELECT jsonb_build_object('reason', reason, 'urgent', urgent, 'summary', summary) FROM lender.handovers WHERE call_id = c.id)
)) FROM lender.calls c JOIN lender.accounts a ON a.id = c.account_id WHERE c.id = %(call)s
"""


@dataclass(frozen=True)
class Account:
    id: str
    name: str
    name_hi: str
    language: str
    birth_day: int
    birth_month: int
    phone: str


@dataclass(frozen=True)
class Dues:
    due_date: date
    amount: int
    late_fee: int

    @property
    def total(self) -> int:
        return self.amount + self.late_fee


class Store:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self.pool = pool

    @classmethod
    async def open(cls, url: str | None = None, *, size: int = 8) -> Store:
        pool = AsyncConnectionPool(url or database_url(), min_size=1, max_size=size, open=False, kwargs={"row_factory": dict_row})
        await pool.open(wait=True, timeout=10)
        return cls(pool)

    async def close(self) -> None:
        await self.pool.close()

    async def migrate(self) -> None:
        async with self.pool.connection() as conn:
            # Two processes starting together must not both create the tables.
            await conn.execute("SELECT pg_advisory_xact_lock(5544)")
            await conn.execute(SCHEMA.read_text())

    async def rows(self, query: str, *args: Any) -> list[dict]:
        async with self.pool.connection() as conn:
            return await (await conn.execute(query, args)).fetchall()

    async def add_account(self, account: Account, dues: Dues | None) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO lender.accounts (id, name, name_hi, language, birth_day, birth_month, phone) VALUES (%s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (id) DO NOTHING",
                (
                    account.id,
                    account.name,
                    account.name_hi,
                    account.language,
                    account.birth_day,
                    account.birth_month,
                    account.phone,
                ),
            )
            if dues:
                await conn.execute(
                    "INSERT INTO lender.instalments (account_id, due_date, amount, late_fee) VALUES (%s, %s, %s, %s)",
                    (account.id, dues.due_date, dues.amount, dues.late_fee),
                )

    async def account(self, account_id: str) -> Account:
        rows = await self.rows(
            "SELECT id, name, name_hi, language, birth_day, birth_month, phone FROM lender.accounts WHERE id = %s", account_id
        )
        if not rows:
            raise KeyError(account_id)
        return Account(**rows[0])

    async def dues(self, account_id: str) -> Dues | None:
        """The oldest unpaid instalment."""
        rows = await self.rows(
            "SELECT due_date, amount, late_fee FROM lender.instalments WHERE account_id = %s AND paid_at IS NULL ORDER BY due_date LIMIT 1",
            account_id,
        )
        return Dues(**rows[0]) if rows else None

    async def start_call(self, call_id: UUID, account_id: str, at: datetime, *, requested: bool, simulated: bool) -> None:
        await self.rows(
            "INSERT INTO lender.calls (id, account_id, started_at, requested, simulated, retain_until) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            call_id, account_id, at, requested, simulated, at.date() + timedelta(days=RETENTION_DAYS),
        )  # fmt: skip

    async def add_event(self, call_id: UUID, seq: int, kind: str, data: dict) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO lender.call_events (call_id, seq, kind, data) VALUES (%s, %s, %s, %s)",
                (call_id, seq, kind, Jsonb(data)),
            )

    async def set_identity(self, call_id: UUID, identity: str) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("UPDATE lender.calls SET identity = %s WHERE id = %s", (identity, call_id))

    async def record(self, table: str, call_id: UUID, account_id: str, **values: Any) -> None:
        """Set this call's one promise, callback, dispute, message or handover. Doing it again replaces it, so a
        repeated tool call changes nothing and a customer can change their mind."""
        assert table in {"promises", "callbacks", "disputes", "messages", "handovers"}
        columns = ", ".join(["call_id", "account_id", *values])
        marks = ", ".join(["%s"] * (len(values) + 2))
        updates = ", ".join(f"{c} = excluded.{c}" for c in values)
        async with self.pool.connection() as conn:
            await conn.execute(
                f"INSERT INTO lender.{table} ({columns}) VALUES ({marks}) ON CONFLICT (call_id) DO UPDATE SET {updates}",
                (call_id, account_id, *values.values()),
            )

    async def end_call(self, call_id: UUID, at: datetime, outcome: str) -> bool:
        """End the call and queue its result for the CRM, together or not at all. False if it had already ended."""
        async with self.pool.connection() as conn:
            done = await conn.execute(
                "UPDATE lender.calls SET ended_at = %s, outcome = %s WHERE id = %s AND ended_at IS NULL", (at, outcome, call_id)
            )
            if done.rowcount != 1:
                return False
            await conn.execute(_QUEUE_RESULT, {"event": uuid4(), "call": call_id})
            return True
