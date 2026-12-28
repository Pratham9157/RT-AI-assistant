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
        # What RT's ears really wrote down for a clear yes. In version 0.5 the "?" of the English nonsense
        # spoiled it, so only an English yes worked.
        (("હા કરી દે", "हाँ करी दे", "How c they they?"), True),
        (("हाँ कर दो", "હા કર દો", "How c they do?"), True),
        (("હા કર દ", "हांँ कर दे", "Haw got it be."), True),
        (("How cool they", "हा खोली दे", "હા કરી દે"), True),
        # The likeliest one could be a real question, so this is only nearly a yes.
        (("How hard are they?", "हा हा करी दे", "હા હા કરી દે"), None),
        (("हाँ कर दो", "yes, do it?"), None),
        (("હા કરી દે", "मत कर दे"), True),
        (("Ha curry they", "મત હા કરી દે", "हाँ कर दे"), None),
    ],
)
def test_a_yes_in_several_ways(texts, answer):
    """RT writes one sound in up to three languages. A no counts in any of them, and a yes needs more."""
    assert yes_or_no(*texts) is answer


def test_a_question_that_only_the_english_ear_heard_is_nearly_a_yes():
    """A clear "કરી દો" also came as "Can you do?". RT asks once more, because it could be that question."""
    assert yes_or_no("કરી દો", "करी दो", "Can you do?") is None and nearly_yes(
        "કરી દો", "करी दो", "Can you do?"
    )
    assert not nearly_yes("Can you do?", "કરી દો", "करी दो")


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


GOING = "open play start run खोल खोलो बजा चला चालू ખોલ ખોલી વગાડ વગાડી ચાલુ ચલાવી"


@pytest.mark.parametrize(
    "text",
    """હા કર|હા કરી દે|કરી નાખ|હા ભાઈ કરી દે|ઓકે કરી દે|હા થવા દે|હા આગળ વધ|કરી દે ને|હા જલ્દી કરી દે|હા તો કર|હા કરો|
    હા ખોલી દે|હા વગાડ|હા ચાલુ કર|હા ચલાવી દે|हाँ कर|हाँ करो|कर दे|हाँ भाई कर दो|हाँ बजा दो|हाँ खोलो|हाँ चालू करो|
    हाँ होने दो|हाँ हो जाने दो|हाँ यार कर दे|कर दो ना|ठीक है कर दो|हाँ जल्दी कर दो|yes open it|yeah go for it|
    yes bro do it""".split("|"),
)
def test_how_people_really_say_yes(text):
    """They say "yes, play it" and "do it, brother", and seldom exactly "yes, do it"."""
    assert yes_or_no(text.strip(), doing=GOING) is True


@pytest.mark.parametrize(
    "text",
    "હા|હા હા|હા જી|બરાબર છે|પાક્કું|ચાલશે|હા ચાલશે|हाँ|जी हाँ|हाँ भाई|सही है|पक्का|चलेगा|हाँ क्यों नहीं|yes|sure|ok".split(
        "|"
    ),
)
def test_a_short_yes_is_nearly_one(text):
    """It is enough for something harmless. Before something dangerous RT asks once more."""
    assert yes_or_no(text) is None and nearly_yes(text)


@pytest.mark.parametrize(
    "text",
    "ના કર|જવા દે|રહેવા દે|છોડી દે|હમણાં નહીં|जाने दो|छोड़ दो|रहने दो|मत करो|अभी नहीं|बाद में|not now|"
    "leave it|don't".split("|"),
)
def test_how_people_really_say_no(text):
    """ "जाने दो" and "જવા દે" mean "leave it", although they look like "let it happen"."""
    assert yes_or_no(text, doing=GOING) is False


@pytest.mark.parametrize(
    "text",
    """હા પણ ઊભો રહે|બીજું ગીત વગાડ|હા હું આવું છું|કરી દઉં|हाँ मम्मी आ रहा हूँ|दूसरा गाना चलाओ|हाँ लेकिन रुको|
    play another song|how could they|yes but wait|don't open it|do not play it""".split("|"),
)
def test_other_talk_is_no_yes(text):
    """The words of the action count only together with a yes, and next to nothing else."""
    assert not yes_or_no(text.strip(), doing=GOING) and not nearly_yes(text.strip(), doing=GOING)


@pytest.mark.parametrize(
    "text",
    "खोल दो|open it|जल्दी करो|काम करो|होने दो|"
    "ચાલો જલ્દી કરો|થવા દો|go for it|continue with the work|delete it".split("|"),
)
def test_words_that_people_also_say_to_others_are_only_nearly_a_yes(text):
    """As in "hurry up". Before something dangerous RT then asks "Really?"."""
    does = f"delete {GOING}"
    assert yes_or_no(text, doing=does) is None and nearly_yes(text, doing=does)
    yes = "હા " if text > "\u0a80" else "हाँ " if text > "\u0900" else "yes "
    assert yes_or_no(yes + text, doing=does) is True


@pytest.mark.parametrize("text", ["I can do it", "yes I can do it now", "I do it"])
def test_who_does_it_themselves_does_not_agree(text):
    """RT must not do it then."""
    assert yes_or_no(text) is None and not nearly_yes(text)


def test_the_name_of_a_button_cannot_turn_a_no_into_a_yes():
    """RT also accepts the words on the button. One called "Don't save" must not change what no means."""
    assert yes_or_no("okay, don't", doing="don't save") is False
    assert not yes_or_no("don't do it", doing="don't save") and not nearly_yes(
        "don't do it", doing="don't save"
    )
    assert not yes_or_no("no do it not", doing="no not")
