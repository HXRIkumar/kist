"""Made-up customers for the demo and the tests. None of them is a real person."""

from __future__ import annotations

from datetime import date, timedelta

from kist.store import Account, Dues, Store

PEOPLE = {
    "rohan": (Account("rohan", "Rohan Mehta", "रोहन मेहता", "en", 14, 3, "+919000004321"), 17, 4100, 250),
    "priya": (Account("priya", "Priya Nair", "प्रिया नायर", "hi", 2, 11, "+919000008765"), 9, 7800, 300),
    "imran": (Account("imran", "Imran Sheikh", "इमरान शेख", "hi", 27, 6, "+919000001199"), 23, 2650, 150),
}


async def seed(store: Store, today: date) -> None:
    for account, days_late, amount, fee in PEOPLE.values():
        if not await store.rows("SELECT 1 FROM lender.accounts WHERE id = %s", account.id):
            await store.add_account(account, Dues(today - timedelta(days=days_late), amount, fee))


async def _main() -> None:
    from datetime import datetime

    from kist.rules import IST

    store = await Store.open(size=1)
    await store.migrate()
    await seed(store, datetime.now(IST).date())
    await store.close()


if __name__ == "__main__":
    import asyncio

    asyncio.run(_main())
