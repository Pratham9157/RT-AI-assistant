"""The messages exchanged between the Python core and the window.

Why this exists: both sides must agree on the exact shape of every message. This file is the
single definition. ui/src/events.ts mirrors it, so change both together.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, TypeAdapter

from rt.config import KeyOwner, Settings, VoiceName, WakeWord
from rt.notebook import Note, Reminder

# What RT is doing right now. The window shows a different shape for each one.
State = Literal["idle", "listening", "thinking", "acting", "asking", "speaking"]


# ---------- Core -> window ----------


class StateChanged(BaseModel):
    """RT started doing something different."""

    type: Literal["state"] = "state"
    state: State


class Message(BaseModel):
    """A line of conversation, from the user or from RT."""

    type: Literal["message"] = "message"
    role: Literal["user", "rt"]
    text: str
    cannot: bool = False  # True if RT says here that it cannot do something, so the window can mark it.


class Action(BaseModel):
    """Progress of one action. The same id is sent again each time its status changes."""

    type: Literal["action"] = "action"
    id: str
    tool: str
    args: dict[str, Any]
    status: Literal["running", "done", "failed", "denied"]
    result: str = ""


class Approval(BaseModel):
    """RT needs a yes or no. The window must show the tool and args exactly as given."""

    type: Literal["approval"] = "approval"
    id: str
    tool: str
    args: dict[str, Any]
    reason: Literal["risky", "after_untrusted_text", "overheard"]
    # True if a yes also covers the next harmless clicks and typing in the same website or window.
    whole_task: bool = False
    # False if it cannot lose, send, buy or start anything. Then a short "yes" is enough. See rt/danger.py.
    dangerous: bool = True
    # True if only a click counts as a yes. RT may have started a video, and that could say "yes, do it".
    by_click: bool = False
    expires_in: float  # Seconds until silence counts as "no".


class ApprovalClosed(BaseModel):
    """The question was answered or ran out of time, so the window can remove it."""

    type: Literal["approval_closed"] = "approval_closed"
    id: str
    approved: bool


class Choice(BaseModel):
    """RT needs to know how to go on, such as which account to use. This is never a permission."""

    type: Literal["choice"] = "choice"
    id: str
    question: str
    choices: list[str]  # Empty if the user should answer in their own words.
    outside_text: bool  # True if RT has read a page, file or screen, which could make it ask for a secret.
    expires_in: float  # Seconds until RT gives up waiting.


class ChoiceClosed(BaseModel):
    """The user answered or RT stopped waiting, so the window can remove the question."""

    type: Literal["choice_closed"] = "choice_closed"
    id: str


class Level(BaseModel):
    """Loudness of the microphone or RT's voice, from 0 to 1. It makes RT's grains move."""

    type: Literal["level"] = "level"
    value: float


class Provider(BaseModel):
    """Which AI is answering, and why RT switched if it did."""

    type: Literal["provider"] = "provider"
    name: str
    note: str = ""


class Error(BaseModel):
    """Something went wrong that the user should know about."""

    type: Literal["error"] = "error"
    text: str


class SettingsShown(BaseModel):
    """Everything the Settings screen shows. Sent to each new window, and after every change."""

    type: Literal["settings"] = "settings"
    settings: Settings
    # Whether each AI has what it needs: a saved key, an installed Claude Code, or a running Ollama
    # with a model. For Sarvam's voices, whether a key is saved. The keys themselves are never sent.
    ready: dict[KeyOwner, bool]
    recorded_words: list[str]  # Names of the wake words the user recorded.
    voice: bool  # False if RT was started with --text-only, so nothing can be recorded.
    first_run: bool  # True until settings are saved for the first time.


class Recording(BaseModel):
    """Progress of recording a wake word. RT needs to hear it several times."""

    type: Literal["recording"] = "recording"
    name: str
    status: Literal["speak", "saved", "failed", "stopped"]  # "speak" means: say the word now.
    step: int = 0  # Which repetition RT is waiting for, starting at 1.
    steps: int = 0
    text: str = ""  # Why it failed, or why RT asks once more, in words for the user.


class NotebookShown(BaseModel):
    """All notes and reminders. Sent to each new window, and after every change.

    A reminder with rang=True needs the user's attention until it is put away.
    """

    type: Literal["notebook"] = "notebook"
    notes: list[Note]
    reminders: list[Reminder]


class PcShown(BaseModel):
    """What the dials in the window show. Sent to each new window, and whenever one of them changes."""

    type: Literal["pc"] = "pc"
    volume: int | None  # 0 to 100. None on a PC without speakers.
    muted: bool
    brightness: int | None  # None if Windows cannot change the brightness of this screen.
    battery: int | None  # None on a PC without a battery.
    charging: bool


class Talking(BaseModel):
    """Whether an open conversation is on. The microphone then stays open, and every sentence is a request."""

    type: Literal["talking"] = "talking"
    on: bool


Event = (
    StateChanged
    | Talking
    | Choice
    | ChoiceClosed
    | Message
    | Action
    | Approval
    | ApprovalClosed
    | Level
    | Provider
    | Error
    | SettingsShown
    | Recording
    | NotebookShown
    | PcShown
)


# ---------- Window -> core ----------


class _FromWindow(BaseModel):
    """Shared rule for incoming messages: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


class SendText(_FromWindow):
    """The user typed something."""

    type: Literal["text"]
    text: str = Field(min_length=1, max_length=4000)  # The limit stops a huge paste from using up AI quota.


class Answer(_FromWindow):
    """The user clicked yes or no on an approval."""

    type: Literal["answer"]
    id: str
    approved: bool


class Listen(_FromWindow):
    """The user pressed the microphone button."""

    type: Literal["listen"]


class Talk(_FromWindow):
    """The user began or ended an open conversation with a click, instead of "RT on" and "RT off"."""

    type: Literal["talk"]
    on: bool


class Choose(_FromWindow):
    """The user clicked one of the choices. Typed words arrive as SendText."""

    type: Literal["choose"]
    id: str
    text: str = Field(min_length=1, max_length=4000)


class TryVoice(_FromWindow):
    """The user wants to hear one of the voices in Settings."""

    type: Literal["try_voice"]
    voice: VoiceName


class Stop(_FromWindow):
    """The user wants RT to stop what it is doing, including recording a wake word."""

    type: Literal["stop"]


class ResizeWindow(_FromWindow):
    """The user wants the small window, which stays above other apps, or the full one again."""

    type: Literal["resize"]
    small: bool


class UsePc(_FromWindow):
    """The user turned a dial or pressed a button of the dock. No AI is involved.

    Only the actions named here can be started this way. They still pass the safety gate, which also
    checks the arguments.
    """

    type: Literal["use_pc"]
    tool: Literal[
        "set_volume",
        "mute",
        "set_brightness",
        "media_control",
        "open_app",
        "open_website",
        "take_screenshot",
        "lock_pc",
    ]
    args: dict[str, int | bool | str]


class OpenSettings(_FromWindow):
    """The Settings screen was opened, so RT checks again what is ready. Answered by SettingsShown."""

    type: Literal["open_settings"]


class SaveSettings(_FromWindow):
    """The user changed a setting. Always holds all settings. Answered by SettingsShown."""

    type: Literal["save_settings"]
    settings: Settings


class SaveKey(_FromWindow):
    """The user entered an API key, or removed it with an empty one. Answered by SettingsShown."""

    type: Literal["save_key"]
    provider: Literal["gemini", "groq", "xai", "sarvam"]
    key: SecretStr = Field(max_length=400)  # SecretStr shows as ***, so it cannot be printed by accident.


class RecordWord(_FromWindow):
    """The user wants to record a wake word. Answered by several Recording events."""

    type: Literal["record_word"]
    name: WakeWord


class DeleteWord(_FromWindow):
    """The user removed a recorded wake word. Answered by SettingsShown."""

    type: Literal["delete_word"]
    name: str = Field(max_length=40)


class ForgetNote(_FromWindow):
    """The user deleted a note. Answered by NotebookShown."""

    type: Literal["forget_note"]
    id: str


class RemoveReminder(_FromWindow):
    """The user deleted a reminder, or is done with one that rang. Answered by NotebookShown."""

    type: Literal["remove_reminder"]
    id: str


class SnoozeReminder(_FromWindow):
    """The user wants to hear a reminder that rang again in 10 minutes. Answered by NotebookShown."""

    type: Literal["snooze_reminder"]
    id: str


ClientMessage = (
    SendText
    | Answer
    | Listen
    | Talk
    | Choose
    | TryVoice
    | Stop
    | ResizeWindow
    | UsePc
    | OpenSettings
    | SaveSettings
    | SaveKey
    | RecordWord
    | DeleteWord
    | ForgetNote
    | RemoveReminder
    | SnoozeReminder
)

# Reads raw text from the window and picks the matching class using its "type" field.
parse_client_message = TypeAdapter(Annotated[ClientMessage, Field(discriminator="type")]).validate_json
