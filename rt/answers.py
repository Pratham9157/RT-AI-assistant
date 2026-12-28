"""Understands a spoken yes or no to a permission.

Why fixed words decide this and never an AI: so no AI, and no web page that tricks one, can decide that the
user agreed. rt/app.py asks the questions, and rt/safety.py waits for the answer.

    "yes, do it", "I give you permission, do this task", "હા, કરી દો"  -> yes
    "yes, close it"          -> yes, if RT has asked whether it may close something
    "હા, વગાડ", "हाँ, खोल दो" -> yes, because people name what they want instead of saying "do it"
    "yes", "હા", "okay"      -> nearly. Enough for something harmless. Before something dangerous RT asks
                                "Really?", and one more yes is enough. The word alone is common in small talk
                                and songs, and is also heard in noise.
    "no", "ના", "stop"       -> no
    "no, take the other one" -> no, and the AI is told what the user wants instead
    "yes but wait"           -> none of these, so nothing happens

RT writes down each sound in all three languages, because short words sound alike. To its English ear a Hindi
or Gujarati "yes" sounds like "How", so "હા, કરી દે" also arrives as "How c they they?". That nonsense must not
spoil the right one, so each way to write it is judged by itself.
"""

from rt.language import one_of, plain

# A sentence is a yes if it has only words from AGREE, and at least one part from DOES. The words that change
# nothing, such as "brother" and "quickly", are here too.
AGREE = """
    yes yeah yep yup ok okay sure alright right fine please rt go ahead do it this that the my have now
    for me i you your can may to just so and then with task work job allow allowed give giving given
    permission approve approved granted grant proceed continue confirm confirmed absolutely definitely
    of course bro buddy man now quickly then go for ya yah right really
    भाई यार अच्छा अच्छे सच में पक्का अब जल्दी तो होने चलेगा बिलकुल ऑल राइट फॉर कंटिन्यू रहे रहा रही
    ભાઈ યાર બરાબર પાક્કું પાકું પાક્કુ સાચે સાચું ખરેખર હવે જલ્દી જલદી તો થવા દેજે દેજો દેને देने करी अ हैड અ હેડ કરને ચાલે ફોર કન્ટિન્યુ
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
    "approved", "granted", "confirm", "confirmed",
    "कर दो", "कर दे", "कर दें", "कर दीजिए", "कर दीजिये", "कर लो", "कर ले", "कर लीजिए", "करी देने", "आगे बढ़ो",
    "आगे बढ़िए", "इजाज़त", "अनुमति", "परमिशन", "मंज़ूरी", "मंज़ूर", "अलाउ", "डू इट", "गो अहेड", "गो अ हैड",
    "કરી દો", "કરી દે", "કરી દ્યો", "કરી દેને", "કરી દેજે", "કરી દેજો", "કરી લો", "કરી લે", "કરી નાખ", "કરી નાખો",
    "આગળ વધો", "આગળ વધ", "મંજૂરી", "મંજૂર", "પરમિશન", "પરવાનગી", "રજા", "એલાઉ", "ડુ ઇટ", "ડૂ ઇટ", "ગો અહેડ",
    "ગો અ હેડ",
    "kar do", "kari do", "kari nakho", "kar dijiye",
}  # fmt: skip
# People also say these to somebody else, as in "hurry up" (जल्दी करो). So they are enough only with a "yes" in
# the same sentence, and alone they are nearly a yes. The words of the action are treated alike.
VERBS = {
    "go", "go for it", "proceed", "continue", "kar", "karo",
    "कर", "करो", "करने", "करिए", "कीजिए", "कीजिये", "जल्दी कर", "होने दो", "होने दे", "गो फॉर इट", "कंटिन्यू",
    "કર", "કરો", "કરજો", "કરને", "જલ્દી કર", "થવા દે", "થવા દો", "ગો ફોર ઇટ", "કન્ટિન્યુ",
}  # fmt: skip
# Without a question mark these still ask for something, or tell what somebody has to do.
ASKS = {"can you", "can i", "may i", "do i", "have to", "i can", "i do it"}
# The "yes" in a sentence.
NEARLY = """
    yes yeah yep yup ya yah ok okay sure alright fine please absolutely definitely course can may
    हाँ हा जी ठीक बिल्कुल बिलकुल ज़रूर यस ओके सकते सकती सकता पक्का चलेगा haan han ha ji theek
    હા હાં જી ઠીક સારું બિલકુલ ચોક્કસ જરૂર ચાલશે ચાલે યસ ઓકે શકો શકે પાક્કું પાકું પાક્કુ બરાબર
""".split()
# A no may be short, because stopping by mistake is harmless.
NO = {
    "no", "nope", "nah", "stop", "cancel", "don't", "dont", "do not", "no don't", "no dont", "no no",
    "no thanks",
    "नहीं", "नही", "ना", "न", "मत करो", "नहीं मत करो", "नहीं नहीं", "रुको", "रहने दो", "नो", "स्टॉप", "कैंसल",
    "nahi", "nahin", "जाने दो", "जाने दे", "रहने दे", "छोड़ो", "छोड़ दो", "छोड़ दे", "मत कर", "अभी नहीं", "बाद में",
    "not now", "later", "leave it", "forget it", "skip it",
    "જવા દે", "જવા દો", "રહેવા દે", "છોડ", "છોડો", "છોડી દે", "છોડી દો", "ના કર", "ન કર", "હમણાં નહીં", "પછી",
    "ના", "ન", "નહીં", "નહિ", "ના ના", "ના કરો", "ન કરો", "ના નહીં", "રહેવા દો", "ઊભા રહો", "નો", "સ્ટોપ", "કેન્સલ",
}  # fmt: skip
# One of these at the beginning makes a longer sentence a no: "no, take the other one".
BEGINS_NO = {"no", "nope", "nah", "stop", "cancel", "ના"}
# The same, anywhere in it.
SAYS_NO = {"don't", "dont", "not", "never", "नहीं", "नही", "मत", "મત", "નહીં", "નહિ", "નથી"}
# These have a "no" in them, and mean the opposite.
NO_PROBLEM = {
    "no problem", "no issue", "no worries", "why not", "i don't mind", "i dont mind",
    "क्यों नहीं", "क्यों नही", "કેમ નહીં", "કેમ નહિ", "શા માટે નહીં", "कोई बात नहीं", "कोई दिक्कत नहीं", "कोई प्रॉब्लम नहीं",
    "કોઈ વાંધો નહીં", "કોઈ વાંધો નહિ", "કોઈ વાંધો નથી", "વાંધો નહીં", "વાંધો નહિ", "વાંધો નથી", "કોઈ પ્રોબ્લેમ નથી",
}  # fmt: skip

# The same words in the simple form in which they are compared.
_AGREE, _DOES, _VERBS, _ASKS, _NEARLY, _BEGINS_NO, _SAYS_NO, _NO_PROBLEM = (
    {plain(word) for word in words}
    for words in (AGREE, DOES, VERBS, ASKS, NEARLY, BEGINS_NO, SAYS_NO, NO_PROBLEM)
)
# Speech to text can lose the spaces, as in "yesdo it". One word alone, such as "allow", is not enough.
_JOINED = {does for does in DOES if " " in does} | {
    f"{yes} {does}" for yes in ("yes", "हाँ", "હા") for does in DOES | VERBS
}


# "हो जाने दो" lets it happen, but "जाने दो" alone means "leave it". And the "ना" of "कर दो ना" is no "no".
_SIMPLER = {plain(a): plain(b) for a, b in {
    "हो जाने": "होने", "सही है": "ठीक है", "कर दो ना": "कर दो", "कर दे ना": "कर दे", "करो ना": "करो",
}.items()}  # fmt: skip


def _simple(text: str) -> str:
    """Write a sentence in its simple form, between two spaces, and without a "no problem"."""
    text = f" {plain(text)} "
    for words, simpler in _SIMPLER.items():
        text = text.replace(f" {words} ", f" {simpler} ")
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
    does = doing | _VERBS
    return (_AGREE | does).issuperset(words) and _has(text, does) and _has(text, _NEARLY)


def _refuses(text: str) -> bool:
    """Say whether a longer sentence says no."""
    words = _simple(text).split()
    return bool(words) and (words[0] in _BEGINS_NO or not _SAYS_NO.isdisjoint(words))


def _is_question(text: str, doing: set[str]) -> bool:
    """Say whether the user asks something like "do it?" themselves. Then it is no yes in any language."""
    return "?" in text and (_agrees(text, doing) or _AGREE.issuperset(_simple(text).split()))


def _others(texts: tuple[str, ...], doing: set[str]) -> list[str]:
    """List the less likely ways to write what the user said that can still be a yes."""
    if any(map(_refuses, texts)):
        return []
    # They must be about as long as the likeliest. Otherwise somebody said a longer sentence.
    words = len(texts[0].split())
    return [text for text in texts[1:] if "?" not in text and words <= len(text.split()) + 2]


def yes_or_no(*texts: str, doing: str = "") -> bool | None:
    """Return True for a clear spoken yes, False for a no, and None for anything else.

    texts are the ways in which one sound can be written, likeliest first. A short no counts in any of them.
    A yes needs more, because an unlikely one can turn other words into it. doing holds the words of the
    action that RT asks about, such as "close".
    """
    does = set(plain(doing).split()) - _BEGINS_NO - _SAYS_NO
    if any(one_of(text, NO) for text in texts):
        return False
    if any(_is_question(text, does) for text in texts):
        return None
    if "?" not in texts[0] and _agrees(texts[0], does):
        return True
    if _refuses(texts[0]):
        return False
    # If the likeliest one is a question in English, it may be a real one. Then it is only nearly a yes.
    if "?" not in texts[0] and any(_agrees(text, does) for text in _others(texts, does)):
        return True
    return None


def nearly_yes(*texts: str, doing: str = "") -> bool:
    """Say whether the user agrees in a way that may need a second yes, such as "yes" or "okay, you can"."""
    does = set(plain(doing).split()) - _BEGINS_NO - _SAYS_NO
    # A question that is less likely may be nonsense: "કરી દો" also sounds like "Can you do?".
    if _is_question(texts[0], does):
        return False
    likeliest = [] if "?" in texts[0] else [texts[0]]
    return any(
        _agrees(text, does)
        or (
            (_AGREE | does).issuperset((words := _simple(text)).split())
            and _has(words, _NEARLY | _VERBS | does)
            and not _has(words, _ASKS)
        )
        for text in [*likeliest, *_others(texts, does)]
    )


def more_than_no(text: str) -> str:
    """Return what the user said if it was more than "no", as in "no, take the other one"."""
    return "" if one_of(text, NO) else text
