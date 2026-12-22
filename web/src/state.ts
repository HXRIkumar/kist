// What the page knows about a call, built only from the events the agent sends. The loan is not in here until
// the agent sends it, which it does not do before identity is confirmed.

export type Event = { kind: string; at?: string; [key: string]: unknown };

export type Line = { who: "agent" | "caller"; text: string; cutAfter?: string };
export type Held = { rule: string; word: string };
export type Dues = { amount: number; lateFee: number; dueDate: string };
export type Step = { name: "heard" | "sure" | "thought" | "voice"; ms: number };
export type Turn = { turn: number; silenceMs: number; early: boolean; steps: Step[] };
export type Stamp = { text: string; detail: string; tone: "good" | "person" };

export type CallState = {
  lines: Line[];
  held: Held[];
  dues: Dues | null;
  nothingDue: boolean;
  confirmed: boolean;
  failed: boolean;
  stamps: Stamp[];
  turns: Turn[];
  outcome: string | null;
};

export const empty: CallState = {
  lines: [],
  held: [],
  dues: null,
  nothingDue: false,
  confirmed: false,
  failed: false,
  stamps: [],
  turns: [],
  outcome: null,
};

export const STEP_NAMES: Record<Step["name"], string> = {
  heard: "Hearing you",
  sure: "Making sure you had finished",
  thought: "Thinking",
  voice: "Starting to speak",
};

export const RULES: Record<string, string> = {
  debt_before_identity: "Mentioned money to someone who isn't confirmed",
  amount_before_identity: "Said a number to someone who isn't confirmed",
  threat: "Sounded like a threat",
  concession: "Offered something only a person can",
  amount_not_in_ledger: "Said an amount that isn't in the ledger",
  amount_not_in_digits: "Said an amount that couldn't be checked",
  date_not_allowed: "Named a day that can't be promised",
  claims_to_be_human: "Claimed to be a person",
};

const REASONS: Record<string, string> = {
  dispute: "They dispute the debt",
  hardship: "They can't pay right now",
  anger: "They are angry",
  asked_for_person: "They asked for a person",
  sensitive_time: "This is a bad time for them",
  distress: "They may be in danger",
  low_confidence: "The agent didn't understand them",
};

export const rupees = (n: number) => "₹" + n.toLocaleString("en-IN");

export const longDay = (iso: string) =>
  new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "long", timeZone: "Asia/Kolkata" });

const hour = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

export function apply(state: CallState, e: Event): CallState {
  switch (e.kind) {
    case "caller":
      return e.text ? { ...state, lines: [...state.lines, { who: "caller", text: String(e.text) }] } : state;
    case "agent": {
      const held = ((e.blocked as string[]) ?? []).map((b) => {
        const [rule = "", ...word] = b.split(": ");
        return { rule, word: word.join(": ") };
      });
      const lines: Line[] = e.text ? [...state.lines, { who: "agent", text: String(e.text) }] : state.lines;
      return { ...state, lines, held: [...state.held, ...held] };
    }
    case "tool":
      if (e.tool === "look_up_dues") {
        const dues = e.result === "found" ? { amount: Number(e.amount), lateFee: Number(e.late_fee), dueDate: String(e.due_date) } : null;
        return { ...state, confirmed: true, dues, nothingDue: !dues };
      }
      return e.result === "identity_failed" ? { ...state, failed: true } : state;
    case "recorded": {
      const stamp = stampFor(e);
      return stamp ? { ...state, stamps: [...state.stamps.filter((s) => s.text !== stamp.text), stamp] } : state;
    }
    case "interrupted": {
      const last = state.lines.findLastIndex((l) => l.who === "agent");
      const lines = state.lines.map((l, i) => (i === last ? { ...l, cutAfter: String(e.heard ?? "") } : l));
      return { ...state, lines };
    }
    case "timing":
      return { ...state, turns: [...state.turns, turnFrom(e)] };
    case "ended":
      return { ...state, outcome: String(e.outcome) };
    default:
      return state;
  }
}

function stampFor(e: Event): Stamp | null {
  switch (e.what) {
    case "promise":
      return { text: "Promised", detail: `${rupees(Number(e.amount))} by ${longDay(String(e.day))}`, tone: "good" };
    case "callback":
      return { text: "Call back", detail: `${longDay(String(e.at))}, ${hour(String(e.at))}`, tone: "good" };
    case "handover":
      return { text: "To a person", detail: REASONS[String(e.reason)] ?? String(e.reason), tone: "person" };
    default:
      return null;
  }
}

function turnFrom(e: Event): Turn {
  const steps = (["heard", "sure", "thought", "voice"] as const).map((name) => ({ name, ms: Number(e[`${name}_ms`] ?? 0) }));
  return { turn: Number(e.turn), silenceMs: Number(e.silence_ms), early: Boolean(e.early), steps };
}

export const OUTCOMES: Record<string, string> = {
  promise: "Promised to pay",
  callback: "Will be called back",
  handover: "Passed to a person",
  third_party: "Someone else answered",
  wrong_number: "Wrong number",
  identity_failed: "Couldn't confirm who it was",
  link_sent: "Payment link sent",
  no_result: "Ended without a result",
  hung_up: "The caller hung up",
};

export const middle = (values: number[]) => {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length === 0 ? null : sorted.length % 2 ? sorted[mid]! : (sorted[mid - 1]! + sorted[mid]!) / 2;
};
