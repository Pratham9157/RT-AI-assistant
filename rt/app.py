"""Joins the parts of RT: window, brain, safety gate, ears and voice.

Why this exists: each part knows nothing about the others, so each can be tested and replaced
on its own. This file is the only place that decides what happens when.
"""

import asyncio
import contextlib
import uuid
from collections.abc import Awaitable, Coroutine
from datetime import datetime, timedelta
from typing import Any, Protocol

from rt.answers import more_than_no, nearly_yes, yes_or_no
from rt.config import Settings, VoiceName
from rt.events import (
    Action,
    Answer,
    Approval,
    ApprovalClosed,
    Choice,
    ChoiceClosed,
    Choose,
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
    Talk,
    Talking,
    TryVoice,
    UsePc,
)
from rt.language import is_stop, language_of, one_of
from rt.notebook import Notebook, Reminder
from rt.questions import (
    ASK_AGAIN,
    ASK_FOR_CLICK,
    KEEP_SECRETS,
    SURE,
    doing,
    spoken_choice,
    spoken_question,
)
from rt.safety import SafetyGate, Turn
from rt.server import Hub

# What RT says when an open conversation begins and ends.
TALK_ON = {"gu": "હા, બોલો.", "hi": "जी, बोलिए।", "en": "Yes, I'm listening."}
TALK_OFF = {"gu": "ઠીક છે.", "hi": "ठीक है।", "en": "Okay."}
# What RT says when the user tries a voice in Settings. No word depends on whether RT is a woman or a man.
SAMPLE = (
    "Hi, I'm RT. What shall we do today? "
    "नमस्ते, मैं RT हूँ। बताइए, आज क्या करना है? "
    "કેમ છો, હું RT છું. બોલો, આજે શું કરવાનું છે?"
)
# What people say while they listen. RT goes on speaking then, as a person would.
HM = {
    "hm", "hmm", "mhm", "uh huh", "ok", "okay", "right", "i see", "yes", "yeah", "wow", "nice",
    "हम्म", "हाँ", "अच्छा", "ठीक है", "ओके", "जी", "वाह", "હમ્મ", "હં", "હા", "અચ્છા", "સારું", "ઠીક છે", "ઓકે", "વાહ",
}  # fmt: skip
# What RT says when a reminder rings. Its text is a whole sentence, such as "Your 10 seconds are up".
REMIND = {"gu": "સાંભળો, {}", "hi": "सुनिए, {}", "en": "Hey, {}"}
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
TICK = 0.5  # Seconds between two looks at the clock.
AFTER_PROBLEM = 60  # Seconds of rest, or a lasting problem would be told every second.
MAX_WAITING = 4  # Requests in an open conversation. More means that people talk, and not to RT.
CHOICE_TIME = 180  # Seconds to choose. Longer than for a yes or no, because the user may have to look.
MAX_TO_SAY = 3  # More reminders than this are only shown. Hearing a long list helps nobody.
SAY_REMINDER = 2  # How often RT says a reminder, if something cut it off the first time.

# Actions that turn a dial of the window. The dial itself shows that they worked.
DIALS = {"set_volume", "change_volume", "mute", "set_brightness", "media_control"}
LOOK_AT_DIALS = 3  # Seconds between two looks. The keyboard can change the volume too. One takes about 30 ms.

NO_MICROPHONE = (
    "RT could not open the microphone. Check that one is connected, and that Windows allows "
    "desktop apps to use it."
)


class Brain(Protocol):
    """What this file needs from rt/brain/loop.py."""

    def handle(self, text: str, overheard: bool = False, at: datetime | None = None) -> Awaitable[str]:
        """Answer one request and return the reply.

        overheard: it may not have been meant for RT. at: when the user said it, because it may have to wait.
        """

    def get_ready(self) -> None:
        """Prepare for a request that comes in a moment."""


class Speaker(Protocol):
    """What this file needs from rt/voice/speaker.py."""

    paused: bool  # Whether resume() or stop() must still follow. Until then nothing else can be said.

    def say(self, text: str, voice: VoiceName | None = None) -> Awaitable[None]:
        """Speak with the chosen voice or another one, returning when finished or stopped."""

    def stop(self) -> None:
        """Go silent at once."""

    def pause(self) -> None:
        """Go silent at once, but keep the place."""

    def resume(self) -> bool:
        """Go on from there. Returns False if nothing was left to say."""


class Listener(Protocol):
    """What this file needs from rt/voice/listener.py."""

    def start(self) -> None:
        """Open the microphone."""

    def stop(self) -> None:
        """Close the microphone."""

    def listen_now(self) -> None:
        """Hear one request without the wake word."""

    def talk(self, on: bool) -> None:
        """Hear every sentence as a request, or only those after the wake word."""

    def not_ready(self) -> str:
        """Say why RT cannot understand speech on this PC yet, or nothing if it can."""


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


class App:
    """Decides what RT does when the user types, speaks, clicks or interrupts."""

    def __init__(self, hub: Hub, settings: Settings, pc: PC, notebook: Notebook) -> None:
        """Prepare RT. connect() must be called before use, because the parts also need this object."""
        self._hub, self._settings, self._pc, self._notebook = hub, settings, pc, notebook
        self.gate = SafetyGate(self.emit, settings=settings)
        self._requests: list[asyncio.Task[None]] = []  # The one being worked on, and those behind it.
        self._working = asyncio.Lock()  # Held by the request being worked on, so two never overlap.
        self._question: Approval | None = None  # The question waiting for an answer, if any.
        self._yes_by_voice = False  # True once RT has really asked that question aloud.
        self._nearly = False  # True once the user has said only "yes" to it, which needs a second one.
        self._unclear = False  # True once RT has said that it did not understand the answer.
        self._repeated = False  # True once RT has asked it all again, because the warning was cut off.
        self._asking_aloud: asyncio.Task[None] | None = None
        self._choice: Choice | None = None  # The question about how to go on, if any.
        self._chosen: asyncio.Future[str] | None = None  # Gets the answer to it.
        self._warned = False  # True once RT said aloud, during this request, that secrets stay secret.
        self._by_voice = False  # Whether the current request was spoken.
        self._language = "en"  # The language of the current request.
        self._microphone_open = False
        self._hearing = False  # True while a command or answer is expected from the microphone.
        self._talking = False  # True during an open conversation, from "RT on" to "RT off".
        self._state: State = "idle"  # What RT does apart from listening.
        self._to_say: list[Reminder] = []  # Reminders that rang and were not said yet.
        self._saying: str | None = None  # The id of the one being said now.
        self._one_voice = asyncio.Lock()  # So RT knows which of its sentences the user interrupts.
        self._cuts = 0  # How often RT's voice was cut off. Tells whether a reminder was said to the end.
        self._words = ""  # What RT says now, or said last.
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
        if self._settings.wake_word_enabled or self._talking:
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
            self._question = event
            self._yes_by_voice = self._nearly = self._unclear = self._repeated = False
            # The window ignores clicks until the question is really on screen, so a hidden window
            # must come forward. In a thread, because this waits for the window.
            await asyncio.to_thread(self._pc.show_window)
            if self._may_ask_aloud():
                self._ask_aloud(spoken_question(event, self._language))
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
            case Talk(on=on):
                await self.talk(on)
            case Choose(id=choice_id, text=text):
                if self._choice and self._choice.id == choice_id:
                    await self._choose(text)
            case TryVoice(voice=voice):
                self._run_by_hand(self._try_voice(voice))
            case ResizeWindow(small=small):
                await asyncio.to_thread(self._pc.resize_window, small)  # Waits for the window.
            case UsePc(tool=tool, args=args):
                self._run_by_hand(self._use_pc(tool, args))
            case ForgetNote(id=note_id):
                self._notebook.forget(note_id)
            case RemoveReminder(id=reminder_id):
                self._notebook.remove(reminder_id)
                self._stop_saying(reminder_id)
            case SnoozeReminder(id=reminder_id):
                self._notebook.snooze(reminder_id)
                self._stop_saying(reminder_id)
            case Stop():
                await self.stop()

    def _run_by_hand(self, work: Coroutine[Any, Any, None]) -> None:
        """Begin something that the user clicked. It runs beside everything else, and Stop reaches it."""
        task = asyncio.create_task(work)
        self._by_hand.add(task)
        task.add_done_callback(self._by_hand.discard)

    async def _try_voice(self, voice: VoiceName) -> None:
        """Let the user hear one of the voices. Another one, or a request, replaces it at once."""
        self._stop_asking_aloud()
        self._silence()
        state = self._state
        await self._show("speaking")
        try:
            await self._speak(SAMPLE, voice)
        finally:
            if self._state == "speaking":
                await self._show(state)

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
        """Handle a typed request, or the answer to a question about how to go on.

        A permission is only given with the buttons or by voice, never by typing. That question covers the
        text box, so text that arrives then was sent before it appeared.
        """
        self._stop_hearing()
        if self._choice:
            await self._choose(text)
        else:
            self._start(text, by_voice=False)

    async def listen(self) -> None:
        """Hear one request or answer now. Used by the microphone button and after spoken questions."""
        self._stop_asking_aloud()  # A question that was cut off here must not count as asked.
        self._silence()  # Otherwise RT would hear itself.
        self._brain.get_ready()
        try:
            self._open_microphone()
            self._listener.listen_now()
        except Exception:  # The sound system has many error types, and all mean the same to the user.
            await self.on_microphone_lost(NO_MICROPHONE)
            return
        self._hearing = True
        await self._show(self._state)

    async def talk(self, on: bool, language: str | None = None) -> None:
        """Begin or end an open conversation. In between, the user needs no wake word."""
        self._stop_hearing()
        if on and (problem := self._listener.not_ready()):
            # What RT hears in a conversation stays on this PC, so it would not even understand "RT off".
            await self._hub.emit(Error(text=problem))
            on, language = False, None
        if not on:
            self._stop_asking_aloud()  # RT listens for an answer after it, and that is over now.
        if on:
            try:
                self._open_microphone()
            except Exception:
                await self.on_microphone_lost(NO_MICROPHONE)
                return
        self._talking = on
        self._listener.talk(on)
        self._close_microphone_if_unneeded()
        await self._hub.emit(Talking(on=on))
        await self._show(self._state)
        # Only an answer to the user's voice. After a click the window shows it. The end is always said, so
        # the user knows that the microphone no longer hears everything. RT may still work on a request.
        if language and self._settings.voice_replies and not (self._hearing or (on and self._requests)):
            await self._speak((TALK_ON if on else TALK_OFF)[language])

    # ---------- What the microphone reports ----------

    async def on_wake(self) -> None:
        """The user speaks to RT, and the microphone is already collecting the request."""
        self._hearing = True
        if self._pc.is_locked():
            self._stop_hearing()  # Nobody may control a locked PC by talking to it.
            return
        self._brain.get_ready()
        if self._talking:
            self._speaker.pause()  # It may be a cough or a "hm". Then RT goes on, see on_speech().
        else:
            self._stop_asking_aloud()
            self._silence()
        await self._show(self._state)
        # RT may have misheard its name, so the user must see that it is listening. In an open conversation
        # they know, and the window must not jump in front of their work with every sentence. In a thread,
        # because this waits for the window.
        if not self._talking:
            await asyncio.to_thread(self._pc.show_window)

    async def on_speech(self, text: str, *others: str, over_voice: bool = False) -> None:
        """Handle a spoken request or answer. Empty text means that nothing was heard.

        others are what the same sound would be in the other languages. RT's fixed answers are looked for in
        them too, because a word as short as "no" does not tell which language it is.

        over_voice: the user began while RT was speaking. A yes to a permission does not count then, because
        the user has not heard all of the question, and it could be RT's own voice.
        """
        if not self._hearing:
            return  # RT stopped listening while this was being worked out, so it is out of date.
        self._hearing = False
        # The microphone may have missed the beginning of RT's voice. But if RT had to pause, it was speaking.
        over_voice = over_voice or self._speaker.paused
        self._close_microphone_if_unneeded()
        locked = self._pc.is_locked()
        # After a question, "yes" is an answer and not a "hm".
        asked = self._question or self._choice or self._words.rstrip().endswith("?")
        listens = one_of(text, HM) and not asked
        if over_voice and not locked and (listens or not text) and (self._speaker.resume() or not text):
            await self._show(self._state)
            return
        if over_voice:
            self._make_way()
        if locked:
            await self._show(self._state)
        elif self._choice and text:
            await self._choose(text, *others)
        elif any(is_stop(each) for each in (text, *others)):
            await self.stop()
        elif self._question:
            await self._on_spoken_answer(self._question, (text, *others), over_voice)
        elif self._choice and not self._talking:
            await self.listen()  # The user is still thinking, so go on listening until the time is over.
        elif text:
            busy = bool(self._requests)
            self._start(text, by_voice=True)
            if busy:  # The new request waits, so the window goes back to what RT is doing.
                await self._show(self._state)
        else:
            await self._show(self._state)  # An earlier request may still be running.

    async def on_switch(self, on: bool) -> None:
        """The user said "RT on" or "RT off", with any of their wake words."""
        # An "off" always counts, even if RT stopped listening while it was being worked out. Otherwise the
        # microphone would stay open although the user has closed it.
        if on and not self._hearing:
            return
        self._hearing = False
        if self._speaker.paused:
            self._make_way()
        if self._pc.is_locked():
            await self._show(self._state)
            return
        if not on and self._question:
            self.gate.answer(self._question.id, False)  # Nobody listens for the answer any more.
        await self.talk(on, self._language)

    async def _on_spoken_answer(self, question: Approval, texts: tuple[str, ...], over_voice: bool) -> None:
        """Handle speech while a question is open. It can only answer, never start a new request.

        RT asks a second time at most twice: "Really?" after a short yes, and once when it did not understand.
        After that it only listens, so it never nags. The window still shows the question.
        """
        words = doing(question)
        answer, nearly = yes_or_no(*texts, doing=words), nearly_yes(*texts, doing=words)
        asked = self._yes_by_voice and not over_voice  # A yes counts only for a question RT asked aloud.
        # For something harmless one short yes is enough, and a clear one may also interrupt the question.
        easy = not question.dangerous and self._may_ask_aloud() and (answer or (nearly and asked))
        if answer is False:
            self.gate.answer(question.id, False, more_than_no(texts[0]))
        elif question.by_click:  # A video that RT opened could have said this.
            await self._show("asking")
            if (answer or nearly) and self._yes_by_voice and not self._unclear and self._may_ask_aloud():
                self._unclear = True  # Said only once more, or RT would talk with the video for ever.
                self._ask_aloud(ASK_FOR_CLICK[self._language])
            return
        elif easy or (asked and (answer or (nearly and self._nearly))):
            self.gate.answer(question.id, True)
        elif (answer or nearly) and not self._nearly and self._may_ask_aloud():
            if question.reason == "after_untrusted_text" and not self._yes_by_voice and not self._repeated:
                # The user has not heard that a page or file may have caused this. So RT asks all of it again.
                self._repeated = True
                self._ask_aloud(spoken_question(question, self._language))
                return
            self._nearly = True
            self._ask_aloud(SURE[self._language])
            return
        elif not self._yes_by_voice:
            await self._show("asking")
            if self._may_ask_aloud():  # The question was cut off, so RT asks all of it once more.
                self._ask_aloud(spoken_question(question, self._language))
            return
        else:
            again = bool(texts[0]) and not self._unclear
            self._unclear = self._unclear or again
            self._ask_aloud(ASK_AGAIN[self._language] if again else "")
            return
        await self._show("acting")  # The request goes on, so the window must stop showing "Listening".

    # ---------- Several ways to go on ----------

    async def ask_user(self, question: str, choices: list[str], outside_text: bool) -> str | None:
        """Let the user choose or explain, by voice, by typing or with a click. None if nobody answered.

        The request that asked this waits meanwhile, and then goes on with the answer. outside_text: RT has
        read a page, a file or the screen, which could have caused this question.
        """
        self._stop_hearing()  # What somebody said before the question is no answer to it.
        self._choice = Choice(
            id=uuid.uuid4().hex,
            question=question,
            choices=choices,
            outside_text=outside_text,
            expires_in=CHOICE_TIME,
        )
        self._chosen = asyncio.get_running_loop().create_future()
        closed = ChoiceClosed(id=self._choice.id)
        try:
            await self._hub.emit(self._choice)
            await self._show("asking")
            await asyncio.to_thread(self._pc.show_window)
            private = self._pc.is_locked()  # Whoever hears it may not be the user.
            words = spoken_choice(question, choices) if self._settings.voice_replies and not private else ""
            if words and outside_text and not self._warned:
                words, self._warned = f"{KEEP_SECRETS[language_of(question)]} {words}", True
            self._ask_aloud(words, then_listen=self._by_voice and not private)
            return await asyncio.wait_for(self._chosen, CHOICE_TIME)
        except TimeoutError:
            return None
        finally:
            # Also when the user presses Stop, so that nothing answers an old question.
            self._choice = self._chosen = None
            self._stop_asking_aloud()
            self._stop_hearing()
            await self._hub.emit(closed)

    async def _choose(self, *texts: str) -> None:
        """Pass on the answer, in the likeliest way to write it. The user can also stop the whole request."""
        # First the choices, because "બસ" can mean "enough" and also "bus".
        chosen = next((text for text in texts if one_of(text, set(self._choice.choices))), None)
        if chosen is None and any(map(is_stop, texts)):
            await self.stop()
        elif not self._chosen.done():
            self._chosen.set_result(chosen or texts[0])

    async def on_microphone_lost(self, text: str) -> None:
        """The microphone failed or was unplugged, so stop showing that RT is listening."""
        self.close_microphone()
        if self._talking:
            self._talking = False
            await self._hub.emit(Talking(on=False))
        await self._hub.emit(Error(text=text))
        await self._show("asking" if self._question else self._state)

    # ---------- Working on a request ----------

    async def stop(self) -> None:
        """Go silent and drop every request, closing any open question as "no".

        An open conversation stays open. Only "RT off" or a click on it ends that.
        """
        self._pc.cancel_power()  # First of all, so a shutdown that is counting down cannot win the race.
        self._to_say.clear()  # The reminders stay in the window.
        self._saying = None
        self._silence()
        self._stop_hearing()  # Early, so nothing said before Stop can start a request after it.
        requests = list(self._requests)
        # Also what the user started by hand and what still waits behind it.
        running = [task for task in (*requests, *self._by_hand) if not task.done()]
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        # A request that was cancelled before it began never reported that it ended.
        if set(self._requests) <= set(requests):
            await self._show("idle")

    async def close(self) -> None:
        """Shut down, making sure the microphone is off."""
        await self.stop()
        self.close_microphone()

    def _start(self, text: str, by_voice: bool) -> None:
        """Begin a new request. It replaces the current one, as when talking to a person.

        In an open conversation it waits its turn instead. There the user can go on while RT works, as in
        "open Chrome" and "also turn the volume down", and words between two people must not stop RT.

        The new task is stored at once, so Stop always reaches it, even while it is still waiting
        for the old request to finish tidying up.
        """
        if not (self._talking and by_voice):
            self._silence()
            for request in self._requests:
                request.cancel()
        elif len(self._requests) >= MAX_WAITING:
            return
        overheard, now = self._talking and by_voice, self._notebook.now()
        request = asyncio.create_task(self._work_on(text, by_voice, overheard, now))
        self._requests.append(request)
        request.add_done_callback(self._requests.remove)

    async def _work_on(self, text: str, by_voice: bool, overheard: bool, at: datetime) -> None:
        """Show the request, get the reply, and speak it."""
        async with self._working:
            self._by_voice, self._language, self._warned = by_voice, language_of(text), False
            try:
                await self._hub.emit(Message(role="user", text=text))
                reply = await self._brain.handle(text, overheard, at)
                # While the user is speaking, RT only shows its reply. It would hear itself otherwise.
                if reply and self._settings.voice_replies and not self._hearing:
                    await self._show("speaking")
                    await self._speak(reply)
                    # "Anything else?" can be answered without the wake word.
                    if by_voice and not self._talking and reply.rstrip().endswith("?"):
                        await asyncio.to_thread(self._pc.show_window)  # The user must see that RT listens.
                        await self.listen()
            except Exception as error:  # One bad request must not stop RT from taking the next.
                await self._hub.emit(Error(text=f"Something went wrong ({type(error).__name__})."))
            finally:
                await self._show("idle")

    async def _speak(self, text: str, voice: VoiceName | None = None) -> bool:
        """Speak as soon as RT's voice is free. Returns True if that worked."""
        async with self._one_voice:
            return await self._say(text, voice)

    async def _say(self, text: str, voice: VoiceName | None = None) -> bool:
        """Speak now, for those who hold RT's voice. The words are always shown in the window anyway."""
        self._words = text
        try:
            await self._speaker.say(text, voice)
            return True
        except Exception:
            await self._hub.emit(Error(text="RT could not say this aloud, so it is only shown here."))
            return False

    def _may_ask_aloud(self) -> bool:
        """Say whether RT asks for a permission aloud, so that a spoken yes counts.

        Someone who typed did not choose to turn on the microphone, and another person in the room must not
        approve a typed request. In an open conversation the user did choose it. While the PC is locked,
        whoever hears the question may not be the user.
        """
        by_voice = self._by_voice or self._talking
        return by_voice and self._settings.voice_replies and not self._pc.is_locked()

    def _ask_aloud(self, words: str, then_listen: bool = True) -> None:
        """Say something, then listen for the answer. Runs beside the request, which is waiting."""

        async def ask() -> None:
            """Speak first and listen second, so RT does not hear its own question."""
            spoken = await self._speak(words) if words else True
            self._asking_aloud = None  # From here on, there is nothing left to interrupt.
            if not then_listen:
                return
            # If the question was not heard, a yes would be an answer to nothing. A choice allows nothing,
            # and the window shows it, so there the answer is welcome in any case.
            if self._question and spoken:
                self._stop_hearing()  # Drops what was said before the question ended.
                self._yes_by_voice = True
                await self.listen()
            elif self._choice:
                await self.listen()

        self._asking_aloud = asyncio.create_task(ask())

    def _silence(self) -> None:
        """Cut off RT's voice."""
        self._cuts += 1
        self._speaker.stop()

    def _make_way(self) -> None:
        """Drop what RT was saying, because the user spoke over it."""
        self._saying = None  # The user is there and has heard that a reminder rang.
        self._stop_asking_aloud()
        self._silence()

    def _stop_asking_aloud(self) -> None:
        """Cut off a spoken question, because it was answered or interrupted."""
        if self._asking_aloud:
            self._asking_aloud.cancel()
            self._asking_aloud = None
            self._silence()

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
                    self._saying = None
                    self._silence()  # The PC was locked in the middle of it. It is private now.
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
        # The microphone would hear it. But while a question is open, RT can listen for minutes.
        if not self._hearing or self._question or self._choice:
            self._pc.chime()
        if self._settings.voice_replies:
            self._to_say = [*self._to_say, *reminders][:MAX_TO_SAY]
            if not self._reminding or self._reminding.done():
                self._reminding = asyncio.create_task(self._say_reminders())

    async def _say_reminders(self) -> None:
        """Say what rang, one by one, as soon as it is not the user's turn to speak.

        This does not wait for a request to end. That can take minutes, for example while RT lets the user
        choose, and a timer that speaks up late is useless. RT has one voice, so a reply waits until this is
        said. Only during a permission RT waits, for a minute at most: there a "yes" must have one meaning.
        """
        while self._to_say:
            if self._users_turn() or self._asking_aloud:
                await asyncio.sleep(0.2)
                continue
            before = self._state
            await self._show("speaking")
            # Taken only now, because Stop or the user's voice can arrive while the window is told.
            if self._to_say and not self._users_turn():
                await self._say_reminder(self._to_say.pop(0))
            if self._state == "speaking":
                await self._show("idle" if before == "speaking" else before)

    def _users_turn(self) -> bool:
        """Say whether RT must be silent, because the user speaks or has to. A choice gives them minutes."""
        return self._hearing and not self._choice

    async def _say_reminder(self, reminder: Reminder) -> None:
        """Say one reminder, unless the user has put it away. Once more if something cut it off."""
        for _ in range(SAY_REMINDER):
            # If RT is just saying something else, an interruption cuts off that, and not the reminder.
            async with self._one_voice:
                if not any(each.id == reminder.id and each.rang for each in self._notebook.reminders):
                    return
                language = language_of(reminder.text)
                if self._pc.is_locked():
                    self._to_say.clear()  # They would all sound the same.
                    await self._say(REMIND_LOCKED[language])
                    return
                words = REMIND_LATE if datetime.now() - reminder.at > LATE else REMIND
                self._saying, cuts = reminder.id, self._cuts
                await self._say(words[language].format(reminder.text))
                heard = self._saying is None or self._cuts == cuts  # Stopped by the user, or said to the end.
                self._saying = None
            if heard:
                break
            while self._users_turn():  # noqa: ASYNC110 - it is set in many places.
                await asyncio.sleep(0.2)

    def _stop_saying(self, reminder_id: str) -> None:
        """Go silent when the user puts away the reminder that RT is saying."""
        if self._saying == reminder_id:
            self._saying = None
            self._silence()

    # ---------- The microphone ----------

    def close_microphone(self) -> None:
        """Close the microphone and drop a half-heard command."""
        self._listener.stop()
        self._microphone_open = self._hearing = False
        self._speaker.resume()  # RT may have paused for the user. Nobody will report now what they said.

    def restart_microphone(self) -> None:
        """Use new listening settings. The microphone stays closed if RT need not wait for anything."""
        self.close_microphone()
        self.start()

    def _open_microphone(self) -> None:
        """Open the microphone, unless it is already open."""
        if not self._microphone_open:
            self._listener.start()
            self._listener.talk(self._talking)
            self._microphone_open = True

    def _stop_hearing(self) -> None:
        """Drop a half-heard command, and go back to waiting for the wake word if it is on."""
        if self._hearing:
            self.restart_microphone()

    def _close_microphone_if_unneeded(self) -> None:
        """Close the microphone after a request, unless RT waits for its wake word or the next sentence."""
        if self._microphone_open and not self._settings.wake_word_enabled and not self._talking:
            self._listener.stop()
            self._microphone_open = False
