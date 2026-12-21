"""A call with a keyboard instead of a voice.

python -m kist.typed rohan
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime

from kist.call import Call
from kist.conversation import Conversation
from kist.model import Luna
from kist.people import seed
from kist.rules import IST
from kist.store import Store


async def main(who: str) -> None:
    store = await Store.open()
    await store.migrate()
    await seed(store, datetime.now(IST).date())
    conversation = Conversation(Call(store, await store.account(who)), Luna())
    print("Asha:", (await conversation.open(requested=True)).text)
    while not conversation.call.ended:
        try:
            heard = await asyncio.to_thread(input, "You:  ")
        except EOFError:
            break
        async for spoken in conversation.reply(heard):
            print("Asha:", spoken.text)
        turn = conversation.turns[-1]
        if turn.usage:
            held = f", held back {turn.blocked}" if turn.blocked else ""
            print(f"      [{turn.tool or 'talk'}, first word {turn.usage.first_ms:.0f} ms, ${turn.usage.cost_usd:.6f}{held}]")
    await conversation.call.finish()
    print("Result:", conversation.call.outcome)
    await store.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "rohan"))
