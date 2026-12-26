"""Tests that every request knows the time, the notes, the routines and the reminders that rang."""

import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from rt.brain.context import ANSWER_IN, OVERHEARD, ROOM, with_context
from rt.brain.loop import Brain
from rt.brain.provider import Call, ProviderFailed, Reply
from rt.config import Routine, Settings
from rt.notebook import MAX_NOTES, Notebook
from rt.safety import SafetyGate

NOW = datetime(2026, 12, 26, 14, 5)
NIGHT = Routine(name="શુભ રાત્રી", steps='Volume 10.\nThen lock the PC and say "bye".')


@pytest.fixture
def notebook(tmp_path):
    """Provide an empty notebook whose clock stands still."""
    return Notebook(tmp_path / "notebook.json", now=lambda: NOW)


def test_the_ai_learns_the_time_notes_and_routines(notebook):
    """Everything is there, each text on its own line in quotes, and the user's own words come last."""
    notebook.remember('Mum says "hi"')
    lines = with_context("ક્રોમ ખોલો", "gemini", notebook, [NIGHT], NOW).split("\n")
    assert "Now: Saturday 2026-12-26 14:05" in lines
    assert '"Mum says \\"hi\\""' in lines
    # The line break inside the steps cannot start a new line that looks like something else.
    assert json.loads(lines[-4]) == NIGHT.model_dump()
    assert lines[-2:] == ["ક્રોમ ખોલો", ANSWER_IN["gu"]]


def test_empty_parts_are_left_out(notebook):
    """Ollama users wait for every word, so a new user's request stays short."""
    assert len(with_context("hi", "ollama", notebook, [], NOW)) < 360


@pytest.mark.parametrize("said", ["શુભ રાત્રી", " શુભ  રાત્રી! "])
def test_the_name_of_a_routine_means_its_steps(notebook, said):
    """The button in the window sends only the name, and small models then need to be told."""
    asked = with_context(said, "gemini", notebook, [Routine(name="Work", steps="x"), NIGHT], NOW)
    last = asked.split("\n")[-2]  # Before the line about the language.
    assert "routine" in last and json.dumps(NIGHT.steps, ensure_ascii=False) in last
    # Words that only contain the name are an ordinary request.
    other = with_context(f"{said} means what?", "gemini", notebook, [NIGHT], NOW)
    assert "means what?\n(RT adds: the user speaks Gujarati" in other


@pytest.mark.parametrize(
    ("said", "language"), [("क्रोम खोलो", "hi"), ("Chrome ખોલો", "gu"), ("open Chrome", "en")]
)
def test_the_ai_is_told_the_language(notebook, said, language):
    """Some AIs answered Gujarati or English in Hindi. English letters can be any of the three languages."""
    asked = with_context(said, "gemini", notebook, [], NOW)
    assert asked.endswith(f"{said}\n{ANSWER_IN[language]}")


def test_overheard_words_are_marked(notebook):
    """In an open conversation the AI must know that a TV may be speaking. A routine is always for RT."""
    assert OVERHEARD in with_context("hi", "gemini", notebook, [NIGHT], NOW, overheard=True)
    assert OVERHEARD not in with_context(NIGHT.name, "gemini", notebook, [NIGHT], NOW, overheard=True)
    assert OVERHEARD not in with_context("hi", "gemini", notebook, [NIGHT], NOW)


def test_names_without_letters_are_not_mixed_up(notebook):
    """Punctuation is ignored, so two names made only of signs would otherwise be the same."""
    moon = Routine(name="🌙", steps="Lock the PC.")
    assert with_context("🌙", "gemini", notebook, [moon], NOW).split("\n")[-2].endswith('"Lock the PC.")')
    assert with_context("???", "gemini", notebook, [moon], NOW).split("\n")[-2] == "???"


def test_reminders_that_rang_are_known(notebook):
    """The user can say "done" or "again in ten minutes", so the AI must know what rang."""
    for number in range(7):
        notebook.remind(f"rang {number}", NOW + timedelta(minutes=number + 1))
    notebook.remind("later", NOW + timedelta(days=1))
    assert "rang" not in with_context("done", "gemini", notebook, [], NOW)
    notebook._now = lambda: NOW + timedelta(minutes=10)
    notebook.ring()
    asked = with_context("done", "gemini", notebook, [], NOW)
    # Only the newest five, and none that has not rung.
    assert [f"rang {number}" in asked for number in range(7)] == [False] * 2 + [True] * 5
    assert '{"text": "rang 6", "rang": "2026-12-26 14:12"}' in asked and '"later"' not in asked
    # "Done" must never delete a daily reminder for good, which remove_reminder would do.
    assert "reminder_done" in asked and "remove_reminder" not in asked


@pytest.mark.parametrize("name", list(ROOM))
def test_small_models_get_the_newest_notes_that_fit(notebook, name):
    """Ollama silently drops what does not fit, so RT chooses, and tells the AI that some are missing."""
    for number in range(MAX_NOTES):
        notebook.remember(f"{number} ગ".ljust(200, "ગ"))
    asked = with_context("hi", name, notebook, [NIGHT], NOW)
    kept = [number for number in range(MAX_NOTES) if f'"{number} ગ' in asked]
    assert kept == list(range(MAX_NOTES - len(kept), MAX_NOTES)) and 0 < len(kept) < MAX_NOTES
    assert f"{MAX_NOTES - len(kept)} more" in asked
    assert len(asked.encode()) < ROOM[name] + 1_000
    # AIs with much room get everything.
    full = with_context("hi", "gemini", notebook, [NIGHT], NOW)
    assert all(f'"{number} ગ' in full for number in range(MAX_NOTES)) and "left out" not in full


class FakeAI:
    """Gives prepared answers, and records every conversation it was shown."""

    def __init__(self, *answers):
        """Take the answers in order. An exception among them is raised instead."""
        self.answers, self.seen, self.systems = list(answers), [], []

    async def ready(self):
        """Be ready."""
        return True

    async def ask(self, system, messages, tools):
        """Give the next answer."""
        self.seen.append(json.loads(json.dumps(messages)))
        self.systems.append(system)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_each_request_takes_them_along_and_forgets_them(notebook, monkeypatch):
    """Every step and every AI sees them, but the remembered conversation holds only the user's words."""

    async def emit(event):
        """Ignore the event."""

    monkeypatch.setattr(
        "rt.brain.loop.TOOLS", {"any": SimpleNamespace(name="any")}
    )  # Without actions, a request has one step.
    notebook.remember("parked on level 3")
    step = Reply("", [Call("unknown", {})])
    first = FakeAI(step, ProviderFailed("is slow"))
    second = FakeAI(Reply("Level 3.", []), Reply("Yes.", []), Reply("I do not know.", []))
    settings = Settings(provider_order=["gemini", "groq"], routines=[NIGHT])
    ais = {"gemini": first, "groq": second}
    brain = Brain(SafetyGate(emit), emit, settings, notebook, None, ais)

    async def talk():
        """Ask twice, forget the note, and ask again."""
        await brain.handle("where is my car")
        first.answers = [ProviderFailed("is slow")]
        await brain.handle("really?")
        notebook.forget(notebook.notes[0].id)
        first.answers = [ProviderFailed("is slow")]
        await brain.handle("and now?")

    asyncio.run(talk())
    for seen in (first.seen[0][0], first.seen[1][0], second.seen[0][0]):
        assert "parked on level 3" in seen["content"] and NIGHT.name in seen["content"]
        assert f"{datetime.now().year}-" in seen["content"] and "\nwhere is my car\n" in seen["content"]
    # Ollama rereads everything after the first change, so the steps of one request must begin the same.
    assert first.seen[1][: len(first.seen[0])] == first.seen[0]
    # The conversation holds the user's own words, without the notes.
    assert second.seen[1][0] == {"role": "user", "content": "where is my car"}
    # The AI has repeated the note in its answers. After the user deleted it, all of that is gone too.
    assert len(second.seen[2]) == 1 and "evel 3" not in json.dumps(second.seen[2])
    # The instructions never change, because Ollama and Claude Code need them to stay the same and short.
    assert len({*first.systems, *second.systems}) == 1 and "parked" not in first.systems[0]
