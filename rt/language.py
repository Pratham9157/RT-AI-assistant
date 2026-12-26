"""Tells Hindi, Gujarati and English apart by their letters.

Why its own file: RT's fixed sentences, in app.py and brain/cannot.py, need the language of the user.
"""


def language_of(text: str) -> str:
    """Tell the language from the script, so RT uses the user's language."""
    if any("\u0a80" <= c <= "\u0aff" for c in text):
        return "gu"
    return "hi" if any("\u0900" <= c <= "\u097f" for c in text) else "en"
