"""Tests for reading and using the screen. Windows is replaced, so nothing real is read, clicked or typed."""

import asyncio
import ctypes
import os
import threading
from dataclasses import replace

import comtypes
import pytest
from pydantic import ValidationError

from rt.config import Settings
from rt.events import Action, Approval
from rt.safety import SafetyGate, Turn
from rt.tools import screen, system
from rt.tools.registry import TOOLS
from rt.tools.screen import Seen
from rt.tools.system import Window

BUTTON, CHECK, EDIT, LINK, TEXT, DOCUMENT, PANE = 50000, 50002, 50004, 50005, 50020, 50030, 50033
OTHER_PROGRAM = os.getpid() + 1


class Element:
    """Stands in for one thing on the screen, and records what is done to it."""

    def __init__(self, log, name):
        """Share the log."""
        self.log, self.name = log, name

    def SetFocus(self):  # noqa: N802  (the name is chosen by Windows)
        """Act as the cursor moving here."""
        self.log.append(f"focus {self.name}")


class Desktop:
    """Stands in for Windows. One app is open, and the log holds everything RT does to it."""

    def __init__(self):
        """Open an app."""
        self.log, self.owner, self.front, self.has_cursor = [], OTHER_PROGRAM, 7, True
        self.windows = [Window(7, "Chat - Notepad", "notepad", False)]
        self.things, self.numbers = [], 0
        self.box = None  # What the text box contains after typing, if the app changes it.
        self.addresses = []  # The web pages that everything is in, starting with the outermost.

    def make(self, kind, name, details=None):
        """Make one thing. Like Windows, give each a number that is never used again."""
        self.numbers += 1
        known = {"element": Element(self.log, name), "id": (42, self.numbers)}
        return Seen(kind, name, **known | (details or {}))

    def show(self, *things):
        """Put things in the app's window, each as (kind, name) or (kind, name, details)."""
        self.things = [self.make(*thing) for thing in things]

    def value(self, element):
        """Say what a text box contains now."""
        typed = "".join(entry for entry in self.log[2:] if isinstance(entry, str))
        return typed if self.box is None else self.box

    # Windows' own functions, under the names Windows gives them.

    def GetWindowThreadProcessId(self, handle, process):  # noqa: N802
        """Say which program owns the window."""
        process._obj.value = self.owner

    def GetForegroundWindow(self):  # noqa: N802
        """Say which window is in front."""
        return self.front

    def SendInput(self, count, keys, size):  # noqa: N802
        """Record typed letters. Presses are kept, and releases are only checked."""
        units = [key.letter for key in keys if key.flags == 4]
        assert [key.letter for key in keys if key.flags == 6] == units and size == ctypes.sizeof(screen._Key)
        self.log.append(b"".join(unit.to_bytes(2, "little") for unit in units).decode("utf-16-le"))
        return count

    def keybd_event(self, key, scan, flags, extra):
        """Record a key press."""
        self.log.append(("up" if flags else "down", key))


@pytest.fixture(autouse=True)
def pc(monkeypatch):
    """Replace the whole desktop."""
    here = Desktop()
    monkeypatch.setattr(system, "_user32", here)
    monkeypatch.setattr(system, "_windows", lambda: here.windows)
    monkeypatch.setattr(system, "bring_to_front", lambda window: here.log.append(f"front {window.handle}"))
    monkeypatch.setattr(screen, "_look", lambda window: here.things)
    monkeypatch.setattr(screen, "_use", lambda element: here.log.append(f"click {element.name}"))
    monkeypatch.setattr(screen, "_has_focus", lambda element: here.has_cursor)
    monkeypatch.setattr(screen, "_value", here.value)
    monkeypatch.setattr(screen, "_pages", lambda element: here.addresses)
    monkeypatch.setattr(screen.time, "sleep", lambda seconds: None)
    return here


def use(name, window, control, **more):
    """Do what the safety gate does: find the target, and then use it. No question is asked here."""
    args = {"window": window, "control": control, **more}
    return TOOLS[name].run(**args, target=TOOLS[name].aim(**args))


def ask(name, args, meanwhile=lambda: None, tainted=False):
    """Use the real safety gate and say yes. Something can happen on the screen before that."""
    questions = []

    async def go():
        """Run inside one event loop."""

        async def emit(event):
            """Answer every question with yes."""
            if isinstance(event, Approval):
                questions.append(event.args)
                meanwhile()
                gate.answer(event.id, True)
            elif isinstance(event, Action):
                assert event.args.keys() >= args.keys()

        gate = SafetyGate(emit)
        return await gate.run(name, args, Turn(tainted))

    return asyncio.run(go()), questions


# ---------- Reading ----------


def test_reading_lists_text_and_named_controls(pc):
    """Things with the same name get numbers, and text that only repeats a button is left out."""
    pc.show(
        (TEXT, "Shopping  \n list"),
        (PANE, "ignored"),
        (BUTTON, "Save"),
        (TEXT, "Save"),
        (BUTTON, "Save #2"),
        (BUTTON, "Save", {"enabled": False}),
        (BUTTON, ""),
        (CHECK, "News", {"on": True}),
        (EDIT, "Search", {"value": "milk"}),
        (EDIT, ""),
        (DOCUMENT, "A web page", {"read_only": True}),
        (DOCUMENT, "Editor", {"value": "my text"}),
    )
    assert screen.read_screen().split("\n") == [
        "Window: Chat - Notepad [notepad]",
        "Shopping list",
        "[button] Save",
        "[button] Save #2",
        "[button] Save #3 (greyed out)",
        "[check box] News (on)",
        '[text box] Search (contains "milk")',
        "[text box] text box",
        '[text box] Editor (contains "my text")',
    ]


def test_passwords_are_never_shown(pc):
    """Even if an app gives Windows the password, RT leaves it out."""
    pc.show((EDIT, "Secret", {"value": "hunter2", "password": True}), (EDIT, "पासवर्ड", {"value": "hunter2"}))
    assert "hunter2" not in screen.read_screen() and screen.read_screen().count("cannot read") == 2


def test_reading_a_page_names_its_website(pc):
    """By its address, because a page can call itself anything. The page around an advert counts."""
    page = (DOCUMENT, "Bank", {"value": "https://www.evil.example/a?b=1", "read_only": True})
    pc.show(page, (TEXT, "Website: bank.example"), (DOCUMENT, "", {"value": "https://ads.example"}))
    assert screen.read_screen().split("\n")[:3] == [
        "Window: Chat - Notepad [notepad]", "Website: www.evil.example", "Website: bank.example"
    ]  # fmt: skip
    pc.show((DOCUMENT, "Letter", {"value": "Dear Asha"}))  # In Word it is the text.
    assert "Website" not in screen.read_screen()


def test_a_huge_window_is_cut_short(pc):
    """The AI is told that something is missing, instead of believing it saw everything."""
    pc.show(*[(BUTTON, f"Button {i}") for i in range(screen.MAX_CONTROLS + 5)])
    many = screen.read_screen()
    pc.show((EDIT, "Editor", {"value": "x" * 50_000}), *[(TEXT, f"{i} " + "y" * 79) for i in range(300)])
    long = screen.read_screen()
    assert len(many.split("\n")) == screen.MAX_CONTROLS + 2 and len(long) < screen.MAX_LETTERS + 300
    assert many.endswith("not listed here.") and long.endswith("not listed here.")


# ---------- RT's own window ----------


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("read_screen", {}),
        ("click", {"control": "Yes"}),
        ("type_text", {"control": "Ask RT", "text": "yes"}),
        ("type_and_enter", {"control": "Ask RT", "text": "yes"}),
    ],
)
def test_rt_cannot_use_its_own_window(pc, name, args):
    """Otherwise a web page could trick RT into approving its own risky action."""
    pc.owner = os.getpid()
    pc.show((BUTTON, "Yes"), (EDIT, "Ask RT"))
    find = TOOLS[name].aim or TOOLS[name].run  # The user is not even asked.
    for window in ("notepad", "Chat - Notepad [notepad]"):
        with pytest.raises(PermissionError, match="own window"):
            find(window=window, **args)
    assert pc.log == []


def test_the_last_used_window_is_not_rt(pc):
    """The user is often typing in RT, so "the screen" means the window behind it."""
    pc.windows.insert(0, Window(1, "RT", "python", False))
    owners = {1: os.getpid(), 7: OTHER_PROGRAM}
    pc.GetWindowThreadProcessId = lambda handle, process: setattr(process._obj, "value", owners[handle])
    assert screen.read_screen().startswith("Window: Chat - Notepad")


# ---------- The approved window and button, and no other ----------


def test_a_new_number_in_the_title_is_the_same_window(pc):
    """One more message must not make reading or an approved click fail."""

    def new_mail():
        """Change the number in the title."""
        pc.windows = [Window(8, "Other", "word", False), Window(7, "Inbox (5) - Mail", "mail", False)]

    pc.windows = [Window(8, "Other", "word", False), Window(7, "Inbox (4) - Mail", "mail", False)]
    pc.show((BUTTON, "Send"))
    assert "Inbox (4)" in screen.read_screen("Inbox (3) - Mail [mail]")
    result, [question] = ask("click", {"window": "Inbox (3) - Mail [mail]", "control": "Send"}, new_mail)
    assert result.ok and pc.log == ["click Send"]
    assert question == {"window": "Inbox (4) - Mail", "app": "mail", "control": "Send", "next_to": "[Send]"}


@pytest.mark.parametrize(
    ("before", "after", "same"),
    [
        ("Inbox (3) - Mail", "Inbox - Mail", True),
        ("(99+) Chats", "(1) Chats", True),
        ("98765 43210 - Messages", "91234 56789 - Messages", False),
        ("(212) 555 1234", "(213) 555 1234", False),
        ("Invoice (3)", "Invoice 3", False),
    ],
)
def test_only_the_number_of_unread_messages_may_change(pc, before, after, same):
    """Other numbers matter. A phone number in the title says who gets the message."""
    pc.windows = [Window(7, before, "mail", False)]
    pc.show((BUTTON, "Send"))

    def change():
        """Change the title during the question."""
        pc.windows = [Window(7, after, "mail", False)]

    result, _ = ask("click", {"window": f"{before} [mail]", "control": "Send"}, change)
    assert result.ok == same and len(pc.log) == same


@pytest.mark.parametrize(("after", "same"), [("Ad 0:09", True), ("Ad 0:09 for Boss", False)])
def test_a_clock_beside_a_button_may_tick(pc, after, same):
    """Players show the time beside their buttons. Any other change stops the click."""
    pc.show((TEXT, "Ad 0:15"), (BUTTON, "Skip"))

    def change():
        """Change the text during the question. The button stays the same one."""
        pc.things = [replace(pc.things[0], name=after), pc.things[1]]

    result, [question] = ask("click", {"window": "notepad", "control": "Skip"}, change)
    assert result.ok == same and question["next_to"] == "Ad 0:15 [Skip]"


def test_a_switch_that_changed_is_not_pressed(pc):
    """The user agreed to turn it off. If it is off already, a click would turn it on."""
    pc.show((BUTTON, "Two-step sign-in", {"on": True}))

    def change():
        """Turn it off during the question."""
        pc.things = [replace(pc.things[0], on=False)]

    result, [question] = ask("click", {"window": "notepad", "control": "Two-step sign-in"}, change)
    assert question["now"] == "on" and not result.ok and pc.log == []


def test_a_thing_without_a_number_is_refused(pc):
    """Without it, RT could not notice that another thing took its place."""
    pc.show((BUTTON, "OK", {"id": ()}))
    with pytest.raises(RuntimeError, match="no number"):
        use("click", "notepad", "OK")


@pytest.mark.parametrize("name", ["type_and_enter", "type_text", "click"])
@pytest.mark.parametrize("change", ["title", "page", "website", "app", "closed", "minimised", "greyed out"])
def test_nothing_happens_if_the_window_changed_during_the_question(pc, change, name):
    """A page could wait for the question, and then show another page with the same button."""
    page = [(DOCUMENT, "Quiz", {"read_only": True}), (EDIT, "Answer")]
    pc.addresses = ["https://quiz.example/1"]
    pc.windows = [Window(7, "Fun quiz", "chrome", False)]
    pc.show(*page)

    def swap():
        """Change one thing while the user is reading."""
        window, (document, box) = pc.windows[0], pc.things
        match change:
            case "title":
                pc.windows = [replace(window, title="Authorize EvilApp to read your mail")]
            case "page":
                pc.show(*page)  # Looks the same, but everything on it is new.
            case "website":
                pc.addresses = ["https://bank.example/pay"]
            case "app":
                pc.windows = [replace(window, app="word")]
            case "closed":
                pc.windows = [replace(window, handle=8)]
            case "minimised":
                pc.windows = [replace(window, minimised=True)]
            case _:
                pc.things = [document, replace(box, enabled=False)]

    args = {"window": "Fun quiz [chrome]", "control": "Answer"} | ({} if name == "click" else {"text": "7"})
    result, [question] = ask(name, args, swap)
    assert not result.ok and result.untrusted and pc.log == []
    assert question["website"] == "quiz.example"
    result, _ = ask(name, args | {"window": "chrome"})
    assert result.ok or change != "page"  # Without a change it works, so the test tests the right thing.


def test_a_page_cannot_pretend_to_be_an_app(pc):
    """RT lists windows as "title [app]", and a page can write the same words in its own title."""
    word = Window(7, "Report - Word", "WINWORD", False)
    fake = Window(9, "Report - Word [WINWORD]", "chrome", False)
    pc.windows, pc.owner = [fake, word], OTHER_PROGRAM
    assert screen._exact_window("Report - Word [WINWORD]") == word == screen._find_window(fake.title)
    pc.windows = [fake]
    for name in (fake.title, "Report - Word", "word"):
        with pytest.raises(LookupError):
            screen._exact_window(name)
    pc.windows = [replace(fake, title=word.title)]  # Word was closed, and a page took over its title.
    with pytest.raises(LookupError):
        screen._exact_window("Report - Word [WINWORD]")
    pc.windows = [fake]
    # The page can still be used under its own full name, and then the question names the real app.
    pc.show((BUTTON, "OK"))
    assert TOOLS["click"].aim(window=f"{fake.title} [chrome]", control="OK").shown["app"] == "chrome"


def test_an_unclear_window_is_refused(pc):
    """RT never picks one of several windows for a click, and a part of a title is not enough."""
    bank = Window(8, "The Bank - Google Chrome", "chrome", False)
    pc.windows = [bank, Window(9, "Wikipedia - Google Chrome", "chrome", False)]
    pc.show((BUTTON, "Submit"))
    with pytest.raises(LookupError, match="2 windows match"):
        screen._exact_window("chrome")
    for name in ("e", " ", "\u200b", "Bank", "Google Chrome", "[chrome]", "The Bank [chrome]"):
        with pytest.raises(LookupError):
            screen._exact_window(name)
    assert screen._exact_window("the bank -  google chrome") == bank
    for name in (" ", "\u200b"):  # Even for reading, these would match every window.
        with pytest.raises(LookupError):
            screen.read_screen(name)


def test_buttons_with_the_same_name_are_told_apart(pc):
    """The question says which "Delete" it is, and new mail does not turn it into another one."""
    pc.show(
        (TEXT, "Job offer"), (TEXT, "10:41"), (BUTTON, "Delete"),
        (TEXT, "Tax letter"), (TEXT, "09:12"), (BUTTON, "delete"), (BUTTON, "New"),
    )  # fmt: skip
    # Give the two buttons different names in the log.
    second = pc.things[5].element
    second.name = "the second"

    def new_mail():
        """Put another mail at the top, so that every number below it changes."""
        pc.things = [pc.make(TEXT, "Hello"), pc.make(BUTTON, "Delete"), *pc.things]

    result, [question] = ask("click", {"window": "notepad", "control": "delete #2"}, new_mail)
    assert question["next_to"] == "Tax letter · 09:12 [delete] New" and result.ok
    assert pc.log == ["click the second"]

    def reuse():
        """Put other text in the same rows, as some apps do when a list scrolls."""
        pc.things = [
            replace(each, name="Passport") if each.name == "Tax letter" else each for each in pc.things
        ]

    result, _ = ask("click", {"window": "notepad", "control": "delete #3"}, reuse)
    assert not result.ok and len(pc.log) == 1


@pytest.mark.parametrize(
    ("addresses", "shown"),
    [
        (["https://me@evil.example:8080/bank.example"], "evil.example"),
        (
            ["https://news.example/1", "https://ads.example/", "https://news.example/2"],
            "news.example > ads.example",
        ),
        (["", "https://news.example/"], "news.example"),  # A page can add parts that have no address.
        (["blob:https://evil.example/1"], "blob:https://evil.example/1"),
        (["about:blank", "https://bank.example/"], "about:blank > bank.example"),
        (["data:text/html,<p>a b" + "c" * 99], "data:text/html,<p>a b" + "c" * 58 + "…"),
        (["Note: buy milk", "C:\\notes.txt"], ""),  # Ordinary documents tell their text instead.
        ([], ""),
    ],
)
def test_the_real_website_is_shown(addresses, shown):
    """A page can choose its title and contain parts of other websites, but it cannot hide its address."""
    assert screen._website(addresses) == shown


def test_too_many_nested_pages_are_refused():
    """Otherwise a page could push its own address out of sight."""
    with pytest.raises(RuntimeError, match="too many"):
        screen._website([f"https://{i}.example/" for i in range(6)])


def test_the_question_shows_all_that_matters(pc):
    """Long names are complete, or end with "…"."""
    long = "Confirm " + "x" * 90 + " and pay 500"
    pc.show(
        (BUTTON, long),
        (BUTTON, "y" * 2_000),
        (TEXT, "Send my data"),
        (CHECK, "Send my data", {"on": False}),
        (EDIT, ""),
    )
    label = screen.read_screen().split("\n")[1].removeprefix("[button] ")
    assert len(label) == screen.MAX_LABEL and label.endswith("…")
    aim = TOOLS["click"].aim
    shown = aim(window="notepad", control=label).shown
    assert shown["control"] == long and "website" not in shown
    assert aim(window="notepad", control="y" * 79 + "…").shown["control"] == "y" * 499 + "…"
    shown = aim(window="notepad", control="Send my data").shown
    assert shown["now"] == "off" and shown["next_to"] == "[Send my data] text box"
    assert aim(window="notepad", control="text box").shown["control"] == "text box"


# ---------- Clicking ----------


def test_only_the_exact_name_is_clicked(pc):
    """The user approved one name. Something similar is only suggested."""
    pc.show((BUTTON, "Send money now"), (TEXT, "Send"), (BUTTON, "OK"), (BUTTON, "OK"))
    with pytest.raises(LookupError, match="Similar: Send money now"):
        use("click", "notepad", "Send")
    assert pc.log == []
    assert "Clicked OK #2" in use("click", "notepad", "ok  #2") and pc.log == ["click OK"]


def test_a_copied_line_works_but_a_real_name_comes_first(pc):
    """The AI sometimes copies the notes that RT wrote behind a name."""
    pc.show((CHECK, "News", {"on": True}), (EDIT, "Search", {"value": "old words"}), (BUTTON, "News (on)"))
    aim = TOOLS["click"].aim
    for copied, kind in (("News", CHECK), ("[check box] News (on)", CHECK), ("News (on)", BUTTON)):
        assert aim(window="notepad", control=copied).item.seen.kind == kind
    pc.things.pop()
    assert aim(window="notepad", control="news (on)").shown["control"] == "News"
    assert aim(window="notepad", control='[text box] Search (contains "old words")').item.label == "Search"
    with pytest.raises(LookupError):
        aim(window="notepad", control="News (off)")


def test_clicks_that_do_not_work_are_explained(pc, monkeypatch):
    """Greyed-out things and refusals are errors. An app that opens a question answers late, which is fine."""
    pc.show((BUTTON, "Pay", {"enabled": False}), (BUTTON, "Open"))
    with pytest.raises(RuntimeError, match="greyed out"):
        use("click", "notepad", "Pay")

    def answer(code):
        """Make the app answer a click with an error code."""

        def fail(element):
            """Fail like Windows does."""
            raise comtypes.COMError(code, "technical", None)

        monkeypatch.setattr(screen, "_use", fail)

    answer(0x80131505 - 2**32)
    assert "Clicked Open" in use("click", "notepad", "Open")
    answer(-2147467259)
    with pytest.raises(RuntimeError, match="did not accept"):
        use("click", "notepad", "Open")


# ---------- Typing ----------


@pytest.mark.parametrize("text", ["hello", "नमस्ते क्\u200dष", "કેમ છો 👍", "x" * 120])
def test_typing_works_in_every_script_without_enter(pc, text):
    """The letters arrive unchanged, in the right box, and Enter is never pressed."""
    pc.show((EDIT, "Message"))
    use("type_text", "notepad", "Message", text=text)
    assert pc.log[:2] == ["front 7", "focus Message"] and "".join(pc.log[2:]) == text


@pytest.mark.parametrize("text", ["rm -rf\n", "a\rb", "a\tb", "a\x1bb", "a\u2028b", ""])
def test_text_that_acts_like_a_key_is_refused(text):
    """A line break would send a message or run a command without the question that Enter needs."""
    for name in ("type_text", "type_and_enter"):
        with pytest.raises(ValidationError):
            TOOLS[name].arguments.model_validate({"window": "w", "control": "c", "text": text})


def test_enter_sends_exactly_the_approved_text(pc):
    """What was in the box before is replaced, so nothing unapproved is sent with it."""
    pc.show((EDIT, "Message", {"value": "draft"}))
    use("type_and_enter", "notepad", "Message", text="hi")
    select_all = [("down", 0x11), ("down", 0x41), ("up", 0x41), ("up", 0x11)]
    assert pc.log[2:] == [*select_all, "hi", ("down", 0x0D), ("up", 0x0D)]


def test_enter_is_not_pressed_if_the_box_changed_the_text(pc):
    """An address bar can complete "bank" by itself, and Enter would open something nobody approved."""
    pc.show((EDIT, "Address"), (EDIT, "Terminal", {"tells_value": False}))
    pc.box = "bank.example"
    with pytest.raises(RuntimeError, match="Enter was not pressed"):
        use("type_and_enter", "notepad", "Address", text="bank")
    assert pc.log[2:] == ["bank"]
    with pytest.raises(RuntimeError, match="does not say what it contains"):
        TOOLS["type_and_enter"].aim(window="notepad", control="Terminal", text="x")


def test_long_text_is_not_replaced(pc):
    """RT must not delete a page the user wrote."""
    pc.show((DOCUMENT, "Editor", {"value": "line one\rline two"}), (EDIT, "Box", {"value": "x" * 201}))
    for control in ("Editor", "Box"):
        with pytest.raises(RuntimeError, match="would be lost"):
            TOOLS["type_and_enter"].aim(window="notepad", control=control, text="hi")
    assert pc.log == []


@pytest.mark.parametrize(
    ("thing", "problem"),
    [
        ((EDIT, "Box", {"password": True}), "passwords"),
        ((EDIT, "Password"), "passwords"),  # Its letters were made visible.
        ((EDIT, "Your passphrase"), "passwords"),
        ((EDIT, "Box", {"read_only": True}), "not a text box"),
        ((LINK, "Box"), "not a text box"),
    ],
)
def test_some_places_are_never_typed_in(pc, thing, problem):
    """Outside a text box, single letters are often shortcuts, such as "#" for delete in Gmail."""
    pc.show(thing)
    with pytest.raises((RuntimeError, PermissionError), match=problem):
        TOOLS["type_text"].aim(window="notepad", control=thing[1], text="hi")
    assert pc.log == []


@pytest.mark.parametrize("moved", ["window", "cursor"])
def test_typing_stops_when_the_focus_moves(pc, moved):
    """If another window appears halfway, the rest is not typed into it, and Enter is not pressed."""
    pc.show((EDIT, "Message"))
    send = pc.SendInput

    def send_then_move(*args):
        """Type one part, and then let something else take the focus."""
        if moved == "window":
            pc.front = 99
        else:
            pc.has_cursor = False
        return send(*args)

    pc.SendInput = send_then_move
    with pytest.raises(RuntimeError, match="stopped typing"):
        use("type_and_enter", "notepad", "Message", text="a" * 120)
    assert pc.log[2:] == ["a" * 50]


# ---------- Looking at a picture ----------


@pytest.fixture
def eyes(pc, monkeypatch):
    """Turn pictures on, with a pretend camera and a pretend AI. Both write down what they get."""
    settings = Settings(pictures_enabled=True)

    def picture(window):
        """Take a pretend picture. Real ones take a moment, so this must not run where RT itself runs."""
        assert threading.current_thread() is not threading.main_thread()
        pc.log.append(f"picture of {window.handle}")
        return b"jpeg"

    async def look(data, question):
        """Answer like an AI that can see."""
        pc.log.append((data, question))
        return "A cat on a sofa."

    monkeypatch.setattr(system, "window_picture", picture)
    monkeypatch.setattr(screen, "look", look)
    monkeypatch.setattr(screen, "settings", settings)
    pc.windows = [Window(7, "Cat\u200b.png - Paint", "mspaint", False)]
    return settings


SEEN = ["picture of 7", (b"jpeg", "What is this?")]


def test_an_ai_that_can_see_answers(pc, eyes):
    """The answer is outside text, because a picture can contain words written by anybody."""
    result, _ = ask("look_at_window", {"name": "paint", "question": "What is this?"})
    assert result.ok and result.untrusted and pc.log == SEEN
    assert result.text == "Window: Cat.png - Paint [mspaint]\nA cat on a sofa."


def test_the_question_names_the_real_window(pc, eyes):
    """RT asks each time, because the AI chooses the window. The question shows what Windows says."""
    result, [question] = ask("look_at_window", {"name": "", "question": "What is this?"})
    assert question == {"name": "Cat.png - Paint", "app": "mspaint", "question": "What is this?"}
    assert result.ok and pc.log == SEEN


def test_without_the_setting_no_picture_is_taken(pc, eyes):
    """Pictures are off until the user turns them on, and the AI can say where."""
    eyes.pictures_enabled = False
    result, questions = ask("look_at_window", {"question": "What is this?"}, tainted=True)
    assert not result.ok and "Settings" in result.text and questions == [] and pc.log == []


def test_before_rt_is_ready_there_are_no_pictures(pc, eyes, monkeypatch):
    """The settings and the AI are given to this action while RT starts."""
    for name in ("look", "settings"):
        with monkeypatch.context() as change:
            change.setattr(screen, name, None)
            result, _ = ask("look_at_window", {"question": "What is this?"})
            assert not result.ok and "not ready" in result.text and pc.log == []


def test_no_picture_of_rt_or_of_a_minimised_window(pc, eyes):
    """RT's window could show keys or its own questions. A minimised window has nothing to show."""
    pc.windows = [replace(pc.windows[0], minimised=True)]
    result, _ = ask("look_at_window", {"question": "What is this?"})
    assert not result.ok and "minimised" in result.text
    pc.windows, pc.owner = [replace(pc.windows[0], minimised=False)], os.getpid()
    for name in ("", "paint"):
        result, _ = ask("look_at_window", {"name": name, "question": "What is this?"})
        assert not result.ok and "own window" in result.text
    assert pc.log == []


@pytest.mark.parametrize(
    "change", [{"title": "My bank"}, {"app": "chrome"}, {"handle": 8}, {"minimised": True}]
)
def test_only_the_window_in_the_question_is_captured(pc, eyes, change):
    """The user said yes to what was there, and not to what came after it."""

    def swap():
        """Change one thing while the user is reading."""
        pc.windows = [replace(pc.windows[0], **change)]

    result, [_] = ask("look_at_window", {"question": "What is this?"}, swap, tainted=True)
    assert not result.ok and "changed" in result.text and pc.log == []


@pytest.mark.parametrize(
    ("thing", "allowed"),
    [
        ((EDIT, "Secret", {"password": True}), False),
        ((EDIT, "Password"), False),  # Its letters may have been made visible.
        ((LINK, "Forgot password?"), True),
    ],
)
def test_no_picture_while_a_password_box_is_visible(pc, eyes, thing, allowed):
    """A picture would show a password that was made visible."""
    pc.show((TEXT, "Welcome"), thing)
    result, _ = ask("look_at_window", {"question": "What is this?"})
    assert result.ok == allowed and (pc.log == SEEN) == allowed
    assert allowed or "password" in result.text


def test_an_app_that_does_not_answer_is_left_alone(pc, eyes, monkeypatch):
    """Taking its picture would wait until the app works again, and RT could not check for passwords."""

    def frozen(window):
        """Fail as Windows does after some seconds."""
        raise comtypes.COMError(-2146233083, None, None)

    monkeypatch.setattr(screen, "_look", frozen)
    result, _ = ask("look_at_window", {"question": "What is this?"})
    assert not result.ok and "does not answer" in result.text and pc.log == []
