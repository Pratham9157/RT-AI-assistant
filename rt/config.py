"""RT's settings and API keys.

Why they are kept apart: settings are ordinary preferences in a file the user can read. API
keys are secrets, so they go in Windows Credential Manager and never in a file.
"""

import os
import time
from pathlib import Path
from typing import Annotated, Literal

import keyring
from pydantic import BaseModel, Field, StringConstraints, ValidationError

ProviderName = Literal["claude_code", "gemini", "groq", "xai", "ollama"]

# Outside the project folder, so personal settings cannot be published to GitHub by accident.
SETTINGS_FILE = Path(os.environ.get("APPDATA", Path.home())) / "RT" / "settings.json"
# A wake word typed or named by the user, without spaces around it.
WakeWord = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
KEYRING_SERVICE = "RT assistant"  # The name shown in Windows Credential Manager.


class Routine(BaseModel):
    """Several things the user wants with one short phrase, such as "good night".

    Only the user can write these, in the window. The AI has no action for it, because a routine
    is a standing order. Its steps pass the safety gate like any other request.
    """

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    steps: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class Settings(BaseModel):
    """The user's preferences, with the defaults for a new user."""

    # The order in which AI providers are tried.
    provider_order: list[ProviderName] = ["claude_code", "gemini", "groq", "xai", "ollama"]
    # Off by default. See docs/decisions/002-ai-providers-and-claude.md.
    claude_code_enabled: bool = False
    # Off by default, so RT never opens the microphone until the user chooses to. The microphone
    # button works either way, because pressing it is a clear choice.
    wake_word_enabled: bool = False
    wake_words: list[WakeWord] = Field(default=["RT"], max_length=10)
    # Spoken replies use Microsoft's online voices, so their text leaves this PC. Turning this off
    # keeps replies on the screen only.
    voice_replies: bool = True
    # Which of the two voices speaks. Both exist in all three languages.
    voice: Literal["female", "male"] = "female"
    # The language to expect when listening. "auto" works it out from the speech.
    language: Literal["auto", "hi", "gu", "en"] = "auto"
    # Every request takes these along, so there cannot be many.
    routines: list[Routine] = Field(default=[], max_length=10)
    # Off by default. When it is on, RT may send a picture of one window to the AI, for windows that
    # cannot be read as text. A picture can show more than the user thinks of.
    pictures_enabled: bool = False
    # Off by default. Reminders only ring while RT is open, so some users want it to open by itself.
    start_with_windows: bool = False


def load_settings(path: Path = SETTINGS_FILE) -> Settings:
    """Read the settings, using defaults if there is no file or it is damaged."""
    try:
        return Settings.model_validate_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (ValidationError, UnicodeDecodeError):
        # Keep the damaged file so the user can recover it, and let RT start normally.
        path.replace(path.with_suffix(".broken.json"))
        return Settings()


def save_settings(settings: Settings, path: Path = SETTINGS_FILE) -> None:
    """Save the settings."""
    replace_file(path, settings.model_dump_json(indent=2))


def replace_file(path: Path, text: str) -> None:
    """Write a file without risking the old one. The notebook uses this too."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write a second file and swap it in, so a crash halfway cannot leave a half-written file.
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    # Another program, such as a virus scanner, can hold a new file for a moment. Windows then refuses
    # the swap. In a test that happened to 9 of 600 quick saves, and all worked within 31 ms.
    for wait in (0.02, 0.05, 0.1, 0.2):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            time.sleep(wait)
    temporary.replace(path)


def get_key(provider: ProviderName) -> str | None:
    """Return the saved API key for a provider, or None."""
    return keyring.get_password(KEYRING_SERVICE, provider)


def set_key(provider: ProviderName, key: str) -> None:
    """Save an API key in Windows Credential Manager. An empty key removes the saved one."""
    if key:
        keyring.set_password(KEYRING_SERVICE, provider, key)
    elif get_key(provider):
        keyring.delete_password(KEYRING_SERVICE, provider)
