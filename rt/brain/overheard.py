"""The answer for words that were not meant for RT.

In an open conversation, from "RT on" to "RT off", the microphone hears everything: also the TV, and people
who talk to each other. The AI can tell from the words whether they are for RT, and then RT stays silent.
"""

from pydantic import BaseModel, ConfigDict

from rt.tools.registry import Risk, Tool


class _Nothing(BaseModel):
    """There is nothing to fill in."""

    model_config = ConfigDict(extra="forbid")


# Like CANNOT_DO in cannot.py, the AIs see this as an action, but it is never run. It is only offered in an
# open conversation. After the wake word, or for typed words, RT must always answer.
NOT_FOR_ME = Tool(
    name="not_for_me",
    description=(
        "Stay silent, because these words were not said to RT. Request it alone, without a reply. Use it for "
        "speech from a TV, a video or a song, for people who talk to each other, and for scraps without a "
        "meaning. Never use it for a question or a task that RT can answer or do."
    ),
    risk=Risk.SAFE,
    untrusted_output=False,
    arguments=_Nothing,
    run=None,  # The agent loop handles it, see Brain._work.
)
