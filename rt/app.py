"""Joins the parts of RT: window, brain, safety gate, ears and voice.

Why this exists: each part knows nothing about the others, so each can be tested and replaced
on its own. This file is the only place that decides what happens when.
"""

import asyncio
import contextlib
from collections.abc import Awaitable
from datetime import datetime, timedelta
from typing import Any, Protocol

from rt.config import Settings
from rt.events import (
    Action,
    Answer,
    Approval,
    ApprovalClosed,
    ClientMessage,
    Error,
    Event,
    ForgetNote,
    Listen,
    Message,
    NotebookShown,
    PcShown,
    RemoveReminder,
    ResizeWindow,
    SendText,
    SnoozeReminder,
    State,
    StateChanged,
    Stop,
    UsePc,
)
from rt.language import language_of
from rt.notebook import Notebook, Reminder
from rt.safety import SafetyGate, Turn, yes_or_no
from rt.server import Hub

# Only these actions can be approved by voice, because one short sentence describes them fully.
# Anything else needs a click. For example, a command read aloud could hide what it really does.
SPEAKABLE = {"delete_file", "organise_folder", "close_app", "power"}
SPOKEN_LIMIT = 80  # Characters. A longer description would have to be shortened, so it needs a click.

# What RT says. "No" comes last, so if the microphone picks up the end of RT's own question, the
# worst it can hear is a no.
ASK = {
    "gu": "શું હું આ કરું? હા, કરી દો અથવા ના બોલો.",
    "hi": "क्या मैं यह करूँ? हाँ, कर दो या नहीं बोलिए।",
    "en": "Should I do this? Say yes, do it, or say no.",
}
ASK_AGAIN = {
    "gu": "હા, કરી દો અથવા ના બોલો.",
    "hi": "हाँ, कर दो या नहीं बोलिए।",
    "en": "Please say yes, do it, or say no.",
}
LOOK_AT_SCREEN = {
    "gu": "મને તમારી પરવાનગી જોઈએ છે. કૃપા કરીને સ્ક્રીન જુઓ.",
    "hi": "मुझे आपकी अनुमति चाहिए। कृपया स्क्रीन देखिए।",
    "en": "I need your permission. Please look at the screen.",
}
# What RT says when a reminder rings.
REMIND = {"gu": "યાદ અપાવું છું: {}", "hi": "याद दिला दूँ: {}", "en": "Reminder: {}"}
REMIND_LATE = {
    "gu": "આ રિમાઇન્ડર ચૂકાઈ ગયું હતું: {}",
    "hi": "यह रिमाइंडर छूट गया था: {}",
    "en": "You missed this reminder: {}",
}
# On a locked PC, whoever hears it may not be the user. So RT does not say what it is about.
REMIND_LOCKED = {
    "gu": "તમારા માટે એક રિમાઇન્ડર છે.",
    "hi": "आपके लिए एक रिमाइंडर है।",
    "en": "You have a reminder.",
}
LATE = timedelta(minutes=5)  # From here on, a reminder counts as missed. The same as in ui/src/time.ts.
TICK = 1  # Seconds between two looks at the clock.
AFTER_PROBLEM = 60  # Seconds of rest, or a lasting problem would be told every second.
MAX_TO_SAY = 3  # More reminders than this are only shown. Hearing a long list helps nobody.

# Actions that turn a dial of the window. The dial itself shows that they worked.
DIALS = {"set_volume", "change_volume", "mute", "set_brightness", "media_control"}
LOOK_AT_DIALS = 3  # Seconds between two looks. The keyboard can change the volume too. One takes about 30 ms.

NO_MICROPHONE = (
    "RT could not open the microphone. Check that one is connected, and that Windows allows "
    "desktop apps to use it."
)


class Brain(Protocol):
    """What this file needs from rt/brain/loop.py."""

    def handle(self, text: str) -> Awaitable[str]:
        """Answer one request and return the reply."""


class Speaker(Protocol):
    """What this file needs from rt/voice/speaker.py."""

    def say(self, text: str) -> Awaitable[None]:
        """Speak, returning when finished or stopped."""

    def stop(self) -> None:
        """Go silent at once."""


class Listener(Protocol):
    """What this file needs from rt/voice/listener.py."""

    def start(self) -> None:
        """Open the microphone."""

    def stop(self) -> None:
        """Close the microphone."""

    def listen_now(self, language: str | None = None) -> None:
        """Hear one request without the wake word, in a known language if given."""


class PC(Protocol):
    """What this file needs from Windows."""

    def show_window(self) -> None:
        """Bring RT's window to the front."""

    def resize_window(self, small: bool) -> None:
        """Make RT's window small and always on top, or full again."""

    def is_locked(self) -> bool:
        """Say whether the lock screen is showing."""

    def cancel_power(self) -> object:
        """Cancel a shutdown, restart or sleep that is counting down, if there is one."""

    def chime(self) -> None:
        """Play the short sound of a reminder, without waiting for its end."""

    def dials(self) -> dict[str, Any]:
        """Read the volume, the brightness and the battery, as the fields of PcShown."""


def describe_aloud(question: Approval) -> str | None:
    """Describe an action completely in one sentence, or return None if it needs the screen."""
    if question.tool not in SPEAKABLE or question.reason != "risky":
        return None
    details = []
    for value in question.args.values():
        parts = [str(value)]
        if question.tool != "close_app":  # The title of a window can contain "/" without being a path.
            # A path is said as "notes.txt in Documents". Two files can share a name, so the folder matters.
            parts = [part for part in str(value).replace("/", "\\").split("\\") if part]
        details.append(" in ".join(reversed(parts[-2:])))
    words = ", ".join([question.tool.replace("_", " "), *details])
    return words if len(words) <= SPOKEN_LIMIT else None


class App:
    """Decides what RT does when the user types, speaks, clicks or interrupts."""

    def __init__(self, hub: Hub, settings: Settings, pc: PC, notebook: Notebook) -> None:
        """Prepare RT. connect() must be called before use, because the parts also need this object."""
        self._hub, self._settings, self._pc, self._notebook = hub, settings, pc, notebook
        self.gate = SafetyGate(self.emit)
        self._request: asyncio.Task[None] | None = None  # The newest request, if any.
        self._working = asyncio.Lock()  # Held by the request being worked on, so two never overlap.
        self._question: Approval | None = None  # The question waiting for an answer, if any.
        self._yes_by_voice = False  # True once RT has really asked that question aloud.
        self._asking_aloud: asyncio.Task[None] | None = None
        self._by_voice = False  # Whether the current request was spoken.
        self._language = "en"  # The language of the current request.
        self._microphone_open = False
        self._hearing = False  # True while a command or answer is expected from the microphone.
        self._state: State = "idle"  # What RT does apart from listening.
        self._to_say: list[Reminder] = []  # Reminders that rang and were not said yet.
        self._saying: str | None = None  # The id of the one being said now.
        self._reminding: asyncio.Task[None] | None = None
        self._dials: PcShown | None = None  # What the window was told last.
        self._turned = asyncio.Event()  # Set when a dial was turned, so RT looks at them at once.
        self._hand = asyncio.Lock()  # Lets what the user does by hand happen in the same order.
        self._by_hand: set[asyncio.Task[None]] = set()  # Kept here, because Python can drop a forgotten task.

    def connect(self, brain: Brain, speaker: Speaker, listener: Listener) -> None:
        """Add the parts that need this object to exist first."""
        self._brain, self._speaker, self._listener = brain, speaker, listener

    def start(self) -> None:
        """Begin waiting for the wake word, if the user turned that on."""
        if self._settings.wake_word_enabled:
            try:
                self._open_microphone()
            except Exception:  # Typing must keep working on a PC without a microphone.
                self._telling = asyncio.create_task(self.on_microphone_lost(NO_MICROPHONE))

    async def emit(self, event: Event) -> None:
        """Send an event from the safety gate or brain to the window, and react to questions."""
        if isinstance(event, StateChanged):
            await self._show(event.state)
            return
        await self._hub.emit(event)
        if isinstance(event, Action) and event.status == "done" and event.tool in DIALS:
            self._turned.set()
        if isinstance(event, Approval):
            # Forget anything said before the question. An "okay" from a moment ago is not an answer.
            self._stop_hearing()
            await self._show(self._state)  # If the window showed "Listening", that is over now.
            self._question, self._yes_by_voice = event, False
            # The window ignores clicks until the question is really on screen, so a hidden window
            # must come forward. In a thread, because this waits for the window.
            await asyncio.to_thread(self._pc.show_window)
            # Ask aloud only if the user is talking to RT. Someone who typed did not choose to turn on
            # the microphone, and another person in the room must not approve a typed request.
            if self._by_voice and self._settings.voice_replies:
                words = describe_aloud(event)
                if words:
                    self._ask_aloud(f"{words}. {ASK[self._language]}")
                else:
                    self._ask_aloud(LOOK_AT_SCREEN[self._language], then_listen=False)
        elif isinstance(event, ApprovalClosed):
            self._question, self._yes_by_voice = None, False
            self._stop_asking_aloud()
            self._stop_hearing()  # Matters when the user clicked instead of speaking.

    async def _show(self, state: State) -> None:
        """Show what RT is doing. While it listens the window says so, whatever else is going on.

        A request can still be running when the user calls RT again. Without this rule it would
        replace "Listening" with "Thinking", although the microphone is on.
        """
        self._state = state
        await self._hub.emit(StateChanged(state="listening" if self._hearing else state))

    # ---------- What the user does in the window ----------

    async def on_message(self, message: ClientMessage) -> None:
        """React to the window. Returns quickly, so Stop and approvals always get through."""
        match message:
            case SendText(text=text):
                await self.on_text(text)
            case Answer(id=call_id, approved=approved):
                self.gate.answer(call_id, approved)
            case Listen():
                await self.listen()
            case ResizeWindow(small=small):
                await asyncio.to_thread(self._pc.resize_window, small)  # Waits for the window.
            case UsePc(tool=tool, args=args):
                task = asyncio.create_task(self._use_pc(tool, args))
                self._by_hand.add(task)
                task.add_done_callback(self._by_hand.discard)
            case ForgetNote(id=note_id):
                self._notebook.forget(note_id)
            case RemoveReminder(id=reminder_id):
                self._notebook.remove(reminder_id)
                self._stop_saying(reminder_id)
            case SnoozeReminder(id=reminder_id):
                self._notebook.snooze(reminder_id)
                self._stop_saying(reminder_id)
            case Stop():
                # First of all, so a shutdown that is counting down cannot win the race.
                self._pc.cancel_power()
                await self.stop()

    async def _use_pc(self, tool: str, args: dict[str, Any]) -> None:
        """Do what the user chose with a dial or the dock. It passes the safety gate like everything else."""
        async with self._hand:
            await self.gate.run(tool, args, Turn(), quiet=tool in DIALS)
            if tool in DIALS:
                self._turned.set()

    async def keep_dials(self) -> None:
        """Keep the dials right: look at once after RT or the user turned one, and otherwise regularly.

        Only this loop looks, and nothing waits for it. So a slow answer from Windows cannot hold up a
        request, and an older look can never replace a newer one.
        """
        while True:
            self._turned.clear()
            # Windows can fail for a moment, such as while headphones are plugged in. RT then looks again.
            with contextlib.suppress(Exception):
                now = PcShown(**await asyncio.to_thread(self._pc.dials))
                if now != self._dials:
                    self._dials = now
                    await self._hub.emit(now)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._turned.wait(), LOOK_AT_DIALS)

    async def on_text(self, text: str) -> None:
        """Handle a typed request. Questions are answered with the buttons, never by typing.

        The question covers the text box, so text that arrives now was sent before it appeared.
        """
        self._stop_hearing()
        self._start(text, by_voice=False)

    async def listen(self) -> None:
        """Hear one request or answer now. Used by the microphone button and after spoken questions."""
        self._speaker.stop()  # Otherwise RT would hear itself.
        try:
            self._open_microphone()
            # The language of an answer is known. A new request can be in any language.
            self._listener.listen_now(self._language if self._question else None)
        except Exception:  # The sound system has many error types, and all mean the same to the user.
            await self.on_microphone_lost(NO_MICROPHONE)
            return
        self._hearing = True
        await self._show(self._state)

    # ---------- What the microphone reports ----------

    async def on_wake(self) -> None:
        """The wake word was heard, and the microphone is already collecting the request."""
        self._hearing = True
        if self._pc.is_locked():
            self._stop_hearing()  # Nobody may control a locked PC by talking to it.
            return
        self._stop_asking_aloud()
        self._speaker.stop()
        await self._show(self._state)
        # RT may have misheard its name, so the user must see that it is listening. In a thread,
        # because this waits for the window.
        await asyncio.to_thread(self._pc.show_window)

    async def on_speech(self, text: str) -> None:
        """Handle a spoken request or answer. Empty text means that nothing was heard."""
        if not self._hearing:
            return  # RT stopped listening while this was being worked out, so it is out of date.
        self._hearing = False
        self._close_microphone_if_unneeded()
        if self._pc.is_locked():
            await self._show(self._state)
        elif self._question:
            await self._on_spoken_answer(self._question, yes_or_no(text), heard=bool(text))
        elif text:
            self._start(text, by_voice=True)
        else:
            await self._show(self._state)  # An earlier request may still be running.

    async def _on_spoken_answer(self, question: Approval, answer: bool | None, heard: bool) -> None:
        """Handle speech while a question is open. It can only answer, never start a new request."""
        # A no always counts. A yes counts only for a question that RT has asked aloud.
        if answer is False or (answer and self._yes_by_voice):
            self.gate.answer(question.id, answer)
            # The request continues, so the window must stop showing "Listening".
            await self._show("acting")
        elif self._yes_by_voice:
            self._ask_aloud(ASK_AGAIN[self._language] if heard else "")
        else:
            await self._show("asking")

    async def on_microphone_lost(self, text: str) -> None:
        """The microphone failed or was unplugged, so stop showing that RT is listening."""
        self.close_microphone()
        await self._hub.emit(Error(text=text))
        await self._show("asking" if self._question else self._state)

    # ---------- Working on a request ----------

    async def stop(self) -> None:
        """Go silent, stop listening and drop every request, closing any open question as "no"."""
        self._stop_hearing()  # First, so nothing said before Stop can start a request after it.
        self._to_say.clear()  # The reminders stay in the window.
        self._speaker.stop()
        request = self._request
        # Also what the user started by hand and what still waits behind it.
        running = [task for task in (request, *self._by_hand) if task and not task.done()]
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        # A request that was cancelled before it began never reported that it ended.
        if self._request is request:
            await self._show("idle")

    async def close(self) -> None:
        """Shut down, making sure the microphone is off."""
        await self.stop()
        self.close_microphone()

    def _start(self, text: str, by_voice: bool) -> None:
        """Begin a new request. It replaces the current one, as when talking to a person.

        The new task is stored at once, so Stop always reaches it, even while it is still waiting
        for the old request to finish tidying up.
        """
        self._speaker.stop()
        if self._request:
            self._request.cancel()
        self._request = asyncio.create_task(self._work_on(text, by_voice))

    async def _work_on(self, text: str, by_voice: bool) -> None:
        """Show the request, get the reply, and speak it."""
        async with self._working:
            self._by_voice, self._language = by_voice, language_of(text)
            try:
                await self._hub.emit(Message(role="user", text=text))
                reply = await self._brain.handle(text)
                # While the user is speaking, RT only shows its reply. It would hear itself otherwise.
                if reply and self._settings.voice_replies and not self._hearing:
                    await self._show("speaking")
                    await self._speak(reply)
            except Exception as error:  # One bad request must not stop RT from taking the next.
                await self._hub.emit(Error(text=f"Something went wrong ({type(error).__name__})."))
            finally:
                await self._show("idle")

    async def _speak(self, text: str) -> bool:
        """Speak, and return True if that worked. The words are always shown in the window anyway."""
        try:
            await self._speaker.say(text)
            return True
        except Exception:
            await self._hub.emit(Error(text="RT could not say this aloud, so it is only shown here."))
            return False

    def _ask_aloud(self, words: str, then_listen: bool = True) -> None:
        """Say something, then listen for the answer. Runs beside the request, which is waiting."""

        async def ask() -> None:
            """Speak first and listen second, so RT does not hear its own question."""
            spoken = await self._speak(words) if words else True
            self._asking_aloud = None  # From here on, there is nothing left to interrupt.
            # If the question was not heard, a yes would be an answer to nothing.
            if self._question and spoken and then_listen:
                self._yes_by_voice = True
                await self.listen()

        self._asking_aloud = asyncio.create_task(ask())

    def _stop_asking_aloud(self) -> None:
        """Cut off a spoken question, because it was answered or interrupted."""
        if self._asking_aloud:
            self._asking_aloud.cancel()
            self._asking_aloud = None
            self._speaker.stop()

    # ---------- Reminders ----------

    async def keep_time(self) -> None:
        """Let reminders ring at their time, and keep the window's list right. Runs until RT ends."""
        loop = asyncio.get_running_loop()
        # Actions change the notebook in their own threads.
        self._notebook.on_change = lambda: asyncio.run_coroutine_threadsafe(self._show_notebook(), loop)
        await self._show_notebook()
        while True:
            try:
                if rang := self._notebook.ring():
                    await self._ring(rang)
                if self._saying and self._pc.is_locked():
                    self._speaker.stop()  # The PC was locked in the middle of it. It is private now.
            except Exception as error:  # One problem must not silence every later reminder.
                await self._hub.emit(Error(text=f"A reminder could not ring ({type(error).__name__})."))
                await asyncio.sleep(AFTER_PROBLEM)
            await asyncio.sleep(TICK)

    async def _show_notebook(self) -> None:
        """Send the window all notes and reminders, as they are now."""
        await self._hub.emit(NotebookShown(notes=self._notebook.notes, reminders=self._notebook.reminders))

    async def _ring(self, reminders: list[Reminder]) -> None:
        """Bring the window forward, play a sound, and say the reminders as soon as RT is free."""
        # An open question has already brought the window forward. Doing it again could put "Yes" under a
        # click that is meant for the app in which the user went on working.
        if not self._question:
            await asyncio.to_thread(self._pc.show_window)
        if not self._hearing:  # The microphone would hear it.
            self._pc.chime()
        if self._settings.voice_replies:
            self._to_say = [*self._to_say, *reminders][:MAX_TO_SAY]
            if not self._reminding or self._reminding.done():
                self._reminding = asyncio.create_task(self._say_reminders())

    def _user_first(self) -> bool:
        """Say whether the user speaks or waits for a request. Reminders are only said after that."""
        return self._hearing or bool(self._request and not self._request.done())

    async def _say_reminders(self) -> None:
        """Say what rang, one by one. A new request makes RT silent and is worked on before the rest."""
        while self._to_say:
            if self._user_first():
                await asyncio.sleep(0.2)
                continue
            reminder = self._to_say[0]
            async with self._working:  # A request that arrives now begins when RT is silent.
                await self._show("speaking")
                # Checked only now, because Stop or the user's voice can arrive while the window is told.
                if self._to_say[:1] == [reminder] and not self._user_first():
                    self._to_say.pop(0)
                    await self._say_reminder(reminder)
                await self._show("idle")

    async def _say_reminder(self, reminder: Reminder) -> None:
        """Say one reminder, unless the user has put it away."""
        if not any(each.id == reminder.id and each.rang for each in self._notebook.reminders):
            return
        language = language_of(reminder.text)
        if self._pc.is_locked():
            self._to_say.clear()  # They would all sound the same.
            await self._speak(REMIND_LOCKED[language])
            return
        words = REMIND_LATE if datetime.now() - reminder.at > LATE else REMIND
        self._saying = reminder.id
        await self._speak(words[language].format(reminder.text))
        self._saying = None

    def _stop_saying(self, reminder_id: str) -> None:
        """Go silent when the user puts away the reminder that RT is saying."""
        if self._saying == reminder_id:
            self._speaker.stop()

    # ---------- The microphone ----------

    def close_microphone(self) -> None:
        """Close the microphone and drop a half-heard command."""
        self._listener.stop()
        self._microphone_open = self._hearing = False

    def restart_microphone(self) -> None:
        """Use new listening settings. The microphone stays closed if RT need not wait for its name."""
        self.close_microphone()
        self.start()

    def _open_microphone(self) -> None:
        """Open the microphone, unless it is already open."""
        if not self._microphone_open:
            self._listener.start()
            self._microphone_open = True

    def _stop_hearing(self) -> None:
        """Drop a half-heard command, and go back to waiting for the wake word if it is on."""
        if self._hearing:
            self.restart_microphone()

    def _close_microphone_if_unneeded(self) -> None:
        """Close the microphone after a request, unless RT is waiting for its wake word."""
        if self._microphone_open and not self._settings.wake_word_enabled:
            self._listener.stop()
            self._microphone_open = False
