"""What RT keeps for the user: notes to remember, and reminders.

Why this exists: the conversation is forgotten after a few requests, so anything that must last is
kept here. It is one readable file on this PC, outside the project folder like the settings.

Why it is not in rt/tools/: the window and the clock use it too. The AI can change it only through
the actions in rt/tools/memory.py, which pass the safety gate. It reads it through rt/brain/context.py.
"""

import contextvars
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, NaiveDatetime, StringConstraints, ValidationError

from rt.config import SETTINGS_FILE, replace_file

NOTEBOOK_FILE = SETTINGS_FILE.with_name("notebook.json")
# Every request takes the notes along, or the newest that fit, so they must stay few and short.
MAX_NOTES = 40
MAX_REMINDERS = 50
SNOOZE = timedelta(minutes=10)

# When the user asked for what RT is doing now. A timer of 10 seconds begins there, and not after the AI has
# thought about it. Every request has its own, also in the thread in which its actions run.
asked_at: contextvars.ContextVar[datetime | None] = contextvars.ContextVar("asked_at", default=None)

KeptText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Repeat = Literal["never", "daily", "weekdays", "weekly"]


class Note(BaseModel):
    """One thing the user asked RT to remember."""

    id: str
    text: KeptText


class Reminder(BaseModel):
    """Something RT says at a chosen time. It never does anything else."""

    id: str
    text: KeptText
    # The time on this PC's clock, without a time zone. "Every day at 8" then stays at 8 when the
    # user travels or the clocks change.
    # A time with a zone cannot be compared with that clock, so it is refused.
    at: NaiveDatetime
    repeat: Repeat = "never"
    rang: bool = False  # True from the moment it rang until the user is done with it.


class _Contents(BaseModel):
    """Everything in the file."""

    notes: list[Note] = []
    reminders: list[Reminder] = []


def _next_time(reminder: Reminder, now: datetime) -> datetime:
    """Work out when a repeating reminder rings again, always after now."""
    at = reminder.at
    step = timedelta(days=7 if reminder.repeat == "weekly" else 1)
    while at <= now or (reminder.repeat == "weekdays" and at.weekday() >= 5):  # 5 and 6: the weekend.
        at += step
    return at


class Notebook:
    """Keeps the notes and reminders. Every method can be called from any thread."""

    def __init__(self, file: Path = NOTEBOOK_FILE, now: Callable[[], datetime] = datetime.now) -> None:
        """Read the file. Tests give their own file and clock."""
        self._file, self._now = file, now
        self._lock = threading.RLock()  # Actions run in threads, and the clock and window in another.
        self.on_change: Callable[[], None] = lambda: None  # Called after every change.
        try:
            self._contents = _Contents.model_validate_json(file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self._contents = _Contents()
        except (ValidationError, UnicodeDecodeError):
            # Keep the damaged file so the user can recover it, and let RT start normally.
            file.replace(file.with_suffix(".broken.json"))
            self._contents = _Contents()

    def now(self) -> datetime:
        """Return the time on the clock that decides when to ring."""
        return self._now()

    @property
    def notes(self) -> list[Note]:
        """Everything RT remembers, oldest first."""
        return list(self._contents.notes)

    @property
    def reminders(self) -> list[Reminder]:
        """All reminders, in the order of their time."""
        return sorted(self._contents.reminders, key=lambda each: each.at)

    # ---------- Changes ----------

    def remember(self, text: str) -> Note:
        """Keep a note. The same note twice is kept once."""
        with self._lock:
            text = " ".join(text.split())  # One line, so a note cannot look like several.
            for note in self._contents.notes:
                if note.text == text:
                    return note
            if len(self._contents.notes) >= MAX_NOTES:
                raise ValueError(f"RT already remembers {MAX_NOTES} things. Forget one first.")
            note = Note(id=uuid.uuid4().hex, text=text)
            self._save(notes=[*self._contents.notes, note])
            return note

    def forget(self, note_id: str) -> bool:
        """Delete a note. Returns False if it is already gone."""
        with self._lock:
            kept = [note for note in self._contents.notes if note.id != note_id]
            if len(kept) == len(self._contents.notes):
                return False
            self._save(notes=kept)
            return True

    def remind(self, text: str, at: datetime, repeat: Repeat = "never") -> Reminder:
        """Add a reminder. Its time must be in the future."""
        with self._lock:
            at = at.replace(microsecond=0)
            if at <= self._now():
                raise ValueError(f"That time is already over. It is {self._now():%A %d %B %Y, %H:%M} now.")
            if len(self._contents.reminders) >= MAX_REMINDERS:
                raise ValueError(f"There are already {MAX_REMINDERS} reminders. Remove one first.")
            reminder = Reminder(id=uuid.uuid4().hex, text=" ".join(text.split()), at=at, repeat=repeat)
            if repeat == "weekdays":  # "Every weekday", said on a Saturday, starts on Monday.
                reminder.at = _next_time(reminder, self._now())
            self._save(reminders=[*self._contents.reminders, reminder])
            return reminder

    def remove(self, reminder_id: str) -> bool:
        """Delete a reminder, or put away one that rang. Returns False if it is already gone."""
        with self._lock:
            kept = [each for each in self._contents.reminders if each.id != reminder_id]
            if len(kept) == len(self._contents.reminders):
                return False
            self._save(reminders=kept)
            return True

    def snooze(self, reminder_id: str) -> bool:
        """Let a reminder that rang ring again in a few minutes. Returns False if it is gone."""
        with self._lock:
            again = {"rang": False, "at": (self._now() + SNOOZE).replace(microsecond=0)}
            found = [each for each in self._contents.reminders if each.id == reminder_id and each.rang]
            if not found:
                return False
            others = [each for each in self._contents.reminders if each.id != reminder_id]
            self._save(reminders=[*others, found[0].model_copy(update=again)])
            return True

    # ---------- The clock ----------

    def ring(self) -> list[Reminder]:
        """Mark every reminder whose time has come, and return those. Called once a second.

        Asking the clock again and again also works after the PC slept or its time was changed. A
        single long wait would then end too late.
        """
        with self._lock:
            now = self._now()
            due = [each for each in self.reminders if not each.rang and each.at <= now]
            if not due:
                return []
            rang, kept = [], [each for each in self._contents.reminders if each not in due]
            for reminder in due:
                if reminder.repeat == "never":
                    rang.append(reminder.model_copy(update={"rang": True}))
                    continue
                # A repeating one moves on, and leaves a copy that the user can put away. Its id stays
                # the same, so a daily reminder that nobody looks at does not fill the window.
                kept.append(reminder.model_copy(update={"at": _next_time(reminder, now)}))
                copy = {"id": f"{reminder.id}-rang", "repeat": "never", "rang": True}
                rang.append(reminder.model_copy(update=copy))
            replaced = {each.id for each in rang}
            reminders = [*(each for each in kept if each.id not in replaced), *rang]
            try:
                self._save(reminders=reminders)
            except OSError:
                # For example a full disk. Ringing now matters more, even if it rings again after a
                # restart.
                self._contents = self._contents.model_copy(update={"reminders": reminders})
                self.on_change()
            return rang

    def _save(self, **changed: list) -> None:
        """Write the file first and use the change second, so what RT shows is really saved."""
        contents = self._contents.model_copy(update=changed)
        replace_file(self._file, contents.model_dump_json(indent=2))
        self._contents = contents
        self.on_change()
