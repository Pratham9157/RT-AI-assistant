"""The question RT asks when only the user can decide how to go on.

Examples are two accounts to sign in with, three files with a similar name, or several ways to do something.
The answer comes back into the same request. So the AI still knows what it was doing, takes the next step,
and can ask again. An ordinary reply would end the request, and RT would forget the page it was reading.
"""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from rt.config import one_line
from rt.tools.registry import Risk, Tool


def _short(limit: int) -> StringConstraints:
    """Allow some letters, and nothing empty."""
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=limit)


class AskUser(BaseModel):
    """What the AI fills in. Without choices the user answers in their own words."""

    model_config = ConfigDict(extra="forbid")

    question: Annotated[str, _short(300), AfterValidator(one_line)]
    choices: list[Annotated[str, _short(120), AfterValidator(one_line)]] = Field(default=[], max_length=8)


# Like CANNOT_DO in cannot.py, the AIs see this as an action. It is not in TOOLS, because it does nothing to
# the PC. The answer never counts as permission: risky actions still go through the safety gate.
ASK_USER = Tool(
    name="ask_user",
    description=(
        "Ask the user something in the middle of a task, and get the answer as the result. Use it whenever "
        "more than one account, file, window, person or way fits and the user has not said which, and when a "
        "step needs their guidance. question: one short question in the user's language. choices: the real "
        "options you found, with their exact names, or an empty list if there are none to list. The user can "
        "also answer in their own words. Never ask for a password, PIN or code."
    ),
    risk=Risk.SAFE,
    untrusted_output=False,
    arguments=AskUser,
    run=None,  # The agent loop handles it, see Brain._ask_user.
)
