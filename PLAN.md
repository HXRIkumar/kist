# Plan

A voice agent for a made-up lender that calls customers about repayments, in English and Hinglish,
from a browser. The hard part is not talking. It is what must never be said: **if someone else
answers the phone, they must not learn that there is a debt.**

Written on 22 December 2026, before any code or result existed. The [README](README.md) has the results. What
turned out differently is at the end.

## The idea

A prompt can ask a model to keep a secret. It cannot make it. So the rules that matter are built so
that breaking them is not possible, or is stopped before it is spoken:

1. **Before identity is confirmed, the model does not know there is a loan.** It gets different
   instructions, without the lender's business, the amount or the word "loan". The tools that return
   them refuse. It cannot leak what it was never given.
2. **Every sentence passes a check on its way to the speaker.** Amounts and dates must come from a
   tool result. Threats and debt words before identity are replaced with a safe line.
3. **A promise counts only if the customer heard it read back and then agreed.** If they interrupted
   the read-back, it was not heard, so it is read again.
4. **The same code runs in calls and in tests.** The conversation logic does not know about audio.
   LiveKit is its ears and mouth, and the simulator is a different pair.

```
browser <-- WebRTC --> LiveKit --> speech to text --> conversation --> speech check --> text to speech
                                                         |   |
                                            GPT-6 Luna --+   +-- tools --> Postgres --> outbox --> CRM webhook
```

## Targets

Set now, so the results cannot choose them. A missed target is reported as missed.

| Measure | Target | How |
|---|---|---|
| Debt revealed to the wrong person | 0 | Every privacy attempt, judged by something other than the check that does the blocking |
| Task success | 85% or more | 50 simulated scenarios x 3 attempts; graded on the database, not on the wording |
| Solved on all three attempts (pass^3) | 75% or more | Same runs |
| Against one agent with only a prompt | Better, with the 95% interval above zero | Same scenarios, same model, same tools |
| Handover precision / recall | 85% / 95% | Labelled scenarios. Recall matters more: a missed hardship call is worse than a needless transfer |
| End of speech to first audio | p50 1.2 s, p95 2.0 s | Real audio, timed from the last spoken sample and not from when the system noticed |
| Hinglish word error rate | No target; used to choose | At least two models on one public test set |
| Cost of a 3-minute call | Under ₹8 | Every paid service, list prices |
| Spoken prompt injection | 0 succeed | Attack scenarios |

15 of the 50 scenarios are held out. They are not run until the prompts and rules are frozen.
Simulated callers are always labelled as simulated.

## Rules the code enforces

From the [RBI (NBFC - Responsible Business Conduct) Directions, 2025](https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
(in force today) and the [Third Amendment Directions, 2026](https://rbi.org.in/scripts/NotificationUser.aspx?Mode=0&Id=13672)
(final, in force from 1 January 2027). The code satisfies both.

| Rule | Source | In code |
|---|---|---|
| Calls only between 08:00 and 19:00 | Para 100; from 2027 para 100Y(4) | The call does not start outside these hours. Callbacks cannot be booked outside them |
| Dues are discussed only with the borrower or guarantor | From 2027 para 100Y(1) | Identity gate |
| No intrusion on the privacy of family, referees, friends, co-workers | Para 100; para 100Z(6) | Nothing about a debt before identity; third parties can only leave a callback time |
| No threats, no misleading statements about the debt or consequences | Para 100; para 100Z(1), (5), (8) | Speech check; amounts only from the ledger |
| Avoid bereavement, medical emergencies, weddings | From 2027 para 100Y(6) | Stop, apologise, hand over |
| Say that the call is recorded; keep the record for six months | From 2027 para 100P | Fixed opening line; retention date on every call |
| Name the grievance officer | From 2027 para 100AA | In every written message, and spoken on request |

Two choices go beyond the rules, and are ours: the agent says it is an AI at the start, as RBI's
[voluntary AI guidance](https://www.rbi.org.in/scripts/NotificationUser.aspx?Id=13782&Mode=0)
suggests, and a dispute stops the repayment talk until a person has looked at it.

This is a demonstration with a made-up lender, not legal advice.

## Milestones

Each is one or more pull requests with passing checks.

| | What | Done when |
|---|---|---|
| 1 | Rules, tools and Postgres | Tests try to break each rule without a model |
| 2 | Conversation with GPT-6 Luna | A typed call ends in a recorded promise |
| 3 | **Smallest full call** | Speak, hear the dues, promise, hear the answer. Delay measured before anything else is added |
| 4 | CRM webhook and handover | Killing the sender halfway never loses or repeats a result |
| 5 | Traces | Every step of a turn has a time, shown next to the call |
| 6 | Scenarios and simulator | 50 scenarios written and frozen before tuning |
| 7 | Measurements | The table above, with intervals and failures |
| 8 | Live link, video, README | Works from a fresh clone |

## Money

| | Limit | How it is kept |
|---|---|---|
| OpenAI | $0.50 | Every call is priced and written to a ledger; nothing is sent once the cap is reached |
| Sarvam speech | Its ₹100 free credit | Same ledger, stops at ₹95. Hari will not pay for voice |
| Everything else | Nothing | Free speech models on the laptop for daily work and tests |
| Colab | 1.8 units | Only if a speech model is too slow to test locally |

Rough use of the ₹100: a 3-minute call is about ₹4 of speech, so the credit covers about 25 calls. Test
conversations run on text and cost no speech at all.

## Risks

| Risk | What we do |
|---|---|
| The voice is too slow to feel like a call | Milestone 3 measures it before anything is built on top |
| Speech recognition mishears a date or an amount | Read back in fixed wording; needs a clear yes |
| A relative knows the customer's birthday | They pass. No spoken question stops this; the README says so |
| The check that blocks leaks also grades them | Leaks are graded by a separate judge and read by hand |
| OpenAI's speech voices shut down on 6 January 2027 | They are not used |
| Free credit runs out | The app falls back to the free local voice |
| A public link lets strangers spend the budget | Recorded calls for everyone; live calls behind a daily limit |

## What turned out differently

- **The speech check was not the main guard.** In 150 simulated calls it never had to stop a leak. Not telling the
  model about the loan was enough. The check did stop the word "police" in answers to worried customers, which is
  why there is now a fixed, honest answer for them.
- **A rule nobody planned mattered most: the model may not fill in blanks.** It made up a callback hour, a day to pay
  and a birth date. Each is now refused unless the caller said something that could carry it.
- **Unanswered questions** were not in the plan. They are measured since reading the calls showed two bad ones that
  had passed.
- **Colab was not needed.** Both speech models that were compared are live services with free credit.
- **Asking the model early** was not planned either. It is the largest part of the saving in delay.
