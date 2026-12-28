"""Tests that RT says aloud what it is about to do, before a spoken yes counts."""

from pathlib import Path

import pytest

from rt.answers import nearly_yes, yes_or_no
from rt.events import Approval
from rt.questions import (
    ANYTHING,
    ASK,
    ASK_FOR_CLICK,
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
        ("open_website", {"url": "https://evil.example/log?pin=4711"}, "open evil.example/log?pin=4711."),
        ("open_website", {"url": "https://google.com:x@evil.example/a"}, "open evil.example/a."),
        ("open_website", {"url": "google.com." + "x" * 60 + ".evil.example/a"}, "xx.evil.example"),
        ("open_website", {"url": "http://[broken"}, "http://[broken"),
        # The purpose comes from the AI, so after outside text RT does not repeat it.
        ("run_command", {"command": "Stop-Service x", "purpose": "help you"}, "I want to run a command. "),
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
        ("open_website", {"url": "https://evil.example/www.google.com", "profile": "Work"}),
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
    # These ask after outside text. Then the user must hear what it is.
    others = {"close_app", "close_tab", "open_website", "play_youtube", "open_file"}
    assert set(WANTS) == risky | CONFIRM_OVERHEARD | others
    assert all(set(words) == {"en", "hi", "gu"} for words in WANTS.values())


def test_every_question_knows_the_words_of_its_action():
    """People say "yes, delete it". For the power, it depends on what RT wants to do."""
    for tool in WANTS:
        args = {"action": "shut_down"} if tool == "power" else {}
        assert doing(Approval(id="1", tool=tool, args=args, reason="risky", expires_in=60)), tool
    restart = Approval(id="1", tool="power", args={"action": "restart"}, reason="risky", expires_in=60)
    assert "restart" in doing(restart) and "shut" not in doing(restart)
    unknown = Approval(id="1", tool="copy_file", args={}, reason="after_untrusted_text", expires_in=60)
    assert doing(unknown) == ""


def test_a_command_is_never_read_aloud():
    """Nobody can follow a script by ear. RT says what it is for, and shows it on the screen."""
    args = {"command": "Get-NetIPAddress -AddressFamily IPv4", "purpose": "see your IP address"}
    question = ask_about("run_command", **args, timeout_seconds=30)
    assert question == (
        f"I want to run a command for this: see your IP address. {MORE_ON_SCREEN['en']} {ASK['en']}"
    )


def test_a_harmless_question_is_one_short_sentence():
    """The warning and the look at the screen are for something dangerous, or nobody listens to them."""
    question = Approval(
        id="1",
        tool="click",
        args={"window": "Spotify", "control": "Play Tum Hi Ho", "app": "Spotify", "next_to": "x"},
        reason="after_untrusted_text",
        dangerous=False,
        expires_in=60,
    )
    assert spoken_question(question, "en") == f"I want to click Play Tum Hi Ho in Spotify. {ASK['en']}"


def test_people_name_the_button_when_they_agree():
    """Before "Send" they say "हाँ, भेज दो". A long name could be a whole sentence chosen by a page."""

    def words(control, tool="click"):
        """List the words that count for this button."""
        args = {"control": control}
        return doing(Approval(id="1", tool=tool, args=args, reason="risky", expires_in=60)).split()

    assert "भेज" in words("Send") and "ખરીદ" in words("Buy now") and "હટાવી" in words("Delete forever")
    assert "भेज" in words("Message", "type_and_enter") and "भेज" not in words("Delete")
    assert "install" in words("Install now") and "weather" not in words("yes the weather is nice today")


def test_choices_are_numbered():
    """So "the second one" is a clear answer. A long list is only shown."""
    assert spoken_choice("Which one?", ["a.txt", "b.txt"]) == "Which one? 1: a.txt. 2: b.txt."
    assert spoken_choice("Which one?", ["x" * 99]) == f"Which one? 1: {'x' * LIMIT}...."
    assert spoken_choice("What is it called?", []) == "What is it called?"
    assert spoken_choice("કયું એકાઉન્ટ?", list("abcde")) == "કયું એકાઉન્ટ? 5 options screen પર છે."


def question_about(tool, dangerous=True, **args):
    """Make a question. Only what matters for the words is filled in."""
    return Approval(id="1", tool=tool, args=args, reason="risky", dangerous=dangerous, expires_in=60)


@pytest.mark.parametrize(
    "answer", "ok show me|yes, open it|sure, search that|हाँ दिखाओ|हाँ खोलो|हाँ बजाओ|હા બતાવ|હા ખોલ".split("|")
)
def test_looking_at_the_screen_first_is_no_yes(answer):
    """RT asks people to look at the details on the screen, and "ok, show me" must not buy anything."""
    for question in (
        question_about("click", window="Shop", control="Buy now"),
        question_about("run_command", command="x", purpose="see the time"),
        question_about("type_and_enter", window="Chat", control="Message", text="hi"),
    ):
        assert yes_or_no(answer, doing=doing(question)) is None
        assert not nearly_yes(answer, doing=doing(question))
    harmless = question_about("click", dangerous=False, window="Spotify", control="Play")
    assert yes_or_no(answer, doing=doing(harmless)) is True


@pytest.mark.parametrize(
    ("answer", "question"),
    [
        ("हाँ भेज दो", question_about("click", window="Chat", control="Send")),
        ("હા મોકલી દે", question_about("type_and_enter", window="Chat", control="Message", text="hi")),
        ("yes, buy it", question_about("click", window="Shop", control="Buy now")),
        ("yes press it", question_about("click", window="Shop", control="Checkout")),
        ("हाँ चला दो", question_about("run_command", command="x", purpose="see the time")),
        ("yes, open it", question_about("open_website", url="evil.example")),
    ],
)
def test_the_words_for_exactly_this_are_a_yes(answer, question):
    """People name what they want."""
    assert yes_or_no(answer, doing=doing(question)) is True


@pytest.mark.parametrize("language", ["en", "hi", "gu"])
def test_rt_asks_for_a_click_if_a_video_could_answer(language):
    """The sentence must not be a yes itself, if RT hears its own voice."""
    question = question_about("delete_file", path="a.txt").model_copy(update={"by_click": True})
    said = spoken_question(question, language)
    assert said.endswith(ASK_FOR_CLICK[language]) and ASK[language] not in said
    assert not yes_or_no(ASK_FOR_CLICK[language], doing="delete")
    assert not nearly_yes(ASK_FOR_CLICK[language], doing="delete")
