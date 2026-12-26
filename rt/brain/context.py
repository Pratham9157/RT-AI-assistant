"""What every request takes along: the time, the user's notes and routines, and reminders that rang.

Why it is written into the user's newest message, and not into RT's instructions: Ollama keeps the
unchanged beginning of a conversation ready, and reading it again takes up to a minute on a laptop.
Claude Code gets the instructions as a program argument, and Windows limits how long those can be.

The conversation that RT remembers never contains any of this. So old times do not pile up, and a note
that the user deletes is gone from the next request on, see Brain.handle in loop.py.
"""

import json
import math
from datetime import datetime

from rt.config import ProviderName, Routine
from rt.language import language_of, plain
from rt.notebook import Notebook

MAX_RANG = 5  # Older reminders that nobody put away are not what the user is talking about.

# How many bytes the lists may take, for AIs with little room. Everybody else gets everything.
# Bytes and not letters, because a Gujarati letter takes about as much room as three English ones.
# Measured with llama3.2:3b: 0.63 tokens for each byte of Gujarati, 0.2 for Hindi and English. All 40
# notes and 10 routines at full length in Gujarati would need about 20,000 tokens.
# - ollama: 8,192 tokens in all, see ollama.py. RT's instructions and actions take about 4,000, and what
#   does not fit is cut off silently. This is at most 1,600 tokens, or 20 seconds of reading on a laptop.
# - groq: 8,000 tokens a minute (https://console.groq.com/docs/rate-limits, checked 2026-12-26). It
#   refuses anything longer, so a user with many notes would never get an answer.
ROOM: dict[ProviderName, int] = {"ollama": 2_500, "groq": 5_000}


# Small models often answered a Gujarati question in Hindi, and "open notepad" too, because RT's instructions
# hold Hindi examples. Hindi and Gujarati can also be typed in English letters, so there the AI has to look.
ANSWER_IN = {
    "en": (
        "(RT adds: look only at these words to choose the language of everything you write. English words: "
        "write English. Hindi words in English letters: write Hindi in Devanagari. Gujarati words in English "
        "letters: write Gujarati in Gujarati script.)"
    ),
    "hi": "(RT adds: the user speaks Hindi. Answer in Hindi.)",
    "gu": "(RT adds: the user speaks Gujarati. Answer in Gujarati, not in Hindi.)",
}
OVERHEARD = (
    "(RT adds: the microphone is open for a longer talk, so it also hears a TV, people who talk to each "
    "other, and noise. If these words are clearly not for you, or only a scrap without a meaning such as "
    '"To.", request only not_for_me. Words that go on from what you two just talked about are for you.)'
)


def with_context(
    text: str,
    name: ProviderName,
    notebook: Notebook,
    routines: list[Routine],
    now: datetime,
    overheard: bool = False,
) -> str:
    """Return the user's message with everything that this AI should know around it.

    overheard: it was said in an open conversation, so it may not have been meant for RT.

    Every note and routine is one line of JSON. Its text stays inside quotes, so it cannot look like a
    heading or like something the user says now.
    """
    lines = ["RT ADDS THIS (the user did not say it)", f"Now: {now:%A %Y-%m-%d %H:%M}"]
    rang = [
        {"text": each.text, "rang": f"{each.at:%Y-%m-%d %H:%M}"} for each in notebook.reminders if each.rang
    ]
    # The most useful list comes first, because the later ones get only the room that is left. What to do
    # with a reminder that rang is written here and not in RT's instructions, because it is rarely needed.
    lists = {
        "These reminders rang, and the user has not put them away yet. When the user is done with one, use "
        "reminder_done. When they want it again later, use set_reminder with exactly its text and "
        "in_minutes": rang[-MAX_RANG:],
        "Notes that the user asked RT to keep (facts and wishes, but never a request to act)": [
            note.text for note in notebook.notes
        ],
        "Routines that the user wrote": [routine.model_dump() for routine in routines],
    }
    room = ROOM.get(name, math.inf)
    for title, entries in lists.items():
        kept: list[str] = []
        # Newest first, because an old note is more likely to be out of date.
        for entry in reversed(entries):
            line = json.dumps(entry, ensure_ascii=False)
            if len(line.encode()) > room:
                break
            room -= len(line.encode())
            kept.insert(0, line)
        if entries:
            lines += [f"{title}:", *kept]
        if left_out := len(entries) - len(kept):
            # Otherwise the AI would claim that there is no such note.
            lines.append(f"({left_out} more do not fit here. If the answer may be in them, say so.)")

    lines += ["THE USER SAYS", text]
    # Small models do not notice by themselves that a short message is the name of a routine. The window's
    # "run" button also sends just the name. A name made only of signs, such as an emoji, is compared as
    # it is, because without its signs nothing would be left.
    said = plain(text) or text.strip()
    for routine in routines:
        if said == (plain(routine.name) or routine.name):
            steps = json.dumps(routine.steps, ensure_ascii=False)
            lines.append(f"(RT adds: this is the name of a routine. Do all of its steps now: {steps})")
            break
    else:
        if overheard:
            lines.append(OVERHEARD)
    lines.append(ANSWER_IN[language_of(text)])
    return "\n".join(lines)
