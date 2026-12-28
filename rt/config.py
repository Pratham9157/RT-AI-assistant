"""RT's settings and API keys.

Why they are kept apart: settings are ordinary preferences in a file the user can read. API
keys are secrets, so they go in Windows Credential Manager and never in a file.

Two helpers live here because the notebook needs them too: one_line() refuses text with hidden
characters, and replace_file() saves a file so that it is never half written.
"""

import os
import re
import time
from pathlib import Path
from typing import Annotated, Literal

import keyring
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, ValidationError, field_validator

ProviderName = Literal["claude_code", "gemini", "groq", "xai", "ollama"]
KeyOwner = Literal[
    ProviderName, "sarvam"
]  # Services that can have a saved key. Sarvam only gives RT a voice.
SarvamVoice = Literal["priya", "ritu", "shubh", "ratan"]
VoiceName = Literal["ava", "emma", "andrew", "brian", "swara", "madhur", SarvamVoice]
# Hindi and Gujarati verbs differ for women and men, so RT's words must fit its voice. See prompt.py.
MALE_VOICES = {"andrew", "brian", "madhur", "shubh", "ratan"}

# Outside the project folder, so personal settings cannot be published to GitHub by accident.
SETTINGS_FILE = Path(os.environ.get("APPDATA", Path.home())) / "RT" / "settings.json"
# A wake word typed or named by the user, without spaces around it.
WakeWord = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
KEYRING_SERVICE = "RT assistant"  # The name shown in Windows Credential Manager.


# Characters that nobody can see, although Python calls them printable: fillers, and marks that only
# choose the shape of the letter before them. Many emoji need one U+FE0F, so only a row of them counts.
UNSEEN = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\uffa0\ufe00-\ufe0e\U000e0100-\U000e01ef]"
    "|[\u200c\u200d\ufe0f]{3}"
)


def one_line(text: str) -> str:
    """Accept only text that the user can see completely. Settings, notes and actions all use this.

    Line breaks and tabs act like a key press in many apps. Other invisible characters could hide an
    order for the AI in a harmless sentence, for example one that was copied from a website.
    """
    # Hindi and Gujarati spelling needs two invisible letters that Python calls unprintable.
    if UNSEEN.search(text) or not text.replace("\u200c", "").replace("\u200d", "").isprintable():
        raise ValueError("Use one line of ordinary text, without hidden characters.")
    return text


def _visible_lines(text: str) -> str:
    """Accept several lines, each of them without anything hidden."""
    for line in text.split("\n"):
        one_line(line)
    return text


class Routine(BaseModel):
    """Several things the user wants with one short phrase, such as "good night".

    Only the user can write these, in the window. The AI has no action for it, because a routine
    is a standing order. Its steps pass the safety gate like any other request.
    """

    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40), AfterValidator(one_line)
    ]
    steps: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=400),
        AfterValidator(_visible_lines),
    ]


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
    # Who speaks. rt/voice/speaker.py says which of Microsoft's voices each name means.
    voice: VoiceName = "ava"
    # The language to expect when listening. "auto" works it out from the speech.
    language: Literal["auto", "hi", "gu", "en"] = "auto"
    # Every request takes these along, so there cannot be many.
    routines: list[Routine] = Field(default=[], max_length=10)
    # Off by default. When it is on, RT may send a picture of a window to an AI, for windows that cannot
    # be read as text. It still asks each time.
    pictures_enabled: bool = False
    # Off by default. When it is on, RT asks only before dangerous actions, and does everything else at once.
    # rt/danger.py says what is dangerous.
    only_ask_if_dangerous: bool = False
    # Off by default. Reminders only ring while RT is open, so some users want it to open by itself.
    start_with_windows: bool = False
    # The colours of the window. ui/src/style.css says what each name looks like.
    colours: Literal["gulal", "peacock", "moonlight"] = "gulal"

    @field_validator("voice", mode="before")
    @classmethod
    def _old_voice(cls, voice: object) -> object:
        """Accept a file from before version 0.4, when there were two voices without a name."""
        return {"female": "ava", "male": "andrew"}.get(voice, voice) if isinstance(voice, str) else voice

    @property
    def voice_is_male(self) -> bool:
        """Say whether RT speaks with the voice of a man."""
        return self.voice in MALE_VOICES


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


def get_key(provider: KeyOwner) -> str | None:
    """Return the saved API key for a service, or None."""
    return keyring.get_password(KEYRING_SERVICE, provider)


def set_key(provider: KeyOwner, key: str) -> None:
    """Save an API key in Windows Credential Manager. An empty key removes the saved one."""
    if key:
        keyring.set_password(KEYRING_SERVICE, provider, key)
    elif get_key(provider):
        keyring.delete_password(KEYRING_SERVICE, provider)
