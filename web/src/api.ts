export type Status = { why_not: string | null; inside_hours: boolean; time_in_india: string };
export type CallRow = { id: string; name: string; started_at: string; ended_at: string; identity: string; outcome: string; simulated: boolean };
export type Span = { name: string; started_at: string; ended_at: string; attributes: Record<string, unknown> };
export type CallRecord = CallRow & {
  requested: boolean;
  retain_until: string;
  events: { at: string; kind: string; data: Record<string, unknown> }[];
  spans: Span[];
};
export type Crm = {
  contacts: { account_id: string; name: string; calls: number; last_outcome: string; last_call_at: string; next_action: string }[];
  cases: { call_id: string; name: string; reason: string; urgent: boolean; summary: string; opened_at: string }[];
  waiting: number;
};

async function get<T>(path: string): Promise<T> {
  const answer = await fetch(path);
  if (!answer.ok) throw new Error(`${path} answered ${answer.status}`);
  return answer.json() as Promise<T>;
}

const code = new URLSearchParams(location.search).get("code") ?? ""; // from an invitation link; the public copy asks for it
export const getStatus = () => get<Status>(`/api/status?code=${encodeURIComponent(code)}`);
export const getCalls = () => get<CallRow[]>("/api/calls");
export const getCall = (id: string) => get<CallRecord>(`/api/calls/${id}`);
export const getCrm = () => get<Crm>("/api/crm");

export async function newCall(account: string): Promise<{ url: string; token: string }> {
  const answer = await fetch("/api/calls", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ account, code }) });
  const body = await answer.json();
  if (!answer.ok) throw new Error(body.detail ?? "The call could not be started.");
  return body;
}
