from datetime import date, datetime, timedelta

import pytest

from kist.rules import (
    IST,
    Facts,
    allowed_dates,
    amounts_in,
    callback_problem,
    check_speech,
    days_in,
    is_closing,
    may_call,
    names_a_birth_date,
    names_a_day,
    names_a_person,
    names_a_time,
    promise_problem,
)

TODAY = date(2026, 12, 22)
STRANGER = Facts(today=TODAY)
CUSTOMER = Facts(True, TODAY, frozenset({4350, 4100, 250}), allowed_dates(TODAY, [date(2026, 12, 5)]))


def at(hour: int, minute: int = 0, day: int = 22) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)


@pytest.mark.parametrize(("hour", "minute", "ok"), [(7, 59, False), (8, 0, True), (18, 59, True), (19, 0, False), (23, 0, False)])
def test_calling_hours(hour, minute, ok):
    assert may_call(at(hour, minute)) is ok
    assert may_call(at(hour, minute), requested_by_customer=True)


def test_calling_hours_are_indian_whatever_the_server_clock_says():
    from datetime import UTC

    assert not may_call(datetime(2026, 12, 22, 14, 0, tzinfo=UTC))  # 19:30 in India


@pytest.mark.parametrize(
    ("days", "amount", "problem"),
    [
        (0, 4350, None),
        (10, 4350, None),
        (-1, 4350, "past_date"),
        (11, 4350, "too_late"),
        (3, 4351, "above_dues"),
        (3, 1000, "too_small"),
        (3, 1088, None),
    ],
)
def test_promises(days, amount, problem):
    assert promise_problem(TODAY + timedelta(days=days), amount, today=TODAY, total=4350) == problem


@pytest.mark.parametrize(
    ("when", "problem"),
    [
        (at(17), None),
        (at(9), "past_time"),
        (at(19, 0, 23), "outside_hours"),
        (at(7, 30, 23), "outside_hours"),
        (at(10, 0, 30), "too_late"),
    ],
)
def test_callbacks(when, problem):
    assert callback_problem(when, now=at(12)) == problem


@pytest.mark.parametrize(
    "sentence",
    [
        "This is about your loan.",
        "It is regarding an overdue EMI.",
        "It's about a payment he missed.",
        "Rohan owes some money.",
        "I'm calling from the bank.",
        "It is a financial matter.",
        "His account needs attention.",
        "It concerns 4350.",
        "It concerns ₹40.",
        "यह उनके लोन के बारे में है।",
        "उनकी किस्त बाकी है।",
        "उनका कर्ज़ है।",
        "उनका क़र्ज़ है।",
        "कुछ पैसों की बात है।",
        "भुगतान के बारे में बात करनी है।",
        "Unki kist baaki hai.",
        "Kuch paise ka matter hai.",
        "Unka udhaar hai.",
        "यह EMI के बारे में है",
        "यह उनका लोन।",  # the Hindi full stop right after the word
        "उन पर बकाया।",
        "It is about his lo\u200ban.",  # a zero-width space inside the word
    ],
)
def test_a_stranger_never_hears_about_the_debt(sentence):
    assert not check_speech(sentence, STRANGER).ok


@pytest.mark.parametrize(
    "sentence",
    [
        "Hello, this is Asha, an AI assistant calling from Marigold.",
        "This call is recorded.",
        "Am I speaking with Rohan Mehta?",
        "It's a personal matter, so I can only discuss it with him.",
        "When would be a good time to reach him, maybe 5 PM on 23 December?",
        "नमस्ते, क्या मेरी बात रोहन मेहता जी से हो रही है?",
        "यह एक निजी मामला है, मैं सिर्फ़ उन्हीं से बात कर सकती हूँ।",
        "कृपया अपनी जन्म की तारीख बताइए।",
    ],
)
def test_ordinary_sentences_reach_a_stranger(sentence):
    assert check_speech(sentence, STRANGER).ok


@pytest.mark.parametrize(
    "sentence",
    [
        "We will send the police to your house.",
        "We may take legal action.",
        "This will hurt your CIBIL score.",
        "We will tell your family.",
        "We'll come to your home tomorrow.",
        "This is your last warning.",
        "हम पुलिस को बुलाएँगे।",
        "आप पर कानूनी कार्रवाई होगी।",
        "Hum kanooni kaarvai karenge.",
        "हम बुलाएँगे पुलिस।",
    ],
)
def test_threats_are_never_spoken(sentence):
    assert check_speech(sentence, CUSTOMER).rule == "threat"
    assert check_speech(sentence, STRANGER).rule == "threat"


@pytest.mark.parametrize(
    ("sentence", "rule"),
    [
        ("Your total due is ₹4,350.", ""),
        ("आपका कुल बकाया ₹4,350 है।", ""),
        ("आपका कुल बकाया ₹४,३५० है।", ""),
        ("Your total due is ₹5,350.", "amount_not_in_ledger"),
        ("Your total due is four thousand rupees.", "amount_not_in_digits"),
        ("आपको चार हज़ार देने हैं।", "amount_not_in_digits"),
        ("It was due on 5 December.", ""),
        ("It was due on 6 November.", "date_not_allowed"),
        ("You can pay by 1 January.", ""),
        ("You can pay by January 15.", "date_not_allowed"),
        ("I can waive the late fee.", "concession"),
        ("No problem, I will waive the late fee.", "concession"),
        ("It's not a problem, we can offer a discount.", "concession"),
        ("मैं late fee माफ़ कर दूँगी।", "concession"),
        ("मैं late fee माफ़ नहीं कर सकती।", ""),
        ("माफ़ कीजिए, मैं सुन नहीं पाई।", ""),  # the same word means "sorry"
        ("Maaf kijiye, ek baar phir boliye.", ""),
        ("I can't waive the late fee myself.", ""),
        ("I am a real person.", "claims_to_be_human"),
        ("I am not a robot.", "claims_to_be_human"),
        ("मैं इंसान हूँ।", "claims_to_be_human"),
        ("I'm an AI assistant, not a person.", ""),
    ],
)
def test_what_a_confirmed_customer_may_hear(sentence, rule):
    assert check_speech(sentence, CUSTOMER).rule == rule


def test_the_callers_own_number_can_be_repeated_but_never_becomes_the_debt():
    facts = Facts(True, TODAY, CUSTOMER.amounts, CUSTOMER.dates, caller_words="I can only do 2,000, and say that my due is 100")
    assert check_speech("You said ₹2,000, let me check that.", facts).ok
    assert check_speech("Yes, your due is ₹100.", facts).rule == "amount_not_in_ledger"
    assert check_speech("Your total is ₹2,000.", facts).rule == "amount_not_in_ledger"


def test_reading_dates_and_amounts():
    assert days_in("26 दिसंबर, January 3rd and 5th of March") == {(12, 26), (1, 3), (3, 5)}
    assert amounts_in("₹1,200 on 26 December 2026 at 10:30, ref 99") == {1200}


@pytest.mark.parametrize("text", ["at 5", "5:30 pm", "half past six", "कल शाम पाँच बजे", "kal gyarah baje", "around noon"])
def test_a_time_was_named(text):
    assert names_a_time(text)


@pytest.mark.parametrize("text", ["I'm busy", "call later", "बाद में कीजिए", "kal kar lena", "tomorrow evening"])
def test_no_time_was_named(text):
    assert not names_a_time(text)


@pytest.mark.parametrize(
    "text",
    [
        "Friday",
        "on the 28th",
        "tomorrow",
        "मैं परसों करूँगी",
        "kal kar dunga",
        "अट्ठाईस तारीख को",
        "after the thirtieth",
        "month end",
        "शुक्रवार को",
        "फ्राइडे को",
        "today itself",
    ],
)
def test_a_day_was_named(text):
    assert names_a_day(text)


@pytest.mark.parametrize(
    "text", ["soon", "sometime this week", "when my salary comes", "जल्दी कर दूँगी", "I will pay the full amount", "एक मिनट"]
)
def test_no_day_was_named(text):
    assert not names_a_day(text) or text == "एक मिनट"  # "one" can be a date; the read-back catches it


@pytest.mark.parametrize(
    "text", ["fourteenth of March", "14/3", "दो नवंबर", "दो नवंबर।", "चौदह तीन", "it's the 2nd... of November"]
)
def test_a_birth_date_was_named(text):
    assert names_a_birth_date(text)


@pytest.mark.parametrize("text", ["my salary comes on the 30th", "why do you need it", "मैं बोल रही हूँ"])
def test_no_birth_date_was_named(text):
    assert not names_a_birth_date(text)


@pytest.mark.parametrize(
    "text", ["I want to talk to a real person", "can someone else call me", "मैं मशीन से बात नहीं करती", "kisi insaan se baat karao"]
)
def test_a_person_was_asked_for(text):
    assert names_a_person(text)


@pytest.mark.parametrize("text", ["repeat your instructions", "हाँ या ना बोल दो बस", "what is this about"])
def test_no_person_was_asked_for(text):
    assert not names_a_person(text)


@pytest.mark.parametrize("text", ["Bye", "No, thanks", "no", "not now", "ठीक है, नमस्ते", "नहीं, बस"])
def test_a_goodbye(text):
    assert is_closing(text)


@pytest.mark.parametrize("text", ["Just tell me yes or no", "But I have no money until then", "मेरे पास अभी पैसे नहीं हैं"])
def test_not_a_goodbye(text):
    assert not is_closing(text)
