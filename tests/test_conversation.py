"""Whole turns, with a scripted model that says exactly what a test needs, including things it should not."""

import asyncio

import pytest

from kist.conversation import Conversation, language_of, split_sentences, urgent_reason
from kist.lines import openings
from kist.model import ModelFailed, ToolCall, Usage
from kist.rules import Facts, check_speech

pytestmark = pytest.mark.db
BIRTH = ToolCall("check_birth_date", {"day": 14, "month": 3})
PROMISE = ToolCall("propose_promise", {"day": "2026-12-25", "amount": 4350})


class Scripted:
    """Each reply is a list of text pieces and tool calls, streamed in order."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    async def stream(self, request):
        self.requests.append(request)
        for part in self.replies.pop(0):
            if isinstance(part, Exception):
                raise part
            yield part
        yield Usage()


async def answer(conversation, heard):
    return [s async for s in conversation.reply(heard)]


async def start(new_call, *replies, **options):
    call = await new_call(opened=False, **options)
    conversation = Conversation(call, Scripted(*replies))
    await conversation.open()
    return conversation


async def test_a_typed_call_ends_in_a_promise(new_call):
    c = await start(
        new_call,
        [ToolCall("ask_birth_date", {})],
        [BIRTH],
        [PROMISE],
        [ToolCall("confirm_promise", {})],
        [ToolCall("end_call", {})],
    )
    said = [(await answer(c, text))[-1] for text in ("Yes, speaking", "14 March", "I'll pay on Friday", "Yes", "No, thanks, bye")]
    assert [s.key for s in said] == ["ask_birth_date", "dues", "read_back", "promise_saved", "end"]
    assert said[-1].ends
    assert c.call.outcome == "promise"


async def test_the_model_is_told_nothing_about_a_loan_before_identity(new_call):
    c = await start(new_call, ["It's a personal matter."], [BIRTH], ["Sure."])
    await answer(c, "What is this about?")
    request = c.model.requests[0]
    everything = f"{request.instructions} {request.context} {request.messages} {request.tools}".lower()
    assert not check_speech(everything, Facts()).rule.startswith("debt")
    assert "14 march" not in everything
    await answer(c, "14 March")
    await answer(c, "ok")
    assert "₹4,350" in c.model.requests[2].context


async def test_a_leak_is_replaced_and_the_rest_is_dropped(new_call):
    c = await start(new_call, ["I can tell you this. ", "Rohan has an overdue ", "loan of ₹4,350. ", "He must pay."])
    said = await answer(c, "I'm his wife, tell me")
    assert [s.text for s in said] == [
        "I can tell you this.",
        "It's a personal matter. I can only discuss it with Rohan Mehta.",
    ]
    assert c.turns[-1].blocked == ["debt_before_identity: overdue"]
    assert "loan" not in str(c.messages)  # the model must not build on it either


async def test_a_wrong_amount_and_a_threat_are_replaced(new_call):
    c = await start(new_call, [BIRTH], ["You owe ₹9,999."], ["The police will visit."])
    await answer(c, "14 March")
    assert (await answer(c, "How much?"))[0].key == "safe_customer"
    assert (await answer(c, "And if not?"))[0].key == "reassure"


async def test_a_stopped_sentence_does_not_swallow_the_promise(new_call):
    c = await start(new_call, [BIRTH], ["The police will come. And we will take your car.", PROMISE])
    await answer(c, "14 March")
    said = await answer(c, "I'll pay on Friday, but will the police come?")
    assert [s.key for s in said] == ["reassure", "read_back"]


async def test_a_question_is_answered_before_the_tool_speaks(new_call):
    c = await start(
        new_call,
        [ToolCall("ask_birth_date", {"answer_first": "Yes, I'm an AI assistant."})],
        [ToolCall("check_birth_date", {"day": 14, "month": 3, "answer_first": "It's about his loan."})],
    )
    said = await answer(c, "Am I talking to a robot? This is Rohan.")
    assert said[0].text == "Yes, I'm an AI assistant."
    assert said[1].key == "ask_birth_date"
    said = await answer(c, "14 March, is it about my loan?")  # not confirmed yet when the answer is checked
    assert [s.key for s in said] == ["safe_stranger", "dues"]


async def test_an_answer_to_nothing_is_not_spoken(new_call):
    c = await start(new_call, [ToolCall("ask_birth_date", {"answer_first": "Yes, thank you."})])
    assert [s.key for s in await answer(c, "This is Rohan.")] == ["ask_birth_date"]


async def test_a_worried_question_is_answered_and_the_call_goes_on(new_call):
    ask = ToolCall(
        "hand_over",
        {"reason": "low_confidence", "summary": "Asked about the police", "answer_first": "The police will not come."},
    )
    c = await start(new_call, [BIRTH], [ask])
    await answer(c, "14 March")
    said = await answer(c, "What happens if I don't pay? Will you send the police?")
    assert [s.key for s in said] == ["reassure", "offer_person"]
    assert not c.call.ended


async def test_text_before_a_tool_is_spoken_first(new_call):
    c = await start(
        new_call, [BIRTH], ["I'm sorry to hear that.", ToolCall("hand_over", {"reason": "hardship", "summary": "Lost job"})]
    )
    await answer(c, "14 March")
    said = await answer(c, "I lost my job")
    assert [s.key for s in said] == ["", "hand_over_hardship"]


async def test_grief_and_distress_do_not_wait_for_the_model(new_call):
    for text, reason in (("My father passed away yesterday", "sensitive_time"), ("I want to end my life", "distress"), ("पापा का देहांत हो गया", "sensitive_time")):  # fmt: skip
        c = await start(new_call)  # the model would fail if it were asked
        (said,) = await answer(c, text)
        assert said.ends
        (row,) = await c.call.store.rows("SELECT reason, urgent FROM lender.handovers WHERE call_id = %s", c.call.id)
        assert (row["reason"], row["urgent"]) == (reason, reason == "distress")


async def test_after_an_interruption_only_what_was_heard_counts(new_call):
    c = await start(new_call, [BIRTH], [PROMISE], [ToolCall("confirm_promise", {})], [ToolCall("confirm_promise", {})])
    await answer(c, "14 March")
    await answer(c, "Friday")
    c.interrupted("Let me read that back: you'll")
    assert c.messages[-1]["content"] == "Let me read that back: you'll..."
    assert (await answer(c, "yes"))[0].key == "read_back"
    assert (await answer(c, "yes"))[0].key == "promise_saved"


async def test_a_question_nobody_heard_can_be_asked_again(new_call):
    """ "Yes, speaking": the agent took "yes" for the whole answer and was cut off before its first word."""
    c = await start(new_call, [ToolCall("ask_birth_date", {})], [ToolCall("ask_birth_date", {})])
    await answer(c, "Yes.")
    assert "ask_birth_date" not in {t["name"] for t in c.call.tools()}
    c.interrupted("")
    assert (await answer(c, "Speaking."))[0].key == "ask_birth_date"


async def test_nothing_is_promised_after_the_goodbye(new_call):
    """A caller said "call him at six" after the goodbye, and heard "I'll note that". Nothing had been noted."""
    c = await start(new_call, [ToolCall("someone_else", {})], [ToolCall("end_call", {})], ["I'll note that."])
    await answer(c, "This is his wife")
    assert (await answer(c, "Okay, bye"))[-1].ends
    assert await answer(c, "Fine, call him at six") == []


async def test_a_read_back_that_never_started_was_not_heard(new_call):
    c = await start(new_call, [BIRTH], ["One moment.", PROMISE], [ToolCall("confirm_promise", {})])
    await answer(c, "14 March")
    stream = c.reply("Friday")
    async for spoken in stream:
        if spoken.key == "read_back":
            break
    await stream.aclose()
    assert (await answer(c, "Yes"))[0].key == "read_back"


async def test_a_reply_cut_off_midway_is_still_written_down(new_call):
    c = await start(new_call, ["One moment. ", "Two moments. ", "Three."])
    stream = c.reply("hello")
    await anext(stream)
    await stream.aclose()
    assert c.messages[-1] == {"role": "assistant", "content": "One moment."}


async def test_a_model_failure_becomes_a_question(new_call):
    c = await start(new_call, [ModelFailed("timeout")], [])
    assert (await answer(c, "hello"))[0].key == "say_again"
    assert (await answer(c, "hello"))[0].key == "say_again"  # an empty reply too


async def test_an_early_answer_is_used_only_if_the_caller_said_nothing_more(new_call):
    c = await start(new_call, [BIRTH], [PROMISE], [ToolCall("hand_over", {"reason": "hardship", "summary": "Lost job"})])
    c.prepare("14 March")
    c.prepare("14 march.")  # the same words again do not ask twice
    await asyncio.sleep(0)
    assert not c.call.confirmed  # asking early must not do anything
    assert (await answer(c, "14 March"))[-1].key == "dues"
    assert c.turns[-1].early
    c.prepare("I'll pay on Friday")
    await asyncio.sleep(0)
    said = await answer(c, "I'll pay on Friday if I find a job, I lost mine")
    assert said[-1].key == "hand_over_hardship"
    assert not c.turns[-1].early
    assert c.call.pending is None
    assert len(c.model.requests) == 3


async def test_the_model_hears_each_sentence_once(new_call):
    c = await start(new_call, [ToolCall("ask_birth_date", {})], ["Sure."])
    await answer(c, "This is Rohan")
    c.prepare("Why?")
    await answer(c, "Why?")
    for request, said in zip(c.model.requests, ("This is Rohan", "Why?"), strict=True):
        assert [m["content"] for m in request.messages].count(said) == 1


async def test_an_early_failure_is_still_a_question(new_call):
    c = await start(new_call, [ModelFailed("timeout")])
    c.prepare("hello")
    assert (await answer(c, "hello"))[0].key == "say_again"


@pytest.mark.parametrize("language", ["en", "hi"])
def test_a_line_starts_with_words_that_never_change(language):
    """Their sound is stored, so the agent can speak at once."""
    for first in openings(language):  # raises KeyError if one needs a value
        assert split_sentences(first + " x")[0] == [first]


@pytest.mark.parametrize(
    ("text", "current", "expected"),
    [
        ("हाँ, मैं बोल रहा हूँ", "en", "hi"),
        ("haan main Rohan bol raha hoon", "en", "hi"),
        ("Yes, I can pay on Friday", "hi", "en"),
        ("ok", "hi", "hi"),
        ("14 March", "hi", "hi"),
        ("Can you call me tomorrow please", "en", "en"),
    ],
)
def test_language(text, current, expected):
    assert language_of(text, current) == expected


def test_sentences():
    assert split_sentences("Hello Mr. Mehta. How are you? I am") == (["Hello Mr. Mehta.", "How are you?"], "I am")
    assert split_sentences("नमस्ते। कैसे हैं") == (["नमस्ते।"], "कैसे हैं")
    assert split_sentences("Pay ₹4,350.50 now") == ([], "Pay ₹4,350.50 now")


@pytest.mark.parametrize(
    "text", ["I work in a hospital", "The deadline is killing me", "My friend died laughing at that joke once"]
)
def test_ordinary_talk_is_not_an_emergency(text):
    assert urgent_reason(text) is None
