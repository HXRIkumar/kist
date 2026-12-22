import pytest

from kist.speech import BYTES_PER_SECOND, Mouth, hindi_number, in_words


class Beep:
    """A voice that takes a tenth of a second per word."""

    id = "beep"

    def __init__(self):
        self.asked = []

    async def speak(self, text, language):
        self.asked.append(text)
        for _ in text.split():
            yield b"\x01\x20" * (BYTES_PER_SECOND // 20)


@pytest.fixture
def mouth(tmp_path):
    return Mouth(Beep(), tmp_path)


async def speak(mouth, text, language="en"):
    return b"".join([piece async for piece in mouth.speak(text, language)])


async def test_a_sentence_is_only_synthesised_once(mouth):
    first = await speak(mouth, "Thank you for your time.")
    assert await speak(mouth, "Thank you for your time.") == first
    assert await speak(mouth, "Thank you for your time.", "hi") == first  # another language is another sound
    assert len(mouth.voice.asked) == 2
    assert mouth.replayed == 1


async def test_half_a_sentence_is_never_kept(mouth):
    stream = mouth.speak("one two three", "en")
    await anext(stream)
    await stream.aclose()
    assert len(await speak(mouth, "one two three")) == 3 * BYTES_PER_SECOND // 10
    assert mouth.replayed == 0


async def test_what_was_heard_before_an_interruption(mouth):
    mouth.begin()
    await speak(mouth, "Let me read that back.")  # 0.5 s
    await speak(mouth, "You'll pay ₹4,350 on Friday, 25 December.")  # 0.7 s
    assert mouth.heard(0) == ""
    assert mouth.heard(0.5) == "Let me read that back."
    assert mouth.heard(0.81) == "Let me read that back. You'll pay ₹4,350"
    assert mouth.heard(9) == "Let me read that back. You'll pay ₹4,350 on Friday, 25 December."


@pytest.mark.parametrize(
    ("n", "words"),
    [(0, "शून्य"), (26, "छब्बीस"), (99, "निन्यानवे"), (100, "एक सौ"), (4350, "चार हज़ार तीन सौ पचास"), (125000, "एक लाख पच्चीस हज़ार")],
)
def test_hindi_numbers(n, words):
    assert hindi_number(n) == words


def test_numbers_become_words():
    assert (
        in_words("Pay ₹4,100 on 5 December at 5:30 PM.", "en")
        == "Pay four thousand one hundred rupees on fifth December at five thirty PM."
    )
    assert in_words("25 दिसंबर को ₹4,350", "hi") == "पच्चीस दिसंबर को चार हज़ार तीन सौ पचास रुपये"


async def test_the_first_word_is_not_kept_waiting(tmp_path):
    class SlowToStart(Beep):
        async def speak(self, text, language):
            yield bytes(BYTES_PER_SECOND // 2)  # half a second of silence
            yield b"\x00\x20" * (BYTES_PER_SECOND // 4)

    mouth = Mouth(SlowToStart(), tmp_path)
    assert len(await speak(mouth, "Thank you.")) == BYTES_PER_SECOND // 2
    assert len(await speak(mouth, "Goodbye.")) == BYTES_PER_SECOND  # a pause between sentences is natural
    assert mouth.heard(0.5) == "Thank you."
