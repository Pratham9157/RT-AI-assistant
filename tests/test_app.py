"""Tests for how RT's parts work together, using simple stand-ins for each part."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from rt.answers import nearly_yes, yes_or_no
from rt.app import MAX_WAITING, REMIND_LOCKED, SAMPLE, TALK_OFF, TALK_ON, App
from rt.config import Settings
from rt.events import (
    Answer,
    Approval,
    Choice,
    ChoiceClosed,
    Choose,
    Error,
    ForgetNote,
    Listen,
    NotebookShown,
    PcShown,
    RemoveReminder,
    ResizeWindow,
    SendText,
    SnoozeReminder,
    StateChanged,
    Stop,
    Talk,
    Talking,
    TryVoice,
    UsePc,
)
from rt.notebook import Notebook
from rt.questions import (
    ASK,
    ASK_AGAIN,
    ASK_FOR_CLICK,
    ASK_WHOLE_TASK,
    KEEP_SECRETS,
    READ_OUTSIDE_TEXT,
    SURE,
)
from rt.safety import Turn
from rt.tools import registry
from rt.tools.registry import Risk, tool


class Parts:
    """Stand-ins for the brain, voice, microphone and window that record what happened."""

    def __init__(self, reply="done"):
        """Set the brain's reply, or an exception for it to raise."""
        self.reply, self.log, self.events = reply, [], []
        self.asked = asyncio.Event()
        self.shown = 0  # How often the window was brought forward.
        self.locked, self.cancelled = False, 0
        self.prepared = 0  # How often the brain was told that a request comes.
        self.talking = False
        self.problem = ""  # Why speech cannot be understood yet.
        self.volume = 50
        self.overheard = []
        self.go_on = asyncio.Event()

    async def emit(self, event):
        """Record an event for the window."""
        self.events.append(event)

    def show_window(self):
        """Act as the window coming forward, which happens for a question and for the wake word."""
        self.shown += 1
        if self.app._question:
            self.loop.call_soon_threadsafe(self.asked.set)

    def resize_window(self, small):
        """Act as the window changing its size."""
        self.log.append(f"small {small}")

    def is_locked(self):
        """Act as Windows saying whether the PC is locked."""
        return self.locked

    def cancel_power(self):
        """Act as Windows cancelling a shutdown."""
        self.cancelled += 1

    def dials(self):
        """Act as Windows saying how loud the PC is."""
        return {"volume": self.volume, "muted": False, "brightness": None, "battery": None, "charging": False}

    def chime(self):
        """Act as the sound of a reminder."""
        self.log.append("chime")

    async def handle(self, text, overheard, at=None):
        """Act as the brain. One chosen request leads to a risky action, and "slow" never finishes."""
        self.log.append(f"handle {text}")
        self.overheard.append(overheard)
        if text == "wait":
            await self.go_on.wait()
        if text == "slow":
            await asyncio.sleep(60)
        if text == self.act_on:
            await self.app.gate.run(*self.action, Turn(tainted=self.tainted))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def get_ready(self):
        """Act as the brain preparing for a request."""
        self.prepared += 1

    async def say(self, text, voice=None):
        """Act as the voice."""
        self.log.append(f"say {text}" + (f" as {voice}" if voice else ""))

    def start(self):
        """Act as the microphone opening."""
        self.log.append("mic on")

    def listen_now(self):
        """Act as the microphone hearing one request or answer."""
        self.log.append("listen")

    def talk(self, on):
        """Act as the microphone in an open conversation. Only a change is written down."""
        if on != self.talking:
            self.log.append("talk on" if on else "talk off")
        self.talking = on

    def not_ready(self):
        """Act as the speech models, which are missing if the test says so."""
        return self.problem

    def stop(self):
        """Act as the microphone closing. The voice uses a separate stand-in for stop."""
        self.log.append("mic off")


class Voice:
    """A voice stand-in whose stop is not confused with the microphone's."""

    def __init__(self, parts):
        """Share the log."""
        self.say, self._log = parts.say, parts.log
        self._stopped = asyncio.Event()
        self.paused = self._speaking = False

    def stop(self):
        """Go silent."""
        self.paused = self._speaking = False
        self._stopped.set()

    def pause(self):
        """Go silent, but keep the place."""
        self.paused = self._speaking

    def resume(self):
        """Go on, if there was anything left to say."""
        if self.paused:
            self._log.append("goes on")
        going_on, self.paused = self.paused, False
        return going_on

    def finish(self):
        """Act as if all was said."""
        self._speaking = False
        self._stopped.set()

    def speak_slowly(self, parts):
        """From now on, speak until stopped. Like the real voice, say() then returns as if all was said."""

        async def say(text, voice=None):
            """Begin to speak."""
            await parts.say(text, voice)
            self._speaking = True
            self._stopped.clear()
            await self._stopped.wait()

        self.say = say


DELETE = ("delete_file", {"path": str(Path.home() / "Documents" / "notes.txt")})


class Memory(Notebook):
    """A notebook that never touches the disk."""

    def __init__(self):
        """Start empty."""
        super().__init__(Path("does not exist"))

    def _save(self, **changed):
        """Keep the change without writing a file."""
        self._contents = self._contents.model_copy(update=changed)
        self.on_change()


def play(steps, reply="done", act_on="delete", action=DELETE, tainted=False, **settings):
    """Build RT from stand-ins, run the steps, and return what happened."""

    async def go():
        """Run inside one event loop."""
        parts = Parts(reply)
        parts.act_on, parts.action, parts.tainted = act_on, action, tainted
        parts.loop = asyncio.get_running_loop()
        parts.book = Memory()
        app = parts.app = App(parts, Settings(**settings), parts, parts.book)
        app.connect(parts, Voice(parts), parts)
        app.start()
        await steps(app, parts)
        if app._requests:
            await asyncio.wait_for(asyncio.gather(*app._requests, return_exceptions=True), 2)
        return parts

    return asyncio.run(go())


@pytest.fixture
def deleted(monkeypatch):
    """Provide two risky actions, and record whether they ran."""
    monkeypatch.setattr(registry, "TOOLS", {})
    monkeypatch.setattr("rt.safety.TOOLS", registry.TOOLS)
    ran = []

    @tool(Risk.RISKY)
    def delete_file(path: str):
        """Delete something."""
        ran.append(True)

    @tool(Risk.RISKY)
    def run_command(command: str):
        """Run a command."""
        ran.append(command)

    return ran


def test_text_is_answered_and_spoken():
    """The normal path ends with RT idle again."""

    async def steps(app, parts):
        """Type one request."""
        await app.on_message(SendText(type="text", text="ક્રોમ ખોલો"))

    parts = play(steps)
    assert parts.log == ["handle ક્રોમ ખોલો", "say done"]
    assert parts.events[-1] == StateChanged(state="idle")


def test_the_window_can_be_made_small():
    """The button in the window reaches Windows, and does not disturb a request."""

    async def steps(app, parts):
        """Press the button during a request."""
        await app.on_text("hi")
        await app.on_message(ResizeWindow(type="resize", small=True))
        await app.on_message(ResizeWindow(type="resize", small=False))

    log = play(steps).log
    assert [entry for entry in log if "small" in entry] == ["small True", "small False"] and "say done" in log


def test_typing_never_answers_a_question(deleted):
    """Typed words were sent before the question appeared, so they cannot approve it."""

    async def steps(app, parts):
        """Ask for something risky, then type a yes phrase."""
        await app.on_text("delete")
        await parts.asked.wait()
        await app.on_text("yes, do it")

    assert "handle yes, do it" in play(steps).log and deleted == []


@pytest.mark.parametrize("interruption", ["stop", "new request"])
def test_interrupting_closes_the_question(deleted, interruption):
    """After an interruption, the old question can no longer be approved."""

    async def steps(app, parts):
        """Interrupt while a question is open, then approve it late."""
        await app.on_text("delete")
        await parts.asked.wait()
        question = next(e for e in parts.events if isinstance(e, Approval))
        await app.on_message(
            Stop(type="stop") if interruption == "stop" else SendText(type="text", text="hello")
        )
        await app.on_message(Answer(type="answer", id=question.id, approved=True))

    play(steps)
    assert deleted == []


def test_new_request_replaces_the_old_one():
    """Only the newest request gets a reply."""

    async def steps(app, parts):
        """Start something slow, then ask for something else."""
        await app.on_text("slow")
        await asyncio.sleep(0)
        await app.on_text("quick")

    assert play(steps).log == ["handle slow", "handle quick", "say done"]


def test_microphone_is_off_unless_chosen():
    """RT opens the microphone only for the button, and closes it after the request."""

    async def type_only(app, parts):
        """Type without touching the microphone."""
        await app.on_text("hi")

    async def press_button(app, parts):
        """Press the button, then speak."""
        await app.on_message(Listen(type="listen"))
        await app.on_speech("hi")

    assert "mic on" not in play(type_only).log
    assert play(press_button).log == ["mic on", "listen", "mic off", "handle hi", "say done"]


@pytest.mark.parametrize("wake_word", [False, True])
def test_stop_while_listening_drops_what_was_heard(wake_word):
    """Stop closes the microphone. It opens again only if RT should wait for its wake word."""

    async def steps(app, parts):
        """Press the microphone button, then Stop."""
        await app.on_message(Listen(type="listen"))
        await app.on_message(Stop(type="stop"))

    parts = play(steps, wake_word_enabled=wake_word)
    assert parts.log == ["mic on", "listen", "mic off"] + ["mic on"] * wake_word
    assert parts.events[-1] == StateChanged(state="idle")


def test_wake_word_keeps_the_microphone_open():
    """With the wake word on, the microphone opens at start and stays open."""

    async def steps(app, parts):
        """Make one spoken request."""
        await app.on_wake()
        await app.on_speech("hi")

    assert play(steps, wake_word_enabled=True).log == ["mic on", "handle hi", "say done"]


def test_failure_is_reported_without_private_details():
    """RT recovers from an error, and does not show its text, which could contain secrets."""

    async def steps(app, parts):
        """Make a request that fails."""
        await app.on_text("hi")

    events = play(steps, reply=RuntimeError("secret-key-123")).events
    assert [e for e in events if isinstance(e, Error)] and "secret-key-123" not in str(events)
    assert events[-1] == StateChanged(state="idle")


async def speak(app, text):
    """Press the microphone button and say something."""
    await app.on_message(Listen(type="listen"))
    await app.on_speech(text)


def settle():
    """Let every task that is ready run. A busy PC needs a little longer to start a thread."""
    return asyncio.sleep(0.05)


@pytest.mark.parametrize(("yes", "ran"), [("हाँ, कर दो।", [True]), ("नहीं", [])])
def test_spoken_request_is_asked_and_answered_aloud(deleted, yes, ran):
    """RT asks in the user's language, then listens. The window comes forward as well."""

    async def steps(app, parts):
        """Ask by voice for something risky, wait for the spoken question, and answer it."""
        await app.on_message(Listen(type="listen"))
        await app.on_speech("मेरी फ़ाइल हटा दो")
        await parts.asked.wait()
        await settle()
        assert parts.log[-2:] == ["mic on", "listen"]  # Listening again, after the question.
        await app.on_speech(yes)

    parts = play(steps, act_on="मेरी फ़ाइल हटा दो")
    assert deleted == ran and parts.shown == 1
    question = next(each for each in said(parts) if ASK["hi"] in each)
    assert question.startswith("notes.txt in Documents को Recycle Bin में")
    assert parts.log.count("mic on") == parts.log.count("mic off") == 2  # The microphone ends up closed.


@pytest.mark.parametrize(
    ("heard", "ran"),
    [
        (("નવ", "नौ", "No"), []),
        (("यस डू इट", "Yes, do it"), [True]),
        (("हाँ कर दो", "Nah, no", "no"), []),  # If one of them is a no, it is a no.
    ],
)
def test_a_short_answer_counts_in_any_language(deleted, heard, ran):
    """ "No" sounds like the Hindi and Gujarati words for nine, so RT looks at all ways to write it."""

    async def steps(app, parts):
        """Ask by voice for something risky, and answer it."""
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        await app.on_speech(*heard)
        await settle()
        assert app._question is None

    play(steps)
    assert deleted == ran


def test_unclear_answer_is_asked_again_and_never_counts(deleted):
    """A misheard answer is neither a yes nor a new request."""

    async def steps(app, parts):
        """Give useless answers, then a clear one."""
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        for useless in ("yes but", "", "what was that", "yesterday"):
            await app.on_speech(useless)
            await settle()
            assert deleted == [] and parts.log[-1] == "listen"
        await app.on_speech("yes do it")

    parts = play(steps)
    assert deleted == [True]
    assert parts.log.count(f"say {ASK_AGAIN['en']}") == 1  # After that RT only listens, without nagging.
    assert [entry for entry in parts.log if entry.startswith("handle")] == ["handle delete"]


@pytest.mark.parametrize(("second", "ran"), [("yes", [True]), ("હા", [True]), ("no", []), ("", [])])
def test_a_short_yes_needs_a_second_one(deleted, second, ran):
    """ "Yes" is heard in small talk and in noise, so RT asks "Really?" and does nothing before that."""

    async def steps(app, parts):
        """Say only yes, and then something else."""
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        await app.on_speech("yes")
        await settle()
        assert deleted == [] and said(parts)[-1] == SURE["en"] and parts.log[-1] == "listen"
        await app.on_speech(second)
        await settle()
        assert deleted == ran
        await app.stop()

    play(steps)


def test_no_take_the_other_one_reaches_the_ai(deleted):
    """What the user says besides "no" holds the next step."""

    async def steps(app, parts):
        """Refuse, and say what to do instead."""
        answers, answer = [], app.gate.answer
        app.gate.answer = lambda *given: answers.append(given[1:]) or answer(*given)
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        await app.on_speech("no, take the other one")
        assert answers == [(False, "no, take the other one")]

    play(steps)
    assert deleted == []


def test_typed_request_never_opens_the_microphone(deleted):
    """Someone who types is asked on screen only."""

    async def steps(app, parts):
        """Type something risky and click yes."""
        await app.on_text("delete")
        await parts.asked.wait()
        await settle()
        question = next(e for e in parts.events if isinstance(e, Approval))
        await app.on_message(Answer(type="answer", id=question.id, approved=True))

    parts = play(steps)
    assert deleted == [True] and "mic on" not in parts.log


def test_click_ends_the_spoken_question(deleted):
    """After a click, the microphone closes and a late spoken yes does nothing."""

    async def steps(app, parts):
        """Click no while RT is listening for the answer, then say yes too late."""
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        question = next(e for e in parts.events if isinstance(e, Approval))
        await app.on_message(Answer(type="answer", id=question.id, approved=False))
        await settle()
        assert parts.log.count("mic on") == parts.log.count("mic off")
        await app.on_speech("yes do it")

    assert "handle yes do it" not in play(steps).log  # It is not a new request either.
    assert deleted == []


def states(parts):
    """List what the window showed, in order."""
    return [event.state for event in parts.events if isinstance(event, StateChanged)]


@pytest.mark.parametrize("how", ["button", "wake word"])
def test_the_window_says_listening_as_long_as_the_microphone_is_on(how):
    """An earlier request may still be running, and must not replace "Listening" with "Thinking"."""

    async def steps(app, parts):
        """Call RT during a request that keeps working, finishes, and has something to say."""
        go_on = asyncio.Event()

        async def handle(text, overheard, at=None):
            """Act as the brain, and report states like the real one."""
            await app.emit(StateChanged(state="thinking"))
            await go_on.wait()
            await app.emit(StateChanged(state="acting"))
            return "done"

        parts.handle = handle
        await app.on_text("first")
        await settle()
        await (app.listen() if how == "button" else app.on_wake())
        go_on.set()
        await settle()
        assert states(parts)[:2] == ["thinking", "listening"] and set(states(parts)[1:]) == {"listening"}
        assert not [entry for entry in parts.log if entry.startswith("say")]  # RT would hear itself.
        await app.on_speech("")
        assert states(parts)[-1] == "idle"  # The request ended meanwhile.

    play(steps, wake_word_enabled=how == "wake word")


def test_after_hearing_nothing_the_running_request_is_shown_again():
    """The window goes back to what RT is really doing."""

    async def steps(app, parts):
        """Call RT during a request, and say nothing."""
        await app.on_text("slow")
        await settle()
        await app.emit(StateChanged(state="acting"))
        await app.listen()
        await app.on_speech("")
        assert states(parts)[-2:] == ["listening", "acting"]
        await app.stop()

    assert states(play(steps))[-1] == "idle"


def test_a_question_ends_listening(deleted):
    """The user called RT while a request was running, and then that request asked something."""

    async def steps(app, parts):
        """Listen, let the question appear, and answer no."""
        await app.on_text("delete")
        await app.listen()
        await parts.asked.wait()
        await settle()
        assert states(parts)[-1] != "listening" and parts.log.count("mic off") == 1
        question = next(e for e in parts.events if isinstance(e, Approval))
        await app.on_message(Answer(type="answer", id=question.id, approved=False))

    play(steps)
    assert deleted == []


def test_the_wake_word_shows_the_window():
    """RT may have misheard its name, so the user must see that it is listening. Not on a locked PC."""

    async def steps(app, parts):
        """Say the wake word."""
        parts.locked = locked
        await app.on_wake()

    for locked in (False, True):
        assert play(steps, wake_word_enabled=True).shown == (not locked)


def test_hearing_nothing_returns_to_idle():
    """Silence after the wake word is not a request."""

    async def steps(app, parts):
        """Wake RT and say nothing."""
        await app.on_wake()
        await app.on_speech("")

    parts = play(steps, wake_word_enabled=True)
    assert parts.log == ["mic on"] and parts.events[-1] == StateChanged(state="idle")


def test_lost_microphone_is_explained():
    """If the microphone cannot open, the user is told and RT stops showing "Listening"."""

    async def steps(app, parts):
        """Press the button without a working microphone."""

        def broken():
            """Fail as the sound system does."""
            raise OSError("no device")

        parts.start = broken
        await app.on_message(Listen(type="listen"))

    events = play(steps).events
    assert "microphone" in events[-2].text and events[-1] == StateChanged(state="idle")


def test_rt_starts_without_a_microphone():
    """With the wake word on and no microphone, RT explains it and can still be used by typing."""

    async def steps(app, parts):
        """Start again after the microphone was unplugged, then type."""

        def broken():
            """Fail as the sound system does."""
            raise OSError("no device")

        parts.start = broken
        app.restart_microphone()
        await settle()
        await app.on_text("hi")

    parts = play(steps, wake_word_enabled=True)
    assert "microphone" in next(e.text for e in parts.events if isinstance(e, Error))
    assert parts.log[-2:] == ["handle hi", "say done"]


def test_failed_voice_still_shows_the_reply():
    """If RT cannot speak, it says so on screen and carries on."""

    async def steps(app, parts):
        """Ask while the voice service is down."""

        async def silent(text, voice=None):
            """Fail as the voice does."""
            raise RuntimeError("no voice")

        app._speaker.say = silent
        await app.on_text("hi")

    events = play(steps).events
    assert "aloud" in next(e.text for e in events if isinstance(e, Error))
    assert events[-1] == StateChanged(state="idle")


# ---------- Attacks found by the security review ----------

COMMAND = ("run_command", {"command": "Get-Process"})


@pytest.mark.parametrize("case", [{}, {"action": COMMAND}, {"tainted": True}])
def test_every_question_can_be_answered_by_voice(deleted, case):
    """Whatever RT asks, a user who talks to RT needs no mouse. RT says it aloud first."""

    async def steps(app, parts):
        """Ask by voice, and approve by voice."""
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        assert deleted == []
        await app.on_speech("yes, do it")

    parts = play(steps, **case)
    assert len(deleted) == 1
    (question,) = [each for each in said(parts) if ASK["en"] in each]
    assert (READ_OUTSIDE_TEXT["en"] in question) == ("tainted" in case)


def test_without_spoken_replies_a_question_needs_a_click(deleted):
    """RT did not say what it is about to do, so a yes would be an answer to nothing."""

    async def steps(app, parts):
        """Ask by voice, then try to approve by voice."""
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        await speak(app, "yes do it")
        assert deleted == [] and app._question
        await speak(app, "no")  # A no still works.

    play(steps, voice_replies=False)
    assert deleted == []


def test_voices_cannot_approve_a_typed_request(deleted):
    """Another person or a video in the room cannot approve what the user typed."""

    async def steps(app, parts):
        """Type a request, then let somebody else wake RT and agree."""
        await app.on_text("delete")
        await parts.asked.wait()
        await app.on_wake()
        await app.on_speech("yes do it")
        assert app._question
        await app.stop()

    play(steps, wake_word_enabled=True)
    assert deleted == []


@pytest.mark.parametrize("how", [Listen(type="listen"), TryVoice(type="try_voice", voice="emma")])
def test_a_question_that_was_cut_off_needs_more_than_one_yes(deleted, how):
    """Who hears only "I want to mo..." may not know what a yes would allow. RT does not say it all again."""

    async def steps(app, parts):
        """Cut the question off, and say yes twice."""
        spoken, say = app._speaker, app._speaker.say
        await speak(app, "delete")
        spoken.speak_slowly(parts)
        await parts.asked.wait()
        await settle()
        await app.on_message(how)
        await settle()
        spoken.say = say
        await speak(app, "yes, do it")
        await settle()
        assert deleted == [] and app._question
        await app.on_speech("yes")

    parts = play(steps)
    assert deleted == [True] and said(parts)[-2:] == [SURE["en"], "done"]


@pytest.mark.parametrize("cuts", [0, 1, 2])
def test_a_warning_that_was_cut_off_is_said_again(deleted, cuts):
    """After RT read a page, the user should hear that it may be behind the question. RT repeats it once."""

    async def steps(app, parts):
        """Cut the question off, or listen to it, and always agree."""
        spoken, say = app._speaker, app._speaker.say
        await speak(app, "delete")
        spoken.speak_slowly(parts)
        await parts.asked.wait()
        await settle()
        for _ in range(cuts):
            await speak(app, "yes, do it")
            await settle()
        spoken.say = say
        if cuts < 2:
            spoken.finish()  # This time the user listens to the end.
            await settle()
            await app.on_speech("yes")
            await settle()
        assert deleted == [] and said(parts)[-1] == SURE["en"]
        assert len([each for each in said(parts) if READ_OUTSIDE_TEXT["en"] in each]) == (
            1 if cuts == 0 else 2
        )
        if cuts == 2:
            spoken.finish()
            await settle()
        await app.on_speech("yes")

    play(steps, tainted=True)
    assert deleted == [True]


PLAY = ("click", {"window": "Spotify", "control": "Play Tum Hi Ho"})


@pytest.fixture
def played(monkeypatch):
    """Provide a harmless click, which RT asks about only if it asks before every step."""
    monkeypatch.setattr(registry, "TOOLS", {})
    monkeypatch.setattr("rt.safety.TOOLS", registry.TOOLS)
    ran = []

    @tool(Risk.RISKY, untrusted_output=True)
    def click(window: str, control: str):
        """Click something."""
        ran.append(control)

    return ran


@pytest.mark.parametrize(
    "answer", [["હા"], ["हाँ"], ["yes"], ["હા વગાડ"], ["હા કરી દે", "हाँ करी दे", "How c they they?"]]
)
def test_one_short_yes_is_enough_for_something_harmless(played, answer):
    """A second question before each step of a song would only annoy."""

    async def steps(app, parts):
        """Say yes once."""
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        await app.on_speech(*answer)

    parts = play(steps, action=PLAY)
    assert played == ["Play Tum Hi Ho"] and SURE["en"] not in said(parts)


def test_a_clear_yes_may_interrupt_a_harmless_question(played):
    """The user knows what they asked for. Before something dangerous they have to hear all of it."""

    async def steps(app, parts):
        """Say yes while RT is still asking. A "hm" is no answer then."""
        app._speaker.speak_slowly(parts)
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        await app.on_wake()
        await app.on_speech("yes", over_voice=True)  # Common in small talk, and heard in noise.
        await settle()
        assert played == []
        await app.on_wake()
        await app.on_speech("હા, કરી દે", over_voice=True)
        await settle()
        assert played == ["Play Tum Hi Ho"]
        await app.stop()

    play(steps, action=PLAY)


def test_a_typed_harmless_request_still_needs_a_click(played):
    """Who typed did not choose to be heard, and somebody else in the room could say yes."""

    async def steps(app, parts):
        """Type, and let somebody say yes."""
        await app.on_message(SendText(type="text", text="delete"))
        await parts.asked.wait()
        await app.on_wake()
        await app.on_speech("yes, do it")
        await settle()
        assert played == []
        await app.stop()

    play(steps, action=PLAY)


def test_a_video_that_rt_opened_cannot_say_yes(deleted, monkeypatch):
    """The gate marks such a question. RT asks for a click, once more after a yes, and a spoken no counts."""

    async def steps(app, parts):
        """Let the video talk, and then say no."""
        emit = app.gate._emit

        async def marked(event):
            """Act as if RT had opened a video after it read a page."""
            await emit(event.model_copy(update={"by_click": True}) if isinstance(event, Approval) else event)

        app.gate._emit = marked
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        for _ in range(4):
            await app.on_speech("yes, do it")
            await settle()
        assert deleted == [] and app._question
        await app.on_wake()  # RT does not listen for ever.
        await app.on_speech("no")

    parts = play(steps)
    assert deleted == [] and len([each for each in said(parts) if ASK_FOR_CLICK["en"] in each]) == 2


def test_with_the_setting_the_song_just_plays(played):
    """The shared settings reach the safety gate, also when the user changes them later."""

    async def steps(app, parts):
        """Turn it on, and ask for the song."""
        app._settings.only_ask_if_dangerous = True
        await speak(app, "delete")
        await settle()

    assert played == [] and not [e for e in play(steps, action=PLAY).log if ASK["en"] in str(e)]
    assert played == ["Play Tum Hi Ho"]


def test_rt_cannot_agree_with_itself():
    """If the microphone hears RT's own question, that is no answer."""
    for sentences in (SURE, ASK, ASK_WHOLE_TASK):
        for sentence in sentences.values():
            assert not yes_or_no(sentence) and not nearly_yes(sentence.strip("?")), sentence


def test_a_question_that_was_cut_off_is_asked_again(deleted):
    """If the user said something else, RT begins again, because they do not know what it is about."""

    async def steps(app, parts):
        """Cut the question off, and say something that is no answer."""
        spoken, say = app._speaker, app._speaker.say
        await speak(app, "delete")
        spoken.speak_slowly(parts)
        await parts.asked.wait()
        await settle()
        spoken.say = say
        await speak(app, "what was that")
        await settle()
        await app.stop()

    assert len([each for each in said(play(steps)) if ASK["en"] in each]) == 2


def test_an_old_yes_is_dropped_when_the_question_ends(deleted):
    """A slow PC can need longer to write something down than RT needs to ask."""

    async def steps(app, parts):
        """Let somebody begin to speak while the window comes forward."""
        await app.talk(True)
        show = parts.show_window

        def slowly():
            """Bring the window forward, and hear something meanwhile."""
            app._hearing = True
            show()

        parts.show_window = slowly
        await talk(app, "delete")
        await parts.asked.wait()
        await settle()
        # The restart throws away what was heard until then.
        question = next(i for i, entry in enumerate(parts.log) if entry.startswith("say I want"))
        assert parts.log[question + 1 :] == ["mic off", "mic on", "listen"]
        await app.stop()

    play(steps)


def test_words_from_before_the_question_do_not_count(deleted):
    """Something said just before the question appears, and recognised just after, is ignored."""

    async def steps(app, parts):
        """Say something while RT is working, and deliver it while RT still reads the question aloud."""
        finished = asyncio.Event()

        async def say_slowly(text, voice=None):
            """Speak until the test says that RT has finished."""
            await parts.say(text)
            await finished.wait()

        app._speaker.say = say_slowly
        await speak(app, "delete")
        await app.on_wake()
        await parts.asked.wait()
        await settle()
        await app.on_speech("yes do it")
        assert app._question
        finished.set()
        await settle()
        # The microphone restarts before RT asks, which throws away the sound recorded until then.
        question = next(i for i, entry in enumerate(parts.log) if entry.startswith("say I want"))
        assert parts.log[question - 2 : question] == ["mic off", "mic on"]
        await app.stop()

    play(steps, wake_word_enabled=True)
    assert deleted == []


def test_unheard_question_cannot_be_approved_by_voice(deleted):
    """If RT could not say the question, a yes would be an answer to nothing."""

    async def steps(app, parts):
        """Fail to speak, then hear a yes."""

        async def silent(text, voice=None):
            """Fail as the voice does."""
            raise RuntimeError("no voice")

        app._speaker.say = silent
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        assert parts.log.count("listen") == 1  # Only for the request.
        await speak(app, "yes do it")
        assert app._question
        await app.stop()

    play(steps)
    assert deleted == []


def test_locked_pc_ignores_voices():
    """Nobody can use RT by voice while the lock screen is showing."""

    async def steps(app, parts):
        """Lock the PC, then try the wake word and a request that was already being heard."""
        parts.locked = True
        await app.on_wake()
        assert parts.log == ["mic on", "mic off", "mic on"]  # The request being recorded is thrown away.
        await app.on_speech("open chrome")
        await speak(app, "open chrome")

    assert not [entry for entry in play(steps, wake_word_enabled=True).log if entry.startswith("handle")]


@pytest.mark.parametrize("on", [True, False])
def test_locked_pc_ignores_on_and_off(on):
    """Otherwise a stranger could make RT listen to everything, and the owner would find it so."""

    async def steps(app, parts):
        """Let RT hear its name while the PC is unlocked, and lock the PC before the rest is understood."""
        await app.talk(not on)
        await app.on_wake()
        parts.locked = True
        await app.on_switch(on)
        assert app._talking is not on

    play(steps, wake_word_enabled=True)


def slow_to_stop(parts):
    """Make the brain take a moment to tidy up when it is interrupted, and return what is running."""
    running = []

    async def handle(text, overheard, at=None):
        """Work until interrupted, and write down everything that runs at this moment."""
        running.append(text)
        parts.log.append(" + ".join(running))
        try:
            await asyncio.sleep(60)
        finally:
            await asyncio.sleep(0.05)
            running.remove(text)

    parts.handle = handle
    return running


def test_requests_never_overlap():
    """A new request waits until the old one has tidied up, so two never control the PC at once."""

    async def steps(app, parts):
        """Interrupt one request with another."""
        slow_to_stop(parts)
        await app.on_text("one")
        await settle()
        await app.on_text("two")
        await asyncio.sleep(0.15)
        await app.stop()

    assert play(steps).log == ["one", "two"]  # Overlapping would show "one + two".


def test_stop_reaches_requests_that_are_still_waiting():
    """Requests that arrive while an old one is tidying up never run after Stop."""

    async def steps(app, parts):
        """Keep the old request busy tidying up, send two more, then press Stop."""
        running = slow_to_stop(parts)
        await app.on_text("one")
        await settle()
        await app.on_text("two")
        await app.on_text("three")
        await app.on_message(Stop(type="stop"))
        await asyncio.sleep(0.15)
        assert not running

    parts = play(steps)
    assert parts.log == ["one"] and parts.events[-1] == StateChanged(state="idle")


@pytest.mark.parametrize("how", ["click", "cancel", "रुको"])
def test_stop_cancels_a_shutdown(how):
    """The Stop button and the user's voice work on a countdown without needing an AI."""

    async def steps(app, parts):
        """Stop it in one of the ways."""
        if how == "click":
            await app.on_message(Stop(type="stop"))
        else:
            await speak(app, how)
        assert parts.cancelled == 1

    assert not [entry for entry in play(steps).log if entry.startswith("handle")]


def test_replies_can_stay_on_the_screen():
    """With spoken replies off, no reply text is sent to the online voice service."""

    async def steps(app, parts):
        """Make one request."""
        await app.on_text("hi")

    assert play(steps, voice_replies=False).log == ["handle hi"]


# ---------- An open conversation, from "RT on" to "RT off" ----------


async def talk(app, *text):
    """Say a sentence in an open conversation."""
    await app.on_wake()
    await app.on_speech(*text)


@pytest.mark.parametrize("wake_word", [False, True])
def test_a_conversation_goes_on_until_it_is_ended(wake_word):
    """The microphone stays open between requests. The window is told once, and shows it all the time."""

    async def steps(app, parts):
        """Say "RT on", talk, and say "RT off"."""
        await app.on_wake()
        await app.on_switch(True)
        shown = parts.shown
        await talk(app, "hi")
        await settle()
        assert states(parts)[-1] == "idle" and parts.log.count("mic off") == 0
        assert parts.shown == shown  # The window does not jump in front of the user's work every time.
        await app.on_wake()
        await app.on_switch(False)
        assert states(parts)[-1] == "idle"

    parts = play(steps, wake_word_enabled=wake_word)
    assert said(parts) == [TALK_ON["en"], "done", TALK_OFF["en"]]
    assert [event.on for event in parts.events if isinstance(event, Talking)] == [True, False]
    assert parts.overheard == [True]
    assert parts.log.count("mic off") == (not wake_word) and parts.log.count("talk off") == 1


@pytest.mark.parametrize("how", ["voice", "click"])
def test_no_conversation_before_rt_can_understand_it(how):
    """What RT hears in a conversation stays on this PC. Without the models it would not know "RT off"."""

    async def steps(app, parts):
        """Try it during the first download."""
        parts.problem = "still downloading"
        if how == "click":
            await app.on_message(Talk(type="talk", on=True))
        else:
            await app.on_message(Listen(type="listen"))
            await app.on_switch(True)
        assert not app._talking and not parts.talking

    parts = play(steps)
    assert [event.text for event in parts.events if isinstance(event, Error)] == ["still downloading"]
    assert Talking(on=True) not in parts.events and said(parts) == []
    assert parts.log.count("mic on") == parts.log.count("mic off")


def test_after_a_click_on_end_nothing_is_carried_out():
    """What was half heard at that moment is dropped."""

    async def steps(app, parts):
        """Click while somebody speaks."""
        await app.talk(True)
        await app.on_wake()
        await app.on_message(Talk(type="talk", on=False))
        await app.on_speech("open chrome")

    assert not [entry for entry in play(steps).log if entry.startswith("handle")]


def test_end_also_ends_the_question_that_rt_reads_out():
    """Otherwise RT would turn the microphone on again after it, to hear the answer."""

    async def steps(app, parts):
        """Click on "End" while RT reads out the choices."""
        asks(parts)
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "open my mail")
        await settle()
        await app.on_message(Talk(type="talk", on=False))
        app._speaker.stop()  # The sentence would end now.
        await settle()
        assert parts.log[-1] == "mic off" and app._choice  # It can still be answered with a click.
        await app.stop()

    play(steps)


def test_on_does_not_talk_over_a_request():
    """The bar in the window shows it, and RT may be about to speak."""

    async def steps(app, parts):
        """Say "RT on" while RT is working."""
        await app.on_text("slow")
        await settle()
        await app.on_wake()
        await app.on_switch(True)
        assert said(parts) == [] and app._talking
        await app.stop()

    play(steps, wake_word_enabled=True)


def test_the_window_shows_what_rt_does_while_another_request_waits():
    """The sentence has ended, so "Listening" would be wrong."""

    async def steps(app, parts):
        """Say something while RT is thinking."""
        await app.talk(True)
        await talk(app, "slow")
        await settle()
        await app.emit(StateChanged(state="thinking"))
        await talk(app, "and this")
        assert states(parts)[-2:] == ["listening", "thinking"]
        await app.stop()

    play(steps)


def test_a_click_begins_and_ends_it_too():
    """The window shows it, so RT says nothing. It also works with the wake word turned off."""

    async def steps(app, parts):
        """Click twice."""
        await app.on_message(Talk(type="talk", on=True))
        await app.on_message(Talk(type="talk", on=False))

    assert play(steps).log == ["mic on", "talk on", "talk off", "mic off"]


def test_in_a_conversation_requests_wait_their_turn():
    """The next sentence does not cut off the work on the one before. A typed request still does."""

    async def steps(app, parts):
        """Talk on while RT works."""
        await app.talk(True)
        await talk(app, "wait")
        await settle()
        for number in range(MAX_WAITING + 2):  # The last ones are dropped, because nobody asks so much.
            await talk(app, f"{number}")
        await settle()
        assert parts.log[-1] == "handle wait"
        parts.go_on.set()
        await settle()
        await talk(app, "slow")
        await settle()
        await app.on_text("typed")

    handled = [entry for entry in play(steps).log if entry.startswith("handle")]
    assert handled == ["handle wait", "handle 0", "handle 1", "handle 2", "handle slow", "handle typed"]


@pytest.mark.parametrize("words", [("stop",), ("रुको",), ("બસ કરો",), ("સ્ટાફ", "Stop.")])
def test_stop_by_voice_needs_no_ai(words):
    """It works at once on everything that runs and waits, and the conversation stays open."""

    async def steps(app, parts):
        """Keep RT busy, then say stop."""
        await app.talk(True)
        await talk(app, "slow")
        await talk(app, "second")
        await settle()
        await talk(app, *words)
        await settle()
        assert not app._requests and states(parts)[-1] == "idle"
        await talk(app, "hi")
        await settle()

    parts = play(steps)
    assert [entry for entry in parts.log if entry.startswith("handle")] == ["handle slow", "handle hi"]
    assert parts.talking


@pytest.mark.parametrize("word", ["stop", "रुक जाओ", "બસ"])
def test_stop_also_ends_everything_during_a_question(deleted, word):
    """It is more than a no: what waits behind the question does not run either."""

    async def steps(app, parts):
        """Say stop when RT asks for a permission."""
        await app.talk(True)
        await talk(app, "delete")
        await talk(app, "second")
        await parts.asked.wait()
        await settle()
        await talk(app, word)
        await settle()
        assert not app._requests and app._question is None and parts.cancelled == 1
        await app.on_message(Talk(type="talk", on=False))

    log = play(steps).log
    assert deleted == [] and [entry for entry in log if entry.startswith("handle")] == ["handle delete"]


def test_a_conversation_survives_a_recording_and_new_settings():
    """Both close the microphone for a moment."""

    async def steps(app, parts):
        """Restart the microphone as rt/preferences.py does."""
        await app.talk(True)
        app.close_microphone()
        parts.talking = False  # A real listener forgets it, too.
        app.restart_microphone()
        assert parts.log[-2:] == ["mic on", "talk on"]

    play(steps)


def test_off_during_a_question_means_no(deleted):
    """After "RT off" nobody listens for the answer any more."""

    async def steps(app, parts):
        """Let RT ask, and end the conversation."""
        await app.talk(True)
        await talk(app, "delete")
        await parts.asked.wait()
        await settle()
        await app.on_wake()
        await app.on_switch(False)
        await settle()
        assert app._question is None

    play(steps)
    assert deleted == []


def test_off_always_counts():
    """RT may have stopped listening while it was working "RT off" out. It also says that it heard it."""

    async def steps(app, parts):
        """End the conversation at such a moment, while a request is running."""
        await app.talk(True)
        await talk(app, "slow")
        await settle()
        await app.on_switch(False)
        assert not app._talking and said(parts) == [TALK_OFF["en"]]
        await app.on_switch(True)  # The other way round, RT must not begin to listen by mistake.
        assert not app._talking
        await app.stop()

    play(steps)


def test_talk_between_people_is_no_answer(deleted):
    """While a question is open they may go on talking. RT neither acts nor asks again every time."""

    async def steps(app, parts):
        """Let RT ask, talk about something else, and then answer."""
        await app.talk(True)
        await talk(app, "delete")
        await parts.asked.wait()
        await settle()
        for talking in ("did you see the match yesterday", "what a goal", "unbelievable"):
            await talk(app, talking)
            await settle()
        assert deleted == [] and app._question
        await talk(app, "yes do it")

    parts = play(steps)
    assert deleted == [True] and parts.log.count(f"say {ASK_AGAIN['en']}") == 1
    assert [entry for entry in parts.log if entry.startswith("handle")] == ["handle delete"]


def test_a_locked_pc_hears_nothing_of_a_conversation():
    """It goes on after unlocking."""

    async def steps(app, parts):
        """Talk while the PC is locked, and after that."""
        await app.talk(True)
        parts.locked = True
        await talk(app, "open chrome")
        await app.on_wake()
        await app.on_switch(False)
        parts.locked = False
        await talk(app, "hi")

    parts = play(steps)
    assert [entry for entry in parts.log if entry.startswith("handle")] == ["handle hi"] and parts.talking


def test_a_lost_microphone_ends_the_conversation():
    """The window must not go on saying that RT listens."""

    async def steps(app, parts):
        """Unplug the microphone."""
        await app.talk(True)
        await app.on_microphone_lost("gone")

    events = play(steps).events
    assert events[-3] == Talking(on=False) and events[-1] == StateChanged(state="idle")


def test_words_that_were_not_for_rt_get_no_answer():
    """The brain gives an empty reply then, so RT says nothing."""

    async def steps(app, parts):
        """Hear the TV."""
        await app.talk(True)
        await talk(app, "and now the weather")

    parts = play(steps, reply="")
    assert said(parts) == [] and states(parts)[-1] == "idle"


def test_a_voice_can_be_tried():
    """The user hears it before choosing it, and the next click or Stop ends it."""

    async def steps(app, parts):
        """Click on two voices."""
        await app.on_message(TryVoice(type="try_voice", voice="emma"))
        await settle()
        await app.on_message(TryVoice(type="try_voice", voice="brian"))
        await settle()

    parts = play(steps)
    assert parts.log == [f"say {SAMPLE} as emma", f"say {SAMPLE} as brian"]
    assert states(parts)[-1] == "idle"


# ---------- Several ways to go on ----------

ACCOUNTS = ["me@home.example", "me@work.example"]


def asks(parts, choices=ACCOUNTS, outside=False):
    """Let the brain ask which account to use, and reply with what it heard."""

    async def handle(text, overheard, at=None):
        """Act as a request that needs the user in the middle."""
        parts.log.append(f"handle {text}")
        return f"heard {await parts.app.ask_user('Which account?', choices, outside)}"

    parts.handle = handle


@pytest.mark.parametrize("how", ["voice", "typing", "click"])
def test_the_user_can_guide_a_task(how):
    """RT asks in the middle, and the answer goes back into the same request."""

    async def steps(app, parts):
        """Ask by voice, and answer in one of three ways."""
        asks(parts)
        await speak(app, "open my mail")
        await settle()
        assert states(parts)[-1] == "listening" and parts.shown == 1
        choice = next(event for event in parts.events if isinstance(event, Choice))
        assert choice.choices == ACCOUNTS
        if how == "voice":
            await app.on_speech("")  # The user is still thinking, and RT goes on listening.
            assert parts.log[-1] == "listen"
            await app.on_speech("the second one")
        elif how == "typing":
            await app.on_message(SendText(type="text", text="the second one"))
        else:
            await app.on_message(Choose(type="choose", id="an old one", text=ACCOUNTS[0]))
            await app.on_message(Choose(type="choose", id=choice.id, text=ACCOUNTS[1]))
        await settle()

    parts = play(steps)
    answer = ACCOUNTS[1] if how == "click" else "the second one"
    assert said(parts) == ["Which account? 1: me@home.example. 2: me@work.example.", f"heard {answer}"]
    assert [entry for entry in parts.log if entry.startswith("handle")] == ["handle open my mail"]
    assert [event for event in parts.events if isinstance(event, ChoiceClosed)]
    assert parts.log.count("mic on") == parts.log.count("mic off")


def test_rt_warns_before_it_asks_after_outside_text():
    """A page could make RT ask for a PIN. The window shows that every time, and once is enough by ear."""

    async def steps(app, parts):
        """Answer two questions in one request."""
        asks(parts, [], outside=True)
        ask = parts.handle

        async def twice(text, overheard, at=None):
            """Ask two questions."""
            return await ask(text, overheard) + await ask(text, overheard)

        parts.handle = twice
        for _ in range(2):  # The next request starts from the beginning.
            await speak(app, "open my mail")
            for _ in range(2):
                await settle()
                await app.on_speech("go on")
            await settle()

    parts = play(steps)
    warned = f"{KEEP_SECRETS['en']} Which account?"
    assert [each for each in said(parts) if "Which" in each] == [warned, "Which account?"] * 2
    assert all(event.outside_text for event in parts.events if isinstance(event, Choice))


def test_words_from_before_a_choice_are_no_answer():
    """Somebody may still have been speaking when RT began to ask."""

    async def steps(app, parts):
        """Let RT ask while it hears something."""
        asks(parts)
        await app.talk(True)
        await talk(app, "open my mail")
        await app.on_wake()
        await settle()
        # The restart throws away what was heard until then.
        question = next(i for i, entry in enumerate(parts.log) if entry.startswith("say Which"))
        assert parts.log[question - 2 : question] == ["mic off", "mic on"]
        await app.stop()

    play(steps)


@pytest.mark.parametrize("question", ["choice", "permission"])
def test_a_locked_pc_asks_nothing_aloud(deleted, question):
    """Whoever is near the PC must not hear names of files, and cannot answer anyway."""

    async def steps(app, parts):
        """Lock the PC while RT works."""
        if question == "choice":
            asks(parts)
        await speak(app, "delete")
        parts.locked = True
        await settle()
        assert app._choice or app._question
        assert said(parts) == [] and parts.log.count("listen") == 1
        await app.stop()

    play(steps)


def test_a_typed_task_is_guided_without_the_microphone():
    """Who types did not choose to be heard."""

    async def steps(app, parts):
        """Type the request and the answer."""
        asks(parts)
        await app.on_text("open my mail")
        await settle()
        await app.on_text("home")
        await settle()

    assert "mic on" not in play(steps).log


@pytest.mark.parametrize("words", ["stop", "रुको"])
def test_the_user_can_give_up_instead_of_choosing(words):
    """It stops the whole task and is no answer. Without any answer, the brain hears about that."""

    async def steps(app, parts):
        """Say stop instead of an account."""
        asks(parts)
        await speak(app, "open my mail")
        await settle()
        await app.on_speech(words)
        await settle()
        assert not app._requests and app._choice is None

    assert not [entry for entry in play(steps).log if "heard" in entry]


@pytest.mark.parametrize("how", ["voice", "click", "another way"])
def test_a_choice_can_sound_like_stop(how):
    """ "બસ" means "enough", and also "bus"."""

    async def steps(app, parts):
        """Choose the bus."""
        asks(parts, ["ટ્રેન", "બસ"])
        await speak(app, "find a ticket")
        await settle()
        if how == "click":
            await app.on_message(Choose(type="choose", id=app._choice.id, text="બસ"))
        else:
            await app.on_speech(*(["બસ."] if how == "voice" else ["बस", "બસ", "Bus"]))
        await settle()

    assert "heard બસ" in said(play(steps))[-1]


def test_nobody_chooses(monkeypatch):
    """The brain gets None, and the question disappears."""
    monkeypatch.setattr("rt.app.CHOICE_TIME", 0.03)

    async def steps(app, parts):
        """Do not answer."""
        asks(parts)
        await app.on_text("open my mail")
        await asyncio.sleep(0.1)
        assert app._choice is None

    assert said(play(steps))[-1] == "heard None"


@pytest.mark.parametrize("by_voice", [True, False])
def test_a_question_at_the_end_can_be_answered_directly(by_voice):
    """After "anything else?" the user needs no wake word, but only if they were talking to RT."""

    async def steps(app, parts):
        """Get a reply that ends with a question."""
        await (speak(app, "hi") if by_voice else app.on_text("hi"))
        await settle()
        assert (states(parts)[-1] == "listening") == by_voice == parts.shown  # The window shows it, too.
        if by_voice:
            await app.on_speech("")

    parts = play(steps, reply="Done. Anything else?")
    assert states(parts)[-1] == "idle" and parts.log.count("mic on") == 2 * by_voice


def test_a_question_at_the_end_changes_nothing_in_a_conversation():
    """There RT listens anyway. Listening on purpose would give up after a few seconds without speech."""

    async def steps(app, parts):
        """Get a reply that ends with a question."""
        await app.talk(True)
        await talk(app, "hi")
        await settle()

    assert "listen" not in play(steps, reply="Done. Anything else?").log


# ---------- Reminders ----------


async def ring(app, parts, *texts, late=False):
    """Let some reminders ring now, and stop the clock after a moment."""
    for text in texts:
        parts.book.remind(text, datetime.now() + timedelta(hours=1))
    ago = timedelta(minutes=30 if late else 0)
    due = [each.model_copy(update={"at": datetime.now() - ago}) for each in parts.book.reminders]
    parts.book._save(reminders=due)
    clock = asyncio.create_task(app.keep_time())
    await asyncio.sleep(0.05)
    clock.cancel()


def said(parts):
    """Everything RT said, in order."""
    return [entry.removeprefix("say ") for entry in parts.log if entry.startswith("say ")]


def last_state(parts):
    """The state the window shows. News about the notebook can arrive before or after it."""
    return [event for event in parts.events if isinstance(event, StateChanged)][-1]


def test_a_reminder_rings():
    """The window comes forward and knows it, and RT makes a sound and says it in its language."""

    async def steps(app, parts):
        await ring(app, parts, "મીરાને ફોન કરો")

    parts = play(steps)
    assert parts.shown == 1
    assert parts.log == ["chime", "say સાંભળો, મીરાને ફોન કરો"]
    shown = [event for event in parts.events if isinstance(event, NotebookShown)]
    assert shown[-1].reminders[0].rang
    assert last_state(parts) == StateChanged(state="idle")


def test_a_missed_reminder_says_so():
    """RT was closed at the chosen time, so "now" would be wrong."""

    async def steps(app, parts):
        await ring(app, parts, "Call Meera", late=True)

    assert said(play(steps)) == ["You missed this reminder: Call Meera"]


def test_a_locked_pc_keeps_the_reminder_private():
    """Two reminders ring, and RT says once that there is something."""

    async def steps(app, parts):
        parts.locked = True
        await ring(app, parts, "Buy the ring for Asha", "Call the doctor")

    assert said(play(steps)) == [REMIND_LOCKED["en"]]


def test_without_spoken_replies_a_reminder_only_makes_a_sound():
    """The user chose that RT does not speak."""

    async def steps(app, parts):
        await ring(app, parts, "Call Meera")

    assert play(steps, voice_replies=False).log == ["chime"]


def test_a_long_list_is_only_shown():
    """RT says the first three."""

    async def steps(app, parts):
        await ring(app, parts, *"ABCDE")

    assert said(play(steps)) == ["Hey, A", "Hey, B", "Hey, C"]


def test_a_reminder_does_not_wait_for_a_long_request():
    """A timer that speaks up a minute late is useless. What the user puts away before that is not said."""

    async def steps(app, parts):
        await app.on_message(SendText(type="text", text="slow"))
        await asyncio.sleep(0)
        await ring(app, parts, "A")
        await asyncio.wait_for(app._reminding, 2)
        assert parts.log == ["handle slow", "chime", "say Hey, A"]
        assert last_state(parts) == StateChanged(state="idle")  # What it was before.
        app._hearing = True
        await ring(app, parts, "B", "C")
        for reminder in parts.book.reminders:
            if reminder.text == "B":
                await app.on_message(RemoveReminder(type="remove_reminder", id=reminder.id))
        app._hearing = False
        await asyncio.wait_for(app._reminding, 2)
        app._requests[-1].cancel()

    assert said(play(steps)) == ["Hey, A", "Hey, C"]


def test_a_reminder_does_not_talk_over_the_user():
    """While the microphone listens to a request, RT is silent."""

    async def steps(app, parts):
        await app.listen()
        await ring(app, parts, "A")
        assert said(parts) == []
        await app.on_speech("")
        await asyncio.wait_for(app._reminding, 2)

    assert said(play(steps)) == ["Hey, A"]


def test_a_reminder_that_was_cut_off_is_said_again():
    """A cough or a new request must not swallow it. Version 0.4 then only made its sound."""

    async def steps(app, parts):
        app._speaker.speak_slowly(parts)
        await ring(app, parts, "A")
        assert said(parts) == ["Hey, A"]
        await app.on_message(SendText(type="text", text="slow"))  # This makes RT silent.
        await settle()
        assert said(parts) == ["Hey, A", "Hey, A"]
        app._speaker.finish()
        await asyncio.wait_for(app._reminding, 2)
        app._requests[-1].cancel()

    assert said(play(steps)) == ["Hey, A", "Hey, A"]


def test_a_timer_that_waits_for_rts_voice_is_not_lost():
    """The user interrupts the sentence before it. That is no sign that they have heard the timer."""

    async def steps(app, parts):
        """Let the timer ring during a long story, and interrupt the story."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "tell me a story")
        await settle()
        await ring(app, parts, "Your 10 seconds are up", "B")
        assert said(parts)[-1] == "done"  # The story. There is only one voice.
        await app.on_wake()
        await app.on_speech("make it shorter", over_voice=True)
        await asyncio.sleep(0.3)
        assert "Hey, Your 10 seconds are up" in said(parts)
        for _ in range(3):
            app._speaker.finish()
            await asyncio.sleep(0.3)
        await app.stop()

    words = said(play(steps))
    assert [each for each in words if each.startswith("Hey")] == ["Hey, Your 10 seconds are up", "Hey, B"]


@pytest.mark.parametrize("on", [True, False])
def test_rt_on_and_rt_off_can_interrupt_rt(on):
    """Its voice was only paused for them. If nobody ends the pause, RT is silent from then on."""

    async def steps(app, parts):
        """Say it over a long story, and then let a timer ring."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "tell me a story")
        await settle()
        await app.on_wake()
        switched = asyncio.create_task(app.on_switch(on))
        await asyncio.sleep(0.1)
        assert said(parts)[-1] == (
            "done" if on else TALK_OFF["en"]
        )  # RT is listening already, so it only falls silent.
        app._speaker.finish()
        await asyncio.wait_for(switched, 2)
        await ring(app, parts, "Your 10 seconds are up")
        assert said(parts)[-1] == "Hey, Your 10 seconds are up"
        app._speaker.finish()

    assert "goes on" not in play(steps).log


@pytest.mark.parametrize("heard", ["", "what time is it"])
def test_a_pause_ends_even_if_the_microphone_did_not_notice_rts_voice(heard):
    """It can fall into the moment before RT's first sound. Then nobody says that the user spoke over RT."""

    async def steps(app, parts):
        """Pause a story, and report it without over_voice."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "tell me a story")
        await settle()
        await app.on_wake()
        await app.on_speech(heard)
        await asyncio.sleep(0.1)
        assert not app._speaker.paused
        assert ("goes on" in parts.log) == (not heard)
        assert len(said(parts)) == (2 if heard else 1)  # The answer to the new request comes at once.
        await app.stop()

    play(steps)


@pytest.mark.parametrize("talking", [True, False])
def test_a_timer_is_heard_while_the_user_chooses(talking):
    """RT listens for the answer for up to three minutes. Nobody would wait for the timer so long."""

    async def steps(app, parts):
        """Ask which account, and let a timer ring before the answer."""
        asks(parts)
        await app.talk(talking)
        await speak(app, "open my mail")
        await settle()
        assert app._choice
        await ring(app, parts, "A")
        await asyncio.sleep(0.3)
        assert "chime" in parts.log and said(parts)[-1] == "Hey, A"
        await app.on_speech("the first one")
        await settle()

    parts = play(steps, wake_word_enabled=True)
    assert said(parts)[-1].startswith("heard")  # The answer still reaches the request.


def test_a_timer_during_a_permission_only_makes_its_sound(deleted):
    """After "Your 10 seconds are up", a "yes" would have two meanings. So the words come afterwards."""

    async def steps(app, parts):
        """Let RT ask, and a timer ring meanwhile."""
        await speak(app, "delete")
        await parts.asked.wait()
        await settle()
        await ring(app, parts, "A")
        await asyncio.sleep(0.3)
        assert "chime" in parts.log and "Hey, A" not in said(parts)
        await app.on_speech("no")
        await asyncio.wait_for(app._reminding, 2)

    assert "Hey, A" in said(play(steps, wake_word_enabled=True))


@pytest.mark.parametrize("answer", ["yes", "okay", "हाँ"])
def test_yes_over_the_voice_answers_a_choice(answer):
    """Elsewhere such a word can mean "I am listening", and RT goes on. Here it is what RT waits for."""

    async def steps(app, parts):
        """Answer while RT still reads the choices."""
        asks(parts, ["Yes", "No"])
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "open my mail")
        await settle()
        app._speaker.finish()
        await settle()
        app._speaker.speak_slowly(parts)
        reading = asyncio.create_task(app._speak("1, Yes. 2, No."))
        await settle()
        await app.on_wake()
        await app.on_speech(answer, over_voice=True)
        await settle()
        assert not app._choice and "goes on" not in parts.log
        app._speaker.finish()
        await reading
        await app.stop()

    play(steps)


def test_a_request_that_waits_keeps_the_time_when_it_was_said():
    """ "In 10 seconds" counts from the words of the user, also while RT is still busy with something else."""
    times = {}

    async def steps(app, parts):
        """Say something while RT works on another request."""
        handle = parts.handle

        async def note(text, overheard, at=None):
            """Remember the time that came with it."""
            times[text] = (at, datetime.now())
            return await handle(text, overheard)

        parts.handle = note
        await app.talk(True)
        await talk(app, "wait")
        await talk(app, "in 10 seconds")
        await asyncio.sleep(0.3)
        parts.go_on.set()
        await settle()

    play(steps)
    said_at, begun = times["in 10 seconds"]
    assert begun - said_at > timedelta(seconds=0.25)


@pytest.mark.parametrize("how", ["done", "later", "stop", "wake"])
def test_a_reminder_can_be_silenced(how):
    """All four cut it off, and only Stop also drops the next one. The window keeps what is not done.

    If RT only thought that somebody called it, it says the reminder once more.
    """

    async def steps(app, parts):
        silent = asyncio.Event()

        async def say(text, voice=None):
            """Speak until stopped."""
            parts.log.append(f"say {text}")
            await silent.wait()

        app._speaker.say, app._speaker.stop = say, silent.set
        await ring(app, parts, "A", "B")
        reminder = parts.book.reminders[0].id
        if how == "wake":
            await app.on_wake()
            await app.on_speech("")  # The user said nothing after all.
        else:
            message = {
                "done": RemoveReminder(type="remove_reminder", id=reminder),
                "later": SnoozeReminder(type="snooze_reminder", id=reminder),
                "stop": Stop(type="stop"),
            }[how]
            await app.on_message(message)
        await asyncio.wait_for(app._reminding, 2)

    parts = play(steps)
    then = {"stop": [], "wake": ["Hey, A", "Hey, B"]}.get(how, ["Hey, B"])
    assert said(parts) == ["Hey, A", *then]
    left = {each.text: each.rang for each in parts.book.reminders}
    assert left == {"done": {}, "later": {"A": False}}.get(how, {"A": True}) | {"B": True}


def test_the_window_hears_about_notes():
    """Actions change the notebook in other threads, and the window always shows the present state."""

    async def steps(app, parts):
        clock = asyncio.create_task(app.keep_time())
        await asyncio.sleep(0.05)
        note = await asyncio.to_thread(parts.book.remember, "I park on level 3")
        await asyncio.sleep(0.05)
        await app.on_message(ForgetNote(type="forget_note", id=note.id))
        await asyncio.sleep(0.05)
        clock.cancel()

    shown = [event for event in play(steps).events if isinstance(event, NotebookShown)]
    assert [[note.text for note in event.notes] for event in shown] == [[], ["I park on level 3"], []]


def test_one_problem_does_not_silence_later_reminders(monkeypatch):
    """The user hears about the problem, and the clock goes on."""
    monkeypatch.setattr("rt.app.AFTER_PROBLEM", 0)
    monkeypatch.setattr("rt.app.TICK", 0.01)

    async def steps(app, parts):
        ring_now, broken = parts.book.ring, [True]
        parts.book.ring = lambda: 1 / 0 if broken and broken.pop() else ring_now()
        await ring(app, parts, "A")

    parts = play(steps)
    problems = [event for event in parts.events if isinstance(event, Error)]
    assert problems == [Error(text="A reminder could not ring (ZeroDivisionError).")]
    assert said(parts) == ["Hey, A"]


def test_a_reminder_does_not_move_the_window_during_a_question(deleted):
    """The user may work in another app meanwhile. "Yes" must not appear under a click meant for it."""

    async def steps(app, parts):
        await app.on_message(SendText(type="text", text="delete"))
        await asyncio.wait_for(parts.asked.wait(), 2)
        before, state = parts.shown, app._state
        await ring(app, parts, "A")
        await asyncio.wait_for(app._reminding, 2)
        assert parts.shown == before and "chime" in parts.log and said(parts) == ["Hey, A"]
        assert states(parts)[-2:] == ["speaking", state] and app._question
        await app.on_message(Answer(type="answer", id=app._question.id, approved=False))

    play(steps)


def test_no_sound_while_the_microphone_listens():
    """The sound would end up in the user's request."""

    async def steps(app, parts):
        await app.listen()
        await ring(app, parts, "A")

    assert "chime" not in play(steps).log


@pytest.mark.parametrize("how", ["stop", "wake"])
def test_stop_also_counts_just_before_a_reminder_is_said(how):
    """The window is told first, which takes a moment. RT must not begin to speak after that."""

    async def steps(app, parts):
        show, came = app._show, []

        async def slow_show(state):
            """Let the user act exactly in that moment, once."""
            await show(state)
            if state == "speaking" and not came:
                came.append(True)
                await (app.on_message(Stop(type="stop")) if how == "stop" else app.on_wake())

        app._show = slow_show
        await ring(app, parts, "A")
        assert came and said(parts) == []
        await app.on_speech("")  # The user said nothing after all.
        await asyncio.wait_for(app._reminding, 2)

    # After Stop it is only shown. After the wake word it is said when the user is finished.
    assert said(play(steps)) == ([] if how == "stop" else ["Hey, A"])


def test_locking_the_pc_cuts_a_reminder_off(monkeypatch):
    """What is left of it is private from then on."""
    monkeypatch.setattr("rt.app.TICK", 0.01)

    async def steps(app, parts):
        silent = asyncio.Event()

        async def say(text, voice=None):
            """Speak until stopped, and lock the PC meanwhile."""
            parts.locked = True
            await silent.wait()

        app._speaker.say, app._speaker.stop = say, silent.set
        await ring(app, parts, "A")
        assert silent.is_set() and app._reminding.done()

    play(steps)


# ---------- The dials and the dock ----------


@pytest.fixture
def by_hand(monkeypatch):
    """Replace the actions behind the dials and the dock, and record what they were asked to do."""
    monkeypatch.setattr(registry, "TOOLS", {})
    monkeypatch.setattr("rt.safety.TOOLS", registry.TOOLS)
    ran = []

    @tool(Risk.SAFE)
    async def set_volume(percent: int):
        """Change the volume. A louder one takes longer, so a mix-up of the order would show."""
        await asyncio.sleep(percent / 2000)
        ran.parts.volume = percent
        ran.append(percent)

    @tool(Risk.CHANGES)
    def open_app(name: str):
        """Open an app."""
        ran.append(name)

    class Ran(list):
        """The list of what ran, which also knows the stand-ins."""

    ran = Ran()
    return ran


def test_a_dial_moves_the_volume_in_order_and_without_cards(by_hand):
    """Turning a dial sends many values quickly. The last one must win, and none makes a card."""

    async def steps(app, parts):
        """Turn the dial down quickly."""
        by_hand.parts = parts
        for percent in (90, 60, 30):
            await app.on_message(UsePc(type="use_pc", tool="set_volume", args={"percent": percent}))
        await asyncio.gather(*app._by_hand)

    parts = play(steps)
    assert by_hand == [90, 60, 30]
    assert parts.events == []
    assert parts.log == []  # No AI and no voice took part.


def test_the_dock_shows_a_card(by_hand):
    """Opening an app is an action like any other, so it appears in the list of what RT did."""

    async def steps(app, parts):
        """Press a button of the dock."""
        await app.on_message(UsePc(type="use_pc", tool="open_app", args={"name": "Calculator"}))
        await asyncio.gather(*app._by_hand)

    parts = play(steps)
    assert by_hand == ["Calculator"]
    assert [each.status for each in parts.events] == ["running", "done"]


def test_stop_also_stops_what_was_started_by_hand(by_hand):
    """A user who pressed a wrong button of the dock must be able to stop what still waits."""

    async def steps(app, parts):
        """Start two slow actions, and stop before the first one is done."""
        by_hand.parts = parts
        for percent in (90, 60):
            await app.on_message(UsePc(type="use_pc", tool="set_volume", args={"percent": percent}))
        await asyncio.sleep(0.01)
        await app.on_message(Stop(type="stop"))
        assert not app._by_hand
        await asyncio.sleep(0.1)

    play(steps)
    assert by_hand == []


async def until(done):
    """Wait a moment for something to become true."""
    for _ in range(400):
        if done():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("It never became true.")


def test_the_window_hears_when_the_volume_changes(monkeypatch):
    """Someone can use the keys on the keyboard. The window is told once for each change."""
    monkeypatch.setattr("rt.app.LOOK_AT_DIALS", 0.01)

    async def steps(app, parts):
        """Change the volume once while RT keeps looking."""
        looking = asyncio.create_task(app.keep_dials())
        await until(lambda: parts.events)
        parts.volume = 20
        await until(lambda: len(parts.events) == 2)
        await asyncio.sleep(0.05)  # Several looks without a change.
        looking.cancel()

    parts = play(steps)
    assert [each.volume for each in parts.events] == [50, 20]
    assert all(isinstance(each, PcShown) for each in parts.events)


@pytest.mark.parametrize("by", ["the AI", "hand"])
def test_a_turned_dial_is_shown_at_once(by_hand, by, monkeypatch):
    """The next regular look is far away, so the dial would move long after RT said so."""
    monkeypatch.setattr("rt.app.LOOK_AT_DIALS", 60)

    async def steps(app, parts):
        """Choose another volume."""
        by_hand.parts = parts
        looking = asyncio.create_task(app.keep_dials())
        await until(lambda: parts.events)
        if by == "hand":
            await app.on_message(UsePc(type="use_pc", tool="set_volume", args={"percent": 10}))
        else:
            await app.on_text("quieter")
        await until(lambda: [each.volume for each in parts.events if each.type == "pc"] == [50, 10])
        looking.cancel()

    play(steps, act_on="quieter", action=("set_volume", {"percent": 10}))


def test_a_problem_with_the_dials_disturbs_nothing_else(by_hand):
    """Windows can fail to answer for a moment. The request goes on, and RT looks again later."""

    async def steps(app, parts):
        """Let the first look fail, and then ask RT for another volume."""
        by_hand.parts = parts
        works, looks = parts.dials, []

        def dials():
            """Fail once, then answer."""
            looks.append(1)
            if len(looks) == 1:
                raise OSError("The speakers are gone")
            return works()

        parts.dials = dials
        looking = asyncio.create_task(app.keep_dials())
        await until(lambda: looks)
        await app.on_text("quieter")
        await until(lambda: any(each.type == "pc" for each in parts.events))
        looking.cancel()

    parts = play(steps, act_on="quieter", action=("set_volume", {"percent": 10}))
    assert not any(isinstance(each, Error) for each in parts.events)
    assert next(each for each in parts.events if each.type == "pc").volume == 10


# ---------- Interrupting RT ----------


def interrupted(*heard, reply="A long story."):
    """Let RT answer in an open conversation, say something meanwhile, and return what happened."""

    async def steps(app, parts):
        """Interrupt the reply, and then let the voice come to its end."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "tell me a story")
        await settle()
        assert parts.log[-1] == f"say {reply}"
        parts.log.clear()
        await app.on_wake()
        assert app._speaker.paused  # Silent at once, before RT knows what was said.
        await app.on_speech(*heard, over_voice=True)
        await settle()
        app._speaker.finish()
        await settle()
        app._speaker.finish()

    return play(steps, reply=reply).log


@pytest.mark.parametrize("heard", ["", "hmm", "Okay.", "અચ્છા"])
def test_rt_goes_on_after_a_cough_or_a_hm(heard):
    """That is how people listen. It must not end the story."""
    assert interrupted(heard)[0] == "goes on"


@pytest.mark.parametrize("heard", ["what about the king", "મને બીજી વાર્તા કહે"])
def test_the_user_can_interrupt_rt(heard):
    """RT stops, and answers the new words."""
    log = interrupted(heard)
    assert "goes on" not in log and f"handle {heard}" in log


def test_yes_is_an_answer_if_rt_has_just_asked_something():
    """RT asks "Shall I go on?", and the user says yes before the last word ends."""
    assert "handle yes" in interrupted("yes", reply="That was part one. Shall I go on?")


def test_stop_also_works_while_rt_speaks():
    """No AI is needed for it."""
    assert not [entry for entry in interrupted("stop") if entry.startswith(("handle", "goes on"))]


def test_a_yes_over_the_voice_of_rt_is_not_enough(deleted):
    """It can come from the loudspeaker, and the user has not heard the whole question."""

    async def steps(app, parts):
        """Agree while RT is still asking."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "delete")
        await parts.asked.wait()
        await settle()
        await app.on_wake()
        await app.on_speech("yes, do it", over_voice=True)
        await settle()
        assert deleted == [] and parts.log[-1] == f"say {SURE['en']}"
        await app.on_wake()
        await app.on_speech("yes, do it", over_voice=True)  # Again too early.
        await settle()
        assert deleted == [] and app._question and said(parts).count(SURE["en"]) == 1
        await app.stop()

    play(steps)
    assert deleted == []


@pytest.mark.parametrize(("meanwhile", "heard"), [("did not understand", "yes"), ("reminder", "yes, do it")])
def test_words_over_the_voice_answer_an_open_question_only_with_a_second_yes(deleted, meanwhile, heard):
    """RT says something else now. A "yes" is an answer and no "hm", but it may come from RT itself."""

    async def steps(app, parts):
        """Let RT ask, and agree while it says something else."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "delete")
        await parts.asked.wait()
        await settle()
        app._speaker.finish()  # The question was heard to its end.
        await settle()
        if meanwhile == "reminder":
            app._hearing = False  # Nobody speaks, so the reminder need not wait.
            await ring(app, parts, "A")
        else:
            await app.on_wake()
            await app.on_speech("something about the weather")
        await asyncio.sleep(0.3)
        assert said(parts)[-1] == ("Hey, A" if meanwhile == "reminder" else ASK_AGAIN["en"])
        await app.on_wake()
        await app.on_speech(heard, over_voice=True)
        await settle()
        assert deleted == [] and said(parts)[-1] == SURE["en"]
        await app.stop()

    play(steps)


def test_a_short_yes_to_one_question_does_not_count_for_the_next(deleted):
    """Otherwise the second "yes" could allow something that the user has not thought about."""

    async def steps(app, parts):
        """Say one short yes, let that question end, and answer the next one just as shortly."""
        await app.talk(True)
        for _ in range(2):
            parts.asked.clear()
            await talk(app, "delete")
            await parts.asked.wait()
            await settle()
            await app.on_wake()
            await app.on_speech("yes")
            await settle()
            assert deleted == [] and said(parts)[-1] == SURE["en"]
            app.gate.answer(app._question.id, False)
            await settle()

    play(steps)


def test_a_reminder_waits_until_rt_has_asked(deleted):
    """Said in between, it would sound like a part of the question."""

    async def steps(app, parts):
        """Let a reminder ring while RT asks."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "delete")
        await parts.asked.wait()
        await settle()
        await ring(app, parts, "A")
        await asyncio.sleep(0.3)
        assert "chime" in parts.log and "Hey, A" not in said(parts)
        await app.stop()

    play(steps)


def test_a_reminder_that_was_answered_is_not_said_again():
    """The user spoke over it, so they are there and heard it."""

    async def steps(app, parts):
        """Say "okay, thanks" while RT says the reminder."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await ring(app, parts, "A")
        assert said(parts)[-1] == "Hey, A"
        await app.on_wake()
        await app.on_speech("thanks a lot", over_voice=True)
        await asyncio.sleep(0.5)
        assert said(parts).count("Hey, A") == 1 and "handle thanks a lot" in parts.log
        await app.stop()

    play(steps)


def test_rt_never_stays_paused(deleted):
    """If the microphone closes while RT waits for the words, nobody would tell it to go on."""

    async def steps(app, parts):
        """Interrupt RT, and change the settings meanwhile."""
        await app.talk(True)
        app._speaker.speak_slowly(parts)
        await talk(app, "hello")
        await settle()
        await app.on_wake()
        app.restart_microphone()
        assert parts.log[-1] == "goes on" or "goes on" in parts.log
        app._speaker.finish()

    play(steps)


def test_the_brain_gets_ready_while_the_user_speaks():
    """Starting Claude Code takes a second, which the user would have to wait otherwise."""

    async def steps(app, parts):
        """Begin to speak."""
        await app.on_wake()
        assert parts.prepared == 1

    play(steps, wake_word_enabled=True)
