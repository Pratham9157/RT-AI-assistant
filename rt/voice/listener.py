"""RT's ears: waits for the wake word, then collects one command and turns it into text.

In an open conversation ("RT on" until "RT off") every sentence is a command, without the wake word.

Privacy: sound is kept only in memory, for a few seconds. Until RT has woken, it goes nowhere except the wake
word check on this PC. While RT speaks, a very short sentence is also turned into text on this PC, because it
could be "stop". Anything else is thrown away. What an open conversation hears stays on this PC too.
_finish_command() is the only place that may use an online service, and only for what follows a wake word or
the button.

RT's own voice: the microphone hears it from the speakers. echo.py takes it out, so the user can interrupt RT
at any time (docs/decisions/006-interrupting-rt.md). RT must not answer itself, or even say "yes" to its own
question, so there are three more safeguards:

- The echo remover needs 3 seconds of RT's voice to learn the room, and about 1 second of each later reply to
  see that nothing has changed. Until then, or if it cannot be loaded, RT is "blind": only the wake word
  counts while it speaks, and all other sound is thrown away.
- Words that RT has just said itself are dropped, see _own_words().
- on_text says whether RT was speaking, so that app.py can refuse a "yes" to a question that was not finished.
"""

import contextlib
import difflib
import functools
import importlib.util
import queue
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from rt.config import Settings
from rt.language import is_stop, language_of, on_or_off, plain
from rt.voice import audio, models, offline, speaker, transcribe, wake
from rt.voice.echo import EchoRemover, is_audible

# All times below are counted in blocks of 50 ms, which is how sound arrives.
ECHO_TAIL = 20  # 1 s after RT's last sound, its echo can still arrive, also from a wireless speaker.
OVER_VOICE = 8  # 0.4 s after RT's last sound, the user may still have spoken over it.
SENTENCE_GAP = 6  # 0.3 s of quiet starts a new sentence while waiting for the wake word.
BEFORE_SPEECH = 6  # Keep 0.3 s from before speech was noticed, so the first sound is not cut off.
BEFORE_OVER_VOICE = 12  # 0.6 s while RT speaks, because soft first sounds are noticed later then.
COMMAND_END = 16  # 0.8 s of quiet ends a command. Shorter would cut off people who pause to think.
COMMAND_PAUSE = 8  # But after 0.4 s, RT already begins to write it down, in case that was all.
COMMAND_WAIT = 120  # 6 s for the user to start speaking.
COMMAND_MAX = 400  # 20 s is the longest command.
QUIETER = 4  # A user who is 4 times quieter than RT's echo (12 decibels) is not heard.
REAL_SPEECH = 4  # 0.2 s of sound counts as speech. Less is probably a cough.
SHORT = 60  # 3 s is enough for "RT off", with the quiet around it.
STOP_WORD = 24  # 1.2 s of speech is enough for "stop" or "be quiet".
CALL = 2.0  # Seconds. A wake word that ended later in a sentence has other talk before it.
# 1.5 s after the wake word, of which 0.8 are quiet. "Off" fits in there, "the wifi off" does not.
ONE_WORD = 30
OWN_SHARE = 0.8  # So many of the letters must be RT's own, or else the user said it.
QUEUE_LIMIT = 1200  # 1 minute. If RT falls further behind than this, newer sound is dropped.


@functools.cache
def _voice_detector() -> Any:
    """Load Silero, a small model that tells voices from all other sounds. It is part of faster-whisper."""
    import onnxruntime

    folder = Path(importlib.util.find_spec("faster_whisper").origin).parent
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1  # It needs 0.2 ms for each block.
    return onnxruntime.InferenceSession(
        str(folder / "assets" / "silero_vad_v6.onnx"), options, providers=["CPUExecutionProvider"]
    )


class _Voices:
    """Says in which blocks somebody speaks. A fan, a keyboard or a closing door does not count.

    Until version 0.3 RT only compared the loudness. That cut off quiet voices, and a keyboard could
    start a command.
    """

    PART, BEFORE = 512, 64  # Silero looks at 32 ms at a time, together with the 4 ms before them.
    BEGINS, GOES_ON = 0.5, 0.35  # How likely a voice must be. Lower inside speech, so soft endings count.

    def __init__(self) -> None:
        """Start without having heard anything."""
        self._model = _voice_detector()
        self._memory = {each: np.zeros((1, 1, 128), np.float32) for each in ("h", "c")}
        self._before = np.zeros(self.BEFORE, np.float32)
        self._rest = np.zeros(0, np.float32)  # Sound that does not fill a part yet.
        self._speech = False

    def add(self, block: np.ndarray) -> bool:
        """Take the next block, and say whether somebody speaks in it."""
        self._rest = np.append(self._rest, block.astype(np.float32) / 32768)
        found = False
        while len(self._rest) >= self.PART:
            part, self._rest = np.append(self._before, self._rest[: self.PART]), self._rest[self.PART :]
            likely, h, c = self._model.run(None, {"input": part[None], **self._memory})
            self._memory, self._before = {"h": h, "c": c}, part[-self.BEFORE :]
            self._speech = likely.item() > (self.GOES_ON if self._speech else self.BEGINS)
            found = found or self._speech
        return found


class _Command:
    """Collects one spoken command and notices when it ends."""

    def __init__(self, patient: bool = False) -> None:
        """Start with nothing heard. A patient one waits for as long as nobody speaks."""
        self._patient = patient
        self._blocks: list[np.ndarray] = []
        self._waited = 0
        self._loud = 0  # Blocks that contained speech.
        self._quiet = 0  # Quiet blocks since the last speech.
        self.over_voice = False  # Whether RT was speaking too, since the first word.
        self.early: Future[list[str]] | None = None  # Its text, if RT writes it down during a pause.

    @property
    def begun(self) -> bool:
        """Say whether somebody really speaks."""
        return self._loud >= REAL_SPEECH

    @property
    def pausing(self) -> bool:
        """Say whether the user has just made a pause that could be the end."""
        return self.begun and self._quiet == COMMAND_PAUSE

    def sound(self) -> np.ndarray:
        """Return everything so far."""
        return np.concatenate(self._blocks)

    def add(self, block: np.ndarray, speech: bool, over_voice: bool = False) -> np.ndarray | None:
        """Take one block. Returns the whole command when it ends, or None to keep listening.

        The result is empty if nobody spoke in time. While RT speaks, that time does not begin.
        """
        self._blocks.append(block)
        self._waited = 0 if over_voice else self._waited + 1
        self._loud += speech
        self._quiet = 0 if speech else self._quiet + 1
        if speech and self.early:  # The user goes on. If it is already being written, nobody will read it.
            self.early.cancel()
            self.early = None

        if not self.begun and self._quiet >= BEFORE_SPEECH:  # Forget coughs, and silence before the command.
            self._loud = 0
            self._blocks = self._blocks[-(BEFORE_OVER_VOICE if over_voice else BEFORE_SPEECH) :]
        self.over_voice = self._loud > 0 and (self.over_voice or over_voice)
        if not self.begun:
            given_up = self._waited >= COMMAND_WAIT and not self._patient
            return np.zeros(0, np.int16) if given_up else None
        if self._quiet >= COMMAND_END or len(self._blocks) >= COMMAND_MAX:
            return self.sound()
        return None


def _letters(text: str) -> str:
    """Reduce text to what it sounds like: without spaces, and Gujarati in the Hindi letters for it."""
    return speaker.in_hindi_letters(plain(text)).replace(" ", "")


def _own_words(texts: list[str]) -> bool:
    """Say whether RT has just said this itself, so that it is probably its own voice coming back.

    Speech to text can get a few letters wrong, so most of them are enough. A single word always counts as the
    user's: it can be "no" or the answer to "Chrome or Edge?", and one word never allows an action.
    """
    said = " ".join(speaker.recently_said)
    single = {_letters(word) for word in said.split()}
    whole = _letters(said)
    for heard in map(_letters, texts):
        if not heard or heard in single:
            continue
        # Look at the place in RT's words where it fits best.
        fit = difflib.SequenceMatcher(None, heard, whole, autojunk=False).find_longest_match()
        begin = max(0, fit.b - fit.a)
        place = whole[begin : begin + len(heard)]
        if difflib.SequenceMatcher(None, heard, place, autojunk=False).ratio() >= OWN_SHARE:
            return True
    return False


def _switch_in(texts: list[str]) -> bool | None:
    """Return the first "on" or "off" among several ways to write the same sound."""
    return next((on_or_off(text) for text in texts if on_or_off(text) is not None), None)


def _is_fixed(word: str) -> bool:
    """Say whether a word is one of those that can follow the wake word alone, such as "off"."""
    return on_or_off(word) is not None or is_stop(word)


def _blocks_of(pcm: np.ndarray) -> Iterator[np.ndarray]:
    """Cut sound into blocks of the usual size."""
    for start in range(0, len(pcm), audio.BLOCK):
        yield pcm[start : start + audio.BLOCK]


class Listener:
    """Listens for the wake word and for commands.

    All callbacks run on a worker thread. They must return quickly, and must hand work to asyncio
    with loop.call_soon_threadsafe.

    on_wake():       the wake word was confirmed, or the user began to speak in an open conversation or over
                     RT's voice. The caller should silence RT now.
    on_text(text, *others, over_voice): the command. It is called exactly once after each on_wake or
                     listen_now, unless stop() is called first. "" means that nothing was understood, so RT
                     may go on speaking. others are less likely ways to write the same sound, which can tell
                     what a very short answer was. over_voice says whether RT was speaking at the same time.
    on_switch(on):   the user said "RT on" or "RT off". It is called instead of on_text. An "off" can also
                     arrive after stop(), because the user must be able to rely on it.
    on_level(value): loudness from 0 to 1. It is only called while a command is being heard.
    is_speaking():   whether sound of RT is coming out. It is called on the sound system's thread.
    on_error(text):  something the user should know. Listening continues.
    on_lost(text):   the microphone is gone or listening failed. No on_text follows. Call stop().
    on_progress(model, part): download progress from 0 to 1, the first time RT is used.
    """

    def __init__(
        self,
        on_wake: Callable[[], None],
        on_text: Callable[..., None],
        on_switch: Callable[[bool], None],
        on_level: Callable[[float], None],
        is_speaking: Callable[[], bool],
        settings: Settings,
        on_error: Callable[[str], None] = lambda text: None,
        on_lost: Callable[[str], None] = lambda text: None,
        on_progress: models.Progress | None = None,
    ) -> None:
        """Remember the settings. The microphone stays closed until start().

        The settings are read again at each start, so rt/app.py restarts listening after a change.
        """
        self._on_wake = on_wake
        self._on_text = on_text
        self._on_switch = on_switch
        self._on_level = on_level
        self._is_speaking = is_speaking
        self._settings = settings
        self._on_error = on_error
        self._on_lost = on_lost
        self._on_progress = on_progress
        self._stream = None
        self._button = threading.Event()
        self._talking = threading.Event()  # Set during an open conversation.
        self._lately: str | None = None  # The language of the last command. It helps with the next one.
        self._detector: wake.WakeDetector | None = None
        # Sound waiting to be checked, with what RT played meanwhile, and whether it was speaking. Each
        # start() makes a new queue. A thread that still holds an old one knows it has been stopped.
        self._queue: queue.Queue[tuple[np.ndarray, np.ndarray, bool] | None] | None = None
        self._early = ThreadPoolExecutor(1, "rt-early")  # Writes down a command that may not be complete.
        # Kept as long as RT runs, because it has to learn the room only once.
        self._echo_remover: EchoRemover | None = None
        with contextlib.suppress(Exception):  # Without it RT still hears its wake word while it speaks.
            self._echo_remover = EchoRemover()

    # ---------- Called by rt/app.py ----------

    def start(self) -> None:
        """Open the microphone and wait for the wake word.

        The wake word works once its models are loaded. The button works straight away. Raises an
        error if there is no microphone.
        """
        if self._queue is not None:
            return
        blocks = self._queue = queue.Queue(QUEUE_LIMIT)
        self._button.clear()
        self._detector = None  # The old one may still be in use by a thread that is ending.

        def receive(block: np.ndarray, played: np.ndarray) -> None:
            """Store one block. This runs on the sound system's thread, so it does nothing slow."""
            # RT may be a second behind while it checks a wake word, so whether RT is speaking has
            # to be noted now and not when the block is examined.
            try:
                blocks.put_nowait((block, played, self._is_speaking()))
            except queue.Full:
                pass

        def lost() -> None:
            """Report a microphone that stopped without being asked, such as one unplugged."""
            if self._queue is blocks:
                self._on_lost(
                    "The microphone stopped working. Please check it, then turn listening on again."
                )

        try:
            self._stream = audio.open_microphone(receive, lost)
        except Exception:
            self._queue = None
            raise
        threading.Thread(target=self._run, args=(blocks,), name="rt-listener", daemon=True).start()
        threading.Thread(target=self._load, args=(blocks,), name="rt-voice-models", daemon=True).start()

    def stop(self) -> None:
        """Close the microphone completely. Speech that is still being worked on is thrown away."""
        blocks, self._queue = self._queue, None
        if self._stream is not None:
            self._stream.close()
            self._stream = None
        if blocks is not None:
            # Wake the worker so that it notices and ends. If the queue is full it is not asleep.
            try:
                blocks.put_nowait(None)
            except queue.Full:
                pass

    def listen_now(self) -> None:
        """Listen for a command straight away, as if the wake word had been said. Also while RT speaks."""
        if self._queue is None:
            raise RuntimeError("The microphone is off. Call start() first.")
        self._button.set()

    def talk(self, on: bool) -> None:
        """Begin or end an open conversation. In between, every sentence is a command, and interrupts RT."""
        (self._talking.set if on else self._talking.clear)()

    def not_ready(self) -> str:
        """Say why RT cannot understand speech on this PC yet, or nothing if it can."""
        return transcribe.not_ready(self._settings.language)

    # ---------- Worker threads ----------

    def _load(self, blocks: queue.Queue) -> None:
        """Load the models for the wake word, then those for everything else the user says."""
        try:
            detector = wake.WakeDetector(self._settings.wake_words, wake.recorded_words(), self._on_progress)
            if detector.unusable:
                names = ", ".join(detector.unusable)
                self._on_error(f"RT cannot listen for: {names}. Please record it in Settings instead.")
            if self._queue is blocks:
                self._detector = detector
            transcribe.prepare_offline(self._settings.language, self._on_progress)
        except Exception as error:  # For example no internet during the first start.
            self._on_error(f"Part of RT's hearing could not be set up: {error}")

    def _run(self, blocks: queue.Queue) -> None:
        """Run the worker, and tell the user if it fails. Otherwise RT would be deaf without a sign."""
        try:
            self._work(blocks)
        except Exception as error:
            if self._queue is blocks:
                self.stop()
                self._on_lost(f"Listening stopped because of a problem: {type(error).__name__}: {error}")

    def _work(self, blocks: queue.Queue) -> None:
        """Examine sound as it arrives, until stop() is called."""
        voices = _Voices()
        waiting = _WaitForWake()
        command: _Command | None = None  # None while waiting for the wake word.
        call: np.ndarray | None = None  # The sound of the wake word, if the command began with it.
        asked = second_chance = told = False  # asked: the user called RT. told: on_wake was called.
        echo = 0  # Blocks left in which RT's own voice may still be heard.

        while (item := blocks.get()) is not None and self._queue is blocks:
            block, played, speaking = item
            echo = ECHO_TAIL if is_audible(played) else max(0, echo - 1)
            over_voice = speaking or echo > ECHO_TAIL - OVER_VOICE
            block, speech, blind = self._without_echo(block, played, voices, echo > 0)
            talking = self._talking.is_set()

            if self._button.is_set():
                self._button.clear()
                command, call, asked, second_chance, told = _Command(), None, True, True, False
            elif command is not None and not (asked or told) and (blind or not talking):
                # RT began to speak, or the conversation ended, before the user said anything.
                command, waiting = None, _WaitForWake()
            elif command is None and talking and not blind:
                command, call, asked, second_chance, told = _Command(patient=True), None, False, False, False

            if command is None:
                # Waiting. This stays on the PC.
                found = waiting.add(self._detector, block, speech, over_voice, blind)
                if found is None:
                    if waiting.short is not None and (stop := self._stop_word(waiting.short)):
                        self._on_wake()
                        self._on_text(*stop, over_voice=True)
                    continue
                self._on_wake()
                call, after = found
                command, asked, second_chance, told = _Command(), True, True, True
                if blind:  # RT's voice is mixed in, so wait for the user to go on.
                    continue
                # The user may already have said the command, as in "RT, open Chrome".
                done = None
                for piece, spoken in after:
                    done = done if done is not None else command.add(piece, spoken, over_voice)
            elif blind:
                # RT is speaking. Throw away everything heard so far, and wait until it is quiet.
                command = _Command()
                continue
            else:
                done = command.add(block, speech, over_voice)
                if command.begun and not told:
                    told = True
                    if not asked or command.over_voice:  # After the button, only RT's voice has to stop.
                        self._on_wake()
                if asked or told:
                    self._on_level(audio.level(block))

            if command.pausing:
                command.early = self._write_early(call, command.sound())
            if done is not None:
                heard = self._finish_command(call, done, command.early) if len(done) else []
                if self._queue is not blocks:
                    if heard is False:  # "RT off" counts even if RT stopped listening in the meantime.
                        self._on_switch(False)
                    return
                over_voice = command.over_voice
                if over_voice and isinstance(heard, list) and _own_words(heard):
                    heard = []
                # If the sound had no words in it, give the user one more chance to speak.
                if len(done) and heard == [] and second_chance:
                    command, second_chance = _Command(), False
                    continue
                command, waiting = None, _WaitForWake()
                self._on_level(0.0)
                if isinstance(heard, bool):
                    self._on_switch(heard)
                else:
                    self._on_text(*(heard or [""]), over_voice=over_voice)

    def _without_echo(
        self, block: np.ndarray, played: np.ndarray, voices: _Voices, echo: bool
    ) -> tuple[np.ndarray, bool, bool]:
        """Take RT's voice out of a block. Returns it, whether the user speaks in it, and whether RT is blind.

        Blind means that RT's voice is still in there, so only the wake word can be looked for. The voice
        detector must not hear RT then, because it would take the quiet rest of that voice for the user later.
        """
        if not echo:
            return block, voices.add(block), False
        if self._echo_remover is None:
            return block, False, True
        words, voice = self._echo_remover.clean(block, played)
        if not self._echo_remover.ready:
            return block, False, True
        # What is left of RT's voice can sound like somebody who speaks softly, far away.
        speech = voices.add(voice)
        echo = audio.loudness(block / 32768 - words / 32768)
        return words, speech and audio.loudness(voice) * QUIETER > echo, False

    def _stop_word(self, pcm: np.ndarray) -> list[str]:
        """Return "stop" if that is all somebody said while RT speaks. Stays on this PC, whatever it was."""
        if not offline.ready(self._settings.language):
            return []
        try:
            texts = transcribe.transcribe(pcm, self._settings.language, self._lately, None, True)
        except transcribe.CannotTranscribeError:
            return []  # The user did not ask RT for anything, so there is nothing to report.
        return sorted(texts, key=is_stop, reverse=True) if any(map(is_stop, texts)) else []

    def _write_early(self, call: np.ndarray | None, pcm: np.ndarray) -> Future[list[str]] | None:
        """Begin to write down a command, although the user may go on. Only on this PC.

        This saves about 0.4 seconds of every command, and costs one more try for each longer pause in one.
        """
        if not offline.ready(self._settings.language):
            return None
        return self._early.submit(
            transcribe.transcribe, pcm, self._settings.language, self._lately, call, True
        )

    def _finish_command(
        self, call: np.ndarray | None, pcm: np.ndarray, early: Future[list[str]] | None = None
    ) -> list[str] | bool | None:
        """Turn a command into text without the wake word, or into True for "RT on" and False for "RT off".

        The likeliest text comes first. None means that RT cannot do it now, and has told the user why.
        call is the sound of the wake word, if the command began with it. early is the text of the same
        command, if RT began to write it down during the pause at its end. What comes out for example:

            "RT, open Chrome"        -> "open Chrome"
            "RT off"                 -> False
            "આ ટી ઓફ"                -> False. The name is misspelt, but it sounds like the wake word.
            "light off"              -> "light off". That is a request, because "light" does not.
            "off", in a conversation -> "off". It can answer "should the lamp be on or off?"
        """
        # In an open conversation the microphone hears the whole room. So only what follows the wake word may
        # go to an online service, and everything else stays on this PC.
        private = call is None and self._talking.is_set()
        # The models on this PC hear the wake word too, because very short words such as "on" are hard to
        # hear alone. Then its name must be in the text, and is taken out. An online service gets the sound
        # after the wake word only.
        name_in_text = call is not None and len(call) > 0 and offline.ready(self._settings.language)
        try:
            texts = self._to_text(pcm, call, private, early)
            # 1. Take the wake word out of each text. None means that a text does not begin with it.
            # In a conversation "Aarti" can be a person, and only a sentence that woke RT began with "RT".
            strip = wake.after_wake_word if private else wake.without_wake_word
            typed = [wake.typed_word(word) for word in self._settings.wake_words]
            stripped = [strip(text, typed) for text in texts]
            if call is not None and not name_in_text:  # The whole text is the command, name or not.
                stripped = [text if s is None else s for text, s in zip(texts, stripped, strict=True)]
            commands = [text for text in stripped if text is not None]

            # 2. Look for "on" and "off". First in the text, and then in the sound, if all that follows a
            # possible name is a word like "off". "Us off" can be the rest of "Jarvis off".
            switch, last_words = _switch_in(commands), []
            if switch is None and texts and (private or call is not None):
                longer = [text for text in commands if " " in text]
                if all(_is_fixed(text.split()[-1]) for text in longer):
                    last_words = self._word_after_name([] if longer else texts, call, pcm)
                    switch = _switch_in(last_words)
            if switch is not None:
                return switch

            # 3. It is a command. If the likeliest text does not begin with the name, that is written in
            # another way, or the user recorded the wake word and it can be anything. Then RT listens to the
            # sound after it once more.
            if texts and stripped[0] is None:
                commands = [*(self._to_text(pcm) if name_in_text else texts[:1]), *commands, *texts[1:]]
            return [*commands, *last_words]
        except transcribe.CannotTranscribeError as error:
            self._on_error(str(error))
            return None

    def _word_after_name(self, texts: list[str], call: np.ndarray | None, pcm: np.ndarray) -> list[str]:
        """Return what the single word in "RT off" or "RT stop" can be, or nothing if it is another sentence.

        The name in a short sentence is easily misspelt, but the wake word check knows its sound.
        """
        sound = pcm if call is None else np.concatenate([call, pcm])
        if self._detector is None or len(sound) > SHORT * audio.BLOCK:
            return []
        self._detector.begin()
        rest = self._detector.hear(sound, last=True)
        said = self._detector.said  # Nothing for a recorded wake word, because Whisper cannot read those.
        if rest is None and call is not None:
            rest = pcm  # The wake word was heard before, so it is there.
        elif rest is None and self._detector.maybe is not None:
            # Alone this would be too little to wake RT. But here a word such as "off" must follow as well.
            rest = sound[self._detector.maybe :]
        if rest is None:
            return []
        if " " in said:
            if _is_fixed(said.split()[-1]):
                return []  # As in "light off", which is a request.
            said = ""  # Whisper sometimes writes "Artie's job" for "RT stop".
        ends = [text.split()[-1] for text in texts] if len(rest) <= ONE_WORD * audio.BLOCK else []
        return [word for word in (said, *ends) if word]

    def _to_text(
        self,
        pcm: np.ndarray,
        before: np.ndarray | None = None,
        private: bool = False,
        early: Future[list[str]] | None = None,
    ) -> list[str]:
        """Ask for the text, and remember the language for the next command."""
        if early and not early.exception():  # This waits until it is written.
            texts = early.result()
        else:
            texts = transcribe.transcribe(pcm, self._settings.language, self._lately, before, private)
        if texts:
            self._lately = language_of(texts[0])
        return texts


class _WaitForWake:
    """Splits sound into sentences and passes each one to the wake word detector."""

    def __init__(self) -> None:
        """Start in silence."""
        self.short: np.ndarray | None = None  # A very short sentence that has just ended while RT speaks.
        self._before: deque[np.ndarray] = deque(maxlen=BEFORE_SPEECH)  # Sound from just before speech.
        self._speech: deque[bool] = deque(maxlen=100)  # In which of the last blocks somebody spoke.
        self._sentence: list[np.ndarray] = []  # All of the sentence so far.
        self._in_sentence = False
        self._loud = self._quiet = 0  # Blocks with speech in the sentence, and without since the last one.
        self._over_voice = False  # Whether RT was speaking when the sentence began.
        self._blind = False

    def add(
        self,
        detector: wake.WakeDetector | None,
        block: np.ndarray,
        speech: bool,
        over_voice: bool,
        blind: bool,
    ) -> tuple[np.ndarray, list[tuple[np.ndarray, bool]]] | None:
        """Take one block. Once a wake word was said, returns its sound and the blocks after it.

        With each of those blocks comes whether somebody spoke in it.
        """
        self.short = None
        if detector is None:  # The models are still loading.
            return None

        # With RT's voice in the sound, it fills every pause, so there are no separate sentences.
        if blind != self._blind:
            self._blind, self._in_sentence = blind, False
            self._before.clear()
            detector.begin(blind)
        if blind:
            return None if detector.hear(block) is None else (block[:0], [])

        self._speech.append(speech)
        last = False
        if not self._in_sentence:
            self._before.append(block)
            if not speech:
                return None  # Silence is not examined, so RT uses almost no processor time.
            self._in_sentence, self._loud, self._quiet, self._sentence = True, 0, 0, []
            self._over_voice = over_voice
            detector.begin(over_voice)
            block = np.concatenate(self._before)
        else:
            self._quiet = 0 if speech else self._quiet + 1
            last = self._quiet >= SENTENCE_GAP
            if last:
                self._in_sentence = False
                self._before.clear()
        self._loud += speech
        self._sentence.append(block)
        after = detector.hear(block, last=last)
        if after is None:
            if last and self._over_voice and REAL_SPEECH <= self._loud <= STOP_WORD:
                self.short = np.concatenate(self._sentence)
            if len(self._sentence) * audio.BLOCK > wake.GIVE_UP * audio.MIC_RATE:
                self._sentence = []  # Too late for a wake word, so do not keep a long talk.
            return None
        whole = np.concatenate(self._sentence)
        end = len(whole) - len(after)
        # While RT speaks, the wake word can come at any place of a sentence.
        call = whole[:end] if 0 < end <= CALL * audio.MIC_RATE or not self._over_voice else whole[:0]
        pieces = list(_blocks_of(after))
        spoken = list(self._speech)[-len(pieces) :]
        return call, list(zip(pieces, spoken, strict=False))


def record_sample(
    on_level: Callable[[float], None], seconds: float = 8, stop: threading.Event | None = None
) -> np.ndarray:
    """Record one example of a new wake word, for the Settings screen.

    Call it 3 to 5 times, then pass the results to wake.save_recorded_word(). Stop the listener
    first. This waits for the user to speak, so run it in a thread. Raises TimeoutError if nothing
    was said in time. Setting stop ends the recording early.
    """
    blocks: queue.Queue[np.ndarray] = queue.Queue()
    voices, command, end = _Voices(), _Command(), time.monotonic() + seconds
    stream = audio.open_microphone(lambda block, played: blocks.put(block), lambda: None)
    try:
        while (left := end - time.monotonic()) > 0 and not (stop and stop.is_set()):
            try:
                block = blocks.get(timeout=left)
            except queue.Empty:
                break
            on_level(audio.level(block))
            word = command.add(block, voices.add(block))
            if word is not None and len(word):
                return word
    finally:
        stream.close()
    raise TimeoutError("RT did not hear anything. Please check the microphone and try again.")
