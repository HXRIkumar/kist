import { RoomAgentDispatch, RoomConfiguration } from "@livekit/protocol";
import { AccessToken } from "livekit-server-sdk";
import { ACCOUNTS, whyNot } from "./_ticket.js";

export async function POST(request: Request): Promise<Response> {
  const { account, code } = (await request.json().catch(() => ({}))) as { account?: string; code?: string };
  if (!account || !ACCOUNTS.includes(account)) return Response.json({ detail: "No such customer" }, { status: 404 });
  const reason = whyNot(code ?? null);
  if (reason) return Response.json({ detail: reason }, { status: 403 });
  const room = `call-${crypto.randomUUID().slice(0, 13)}`;
  const token = new AccessToken(process.env.LIVEKIT_API_KEY, process.env.LIVEKIT_API_SECRET, { identity: "caller", ttl: "10m" });
  token.addGrant({ roomJoin: true, room });
  token.roomConfig = new RoomConfiguration({
    emptyTimeout: 20,
    maxParticipants: 3,
    agents: [new RoomAgentDispatch({ agentName: "kist", metadata: JSON.stringify({ account, requested: true }) })],
  });
  return Response.json({ url: process.env.LIVEKIT_URL, room, token: await token.toJwt() });
}
