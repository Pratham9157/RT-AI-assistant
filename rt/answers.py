"""Understands a spoken yes or no to a permission.

Why fixed words decide this and never an AI: so no AI, and no web page that tricks one, can decide that the
user agreed. rt/app.py asks the questions, and rt/safety.py waits for the answer.

    "yes, do it", "I give you permission, do this task", "હા, કરી દો"  -> yes
    "yes, close it"          -> yes, if RT has asked whether it may close something
    "yes", "હા", "okay"      -> nearly. RT asks "Really?", and one more yes is enough. Alone it is too little,
                                because it is common in small talk and songs, and is also heard in noise.
    "no", "ના", "stop"       -> no
    "no, take the other one" -> no, and the AI is told what the user wants instead
    "yes but wait"           -> none of these, so nothing happens
"""

from rt.language import one_of, plain

# A sentence is a yes if it has only words from AGREE, and at least one part from DOES.
AGREE = """
    yes yeah yep yup ok okay sure alright right fine please rt go ahead do it this that the my have now
    for me i you your can may to just so and then with task work job allow allowed give giving given
    permission approve approved granted grant proceed continue confirm confirmed absolutely definitely
    of course हाँ हा जी ठीक है हैं बिल्कुल ज़रूर कर दो दे दें दीजिए दीजिये करो कीजिए कीजिये करिए यह ये
    वह वो इसे उसे आगे बढ़ो लो ले लें लीजिए बढ़िए चलो अभी प्लीज़ मैं मेरी मेरा तुम तुम्हें तुमको आप आपको
    तू तुझे इजाज़त अनुमति परमिशन मंज़ूरी मंज़ूर अलाउ देता देती हूँ सकते सकती सकता हो काम टास्क तरफ से की
    का के को लिए यस ओके डू इट गो अहेड લો લે હા હાં જી ઠીક છે છો સારું બિલકુલ ચોક્કસ જરૂર કરી દો દે દ્યો
    કર કરો કરજો નાખ નાખો આ એ તે આને એને આગળ વધ વધો ચાલ ચાલો ચાલશે હમણાં પ્લીઝ હું મારી મારા તું તને તમે
    તમને મંજૂરી મંજૂર પરમિશન પરવાનગી રજા એલાઉ આપું આપી છું શકો શકે કામ ટાસ્ક ની નું નો ને માટે કરવાની યસ
    ઓકે ડુ ડૂ ઇટ ગો અહેડ haan han ha ji theek hai kar do karo de dijiye kijiye kari nakho chhe
""".split()
DOES = {
    "do it", "do this", "do that", "do the", "do my", "go ahead", "allow", "allowed", "permission", "approve",
    "approved", "granted", "proceed", "continue", "confirm", "confirmed",
    "कर लो", "कर ले", "कर लीजिए",
    "कर दो", "कर दे", "कर दें", "करो", "कर दीजिए", "कर दीजिये", "कीजिए", "कीजिये", "करिए", "आगे बढ़ो", "आगे बढ़िए",
    "इजाज़त", "अनुमति", "परमिशन", "मंज़ूरी", "मंज़ूर", "अलाउ", "डू इट", "गो अहेड",
    "કરી લો", "કરી લે",
    "કરી દો", "કરી દે", "કરી દ્યો", "કરો", "કરજો", "કરી નાખ", "કરી નાખો", "આગળ વધો", "આગળ વધ", "મંજૂરી", "મંજૂર",
    "પરમિશન", "પરવાનગી", "રજા", "એલાઉ", "ડુ ઇટ", "ડૂ ઇટ", "ગો અહેડ",
    "kar do", "karo", "kari do", "kari nakho", "kar dijiye",
}  # fmt: skip
# Without a question mark these still ask for something, or tell what the user has to do.
ASKS = {"can you", "can i", "may i", "do i", "have to"}
# One of these must be in a sentence that is nearly a yes.
NEARLY = """
    yes yeah yep yup ok okay sure alright fine please absolutely definitely course can may
    हाँ हा जी ठीक बिल्कुल ज़रूर यस ओके सकते सकती सकता haan han ha ji theek
    હા હાં જી ઠીક સારું બિલકુલ ચોક્કસ જરૂર ચાલશે યસ ઓકે શકો શકે
""".split()
# A no may be short, because stopping by mistake is harmless.
NO = {
    "no", "nope", "nah", "stop", "cancel", "don't", "dont", "do not", "no don't", "no dont", "no no",
    "no thanks",
    "नहीं", "नही", "ना", "न", "मत करो", "नहीं मत करो", "नहीं नहीं", "रुको", "रहने दो", "नो", "स्टॉप", "कैंसल",
    "nahi", "nahin",
    "ના", "ન", "નહીં", "નહિ", "ના ના", "ના કરો", "ન કરો", "ના નહીં", "રહેવા દો", "ઊભા રહો", "નો", "સ્ટોપ", "કેન્સલ",
}  # fmt: skip
# One of these at the beginning makes a longer sentence a no: "no, take the other one".
BEGINS_NO = {"no", "nope", "nah", "stop", "cancel", "ના"}
# The same, anywhere in it.
SAYS_NO = {"don't", "dont", "not", "never", "नहीं", "नही", "मत", "નહીં", "નહિ", "નથી"}
# These have a "no" in them, and mean the opposite.
NO_PROBLEM = {
    "no problem", "no issue", "no worries", "why not", "i don't mind", "i dont mind",
    "क्यों नहीं", "क्यों नही", "કેમ નહીં", "કેમ નહિ", "શા માટે નહીં", "कोई बात नहीं", "कोई दिक्कत नहीं", "कोई प्रॉब्लम नहीं",
    "કોઈ વાંધો નહીં", "કોઈ વાંધો નહિ", "કોઈ વાંધો નથી", "વાંધો નહીં", "વાંધો નહિ", "વાંધો નથી", "કોઈ પ્રોબ્લેમ નથી",
}  # fmt: skip

# The same words in the simple form in which they are compared.
_AGREE, _DOES, _ASKS, _NEARLY, _BEGINS_NO, _SAYS_NO, _NO_PROBLEM = (
    {plain(word) for word in words} for words in (AGREE, DOES, ASKS, NEARLY, BEGINS_NO, SAYS_NO, NO_PROBLEM)
)
# Speech to text can lose the spaces, as in "yesdo it". One word alone, such as "allow", is not enough.
_JOINED = {does for does in DOES if " " in does} | {
    f"{yes} {does}" for yes in ("yes", "हाँ", "હા") for does in DOES
}


def _simple(text: str) -> str:
    """Write a sentence in its simple form, between two spaces, and without a "no problem"."""
    text = f" {plain(text)} "
    for words in sorted(_NO_PROBLEM, key=len, reverse=True):  # The longest first.
        text = text.replace(f" {words} ", " ")
    return text


def _has(text: str, parts: set[str]) -> bool:
    """Say whether a simple sentence has one of these parts in it, as whole words."""
    return any(f" {part} " in text for part in parts)


def _agrees(text: str, doing: set[str]) -> bool:
    """Say whether a sentence says that the user agrees, and nothing else. doing: words of the action."""
    if one_of(text, _JOINED):
        return True
    text = _simple(text)
    words = text.split()
    if len(words) < 2 or _has(text, _ASKS):
        return False
    if _AGREE.issuperset(words) and _has(text, _DOES):
        return True
    # "Yes, close it." Without the "yes", it could be a new order for something else.
    return (_AGREE | doing).issuperset(words) and _has(text, doing) and _has(text, _NEARLY)


def _refuses(text: str) -> bool:
    """Say whether a longer sentence says no."""
    words = _simple(text).split()
    return bool(words) and (words[0] in _BEGINS_NO or not _SAYS_NO.isdisjoint(words))


def yes_or_no(*texts: str, doing: str = "") -> bool | None:
    """Return True for a clear spoken yes, False for a no, and None for anything else.

    texts are the ways in which one sound can be written, likeliest first. A short no counts in any of them.
    A yes needs more, because an unlikely one can turn other words into it. doing holds the words of the
    action that RT asks about, such as "close".
    """
    does = set(plain(doing).split())
    if any(one_of(text, NO) for text in texts):
        return False
    # With a question mark somebody is asking, not agreeing. Only one language may have noticed that.
    asks = any("?" in text for text in texts)
    if _agrees(texts[0], does) and not asks:
        return True
    if _refuses(texts[0]):
        return False
    # The likeliest text must be about as short. Otherwise somebody said a longer sentence.
    words = len(texts[0].split())
    if not asks and any(_agrees(text, does) and words <= len(text.split()) + 1 for text in texts):
        return True
    return None


def nearly_yes(*texts: str) -> bool:
    """Say whether the user agrees in a way that needs a second yes, such as "yes" or "okay, you can"."""
    if any("?" in text for text in texts):
        return False
    simple = map(_simple, texts)
    return any(
        _AGREE.issuperset(text.split()) and _has(text, _NEARLY) and not _has(text, _ASKS) for text in simple
    )


def more_than_no(text: str) -> str:
    """Return what the user said if it was more than "no", as in "no, take the other one"."""
    return "" if one_of(text, NO) else text
