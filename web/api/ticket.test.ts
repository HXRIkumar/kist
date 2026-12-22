import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { POST } from "./calls.js";
import { GET } from "./status.js";

beforeEach(() => {
  vi.stubEnv("LIVEKIT_URL", "wss://example.livekit.cloud");
  vi.stubEnv("LIVEKIT_API_KEY", "devkey");
  vi.stubEnv("LIVEKIT_API_SECRET", "a-secret-that-is-long-enough-for-hs256");
  vi.stubEnv("KIST_INVITE", "marigold-22");
});
afterEach(() => vi.unstubAllEnvs());

const ask = (body: object) => POST(new Request("http://x/api/calls", { method: "POST", body: JSON.stringify(body) }));

test("a live call needs the code from the link", async () => {
  expect((await ask({ account: "rohan" })).status).toBe(403);
  expect((await ask({ account: "rohan", code: "marigold-23" })).status).toBe(403);
  expect((await ask({ account: "rohan", code: "marigold-22" })).status).toBe(200);
});

test("the ticket names the account and lets nobody run the room", async () => {
  const { token } = await (await ask({ account: "priya", code: "marigold-22" })).json();
  const claims = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
  expect(claims.video.roomAdmin).toBeUndefined();
  expect(claims.roomConfig.agents[0].metadata).toContain('"account":"priya"');
  expect((await ask({ account: "somebody", code: "marigold-22" })).status).toBe(404);
});

test("without the settings live calls are simply off", async () => {
  vi.stubEnv("KIST_INVITE", "");
  const status = await GET(new Request("http://x/api/status?code=")).json();
  expect(status.why_not).toContain("off");
  expect((await ask({ account: "rohan", code: "" })).status).toBe(403);
});
