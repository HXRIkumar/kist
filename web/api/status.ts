import { whyNot } from "./_ticket.js";

export function GET(request: Request): Response {
  const code = new URL(request.url).searchParams.get("code");
  return Response.json({ why_not: whyNot(code), inside_hours: true, time_in_india: "" });
}
