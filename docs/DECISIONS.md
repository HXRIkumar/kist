# Decisions

## LiveKit Agents, not Pipecat

Both are open source, run on your own machine, support Sarvam and Deepgram, and have a free turn
detector that knows Hindi. Versions compared on 22 December 2026: LiveKit Agents 1.9.6, Pipecat 1.19.0.

| | LiveKit Agents | Pipecat |
|---|---|---|
| Shape | A room that people and agents join | A pipeline that frames flow through |
| WebRTC | Its own server, one binary, also hosted with a free plan | Peer to peer, or a hosted service |
| Phone calls later | Built in (SIP) | Through a provider's transport |
| Handing over to a person | They join the same room | You build it |
| Changing one stage | Override a method | Swap a processor. This is Pipecat's strength |

**Chosen: LiveKit.** A recovery call ends in a handover often, and a room is the natural place for a second
person. Moving from this laptop to a public link changes an address and nothing else. The cost is a server
to run next to the agent.

The choice is cheap to undo: `conversation.py` does not import LiveKit. Only `agent.py` does.

## One model request per turn

The usual agent loop asks the model, runs a tool, then asks the model again to word the result. Here a tool
answers with a fixed line. That removes the second request, which is a large part of the delay, and it means
the model never words an amount, a date or a promise.

The cost is that the agent sounds a little more formal at those moments, and that each line had to be
written twice, in English and in Hindi.

## No reply starts before the caller has finished

LiveKit can start generating while the caller may still be speaking. Its version runs tools too, and a tool
here can record a promise. So it is off.

## Voices

OpenAI's speech endpoint and all its voices shut down on
[6 January 2027](https://developers.openai.com/api/docs/deprecations). Sarvam's Bulbul v3 reads mixed Hindi
and English well, and starts with free credit. Without a Sarvam key the agent uses Kokoro, which is free and
runs on the machine; its Hindi pronounces English words poorly.
