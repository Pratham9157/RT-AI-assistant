"""The answer for a task that RT cannot do: a plain "I cannot do this", and the reason.

Why this is code and not only an instruction: an AI likes to sound helpful. It can hide a "no" in friendly
words, forget the reason, or say "done" after RT refused an action. So the AI only fills in what it
cannot do and why, and the sentence itself is always written here.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from rt.language import language_of
from rt.tools.registry import Risk, Tool

# None of them says whether RT is male or female, because the user chooses the voice.
SENTENCE = {
    "en": "I cannot do this: {}. The reason: {}.",
    "hi": "यह काम मुझसे नहीं हो सकता: {}। कारण: {}।",
    "gu": "આ કામ મારાથી થઈ શકે તેમ નથી: {}. કારણ: {}.",
}
# For when the AI says nothing about an action that was not allowed. RT cannot know whether the AI then
# found a proper other way, so this only says what is certainly true.
ONE_THING = {
    "en": "One thing could not be done: {}. The reason: {}.",
    "hi": "एक काम नहीं हो सका: {}। कारण: {}।",
    "gu": "એક કામ થઈ શક્યું નહીં: {}. કારણ: {}.",
}


class CannotDo(BaseModel):
    """What the AI fills in. Neither part may be empty, so there is always a reason."""

    model_config = ConfigDict(extra="forbid")

    task: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


# The AIs see it like an action, because that is the one form of answer that all of them can fill in. It is
# not in TOOLS, so the list of what RT can do stays true, and the safety gate can never run it.
CANNOT_DO = Tool(
    name="cannot_do",
    description=(
        "Tell the user that RT cannot do a task, or a part of it. RT says it in a full sentence, so your "
        "reply must not mention it. task: what cannot be done, in a few words. reason: the true reason in "
        "one or two sentences, and what the user can do instead if there is something. Both in the user's "
        "language, without names of actions."
    ),
    risk=Risk.SAFE,
    untrusted_output=False,
    arguments=CannotDo,
    run=None,  # The agent loop handles it, see Brain._act.
)


def cannot(task: str, reason: str) -> str:
    """Write the sentence that the user sees and hears, in the language that the AI used."""
    return _fill(SENTENCE[language_of(task + reason)], task, reason)


def not_allowed(action: str, reason: str, answer: str) -> str:
    """Write what the AI left out of its answer. The reason is in English, like all of RT's own errors."""
    return _fill(ONE_THING[language_of(answer)], action.replace("_", " "), reason)


def _fill(sentence: str, *parts: str) -> str:
    """Put the parts in, without a second full stop."""
    return sentence.format(*(part.strip().rstrip(".।!") for part in parts))
