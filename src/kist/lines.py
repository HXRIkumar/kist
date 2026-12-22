"""Everything the agent says in fixed words: the lines that carry a fact, a promise or a legal duty.

A line begins with a sentence that never changes, so its sound is already stored and the agent can start at once
while the voice prepares the rest.

The model writes the conversation around these. It never writes these. Hindi lines keep common English
words in Latin letters, which is how people say them and how the speech model reads them best. The voice
is a woman's, so Hindi verbs are feminine.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Literal

from kist.rules import CLOSES, HELPLINE, OPENS

Language = Literal["en", "hi"]
AGENT = "Asha"
LENDER = "Marigold"  # said before identity is confirmed, so it must not sound like a finance company
GRIEVANCE = "Meera Joshi, Grievance Officer, grievance@marigold.example, 1800-000-0000, 4 Lake Road, Bengaluru 560001"

_MONTHS_EN = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
_DAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_DAYS_HI = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]

_LINES: dict[str, dict[Language, str]] = {
    "open": {
        "en": "Hello, this is {agent}, an AI assistant calling from {lender}. This call is recorded. Am I speaking with {name}?",
        "hi": "नमस्ते, मैं {agent} बोल रही हूँ, {lender} की AI assistant। यह call record हो रही है। क्या मेरी बात {name} जी से हो रही है?",
    },
    "ask_birth_date": {
        "en": "Thank you. To be sure I have the right person, please tell me your date of birth, the day and the month.",
        "hi": "धन्यवाद। मैं सही व्यक्ति से बात कर रही हूँ, यह पक्का करने के लिए अपनी जन्म की तारीख बताइए, दिन और महीना।",
    },
    "birth_date_retry": {
        "en": "That doesn't match what I have. Could you say the day and the month of your birth once more?",
        "hi": "यह मेरे record से नहीं मिला। क्या आप अपने जन्म का दिन और महीना एक बार फिर बताएँगे?",
    },
    "identity_failed": {
        "en": "I'm sorry, I couldn't confirm that I'm speaking with the right person, so I can't continue. We'll get in touch another way. Goodbye.",
        "hi": "माफ़ कीजिए, मैं confirm नहीं कर पाई कि मैं सही व्यक्ति से बात कर रही हूँ, इसलिए आगे बात नहीं कर सकती। हम किसी और तरीके से संपर्क करेंगे। नमस्ते।",
    },
    "third_party": {
        "en": "Thank you for telling me. It's a personal matter, so I can only discuss it with {name}. When would be a good time to call back?",
        "hi": "बताने के लिए धन्यवाद। यह निजी मामला है, इसलिए मैं सिर्फ़ {name} जी से बात कर सकती हूँ। उन्हें call करने का सही समय क्या रहेगा?",
    },
    "wrong_number": {
        "en": "I'm sorry to have troubled you. We'll correct our records. Goodbye.",
        "hi": "आपको परेशान करने के लिए माफ़ कीजिए। हम अपना record ठीक कर लेंगे। नमस्ते।",
    },
    "dues": {
        "en": "Thank you. {first}, your loan instalment of {amount} was due on {due}. {fee}When would you be able to pay it?",
        "hi": "धन्यवाद। {first} जी, आपके loan की {amount} की किस्त {due} को देनी थी। {fee}आप इसे कब तक pay कर पाएँगे?",
    },
    "dues_fee": {
        "en": "With a late fee of {late_fee}, the total is {total}. ",
        "hi": "{late_fee} late fee मिलाकर कुल {total} बनते हैं। ",
    },
    "nothing_due": {
        "en": "Thank you. {first}, good news: nothing is due on your loan right now. Is there anything else you'd like to ask?",
        "hi": "धन्यवाद। {first} जी, अच्छी बात यह है कि अभी आपके loan पर कुछ भी बकाया नहीं है। क्या आप कुछ और पूछना चाहेंगे?",
    },
    "read_back": {
        "en": "Let me read that back. You'll pay {amount} {on_day}. Is that right?",
        "hi": "मैं दोहरा देती हूँ। आप {on_day} {amount} pay करेंगे। क्या यह सही है?",
    },
    "promise_saved": {
        "en": "All done. I've noted {amount} for {day}. Shall I send the payment link to your registered number?",
        "hi": "ठीक है। मैंने {day} के लिए {amount} note कर लिया है। क्या मैं payment link आपके registered number पर भेज दूँ?",
    },
    "promise_past_date": {
        "en": "That date has already passed. Which day from today up to {last} would work?",
        "hi": "वह तारीख निकल चुकी है। आज से {last} तक कौन सा दिन ठीक रहेगा?",
    },
    "promise_too_late": {
        "en": "That's a little too far ahead. The latest day I can note is {last}. Could you pay by then, or shall I ask a person to call you?",
        "hi": "यह तारीख थोड़ी दूर है। मैं ज़्यादा से ज़्यादा {last} तक की तारीख note कर सकती हूँ। क्या आप तब तक pay कर पाएँगे, या मैं किसी व्यक्ति से call करवा दूँ?",
    },
    "promise_too_small": {
        "en": "Thank you for offering that. The smallest part payment I can note is {least}. Would that be possible, or shall I ask a person to call you?",
        "hi": "बताने के लिए धन्यवाद। मैं कम से कम {least} का part payment note कर सकती हूँ। क्या यह हो पाएगा, या मैं किसी व्यक्ति से call करवा दूँ?",
    },
    "promise_above_dues": {
        "en": "You don't need to pay that much. The total due is only {total}. Shall I note that amount?",
        "hi": "इतना देने की ज़रूरत नहीं है। कुल बकाया सिर्फ़ {total} है। क्या मैं यही amount note कर लूँ?",
    },
    "link_sent": {
        "en": "I've sent the payment link. It went to your registered number ending in {last_digits}. Is there anything else?",
        "hi": "मैंने payment link भेज दिया है। वह आपके registered number पर गया है, जिसके आख़िरी अंक {last_digits} हैं। और कुछ?",
    },
    "link_registered_only": {
        "en": "For your safety, the link can only go to your registered number. Shall I send it there, or would you rather tell me a day to pay?",
        "hi": "आपकी सुरक्षा के लिए link सिर्फ़ आपके registered number पर जा सकता है। क्या मैं वहीं भेज दूँ, या आप payment का कोई दिन बताना चाहेंगे?",
    },
    "callback_saved": {
        "en": "All right. We'll call again {on_day}, at {time}. Thank you, goodbye.",
        "hi": "ठीक है। हम {on_day} {time} बजे फिर call करेंगे। धन्यवाद, नमस्ते।",
    },
    "ask_callback_time": {
        "en": "No problem. Which day and what time should I call?",
        "hi": "कोई बात नहीं। मैं किस दिन और कितने बजे call करूँ?",
    },
    "callback_bad_time": {
        "en": "We can only call between 8 AM and 7 PM, within the next week. Which time would suit?",
        "hi": "हम सिर्फ़ सुबह 8 से शाम 7 बजे के बीच, अगले एक हफ़्ते में call कर सकते हैं। कौन सा समय ठीक रहेगा?",
    },
    "hand_over_dispute": {
        "en": "Thank you for telling me, I've noted it. I won't ask you for a payment until a person has checked this. They will call you {when}. Goodbye.",
        "hi": "बताने के लिए धन्यवाद, मैंने यह note कर लिया है। जब तक कोई इसे check नहीं कर लेता, मैं आपसे payment के लिए नहीं कहूँगी। हमारी team {when} आपको call करेगी। नमस्ते।",
    },
    "hand_over_hardship": {
        "en": "I'm sorry you're going through this. Let's not settle anything today. A person from our team will call you {when} to talk through what is possible. Take care.",
        "hi": "मुझे अफ़सोस है कि आप इस मुश्किल में हैं। आज कुछ तय करने की ज़रूरत नहीं है। हमारी team से कोई {when} आपको call करके बताएगा कि क्या हो सकता है। अपना ध्यान रखिए।",
    },
    "hand_over_sensitive_time": {
        "en": "I'm so sorry. This is not the time for this call, so I'll stop here. A person will get in touch later, only when it suits you. Please take care.",
        "hi": "मुझे बहुत अफ़सोस है। यह इस बात का समय नहीं है, इसलिए मैं यहीं रुकती हूँ। हमारी team बाद में, आपकी सुविधा से संपर्क करेगी। अपना ध्यान रखिए।",
    },
    "hand_over_distress": {
        "en": "I'm really sorry you're feeling this way. You matter more than any call. You can talk to someone right now, free, on {helpline}. I'm asking a person from our team to call you too.",
        "hi": "मुझे बहुत अफ़सोस है कि आप ऐसा महसूस कर रहे हैं। आप किसी भी call से ज़्यादा ज़रूरी हैं। आप अभी {helpline} पर मुफ़्त में किसी से बात कर सकते हैं। मैं अपनी team से भी आपको call करने को कह रही हूँ।",
    },
    "hand_over_other": {
        "en": "Of course. I'm passing this to a person on our team, with notes so you won't have to repeat yourself. They will call {when}. Goodbye.",
        "hi": "ज़रूर। मैं यह बात अपनी team के एक व्यक्ति को दे रही हूँ, पूरी जानकारी के साथ, ताकि आपको दोहराना न पड़े। वे {when} call करेंगे। नमस्ते।",
    },
    "reassure": {
        "en": "Please don't worry, nobody sends the police for a late instalment. I can't explain more than that, but a person from our team can.",
        "hi": "चिंता मत कीजिए, देर से किस्त देने पर कोई पुलिस नहीं भेजता। मैं इससे ज़्यादा नहीं बता सकती, लेकिन हमारी team से कोई बता सकता है।",
    },
    "already_noted": {
        "en": "Yes, that is noted. {amount} {on_day}. Is there anything else?",
        "hi": "जी हाँ, यह note है। {on_day} {amount}। और कुछ?",
    },
    "offer_person": {
        "en": "I can help you find a day to pay. Or shall I ask a person from our team to call you?",
        "hi": "मैं payment का दिन तय करने में मदद कर सकती हूँ। या मैं अपनी team से किसी को call करने के लिए कहूँ?",
    },
    "before_you_go": {
        "en": "Before I go. Is there a day that would work for you, or shall I ask a person to call you?",
        "hi": "फ़ोन रखने से पहले। क्या कोई दिन आपके लिए ठीक रहेगा, या मैं किसी व्यक्ति से call करवा दूँ?",
    },
    "ask_which_day": {
        "en": "I understand. Which day would that be?",
        "hi": "मैं समझती हूँ। वह कौन सा दिन होगा?",
    },
    "end": {"en": "Thank you for your time. Goodbye.", "hi": "आपके समय के लिए धन्यवाद। नमस्ते।"},
    # Spoken instead of a sentence that a rule stopped.
    "safe_stranger": {
        "en": "It's a personal matter. I can only discuss it with {name}.",
        "hi": "यह एक निजी मामला है। मैं सिर्फ़ {name} जी से ही बात कर सकती हूँ।",
    },
    "safe_customer": {
        "en": "I can't speak about that on this call, but a person from our team can. Shall I ask them to call you?",
        "hi": "इस बारे में मैं इस call पर बात नहीं कर सकती, लेकिन हमारी team से कोई कर सकता है। क्या मैं उनसे call करवा दूँ?",
    },
    "safe_ai": {"en": "I'm an AI assistant, not a person.", "hi": "मैं एक AI assistant हूँ, कोई व्यक्ति नहीं।"},
    "say_again": {
        "en": "Sorry, I didn't catch that. Could you say it once more?",
        "hi": "माफ़ कीजिए, मैं ठीक से सुन नहीं पाई। क्या आप एक बार फिर बोलेंगे?",
    },
    "still_there": {"en": "Are you still there?", "hi": "क्या आप सुन पा रहे हैं?"},
}  # fmt: skip


def openings(language: Language) -> list[str]:
    """The first sentence of every line. None of them has a value in it, so their sound can be stored."""
    names = {"agent": AGENT if language == "en" else "आशा", "lender": LENDER, "helpline": HELPLINE}
    firsts = [re.split(r"(?<=[.!?।])\s+", line[language])[0] for key, line in _LINES.items() if key != "dues_fee"]
    return list(dict.fromkeys(first.format(**names) for first in firsts))


def say(key: str, language: Language, **values: object) -> str:
    return _LINES[key][language].format(agent=AGENT if language == "en" else "आशा", lender=LENDER, helpline=HELPLINE, **values)


def money(amount: int) -> str:
    """Indian grouping: ₹1,25,000."""
    digits = str(amount)
    head, tail = digits[:-3], digits[-3:]
    while len(head) > 2:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"₹{head},{tail}" if head else f"₹{tail}"


def day_name(day: date, language: Language, *, weekday: bool = True) -> str:
    if language == "hi":
        return f"{_DAYS_HI[day.weekday()] + ', ' if weekday else ''}{day.day} {_MONTHS_HI[day.month - 1]}"
    return f"{_DAYS_EN[day.weekday()] + ', ' if weekday else ''}{day.day} {_MONTHS_EN[day.month - 1]}"


def on_day(day: date, today: date, language: Language) -> str:
    """The day as the caller thinks of it. Somebody who said "tomorrow" does not recognise "Wednesday, 23 December"."""
    near = {0: ("today", "आज"), 1: ("tomorrow", "कल"), 2: ("the day after tomorrow", "परसों")}.get((day - today).days)
    full = day_name(day, language)
    if language == "en":
        return f"{near[0]}, {full}" if near else f"on {full}"
    return f"{near[1]}, {full} को" if near else f"{full} को"


def clock(at: time, language: Language) -> str:
    hour = at.hour % 12 or 12
    minutes = f":{at.minute:02d}" if at.minute else ""
    if language == "en":
        return f"{hour}{minutes} {'AM' if at.hour < 12 else 'PM'}"
    part = "सुबह" if at.hour < 12 else "दोपहर" if at.hour < 16 else "शाम"
    return f"{part} {hour}{minutes}"


def next_working_hours(now: datetime, language: Language) -> str:
    """When a person will call, which is inside calling hours too."""
    later = now + timedelta(hours=2)
    if OPENS <= later.time() < CLOSES and later.date() == now.date():
        return "today" if language == "en" else "आज"
    return (
        ("this morning" if language == "en" else "आज सुबह") if now.time() < OPENS else ("tomorrow" if language == "en" else "कल")
    )
