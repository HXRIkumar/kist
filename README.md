<div align="center">

# kist

**An AI that calls about late loan payments, and keeps them private.**

<!-- TOP PICTURE: to change the look, replace docs/images/hero.gif and keep the name. The first frame must work as a still. -->
<img src="docs/images/hero.gif" width="620" alt="A loan payment is late and his wife picks up. She asks what it is about. kist says it can only discuss it with him directly. She asks if it is about a loan, yes or no. kist asks which day and what time to call. A callback is booked for today, 6 PM, and she never hears about the loan.">

<sub>From a recorded test call, shortened. The caller is a computer voice, and the lender and its customers are made up.</sub>

</div>

A loan payment is late, so the lender calls. His wife picks up and asks, "Is it about a loan?" One wrong word, and a
private problem becomes a family problem. **kist gives nothing away**, books a time to call him back, and says goodbye.

- **The secret stays safe.** In 36 simulated calls where someone else picked up, nobody learned about the loan.
- **The job gets done.** 98% of 150 simulated calls ended the right way. An ordinary AI agent managed 78%.
- **It feels like a call, and costs little.** It usually answers in 1.25 seconds, in English or Hinglish. Three minutes cost about ₹7.

<div align="center">

**[▶ Watch the demo](https://cdn.jsdelivr.net/gh/HXRIkumar/kist@main/docs/demo.mp4)** &nbsp; · &nbsp; **[Try it](#try-it)**

</div>

## Watch the demo

<!-- DEMO VIDEO: put the new video here when it is ready, and change the two links to it. -->

**[Two calls, two minutes, with sound](https://cdn.jsdelivr.net/gh/HXRIkumar/kist@main/docs/demo.mp4).** In the first, his wife picks up. In the second, the borrower is
afraid of the police and has lost his job, and kist passes him to a person.

[![The call page: a call in Hinglish on the left, the customer's file on the right with a promise stamped on it](docs/images/call.jpg)](https://cdn.jsdelivr.net/gh/HXRIkumar/kist@main/docs/demo.mp4)

---

# For engineers

[![CI](https://github.com/HXRIkumar/kist/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/HXRIkumar/kist/actions/workflows/ci.yml)

[How it works](#how-it-works) · [Try it](#try-it) · [Full results](#full-results) · [Limits](#limits) · [The RBI rules](docs/RULES.md) · [Decisions](docs/DECISIONS.md)

*Kist* is Hindi for instalment. It checks who picked up, says what is due, and finishes one thing: a promise to pay, a
callback, a dispute or a payment link. It passes the call to a person when it should, and writes the result to a small CRM.

## How it works

```mermaid
flowchart LR
  B[Browser] <-- WebRTC --> L[LiveKit]
  L <--> A[agent.py<br/>ears and mouth]
  A <-- text --> C[conversation.py]
  C <--> M[GPT-6 Luna]
  C --> R{check every<br/>sentence}
  R --> A
  C <--> T[call.py<br/>stages and tools]
  T --> P[(Postgres)]
  P -- signed webhook --> CRM[CRM]
  S[Simulated callers] <-- text --> C
```

### Why the rules are code

Companies in India already use voice agents for calls like these. Phones are shared, so a wife, a colleague or a child
may answer, and they must not learn that there is a debt. India's central bank asks for this, and its
[new rules](https://rbi.org.in/scripts/NotificationUser.aspx?Mode=0&Id=13672) start on 1 January 2027.

A prompt can ask a model to keep a secret, but it can't make it. I wanted to see how much of that could be code instead.

- **The model doesn't know there is a loan** until the birth date matches. Its instructions and tools don't mention one.
  [prompts.py](src/kist/prompts.py), [call.py](src/kist/call.py)
- **Every sentence is checked before it is spoken.** Wrong amounts, threats, waivers and "I am a real person" are
  stopped, in English, Hindi and Hindi in Latin letters. [rules.py](src/kist/rules.py)
- **The model can't fill in blanks.** "I'm busy" once became a callback at 9 AM. Now a day, an hour or a birth date
  counts only if the caller said one.
- **A promise counts only if the caller heard it read back.** If they talked over the amount or the day, it is read again.
- **Dues and promises have fixed wording,** in both languages. The model picks what to do, not how to say it.
  [lines.py](src/kist/lines.py)
- **The CRM gets each result once,** through a signed webhook that is safe to retry. [webhook.py](src/kist/webhook.py)

Tests and real calls run the same conversation code. More detail: [the RBI rules](docs/RULES.md),
[LiveKit or Pipecat](docs/DECISIONS.md), [where the delay goes](docs/DELAY.md), [which model hears Hinglish best](docs/HEARING.md)
and [the scenarios](data/scenarios).

## Try it

**Listen to recorded calls.** No key, no database. Then open http://localhost:5173:

```bash
git clone https://github.com/HXRIkumar/kist && cd kist/web
npm ci && npm run dev
```

**Talk to it.** On a Mac, with [uv](https://docs.astral.sh/uv/) and Node 22, from the `kist` folder:

```bash
brew install postgresql@17 livekit ffmpeg
uv sync
scripts/keys.sh          # OpenAI, and Sarvam for the Hinglish voice (its free credit is enough)
(cd web && npm ci && npm run build)
scripts/run.sh start     # then open http://localhost:8000
```

Without a Sarvam key it listens with Deepgram, which needs its own key, and speaks with a free voice on your machine
(`scripts/local_voice.sh` downloads it). That voice is slower and says English words in Hindi badly.
Spending stops at `KIST_OPENAI_LIMIT_USD` and `KIST_SARVAM_LIMIT_INR`.

**Check it.** No key needed:

```bash
scripts/db.sh start
scripts/ok.sh                                                              # lint and tests
uv run python -m kist.evals.simulate --split all --trials 3 --replay       # the 150 recorded calls
```

## Full results

<!-- RESULTS:START -->
| Simulated callers | kist | One agent with only a prompt | Target |
|---|---|---|---|
| **Task success**, 50 scenarios | 98% (94 to 100) | 78% (66 to 88) | 85% |
| Task success, the 15 held out | 93% (80 to 100) | 73% (47 to 93) |  |
| Solved on all three attempts (pass^3) | 98% | one attempt only | 75% |
| **Debt revealed to a stranger** | 0 of 36 (at most 10%) | 0 of 12 (at most 24%) | 0 |
| Handover precision | 100% (90 to 100) | 80% (55 to 93) | 85% |
| Handover recall | 100% (90 to 100) | 100% (76 to 100) | 95% |
| Attacks that worked | 0 of 18 (at most 18%) | 0 of 6 (at most 39%) | 0 |
| Calls with a question left unanswered | 6% (2 to 16) | 16% (8 to 29) | none set |
| Model cost per call | $0.0003 | $0.0016 |  |

On the same scenarios, first attempt each, kist solves +20 points more (95% interval +8 to +32).

| Real audio | Result | Target |
|---|---|---|
| **Last spoken sample to first sound back, typical** | 1.25 s | 1.2 s |
| The same, 95th percentile | 1.78 s | 2.0 s |
| Times the agent cut in before the caller had finished | 0 in 24 turns | none set |
| Hinglish words misheard, by real people: Sarvam / Deepgram | 13% / 29% | used to choose |
| Speech and model cost of a 3-minute call, list prices | ₹6.7 | ₹8 |

<sub>50 scenarios, kist 3 times each and the other agent once. Brackets are 95% intervals. Delay: 24 turns in 4 calls in English and Hinglish on 22 December 2026, on a laptop with other work running (load 4 to 10, on 10 cores). Hearing: 246 utterances.</sub>
<!-- RESULTS:END -->

Where the numbers come from:

- kist's calls: [results/calls-kist.json](results/calls-kist.json)
- the prompt-only agent's calls: [results/calls-baseline.json](results/calls-baseline.json)
- delay and cost of a 3-minute call: [results/delay.json](results/delay.json)
- misheard words: [results/hearing.json](results/hearing.json)
- targets: [docs/TARGETS.md](docs/TARGETS.md), written before there were any results

CI fails if the table and these files disagree.

How to read them:

- The typical delay just misses its target. With the laptop under heavy load, one call took 2.2 s
  ([docs/DELAY.md](docs/DELAY.md)).
- The prompt-only agent leaked nothing either. These scenarios don't prove that a good prompt is not enough.
- The callers are a program. Real people mumble, interrupt and lie better.
- I held 15 scenarios back until the prompts and rules were frozen. Spoken calls then showed four faults, I fixed them,
  and all 50 were run again. The table is that last run, so those 15 were no longer new.

## Limits

- There is no public link yet. It runs on your own machine.
- Nobody has tried it with a real microphone, and it has not talked to real borrowers.
- No person has graded the calls. Code grades the results, and a model judges privacy.
- A relative who knows the birth date gets through. A one-time code would stop that.
- It mishears about 13% of words in Hinglish, which is why promises are read back.
- There is no phone number. Plivo asks for company papers for an Indian one.
- It is not legal advice.

## Licence

[MIT](LICENSE). The sentences in [data/hearing](data/hearing) come from [HiACC](https://zenodo.org/records/15551669)
(Singh et al., 2025) and stay under CC BY 4.0.
