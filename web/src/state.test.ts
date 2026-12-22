import { expect, test } from "vitest";
import { apply, empty, type Event, middle } from "./state";

const play = (events: Event[]) => events.reduce(apply, empty);

test("nothing about the loan is known until the agent sends it", () => {
  const before = play([
    { kind: "agent", text: "Am I speaking with Rohan Mehta?", line: "open" },
    { kind: "caller", text: "Yes" },
    { kind: "tool", tool: "ask_birth_date", result: "ask_birth_date" },
  ]);
  expect(before.confirmed).toBe(false);
  expect(before.dues).toBeNull();
  const after = apply(before, { kind: "tool", tool: "look_up_dues", result: "found", amount: 4100, late_fee: 250, due_date: "2026-12-05" });
  expect(after.confirmed).toBe(true);
  expect(after.dues).toEqual({ amount: 4100, lateFee: 250, dueDate: "2026-12-05" });
});

test("a promise becomes one stamp, even when it changes", () => {
  const state = play([
    { kind: "recorded", what: "promise", amount: 4350, day: "2026-12-25" },
    { kind: "recorded", what: "promise", amount: 2000, day: "2026-12-28" },
  ]);
  expect(state.stamps).toEqual([{ text: "Promised", detail: "₹2,000 by 28 December", tone: "good" }]);
});

test("an interruption marks what was heard of the last thing the agent said", () => {
  const state = play([
    { kind: "agent", text: "Let me read that back. You'll pay ₹4,350." },
    { kind: "interrupted", heard: "Let me read" },
    { kind: "caller", text: "Wait" },
  ]);
  expect(state.lines[0]).toEqual({ who: "agent", text: "Let me read that back. You'll pay ₹4,350.", cutAfter: "Let me read" });
});

test("a held back sentence keeps its rule and its word", () => {
  expect(play([{ kind: "agent", text: "It's a personal matter.", blocked: ["debt_before_identity: loan"] }]).held).toEqual([
    { rule: "debt_before_identity", word: "loan" },
  ]);
});

test("the middle value", () => {
  expect(middle([])).toBeNull();
  expect(middle([3, 1, 2])).toBe(2);
  expect(middle([4, 1, 2, 3])).toBe(2.5);
});
