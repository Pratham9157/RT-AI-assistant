"""Tests that RT says aloud what it is about to do, before a spoken yes counts."""

from pathlib import Path

import pytest

from rt.events import Approval
from rt.questions import (
    ANYTHING,
    ASK,
    ASK_WHOLE_TASK,
    LIMIT,
    MORE_ON_SCREEN,
    READ_OUTSIDE_TEXT,
    WANTS,
    doing,
    spoken_choice,
    spoken_question,
)
from rt.safety import CONFIRM_OVERHEARD
from rt.tools import files, memory, screen, system, web  # noqa: F401
from rt.tools.registry import TOOLS, Risk


def ask_about(tool_name, reason="risky", language="en", **args):
    """Write the spoken question about one action."""
    return spoken_question(
        Approval(id="1", tool=tool_name, args=args, reason=reason, expires_in=30), language
    )


def test_a_question_says_everything():
    """Two files can share a name, so the folder is said too. A title with "/" is no path."""
    for path in (
        "Documents/Work/c.txt",
        "~/Documents/Work/c.txt",
        Path.home() / "documents" / "Work/./c.txt",
    ):
        assert ask_about("delete_file", path=str(path)).lower() == (
            f"I want to move c.txt in Work in Documents to the Recycle Bin. {ASK['en']}".lower()
        )
    assert "c.txt in b in D: to" in ask_about("delete_file", path="D:/b/c.txt")
    assert ask_about("power", action="shut_down").startswith("I want to shut down the PC.")
    title = "AC/DC - YouTube"
    assert f"close chrome: {title}." in ask_about("close_app", name="chrome", windows=title)
    assert ask_about("power", language="gu", action="restart").startswith("PC ને restart કરવાનું છે.")


@pytest.mark.parametrize(
    ("tool", "args", "said"),
    [
        ("open_website", {"url": "https://evil.example/log?pin=4711"}, ": evil.example/log?pin=4711."),
        ("open_website", {"url": "https://google.com:x@evil.example/a"}, ": evil.example/a."),
        ("open_website", {"url": "google.com." + "x" * 60 + ".evil.example/a"}, "xx.evil.example"),
        ("open_website", {"url": "http://[broken"}, "http://[broken"),
        ("run_command", {"command": "Stop-Service x", "timeout_seconds": 30}, "on your PC: Stop-Service x."),
        (
            "click",
            {"window": "My Bank", "website": "evil.example", "control": "Pay"},
            "in evil.example, My B",
        ),
        (
            "type_text",
            {"window": "~\\send\\Eve", "control": "To", "text": "~\\a\\b"},
            "~\\send\\Eve: ~\\a\\b.",
        ),
        ("remember", {"text": "deals.example is good"}, "from now on: deals.example is good."),
        (
            "copy_file",
            {"source": "a.txt", "destination": "Music/b.txt"},
            "a.txt, destination b.txt in Music.",
        ),
        ("set_reminder", {"text": "tea", "at": "", "in_minutes": 5}, "set reminder: text tea, in_minutes 5."),
        ("lock_pc", {}, "I want to do this: lock pc."),
    ],
)
def test_a_question_says_what_matters(tool, args, said):
    """A user who does not look at the screen must hear what they allow. A web page may have caused it."""
    assert said in ask_about(tool, "after_untrusted_text", **args)


@pytest.mark.parametrize("language", ["en", "hi", "gu"])
def test_a_yes_for_a_whole_task_is_said(language):
    """The user must hear that this yes covers more than one step."""
    question = Approval(
        id="1",
        tool="click",
        args={"window": "YouTube", "control": "Search"},
        reason="risky",
        expires_in=30,
        whole_task=True,
    )
    assert ASK_WHOLE_TASK[language] in spoken_question(question, language)
    one_step = question.model_copy(update={"whole_task": False})
    assert ASK_WHOLE_TASK[language] not in spoken_question(one_step, language)


def test_a_folder_is_called_a_folder(tmp_path, monkeypatch):
    """Its name alone sounds like one file. Outside the home folder RT does not look at the disk."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / "Pictures" / "Wedding").mkdir(parents=True)
    assert "move the folder Wedding in Pictures with everything in it to" in ask_about(
        "delete_file", path="Pictures/Wedding/."
    )
    assert ask_about("delete_file", language="hi", path="Pictures").startswith("पूरा folder Pictures को")
    looked = []
    monkeypatch.setattr(Path, "is_dir", lambda path: looked.append(path))
    ask_about("delete_file", path=r"\\evil.example\share\x")
    assert looked == []


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("run_command", {"command": "Remove-Item -Recurse C:/Users/me/Documents; echo done/open notepad"}),
        ("delete_file", {"path": "C:/a/" + "x" * 200}),
        ("click", {"window": "Bank", "control": "Pay", "app": "Edge"}),
        ("open_website", {"url": "https://evil.example/www.google.com"}),
        ("click", {}),
    ],
)
def test_a_question_never_hides_that_there_is_more(tool, args):
    """What does not fit into the sentence must be read on the screen, and RT says so."""
    question = ask_about(tool, **args)
    assert MORE_ON_SCREEN["en"] in question and "{" not in question and len(question) < 400


@pytest.mark.parametrize("language", ["en", "hi", "gu"])
def test_a_question_after_outside_text_warns(language):
    """A web page may have caused the action, so the user has to know that."""
    question = ask_about("open_app", "after_untrusted_text", language, name="notepad")
    assert READ_OUTSIDE_TEXT[language] in question and MORE_ON_SCREEN[language] in question
    assert ANYTHING[language].format("open app: notepad") in question and question.endswith(ASK[language])


def test_every_risky_action_has_its_own_sentence():
    """A new risky action needs a sentence in all three languages."""
    risky = {name for name, tool in TOOLS.items() if tool.risk is Risk.RISKY}
    # Closing something asks after outside text. Then the user must hear what it is.
    assert set(WANTS) == risky | CONFIRM_OVERHEARD | {"close_app", "close_tab"}
    assert all(set(words) == {"en", "hi", "gu"} for words in WANTS.values())


def test_every_question_knows_the_words_of_its_action():
    """People say "yes, delete it". For the power, it depends on what RT wants to do."""
    for tool in WANTS:
        args = {"action": "shut_down"} if tool == "power" else {}
        assert doing(Approval(id="1", tool=tool, args=args, reason="risky", expires_in=60)), tool
    restart = Approval(id="1", tool="power", args={"action": "restart"}, reason="risky", expires_in=60)
    assert "restart" in doing(restart) and "shut" not in doing(restart)
    unknown = Approval(id="1", tool="open_file", args={}, reason="after_untrusted_text", expires_in=60)
    assert doing(unknown) == ""


def test_choices_are_numbered():
    """So "the second one" is a clear answer. A long list is only shown."""
    assert spoken_choice("Which one?", ["a.txt", "b.txt"]) == "Which one? 1: a.txt. 2: b.txt."
    assert spoken_choice("Which one?", ["x" * 99]) == f"Which one? 1: {'x' * LIMIT}...."
    assert spoken_choice("What is it called?", []) == "What is it called?"
    assert spoken_choice("કયું એકાઉન્ટ?", list("abcde")) == "કયું એકાઉન્ટ? 5 options screen પર છે."
