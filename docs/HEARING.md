# Which model hears Hinglish best

| Live model | Words wrong | Words wrong, either script accepted | Transcript ready after the last word, p50 / p95 | Price |
|---|---|---|---|---|
| **Sarvam Saaras v4** | 13.4% (11.6 to 15.3) | 12.0% (10.4 to 13.7) | 0.68 s / 1.20 s | ₹0.49 a minute |
| Deepgram Nova-3, multilingual | 29.0% (24.0 to 34.7) | 27.8% (22.8 to 33.5) | 0.82 s / 4.73 s | $0.0092 a minute |

246 utterances, 3,007 words. In brackets: 95% intervals, resampling whole utterances.

**The agent uses Sarvam.** It makes about half the mistakes, and its slow cases are much less slow. Deepgram is
one setting away (`KIST_EARS=deepgram`).

## The test

- **Speech:** the adult test part of [HiACC](https://zenodo.org/records/15551669) (CC BY 4.0), every utterance that
  mixes Hindi and English words. Real people answering questions, a few seconds each. It is the closest public set
  I found to how people answer on a call, but it is not phone audio and it is not about loans.
- **How:** each utterance is sent at normal speed over the same live connection the agent uses, then silence. No
  hints about the vocabulary for either model.
- **Two rates.** "Payment" and "पेमेंट" are one word, and the script a model picks says nothing about its hearing.
  The second rate accepts a word in the other script if its consonants sound the same. One rule for both models. It
  never applies inside one script, so it cannot hide a real mistake.
- **Added after seeing the first scores:** two common spellings, ज़/ज and ँ/ं, count as the same letter. That took
  about 1.5 points off both models and did not change their order.
- **A check:** a [published figure](https://huggingface.co/Trelis/tara) for Sarvam's previous model on this whole
  test set is 13.2%, by a company that sells a competing model.

## Where it loses

- About one word in seven is still wrong. That is why a promise is read back and needs a yes.
- The references contain typing errors, so neither rate can reach zero.
- Both numbers for speed include the network from one home connection in India.

## Run it

`uv run python -m kist.evals.hearing score` recomputes the table from the stored transcripts, without a key. To
listen again, save the
[test file](https://huggingface.co/datasets/Trelis/hiacc-adult-test-eval/resolve/main/data/adult_test-00000-of-00001.parquet)
as `.data/hiacc/adult_test.parquet` and run `listen` instead of `score`. It uses about ₹9 of Sarvam credit.
