"""Memory actions: notes that RT keeps for the user, and reminders.

How it works: everything is stored in rt/notebook.py. The actions here are the only way in which the
AI can change it, so every change passes the safety gate.

Safety, on top of the safety gate:
- A note or reminder is named by its text and never guessed. Something similar may be another one.
- Letters that the user cannot see are refused. A web page could otherwise hide an order for the AI in
  a harmless note, and the user would say yes to it.
"""

from datetime import datetime, timedelta
from typing import Annotated

from pydantic import AfterValidator, Field

from rt.config import one_line
from rt.language import plain
from rt.notebook import KeptText, Notebook, Reminder, Repeat, asked_at
from rt.tools.registry import Risk, tool

# Set when RT starts. The window and the clock use the same notebook.
notebook: Notebook | None = None

A_YEAR = 366 * 24 * 60  # In minutes.
A_DAY = 24 * 60 * 60  # In seconds.
WHEN = "%A %d %B %Y, %H:%M"  # With the weekday, so a date that the AI calculated wrongly is noticed.

VisibleText = Annotated[KeptText, AfterValidator(one_line)]
# Longer than a note can be, because the whole line from list_reminders also contains the time.
Wanted = Annotated[str, Field(min_length=1, max_length=300)]


def _book() -> Notebook:
    """Return the notebook, or explain that RT is still starting."""
    if notebook is None:
        raise RuntimeError("RT is not ready yet. Try again in a moment.")
    return notebook


def _named(text: str, entries: list) -> list:
    """Find the notes or reminders with this text. Only capitals, spaces and punctuation may differ."""
    # The exact text comes first, because "C++" and "C#" are the same without their signs.
    exact = [each for each in entries if each.text == " ".join(text.split())]
    wanted = plain(text)  # Empty if there are only signs, and then it must not match other signs.
    return exact or [each for each in entries if wanted and plain(each.text) == wanted]


# ---------- Notes ----------


@tool(Risk.CHANGES)
def remember(text: VisibleText) -> str:
    """Keep a note about the user for all later requests. Only when the user asks you to remember it."""
    _book().remember(text)
    return "RT will remember it."


@tool(Risk.CHANGES)
def forget(text: Wanted) -> str:
    """Delete one of the notes that RT keeps. Give the complete text of that note."""
    book = _book()
    found = _named(text, book.notes)
    if not found:
        raise LookupError("No note says that. Give the complete text of one note, as RT listed it for you.")
    if len(found) > 1:
        raise LookupError(f"Several notes match. Give one exactly: {' | '.join(note.text for note in found)}")
    book.forget(found[0].id)
    return f"RT forgot this: {found[0].text}"  # Complete, so a mistake can be put right.


# ---------- Reminders ----------


def _line(reminder: Reminder) -> str:
    """Write a reminder as one line, for the AI and to tell two with the same text apart."""
    if reminder.rang:
        return f"{reminder.text}: rang on {reminder.at:{WHEN}}"
    repeats = "" if reminder.repeat == "never" else f", repeats {reminder.repeat}"
    return f"{reminder.text}: {reminder.at:{WHEN}}{repeats}"


def _read_time(at: str) -> datetime:
    """Turn the AI's text into a time on this PC's clock.

    Nothing else is accepted. A date alone would mean midnight, and a time zone could be the wrong one.
    """
    for form in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(at.replace("T", " "), form)
        except ValueError:
            continue  # Try the next form.
    raise ValueError(
        "at must be a real date and time on this PC's clock, written as YYYY-MM-DD HH:MM, such as "
        "2026-12-28 08:30."
    )


@tool(Risk.CHANGES)
def set_reminder(
    text: Annotated[VisibleText, Field(description="The sentence that RT says then")],
    at: Annotated[str, Field(max_length=30, description="YYYY-MM-DD HH:MM on this PC's clock")] = "",
    in_minutes: Annotated[int, Field(ge=0, le=A_YEAR, description="From now, instead of at")] = 0,
    in_seconds: Annotated[int, Field(ge=0, le=A_DAY, description="From now, also besides in_minutes")] = 0,
    repeat: Repeat = "never",
) -> str:
    """Timer, alarm or reminder: let RT say something at a certain time. Give either at, or in_minutes \
and in_seconds. For "again in ten minutes", use the same text as before."""
    book = _book()
    if bool(at) == bool(in_minutes or in_seconds):
        raise ValueError("Give either at, or in_minutes and in_seconds, and not both.")
    now = book.now()  # The notebook's own clock, because it also decides when to ring.
    if at:
        time = _read_time(at)
    else:
        time = (asked_at.get() or now) + timedelta(minutes=in_minutes, seconds=in_seconds)
        # A very short one can be over before the AI has answered. Then it rings at once.
        time = max(time, now + timedelta(seconds=1))
    new = book.remind(text, time, repeat)
    # "Again in ten minutes" also means that the user is done with the one that just rang. This comes
    # second, so nothing is lost if the new one cannot be saved.
    rang = _named(text, [each for each in book.reminders if each.rang])
    if len(rang) == 1:
        book.remove(rang[0].id)
    # The time in the answer comes from the notebook, which may move it, for example to Monday.
    seconds = f":{new.at:%S}" if in_seconds else ""
    return f"RT will say this. {_line(new)}{seconds}. It rings only while RT is open."


@tool(Risk.SAFE)
def list_reminders() -> str:
    """List all reminders with their times, including those that rang and were not put away yet."""
    return "\n".join(map(_line, _book().reminders)) or "There are no reminders."


def _series(reminder: Reminder) -> str:
    """Return what a repeating reminder and its copy have in common. The copy is made when it rings."""
    return reminder.id.removesuffix("-rang")


def _meant(text: str, reminders: list[Reminder]) -> list[Reminder]:
    """Find the reminder with this text. A repeating one that rang has two entries, and both are returned."""
    # A whole line is clear. Two entries with the same line are the same for the user.
    same_line = [each for each in reminders if plain(_line(each)) == plain(text)]
    if same_line:
        return same_line
    found = _named(text, reminders)
    if len({_series(each) for each in found}) > 1:
        lines = "\n".join(map(_line, found))
        raise LookupError(f"Several match. Ask the user which one, and give its whole line:\n{lines}")
    return found


NOT_FOUND = "No reminder has that text. Use list_reminders, and give the complete text of one."


@tool(Risk.SAFE)
def reminder_done(text: Wanted) -> str:
    """Put away a reminder that rang, when the user is done with it. A repeating one rings again next time."""
    book = _book()
    # Also one that the user postponed: it waits to ring again, and only its id still tells.
    rang = [each for each in book.reminders if each.rang or each.id != _series(each)]
    found = _meant(text, rang) or _meant(text, book.reminders)
    if not found:
        raise LookupError(NOT_FOUND)
    done = [each for each in rang if _series(each) in map(_series, found)]
    if not done:
        raise LookupError("It has not rung yet, so it stays. Only remove_reminder deletes it for good.")
    for each in done:
        book.remove(each.id)
    return "Put away. If it repeats, it still rings next time."


@tool(Risk.CHANGES)
def remove_reminder(text: Wanted) -> str:
    """Delete a reminder for good, also a repeating one. Give its complete text, or its whole line from \
list_reminders. If it rang and the user is only done with it, use reminder_done."""
    book = _book()
    found = _meant(text, book.reminders)
    if not found:
        raise LookupError(NOT_FOUND)
    for each in found:
        book.remove(each.id)
        book.remove(f"{each.id}-rang")  # The copy of a repeating one. Does nothing if there is none.
    # Complete, so a mistake can be put right.
    return f"Removed for good: {' | '.join(map(_line, found))}"
