"""Tells Hindi, Gujarati and English apart by their letters, and knows the words that switch RT.

Why its own file: RT's fixed sentences, in app.py and brain/cannot.py, need the language of the user. Both
the listener and app.py need the switching words.
"""

import re
import unicodedata

# Speech to text sometimes writes two vowel signs or two nasal dots on one letter, as in "हांं". One is right.
_TWICE = re.compile(
    "([\u0901-\u0903])[\u0901-\u0903]+|([\u093e-\u094c])[\u093e-\u094c]+"
    "|([\u0a81-\u0a83])[\u0a81-\u0a83]+|([\u0abe-\u0acc])[\u0abe-\u0acc]+"
)

# Said after the wake word, these begin and end an open conversation: "RT on" and "RT off". RT writes down
# what it hears, so the same word can arrive in any of the three scripts, or misspelt.
ON = {
    "on", "start listening", "keep listening",
    "ऑन", "ओन", "ओंन", "आन", "चालू", "शुरू", "चालू हो जाओ", "शुरू हो जाओ",
    "ઓન", "ઑન", "ઓંન", "આન", "ચાલુ", "શરૂ", "ચાલુ થા", "ચાલુ થાઓ",
}  # fmt: skip
OFF = {
    "off", "of", "stop listening",
    "ऑफ", "ओफ", "आफ", "बंद", "बन्द", "बंद हो जाओ",
    "ઓફ", "ઑફ", "આફ", "બંધ", "બંદ", "બંધ થા", "બંધ થાઓ",
}  # fmt: skip
# These stop what RT is doing at once, without asking an AI.
STOP = {
    "stop", "stop it", "cancel", "be quiet",
    "स्टॉप", "रुको", "रुक जाओ", "रुकिए", "बस", "बस करो", "चुप", "चुप रहो",
    "સ્ટોપ", "રોકો", "રોકાઈ જા", "રોકાઈ જાઓ", "ઊભા રહો", "બસ", "બસ કર", "બસ કરો", "ચૂપ", "ચૂપ રહો",
}  # fmt: skip


def language_of(text: str) -> str:
    """Tell the language from the script, so RT uses the user's language."""
    if any("\u0a80" <= c <= "\u0aff" for c in text):
        return "gu"
    return "hi" if any("\u0900" <= c <= "\u097f" for c in text) else "en"


def plain(text: str) -> str:
    """Lowercase text and drop punctuation, so "Yes!" and "yes" match.

    Punctuation is removed by Unicode category, because the usual regex approach also deletes
    Hindi and Gujarati vowel signs. NFC makes letters typed in different ways compare equal. The dot
    below a letter and the two signs for a nasal sound are written in more than one way too, as in हाँ and हां.
    """
    text = unicodedata.normalize("NFD", text).replace("\u093c", "").replace("\u0abc", "")
    text = unicodedata.normalize("NFC", text).lower().replace("’", "'")
    text = text.replace("\u0901", "\u0902").replace("\u0a81", "\u0a82")
    text = _TWICE.sub(lambda found: found[0][0], text)
    kept = "".join(c if c == "'" or unicodedata.category(c)[0] not in "PS" else " " for c in text)
    return " ".join(kept.split())


def one_of(text: str, words: set[str]) -> bool:
    """Say whether the whole text is one of some words. Speech to text can lose a space, as in "yesdo it"."""
    return bool(text) and plain(text).replace(" ", "") in {plain(word).replace(" ", "") for word in words}


def on_or_off(text: str) -> bool | None:
    """Return True for "on", False for "off", and None if the text is anything else."""
    return True if one_of(text, ON) else False if one_of(text, OFF) else None


def is_stop(text: str) -> bool:
    """Say whether the user only wants RT to stop."""
    return one_of(text, STOP)
