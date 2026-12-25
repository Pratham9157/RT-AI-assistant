"""What every AI provider must offer, so the agent loop can swap one for another.

Why this exists: Claude Code is a program and the others are web services, but the agent loop
should not care. Each one takes the same conversation and gives back the same kind of Reply.

A conversation is a list of messages in the OpenAI chat format, because three of the five
providers accept it unchanged.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from rt.tools.registry import Tool

# The names shown to the user. The keys are the names used in the settings.
LABELS = {
    "claude_code": "Claude Code",
    "gemini": "Gemini",
    "groq": "Groq",
    "xai": "Grok",
    "ollama": "Ollama",
}


@dataclass(frozen=True)
class Call:
    """One action the AI asks for. The safety gate decides whether it runs."""

    name: str
    args: Any  # Normally a dict. A broken value is kept as it is, so the gate can refuse it.
    extra: dict[str, Any] | None = None  # Data Gemini wants back with the call. See chat_api.py.


@dataclass(frozen=True)
class Reply:
    """What the AI answered: words, requested actions, or both."""

    text: str
    calls: list[Call]
    # True when the AI says these actions finish the request and nobody needs to read their results.
    # The loop can then use the text at once, instead of asking again just to hear "done".
    complete: bool = False


class ProviderFailed(Exception):
    """This provider could not answer, so the next one should try.

    The message completes a sentence that starts with the provider's name, and the user sees it.
    Always write it in our own words: a provider's error text can repeat part of the API key.
    """


class AI(Protocol):
    """What the agent loop needs from a provider."""

    async def ready(self) -> bool:
        """Say whether the user has set this provider up."""

    async def ask(self, system: str, messages: list[dict[str, Any]], tools: list[Tool]) -> Reply:
        """Continue the conversation, or raise ProviderFailed."""

    async def look(self, system: str, question: str, picture: bytes) -> str:
        """Answer one question about a PNG or JPEG picture, or raise ProviderFailed."""


def picture_type(picture: bytes) -> str:
    """Tell a PNG from a JPEG by its first bytes, because AI services want to know which it is."""
    return "image/png" if picture.startswith(b"\x89PNG") else "image/jpeg"


def explain_status(status: int) -> str:
    """Turn an HTTP error number into words the user can act on."""
    if status in (401, 403):
        return "did not accept the API key or sign-in"
    if status == 429:
        return "has reached its usage limit"
    if status >= 500:
        return f"is having problems (error {status})"
    return f"refused the request (error {status})"
