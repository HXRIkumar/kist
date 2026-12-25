# Targets, and what came out

I set these on 22 December 2026, before any code or result existed, so that the results could not choose them. A missed
target is reported as missed. The results are in the [README](../README.md#full-results).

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

15 of the 50 scenarios are held out. They were not run until the prompts and rules were frozen.
Simulated callers are always labelled as simulated.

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
