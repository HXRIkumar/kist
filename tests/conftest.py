import os
from datetime import date, datetime
from uuid import uuid4

import pytest

from kist.call import Call
from kist.rules import IST
from kist.store import Account, Dues, Store

NOON = datetime(2026, 12, 22, 12, 0, tzinfo=IST)


@pytest.fixture
async def store():
    url = os.environ.get("KIST_TEST_DATABASE_URL", "postgresql://kist@127.0.0.1:5544/kist_test")
    try:
        store = await Store.open(url, size=2)
    except Exception:
        if os.environ.get("CI"):
            raise
        pytest.skip("Postgres is not running: scripts/db.sh start")
    await store.migrate()
    yield store
    await store.close()


@pytest.fixture
def new_call(store):
    """A call to Rohan Mehta, born on 14 March, who owes ₹4,100 and a late fee of ₹250."""

    async def make(
        *, language: str = "en", dues: bool = True, at: datetime = NOON, opened: bool = True, says: str = "14 March, Friday"
    ) -> Call:
        account = Account(f"test-{uuid4()}", "Rohan Mehta", "रोहन मेहता", language, 14, 3, "+919000004321")
        await store.add_account(account, Dues(date(2026, 12, 5), 4100, 250) if dues else None)
        call = Call(store, account, clock_now=lambda: at)
        call.hear(says)  # tests that send tool requests directly still need the caller to have said something
        if opened:
            await call.open()
        return call

    return make
