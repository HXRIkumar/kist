import { timingSafeEqual } from "node:crypto";

export const ACCOUNTS = ["rohan", "priya", "imran"];

// Live calls cost money, so they need the code from the link. Recorded calls are open to everybody.
export function whyNot(code: string | null): string | null {
  const { LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET, KIST_INVITE } = process.env;
  if (!LIVEKIT_URL || !LIVEKIT_API_KEY || !LIVEKIT_API_SECRET || !KIST_INVITE) return "Live calls are off. The recorded calls still play.";
  const given = Buffer.from(code ?? "");
  const wanted = Buffer.from(KIST_INVITE);
  if (given.length !== wanted.length || !timingSafeEqual(given, wanted)) return "Live calls need an invitation link. The recorded calls are open to everyone.";
  return null;
}
