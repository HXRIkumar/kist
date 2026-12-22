# Where the wait goes

The delay is measured from outside: a caller joins over WebRTC, speaks real audio, and times from its last
spoken sample to the first sound that comes back. What the agent believes about itself is about 0.3 s shorter,
because it doesn't see the network or the audio buffers on the way.

## How it came down

| Step | Typical | What changed |
|---|---|---|
| First call | about 3 s | One thing after another: hear, wait, ask, speak |
| Connection kept open, stored openings, early question | 1.8 s | [#5](https://github.com/HXRIkumar/kist/pull/5) |
| Everything the trace showed | **1.25 s**, 95th percentile 1.78 s | [#9](https://github.com/HXRIkumar/kist/pull/9) |

The first two rows are single calls on a busy laptop, so read them as directions. The last one is the result: 24 turns
in four calls, two in each language, each started only when the machine's load was under 6 on 10 cores. That condition
was set after a call at load 31 took 2.2 s, and before the other results were seen. One more call was left out because
it overlapped with another recording; including it changes nothing (1.24 s and 1.74 s).

[results/delay.json](../results/delay.json) has every turn. The voices are synthetic, the audio and the network are real.

## What a turn is made of

| Part | About | What it depends on |
|---|---|---|
| Hearing the last words | 0.45 to 0.6 s | The speech model finishing its transcript |
| Being sure the caller has finished | usually 0 | Runs at the same time. Up to 1.2 s when a sentence sounds unfinished |
| Thinking | 0.3 to 0.5 s left over | The model takes 0.55 s, but it was asked while the transcript was being finished |
| Starting to speak | 0.01 s | The first sentence of every fixed line is stored sound |
| Network and buffers, both ways | about 0.3 s | |

## Tried and dropped

| Idea | Result |
|---|---|
| OpenAI's faster service tier | 542 ms against 547 ms. It costs double, and its prompt cache was empty, so up to 8 times as much |
| Asking twice and taking the first answer | 590 ms against 547 ms |
| Letting Sarvam be told when a sentence ends, instead of finding out | The one call I tried did not finish within two minutes. I did not look into why |
| LiveKit's own early generation | It would run tools before the turn is certain, and a tool here can record a promise |

## Two that surprised me

**HTTP/2 mattered more than the model.** Early questions are often dropped, because the caller says one more word.
Over HTTP/1.1 dropping one closes the connection, so the next question had to open a new one. Once it stalled for 17
seconds. Over HTTP/2 the slowest was 0.66 s.

**The voice began with silence.** The clips started with 130 to 370 ms of nothing. The agent now starts at the
first audible sample.

## The price of answering fast

Someone who says "yes... speaking" can be taken to have finished at "yes". The agent waits at least 0.45 s, stops
as soon as the caller goes on, and treats whatever they didn't hear as not said. In the 24 measured turns the caller
never heard it start too early. Those turns are single sentences, though. When a caller says two sentences with a
pause between them, the agent often begins to prepare an answer to the first, and drops it before it makes a sound.
