"""Tickets into a call. The ticket says whose account it is for, so a browser cannot choose another one."""

from __future__ import annotations

import json
from datetime import timedelta
from uuid import uuid4

from livekit import api

from kist.config import livekit_server


def ticket(account_id: str, *, requested: bool = True, simulated: bool = False) -> tuple[str, str, str]:
    """Server address, room name and a signed token that also sends the agent into the room."""
    url, key, secret = livekit_server()
    room = f"call-{uuid4().hex[:12]}"
    order = json.dumps({"account": account_id, "requested": requested, "simulated": simulated})
    token = (
        api.AccessToken(key, secret)
        .with_identity("caller")
        .with_ttl(timedelta(minutes=10))
        .with_grants(api.VideoGrants(room_join=True, room=room))
        .with_room_config(
            api.RoomConfiguration(
                empty_timeout=20, max_participants=3, agents=[api.RoomAgentDispatch(agent_name="kist", metadata=order)]
            )
        )
        .to_jwt()
    )
    return url, room, token
