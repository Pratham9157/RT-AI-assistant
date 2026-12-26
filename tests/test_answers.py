"""Tests that RT understands a spoken yes or no, and never takes anything else for a yes."""

import pytest

from rt.answers import more_than_no, nearly_yes, yes_or_no

CLEAR = ["Yes, do it!", "Go ahead.", "Yes, please do it.", "Allow it"]
CLEAR += ["हाँ, कर दो।", "कर दो", "હા, કરી દો.", "કરી દો", "હા કરી લો", "हाँ, कर लो", "I don't mind, do it"]
# As speech to text writes them: without a space, with another sign for the nasal sound or without a dot, and
# English words in Indian letters.
CLEAR += ["yesdo it", "हां कर दो", "इजाजत है", "હાં કરી દો", "યસ ડુ ઇટ", "यस डू इट", "પરમિશન છે"]


@pytest.mark.parametrize("text", CLEAR)
def test_clear_yes(text):
    """A yes phrase is understood in all three languages, with punctuation."""
    assert yes_or_no(text) is True


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Yes, close it", True),
        ("હા, બંધ કરી દો", True),
        ("हाँ, बंद कर दो", True),
        ("close it", None),  # Perhaps something else.
        ("yes, delete it", None),  # RT did not ask that.
        ("yes, close it?", None),
        ("yes, don't close it", False),
        ("yes, close the other one", None),
    ],
)
def test_people_agree_with_the_words_of_the_action(text, answer):
    """RT has asked whether it may close something."""
    assert yes_or_no(text, doing="close बंद બંધ") is answer
    assert yes_or_no(text) is not True


@pytest.mark.parametrize("text", ["हाँ, क्यों नहीं", "હા કેમ નહીં", "yes, why not", "Sure, I don't mind"])
def test_why_not_is_nearly_a_yes(text):
    """There is a "no" in it, and it means the opposite."""
    assert yes_or_no(text) is None and nearly_yes(text)


@pytest.mark.parametrize("text", ["No.", "Don’t", "नहीं!", "मत करो", "ના", "રહેવા દો", "नो", "નો"])
def test_clear_no(text):
    """No is understood in all three languages."""
    assert yes_or_no(text) is False


# Single words are here on purpose: they are common in laughter and small talk, and "हाँ?" asks back.
UNCLEAR = ["", "yes", "yeah", "Okay", "Ha!", "हाँ", "हाँ?", "जी", "હા", "yes, do it?", "हाँ, कर दो?"]
UNCLEAR += [
    "allow",
    "permission",
    "on",
    "यस",
    "yesterday",
    "yes but wait",
    "हाँ लेकिन रुको",
    "હા પણ પછી",
    "delete it",
    "yes do it or say no",
    "yes please",  # Also the usual answer to "do you want tea?"
]


@pytest.mark.parametrize("text", UNCLEAR)
def test_unclear_words_are_not_an_answer(text):
    """Anything except a clear yes or no is ignored."""
    assert yes_or_no(text) is None


@pytest.mark.parametrize(
    ("texts", "answer"),
    [
        (("यस डू इट", "Yes, do it"), True),
        (("हा करी दो", "હા કરી દો"), True),
        (("Do it?", "डू इट"), None),  # Hindi and Gujarati come without the question mark.
        (("डू इट", "Do it?"), None),
        (("I told him to do it", "कर दो"), None),  # Somebody said more than that.
        (("", "कर दो"), True),
        (("", ""), None),
        (("कर दो", "nah"), False),
        (("कर दो", "no?"), False),
    ],
)
def test_a_yes_in_several_ways(texts, answer):
    """RT writes one sound in up to three languages. A no counts in any of them, and a yes needs more."""
    assert yes_or_no(*texts) is answer


# What people really answer when somebody asks them "may I?".
@pytest.mark.parametrize(
    "text",
    [
        "I give you permission, do this task",  # The user's own words, which version 0.4 did not understand.
        "yes, you have my permission",
        "sure, go ahead and do it",
        "yes please do that now",
        "मैं तुम्हें इजाज़त देता हूँ",
        "हाँ, मेरी तरफ से परमिशन है",
        "ठीक है, आगे बढ़ो",
        "હું તને મંજૂરી આપું છું",
        "હા, તને પરમિશન છે, કરી દે",
        "વાંધો નહીં, કરી દો",  # It has a "no" in it, and means "no problem, do it".
    ],
)
def test_a_yes_in_ones_own_words(text):
    """Every word belongs to agreeing, and one part says that RT shall do it."""
    assert yes_or_no(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "can you do it",
        "can I do this",
        "I have to do this now",
        "do it later",
        "do it with the other one",
        "he said go ahead",
        "પછી કરી દો",
        "करो तो सही",
    ],
)
def test_other_sentences_with_the_same_words_are_no_yes(text):
    """One word that has nothing to do with agreeing is enough."""
    assert yes_or_no(text) is None and not nearly_yes(text)


@pytest.mark.parametrize(
    ("text", "rest"),
    [
        ("no", ""),
        ("ના.", ""),
        ("no, take the other one", "no, take the other one"),
        ("ના, બીજું વાળું", "ના, બીજું વાળું"),
        ("नहीं, दूसरा वाला", "नहीं, दूसरा वाला"),
        ("please don't", "please don't"),
        ("not ok", "not ok"),
        ("ના કરી દો", "ના કરી દો"),
    ],
)
def test_a_longer_no_says_what_the_user_wants(text, rest):
    """The AI gets those words, because they often hold the next step."""
    assert yes_or_no(text) is False and more_than_no(text) == rest


@pytest.mark.parametrize(
    "text", ["yes", "Okay.", "yes please", "हाँ जी", "ठीक है", "હા", "સારું", "હા, કરી શકો છો", "you can"]
)
def test_a_short_yes_needs_a_second_one(text):
    """Alone it is too common in small talk."""
    assert yes_or_no(text) is None and nearly_yes(text)


@pytest.mark.parametrize("text", ["", "yes?", "हाँ?", "to me", "the task", "yes but wait", "no", "can you"])
def test_these_are_not_even_nearly_a_yes(text):
    """Asking back, scraps of small talk, and doubts."""
    assert not nearly_yes(text)
