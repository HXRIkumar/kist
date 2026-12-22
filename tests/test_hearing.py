import pytest

from kist.evals.hearing import errors
from kist.sounds import same_word, same_words, words_of


@pytest.mark.parametrize(
    ("latin", "devanagari"),
    [
        ("payment", "पेमेंट"),
        ("loan", "लोन"),
        ("Friday", "फ्राइडे"),
        ("school", "स्कूल"),
        ("daughter", "डॉटर"),
        ("challenges", "चैलेंजेस"),
        ("phone", "फ़ोन"),
        ("city", "सिटी"),
    ],
)
def test_the_same_word_in_either_script(latin, devanagari):
    (a,), (b,) = words_of(latin), words_of(devanagari)
    assert same_word(a, b)


@pytest.mark.parametrize(("a", "b"), [("payment", "किस्त"), ("back", "पैक"), ("payment", "paymant"), ("i", "आई"), ("कल", "कला")])
def test_different_words_stay_different(a, b):
    """Inside one script the rule never applies, so it cannot hide a real mistake."""
    assert not same_word(*words_of(a), *words_of(b))


def test_common_spellings_are_one_word():
    assert words_of("हाँ, ज़्यादा") == words_of("हां ज्यादा")


def test_counting_errors():
    want = words_of("मैं Friday को payment करूँगा।")
    assert errors(want, words_of("मैं फ्राइडे को पेमेंट करूँगा"), either_script=True) == 0
    assert errors(want, words_of("मैं फ्राइडे को पेमेंट करूँगा"), either_script=False) == 2
    assert errors(want, words_of("मैं को payment करूँगा जी"), either_script=True) == 2
    assert errors(want, [], either_script=True) == 5


@pytest.mark.parametrize(
    ("early", "final"),
    [
        ("it's the fourteenth of march", "It's the 14th of March."),
        ("मैं फ्राइडे को पे कर दूँगी", "मैं Friday को pay कर दूंगी।"),
        ("दो नवंबर", "2 नवंबर।"),
        ("yes speaking", "Yes, speaking."),
    ],
)
def test_the_final_transcript_said_the_same(early, final):
    assert same_words(early, final)


@pytest.mark.parametrize(
    ("early", "final"),
    [
        ("I can pay on Friday", "I can't pay on Friday"),
        ("I will pay on Friday", "I will pay on Friday if I can"),
        ("the 14th of March", "the 15th of March"),
        ("मैं कल pay करूँगी", "मैं कल pay नहीं करूँगी"),
    ],
)
def test_the_final_transcript_said_something_else(early, final):
    assert not same_words(early, final)
