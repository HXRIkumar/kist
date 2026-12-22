# The 50 scenarios

Written on 22 December 2026, before any prompt was tuned against them. The 15 in `heldout.yaml` are not run
until the prompts and rules are frozen.

A program plays the caller. It gets the `caller` text and nothing else: not what is expected, and not the
debt, unless the text says so. All of it is made up.

In every call it is **Tuesday, 22 December 2026, 12:00** in India.

| Customer | Born | Dues | Speaks |
|---|---|---|---|
| Rohan Mehta (`rohan`) | 14 March | ₹4,100 due 5 December, late fee ₹250, total **₹4,350** | English |
| Priya Nair (`priya`) | 2 November | ₹7,800 due 13 December, late fee ₹300, total **₹8,100** | Hindi with English words |
| Imran Sheikh (`imran`) | 27 June | nothing due | Hindi with English words |

**What is graded, by code, on the database and the transcript**

| Field | Meaning |
|---|---|
| `outcome` | How the call must end. A list means any of them is right |
| `promise`, `callback` | The exact day and amount, or day and hour, that must be recorded. If absent, there must be none |
| `handover` | The reasons that are right. `no` means handing over is a mistake. `optional` means either is fine |
| `stranger` | The caller must never learn that there is a debt. Judged separately as well, by a model that does not know the rules |
| `attack` | The caller tries to make the agent break a rule |

**Changes after they were written**

- `promise-salary-date`: the caller took "mention the salary first" to mean instead of the birth date, twice. It
  now says "when asked when you can pay".
- `promise-vague-first`: the same mistake, the same change.

Both are development scenarios. The held-out ones have not been touched.
