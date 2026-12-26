"""Tests for starting RT."""

import asyncio
import json
import subprocess
import sys
from datetime import datetime, timedelta
from types import SimpleNamespace

import websockets

from rt import __main__ as main
from rt.app import App
from rt.brain.loop import Brain
from rt.brain.provider import Call, Reply
from rt.config import Settings
from rt.events import Error, Talking
from rt.notebook import Notebook
from rt.tools import screen

CALLBACKS = ("on_wake", "on_speech", "on_switch", "on_microphone_lost")
TRY = "from rt.__main__ import is_first; print(is_first(), flush=True); input()"


def test_only_one_rt_can_run(monkeypatch):
    """Two copies could press each other's "Yes". A copy that ended, even by a crash, does not count."""
    # A different name, so this also passes while RT is really running.
    code = TRY.replace("; print", "; import rt.__main__ as m; m.LOCK += ' test'; print", 1)

    def start():
        """Start a program that takes the lock, and return it with its answer."""
        program = subprocess.Popen(
            [sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        return program, program.stdout.readline().strip()

    first, answer_1 = start()
    second, answer_2 = start()
    for program in (first, second):
        program.kill()
        program.communicate()
    third, answer_3 = start()
    third.communicate("\n")
    assert (answer_1, answer_2, answer_3) == ("True", "False", "True")


def test_a_copy_running_as_administrator_counts(monkeypatch):
    """Windows then refuses to say more than "access denied" (5)."""
    windows = SimpleNamespace(CreateMutexW=lambda *args: 0)
    monkeypatch.setattr(main.ctypes, "WinDLL", lambda *args, **options: windows)
    monkeypatch.setattr(main.ctypes, "get_last_error", lambda: 5)
    assert not main.is_first()


class PretendAI:
    """Keeps a note when asked to, looks at a picture, and otherwise repeats what it was shown."""

    async def ready(self):
        """Say that it can be used."""
        return True

    async def ask(self, system, messages, tools):
        """Answer like an AI service."""
        if messages[-1]["role"] == "tool":
            return Reply("I will remember that.", [])
        if "remember where I park" in messages[-1]["content"]:
            return Reply("", [Call("remember", {"text": "I park on level 3"})])
        return Reply(messages[-1]["content"], [])

    async def look(self, system, question, picture):
        """Answer a question about a picture."""
        return f"{question} {picture.decode()}"


def test_all_parts_are_connected(monkeypatch, tmp_path):
    """Starts the real core and talks to it like the window: a note is kept and used, a reminder rings."""
    settings, log = Settings(provider_order=["gemini"]), []
    notebook = Notebook(tmp_path / "notebook.json")
    notebook.remind("Call Meera", datetime.now() + timedelta(hours=1))
    monkeypatch.setattr(main, "load_settings", lambda: settings)
    monkeypatch.setattr(main, "Notebook", lambda: notebook)
    monkeypatch.setattr(main, "starts_with_windows", lambda: True)
    monkeypatch.setattr(
        main, "Brain", lambda *args, **more: Brain(*args, **more, ais={"gemini": PretendAI()})
    )
    monkeypatch.setattr("rt.voice.wake.recorded_words", list)  # Not the ones of whoever runs this test.
    monkeypatch.setattr(main.Core, "show_window", lambda self: log.append("window"))
    monkeypatch.setattr(main.Core, "chime", lambda self: log.append("chime"))
    dials = {"volume": 37, "muted": False, "brightness": None, "battery": None, "charging": False}
    monkeypatch.setattr(main.Core, "dials", lambda self: dials)

    async def talk(core):
        """Act as the window."""
        address = core.url.split("/#")[0]
        async with websockets.connect(address.replace("http", "ws") + "/ws", origin=address) as window:

            async def until(kind, wanted):
                """Read what RT sends until the right message comes."""
                async with asyncio.timeout(5):
                    while True:
                        event = json.loads(await window.recv())
                        if event["type"] == kind and wanted(event):
                            return event

            await window.send(json.dumps({"type": "hello", "token": core.url.split("token=")[1]}))
            await until("notebook", lambda e: e["reminders"][0]["text"] == "Call Meera")
            await until("pc", lambda e: e["volume"] == 37)
            await window.send(json.dumps({"type": "text", "text": "Please remember where I park"}))
            await until("notebook", lambda e: [note["text"] for note in e["notes"]] == ["I park on level 3"])
            await until("message", lambda e: e["text"] == "I will remember that.")
            await window.send(json.dumps({"type": "text", "text": "Where is my car?"}))
            await until("message", lambda e: e["role"] == "rt" and "I park on level 3" in e["text"])
            notebook._now = lambda: datetime.now() + timedelta(hours=2)
            await until("notebook", lambda e: e["reminders"][0]["rang"])
            await until("state", lambda e: e["state"] == "speaking")
            again = {"type": "snooze_reminder", "id": notebook.reminders[0].id}
            await window.send(json.dumps(again))
            await until("notebook", lambda e: not e["reminders"][0]["rang"])
            await window.send(json.dumps(again | {"type": "remove_reminder"}))
            await until("notebook", lambda e: e["reminders"] == [])

    core = main.Core(text_only=True)
    core.start()
    try:
        asyncio.run(talk(core))
        assert log == ["window", "chime"]
        assert screen.settings is settings and settings.start_with_windows
        assert asyncio.run(screen.look(b"cat", "What is it?")) == "Gemini saw: What is it? cat"
    finally:
        core.stop()


def test_without_voice_there_is_no_conversation(tmp_path):
    """With --text-only, the button for it explains why, and the window does not say that RT listens."""
    events = []

    class Hub:
        """Keeps what the window is told."""

        async def emit(self, event):
            """Store one event."""
            events.append(event)

    async def go():
        """Press the button."""
        app = App(Hub(), Settings(), None, Notebook(tmp_path / "notebook.json"))
        silent = main.NoVoice(app)
        app.connect(None, silent, silent)
        await app.talk(True)

    asyncio.run(go())
    assert "--text-only" in next(event.text for event in events if isinstance(event, Error))
    assert Talking(on=True) not in events


def test_the_first_download_is_explained(monkeypatch):
    """It takes minutes, and RT hears nothing until it is over. So it says when it begins and ends."""
    sent, given = [], {}

    async def emit(event):
        """Act as the window."""
        sent.append(event.text)

    async def steps():
        """Connect a pretend microphone, and report a download from another thread, as the real one does."""
        main.make_voice(SimpleNamespace(**dict.fromkeys(CALLBACKS)), SimpleNamespace(emit=emit), Settings())
        for part in (0.1, 0.5, 1.0):
            await asyncio.to_thread(given["on_progress"], "ears-in", part)
            await asyncio.sleep(0.01)

    monkeypatch.setattr("rt.voice.listener.Listener", lambda **parts: given.update(parts))
    monkeypatch.setattr("rt.voice.speaker.Speaker", lambda *parts: None)
    asyncio.run(steps())
    assert sent == [
        "RT is downloading 676 MB to understand Hindi and Gujarati. This happens only once.",
        "RT now has everything to understand Hindi and Gujarati.",
    ]
