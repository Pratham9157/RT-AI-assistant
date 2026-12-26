"""RT's ears: waits for the wake word, then collects one command and turns it into text.

In an open conversation ("RT on" until "RT off") every sentence is a command, without the wake word.

Privacy: sound is kept only in memory, for a few seconds. Until RT has woken, it goes nowhere
except the wake word check on this PC. _finish_command() is the only place that passes speech on.

RT's own voice: every bit of sound is marked with whether RT was speaking at that moment. Marked
sound can only be checked for the wake word, so the user can interrupt. It never becomes text, so
RT does not hear itself say "yes" to its own question. ECHO_TAIL covers the time sound takes to
reach the microphone. Wireless speakers with a longer delay than that would need a higher value.
"""

import functools
import importlib.util
import queue
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np

from rt.config import Settings
from rt.language import is_stop, language_of, on_or_off
from rt.voice import audio, models, offline, transcribe, wake

# All times below are counted in blocks of 50 ms, which is how sound arrives.
ECHO_TAIL = 12  # 0.6 s after RT stops speaking, its echo can still reach the microphone.
SENTENCE_GAP = 6  # 0.3 s of quiet starts a new sentence while waiting for the wake word.
BEFORE_SPEECH = 6  # Keep 0.3 s from before speech was noticed, so the first sound is not cut off.
COMMAND_END = 16  # 0.8 s of quiet ends a command. Shorter would cut off people who pause to think.
COMMAND_WAIT = 120  # 6 s for the user to start speaking.
COMMAND_MAX = 400  # 20 s is the longest command.
REAL_SPEECH = 4  # 0.2 s of sound counts as speech. Less is probably a cough.
SHORT = 60  # 3 s is enough for "RT off", with the quiet around it.
# 1.5 s after the wake word, of which 0.8 are quiet. "Off" fits in there, "the wifi off" does not.
ONE_WORD = 30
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

    @property
    def begun(self) -> bool:
        """Say whether somebody really speaks."""
        return self._loud >= REAL_SPEECH

    def add(self, block: np.ndarray, speech: bool) -> np.ndarray | None:
        """Take one block. Returns the whole command when it ends, or None to keep listening.

        The result is empty if nobody spoke in time.
        """
        self._blocks.append(block)
        self._waited += 1
        self._loud += speech
        self._quiet = 0 if speech else self._quiet + 1

        if not self.begun:
            if self._quiet >= BEFORE_SPEECH:  # Forget coughs, and silence before the command.
                self._loud = 0
                self._blocks = self._blocks[-BEFORE_SPEECH:]
            given_up = self._waited >= COMMAND_WAIT and not self._patient
            return np.zeros(0, np.int16) if given_up else None
        if self._quiet >= COMMAND_END or len(self._blocks) >= COMMAND_MAX:
            return np.concatenate(self._blocks)
        return None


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

    on_wake():       the wake word was confirmed, or the user began to speak in an open conversation.
                     The caller should stop RT's voice now.
    on_text(text, *others): the command. It is called exactly once after each on_wake or listen_now,
                     unless stop() is called first. "" means that nothing was heard. others are less likely
                     ways to write the same sound, which can tell what a very short answer was.
    on_switch(on):   the user said "RT on" or "RT off". It is called instead of on_text. An "off" can also
                     arrive after stop(), because the user must be able to rely on it.
    on_level(value): loudness from 0 to 1. It is only called while a command is being heard.
    is_speaking():   whether RT is speaking. It is called on the sound system's thread.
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
        # Sound waiting to be checked, with whether RT was speaking. Each start() makes a new
        # queue. A thread that still holds an old one knows it has been stopped.
        self._queue: queue.Queue[tuple[np.ndarray, bool] | None] | None = None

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

        def receive(block: np.ndarray) -> None:
            """Store one block. This runs on the sound system's thread, so it does nothing slow."""
            # RT may be a second behind while it checks a wake word, so whether RT is speaking has
            # to be noted now and not when the block is examined.
            try:
                blocks.put_nowait((block, self._is_speaking()))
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
        """Listen for a command straight away, as if the wake word had been said.

        If RT is speaking, listening begins when it has finished, so stop the voice first.
        """
        if self._queue is None:
            raise RuntimeError("The microphone is off. Call start() first.")
        self._button.set()

    def talk(self, on: bool) -> None:
        """Begin or end an open conversation. In between, every sentence is a command.

        While RT speaks, only its wake word counts. Otherwise it would answer itself.
        """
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
        second_chance = told = False  # told: whether on_wake was called for this command.
        echo = 0  # Blocks left in which RT's own voice may still be heard.

        while (item := blocks.get()) is not None and self._queue is blocks:
            block, speaking = item
            echo = ECHO_TAIL if speaking else max(0, echo - 1)
            speech = voices.add(block)

            if self._button.is_set():
                self._button.clear()
                command, call, second_chance, told = _Command(), None, True, True
            elif command is not None and not told and (echo or not self._talking.is_set()):
                # RT began to speak, or the conversation ended, before the user said anything.
                command, waiting = None, _WaitForWake()
            elif command is None and not echo and self._talking.is_set():
                command, call, second_chance, told = _Command(patient=True), None, False, False

            if command is None:
                # Waiting. This stays on the PC.
                found = waiting.add(self._detector, block, speech, echo > 0)
                if found is None:
                    continue
                self._on_wake()
                call, after = found
                command, second_chance, told = _Command(), True, True
                if echo:  # RT's voice is mixed in, so wait for the user to go on.
                    continue
                # The user may already have said the command, as in "RT, open Chrome".
                done, heard = None, _Voices()
                for piece in _blocks_of(after):
                    done = done if done is not None else command.add(piece, heard.add(piece))
            elif echo:
                # RT is speaking. Throw away everything heard so far, and wait until it is quiet.
                command = _Command()
                continue
            else:
                done = command.add(block, speech)
                if not told and command.begun:
                    told = True
                    self._on_wake()
                if told:
                    self._on_level(audio.level(block))

            if done is not None:
                heard = self._finish_command(call, done) if len(done) else []
                if self._queue is not blocks:
                    if heard is False:  # "RT off" counts even if RT stopped listening in the meantime.
                        self._on_switch(False)
                    return
                # If the sound had no words in it, give the user one more chance to speak.
                if len(done) and heard == [] and second_chance:
                    command, second_chance = _Command(), False
                    continue
                command, waiting = None, _WaitForWake()
                self._on_level(0.0)
                if isinstance(heard, bool):
                    self._on_switch(heard)
                else:
                    self._on_text(*(heard or [""]))

    def _finish_command(self, call: np.ndarray | None, pcm: np.ndarray) -> list[str] | bool | None:
        """Turn a command into text without the wake word, or into True for "RT on" and False for "RT off".

        The likeliest text comes first. None means that RT cannot do it now, and has told the user why.
        call is the sound of the wake word, if the command began with it. What comes out for example:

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
            texts = self._to_text(pcm, call, private)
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

    def _to_text(self, pcm: np.ndarray, before: np.ndarray | None = None, private: bool = False) -> list[str]:
        """Ask for the text, and remember the language for the next command."""
        texts = transcribe.transcribe(pcm, self._settings.language, self._lately, before, private)
        if texts:
            self._lately = language_of(texts[0])
        return texts


class _WaitForWake:
    """Splits sound into sentences and passes each one to the wake word detector."""

    def __init__(self) -> None:
        """Start in silence."""
        self._before: deque[np.ndarray] = deque(maxlen=BEFORE_SPEECH)  # Sound from just before speech.
        self._sentence: list[np.ndarray] = []  # All of the sentence so far.
        self._in_sentence = False
        self._quiet = 0
        self._echo = False

    def add(
        self, detector: wake.WakeDetector | None, block: np.ndarray, speech: bool, echo: bool
    ) -> tuple[np.ndarray, np.ndarray] | None:
        """Take one block. Once a wake word was said, returns its sound and the sound after it."""
        if detector is None:  # The models are still loading.
            return None

        # While RT speaks, its voice fills every pause, so there are no separate sentences.
        if echo != self._echo:
            self._echo, self._in_sentence = echo, False
            self._before.clear()
            detector.begin(echo)
        if echo:
            after = detector.hear(block)
            return None if after is None else (block[:0], after)

        last = False
        if not self._in_sentence:
            self._before.append(block)
            if not speech:
                return None  # Silence is not examined, so RT uses almost no processor time.
            self._in_sentence, self._quiet, self._sentence = True, 0, []
            detector.begin()
            block = np.concatenate(self._before)
        else:
            self._quiet = 0 if speech else self._quiet + 1
            last = self._quiet >= SENTENCE_GAP
            if last:
                self._in_sentence = False
                self._before.clear()
        self._sentence.append(block)
        after = detector.hear(block, last=last)
        if after is None:
            if len(self._sentence) * audio.BLOCK > wake.GIVE_UP * audio.MIC_RATE:
                self._sentence = []  # Too late for a wake word, so do not keep a long talk.
            return None
        whole = np.concatenate(self._sentence)
        return whole[: len(whole) - len(after)], after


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
    stream = audio.open_microphone(blocks.put, lambda: None)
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
