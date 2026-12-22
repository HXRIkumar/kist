# kist

[![CI](https://github.com/HXRIkumar/kist/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/HXRIkumar/kist/actions/workflows/ci.yml)

A voice agent that calls people about a late loan instalment, in English and Hinglish, from a browser.
*Kist* is Hindi for instalment.

**The hard part is what it must not say.** Phones are shared. If a wife, a colleague or a child answers, the
agent must not reveal that there is a debt, however they ask. India's central bank requires it, and its
[new rules](https://rbi.org.in/scripts/NotificationUser.aspx?Mode=0&Id=13672) take effect on 1 January 2027.

![The call page: the conversation on the left, the customer's file on the right with a promise stamped on it](docs/images/call.jpg)

<sub>A real call with the agent, replayed. The caller is a synthetic voice. The lender, Marigold, and its customers are made up.</sub>

**[Watch two calls (2 minutes)](docs/demo.mp4):** his wife picks up and asks whether it is about a loan. Then the
borrower himself, who is afraid of the police and has lost his job.

## Results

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

**What these numbers do not show**

- The typical delay just misses its target. On the same laptop under heavy load it was 2.2 s.
- The prompt-only agent leaked nothing either. kist *cannot* leak what its model was never told, but these scenarios
  don't prove that a good prompt is not enough.
- The callers are a program. Real people mumble, interrupt and lie better.

## How a secret is kept

A prompt can ask a model to keep a secret. It can't make it. So each rule that matters is code:

1. **Before identity is confirmed, the model does not know there is a loan.** Its instructions don't mention one,
   and neither do its tools. A test checks the whole request against the word list used for speech.
   [prompts.py](src/kist/prompts.py), [call.py](src/kist/call.py)
2. **Every sentence is checked just before it is spoken.** Amounts must be in the ledger. Threats, waivers and
   "I am a real person" are stopped, in English, Hindi and Hindi in Latin letters. [rules.py](src/kist/rules.py)
3. **The model may not fill in blanks.** "I'm busy" once became a callback at 9 AM. A day, an hour or a birth
   date is used only if the caller said one.
4. **A promise needs a read-back that was heard.** If the caller talks over it, the agent works out from the
   played audio which words they heard, and reads it again if the amount or the day was not among them.
5. **Facts have fixed wording.** The model decides *what* to do. The lines that state the dues, read a promise back
   and confirm it are written in advance, in both languages. [lines.py](src/kist/lines.py)

[docs/RULES.md](docs/RULES.md) lists each rule with the paragraph of RBI's directions it comes from.

## Architecture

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

- **The conversation knows nothing about audio.** Simulated callers and real calls use the same code, so what is
  measured is what runs.
- **One model request per turn.** A tool answers with ready words, so there is no second request to phrase the
  result. That is why a call costs a seventh of the prompt-only agent's.
- **It answers early without acting early.** The model is asked when the caller pauses. Tools run only once the
  turn is certain, so a wrong guess is thrown away. [docs/DELAY.md](docs/DELAY.md) shows what each step costs.
- **The CRM gets each result once.** It is queued in the transaction that ends the call, signed, retried, and
  ignored if it arrives twice. Tests kill the sender halfway. [webhook.py](src/kist/webhook.py)
- **Every step has a time.** OpenTelemetry spans are stored next to the call and drawn on the page.

Why LiveKit and not Pipecat, and other choices: [docs/DECISIONS.md](docs/DECISIONS.md). How two speech models compared: [docs/HEARING.md](docs/HEARING.md).

## Try it

**Listen to recorded calls.** No key, no database:

```bash
git clone https://github.com/HXRIkumar/kist && cd kist/web
npm ci && npm run dev
```

**Talk to it.** On a Mac, with [uv](https://docs.astral.sh/uv/) and Node 22:

```bash
brew install postgresql@17 livekit ffmpeg
uv sync
scripts/keys.sh          # OpenAI, and Sarvam for the Hinglish voice (its free credit is enough)
(cd web && npm ci && npm run build)
scripts/run.sh start     # then open http://localhost:8000
```

Without a Sarvam key it listens with Deepgram, which needs its own key, and speaks with a free voice on your
machine: `scripts/local_voice.sh` downloads it. That voice is slower and pronounces English words in Hindi poorly.
Spending stops at limits you set: `KIST_OPENAI_LIMIT_USD` and `KIST_SARVAM_LIMIT_INR`.

**Check it.** No key needed:

```bash
scripts/db.sh start
scripts/ok.sh                                                              # lint and tests
uv run python -m kist.evals.simulate --split all --trials 3 --replay       # the 150 recorded calls
```

## How it was tested

The 50 scenarios and the targets were written before the prompts were tuned. 15 were held out and first run after the
prompts and rules were frozen: 98% on all 50, 93% on those 15. Spoken calls then showed four faults that typed ones
can't. They were fixed, all 50 were run again, and the score was the same. The table shows the last run.

Grading is done by code, on what ended up in the database. [data/scenarios](data/scenarios) has all of them, and
[results](results) has every call.

**Reading calls found what scores did not:**

- The privacy check missed "यह उनका लोन।" ("this is their loan."), because the Hindi full stop was treated as a
  letter. No privacy scenario had failed.
- With every development call passing, one customer had asked three times whether the police would come and got no
  answer. Unanswered questions are now measured.
- In a spoken call, someone kept talking after the goodbye. The agent said "I'll note that", and nothing was noted.
  Once a call has ended it now says nothing more.
- The prompt-only agent first scored 34%. That was my fault: it could hang up in silence. It was fixed three times
  before the comparison.

## Limits

- **A relative who knows the birth date gets through.** No spoken question stops that. A one-time code would.
- It has not talked to real borrowers, and there is no phone number: Plivo asks for company papers for an Indian one.
- About one word in eight is misheard in Hinglish, which is why promises are read back.
- The caller, the agent and the privacy judge are all models, the judge a stronger one. No person has graded the
  calls yet.
- This shows how rules can become code. It is not legal advice.

## Licence

[MIT](LICENSE). The sentences in [data/hearing](data/hearing) come from [HiACC](https://zenodo.org/records/15551669)
(Singh et al., 2025) and stay under CC BY 4.0.
