"""RT's ears: waits for the wake word, then collects one command and turns it into text.

Privacy: sound is kept only in memory, for a few seconds. Until RT has woken, it goes nowhere
except the wake word check on this PC. _finish_command() is the only place that passes speech on.

RT's own voice: every bit of sound is marked with whether RT was speaking at that moment. Marked
sound can only be checked for the wake word, so the user can interrupt. It never becomes text, so
RT does not hear itself say "yes" to its own question. ECHO_TAIL covers the time sound takes to
reach the microphone. Wireless speakers with a longer delay than that would need a higher value.
"""

import queue
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator

import numpy as np

from rt.config import Settings
from rt.voice import audio, models, transcribe, wake

# All times below are counted in blocks of 50 ms, which is how sound arrives.
ECHO_TAIL = 12  # 0.6 s after RT stops speaking, its echo can still reach the microphone.
SENTENCE_GAP = 6  # 0.3 s of quiet starts a new sentence while waiting for the wake word.
BEFORE_SPEECH = 6  # Keep 0.3 s from before speech was noticed, so the first sound is not cut off.
COMMAND_END = 16  # 0.8 s of quiet ends a command. Shorter would cut off people who pause to think.
COMMAND_WAIT = 120  # 6 s for the user to start speaking.
COMMAND_MAX = 400  # 20 s is the longest command.
REAL_SPEECH = 4  # 0.2 s of sound counts as speech. Less is probably a click or a cough.
QUEUE_LIMIT = 1200  # 1 minute. If RT falls further behind than this, newer sound is dropped.


class _Room:
    """Tells speech from background noise by loudness, adjusting to how noisy the room is."""

    def __init__(self) -> None:
        """Start without knowing the room."""
        # The quietest moment of the last 3 seconds is the background noise. Speech always has
        # short dips, so this works even while somebody is talking.
        self._recent: deque[float] = deque(maxlen=60)

    def add(self, block: np.ndarray) -> bool:
        """Learn from one block, and say whether somebody is speaking in it."""
        self._recent.append(audio.loudness(block))
        return self.is_speech(block)

    def is_speech(self, block: np.ndarray) -> bool:
        """Say whether a block is clearly louder than the room."""
        # shortcut: 0.004 suits typical laptop microphones and is not tested on a real one yet.
        # Add a sensitivity setting if quiet voices are missed.
        return audio.loudness(block) > max(0.004, 2 * min(self._recent, default=0))


class _Command:
    """Collects one spoken command and notices when it ends."""

    def __init__(self) -> None:
        """Start with nothing heard."""
        self._blocks: list[np.ndarray] = []
        self._waited = 0
        self._loud = 0  # Blocks that contained speech.
        self._quiet = 0  # Quiet blocks since the last speech.

    def add(self, block: np.ndarray, speech: bool) -> np.ndarray | None:
        """Take one block. Returns the whole command when it ends, or None to keep listening.

        The result is empty if nobody spoke in time.
        """
        self._blocks.append(block)
        self._waited += 1
        self._loud += speech
        self._quiet = 0 if speech else self._quiet + 1

        if self._loud < REAL_SPEECH:
            if self._quiet >= BEFORE_SPEECH:  # Forget clicks, and silence before the command.
                self._loud = 0
                self._blocks = self._blocks[-BEFORE_SPEECH:]
            return np.zeros(0, np.int16) if self._waited >= COMMAND_WAIT else None
        if self._quiet >= COMMAND_END or len(self._blocks) >= COMMAND_MAX:
            return np.concatenate(self._blocks)
        return None


def _blocks_of(pcm: np.ndarray) -> Iterator[np.ndarray]:
    """Cut sound into blocks of the usual size."""
    for start in range(0, len(pcm), audio.BLOCK):
        yield pcm[start : start + audio.BLOCK]


class Listener:
    """Listens for the wake word and for commands.

    All callbacks run on a worker thread. They must return quickly, and must hand work to asyncio
    with loop.call_soon_threadsafe.

    on_wake():       the wake word was confirmed. The caller should stop RT's voice now.
    on_text(text):   the command. It is called exactly once after each on_wake or listen_now,
                     unless stop() is called first. "" means that nothing was heard.
    on_level(value): loudness from 0 to 1. It is only called while a command is being heard.
    is_speaking():   whether RT is speaking. It is called on the sound system's thread.
    on_error(text):  something the user should know. Listening continues.
    on_lost(text):   the microphone is gone or listening failed. No on_text follows. Call stop().
    on_progress(model, part): download progress from 0 to 1, the first time RT is used.
    """

    def __init__(
        self,
        on_wake: Callable[[], None],
        on_text: Callable[[str], None],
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
        self._on_level = on_level
        self._is_speaking = is_speaking
        self._settings = settings
        self._on_error = on_error
        self._on_lost = on_lost
        self._on_progress = on_progress
        self._stream = None
        self._button = threading.Event()
        self._next_language = settings.language  # For the command that follows the button.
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

    def listen_now(self, language: transcribe.SpokenLanguage | None = None) -> None:
        """Listen for a command straight away, as if the wake word had been said.

        Give the language if it is known, for example for the answer to a question. One or two words
        are too short to work it out reliably.

        If RT is speaking, listening begins when it has finished, so stop the voice first.
        """
        if self._queue is None:
            raise RuntimeError("The microphone is off. Call start() first.")
        self._next_language = language or self._settings.language
        self._button.set()

    # ---------- Worker threads ----------

    def _load(self, blocks: queue.Queue) -> None:
        """Load the wake word models, then download the offline backup."""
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
        room = _Room()
        waiting = _WaitForWake()
        command: _Command | None = None  # None while waiting for the wake word.
        second_chance = False
        language = self._settings.language
        echo = 0  # Blocks left in which RT's own voice may still be heard.

        while (item := blocks.get()) is not None and self._queue is blocks:
            block, speaking = item
            echo = ECHO_TAIL if speaking else max(0, echo - 1)
            speech = room.add(block)

            if self._button.is_set():
                self._button.clear()
                language = self._next_language
                command, second_chance = _Command(), True

            if command is None:
                # Waiting. This stays on the PC.
                after = waiting.add(self._detector, block, speech, echo > 0)
                if after is None:
                    continue
                self._on_wake()
                language = self._settings.language
                command, second_chance = _Command(), True
                if echo:  # RT's voice is mixed in, so wait for the user to go on.
                    continue
                # The user may already have said the command, as in "RT, open Chrome". The first
                # two blocks are not counted as speech, because they can hold the end of "RT".
                done = None
                for i, piece in enumerate(_blocks_of(after)):
                    done = done if done is not None else command.add(piece, i >= 2 and room.is_speech(piece))
            elif echo:
                # RT is speaking. Throw away everything heard so far, and wait until it is quiet.
                command = _Command()
                continue
            else:
                self._on_level(audio.level(block))
                done = command.add(block, speech)

            if done is not None:
                text = self._finish_command(done, language) if len(done) else ""
                if self._queue is not blocks:
                    return
                # If the sound had no words in it, give the user one more chance to speak.
                if len(done) and not text and second_chance:
                    command, second_chance = _Command(), False
                    continue
                command, waiting = None, _WaitForWake()
                self._on_level(0.0)
                self._on_text(text)

    def _finish_command(self, pcm: np.ndarray, language: transcribe.SpokenLanguage) -> str:
        """Turn a command into text. RT has woken, so this may use an online service."""
        try:
            text = transcribe.transcribe(pcm, language)
        except transcribe.CannotTranscribeError as error:
            self._on_error(str(error))
            return ""
        return wake.remove_wake_word(text, [wake.typed_word(word) for word in self._settings.wake_words])


class _WaitForWake:
    """Splits sound into sentences and passes each one to the wake word detector."""

    def __init__(self) -> None:
        """Start in silence."""
        self._before: deque[np.ndarray] = deque(maxlen=BEFORE_SPEECH)  # Sound from just before speech.
        self._in_sentence = False
        self._quiet = 0
        self._echo = False

    def add(
        self, detector: wake.WakeDetector | None, block: np.ndarray, speech: bool, echo: bool
    ) -> np.ndarray | None:
        """Take one block. Returns the sound after the wake word once it was said, or None."""
        if detector is None:  # The models are still loading.
            return None

        # While RT speaks, its voice fills every pause, so there are no separate sentences.
        if echo != self._echo:
            self._echo, self._in_sentence = echo, False
            self._before.clear()
            detector.begin(echo)
        if echo:
            return detector.hear(block)

        if not self._in_sentence:
            self._before.append(block)
            if not speech:
                return None  # Silence is not examined, so RT uses almost no processor time.
            self._in_sentence, self._quiet = True, 0
            detector.begin()
            return detector.hear(np.concatenate(self._before))

        self._quiet = 0 if speech else self._quiet + 1
        pause = self._quiet >= SENTENCE_GAP
        if pause:
            self._in_sentence = False
            self._before.clear()
        return detector.hear(block, last=pause)


def record_sample(
    on_level: Callable[[float], None], seconds: float = 8, stop: threading.Event | None = None
) -> np.ndarray:
    """Record one example of a new wake word, for the Settings screen.

    Call it 3 to 5 times, then pass the results to wake.save_recorded_word(). Stop the listener
    first. This waits for the user to speak, so run it in a thread. Raises TimeoutError if nothing
    was said in time. Setting stop ends the recording early.
    """
    blocks: queue.Queue[np.ndarray] = queue.Queue()
    room, command, end = _Room(), _Command(), time.monotonic() + seconds
    stream = audio.open_microphone(blocks.put, lambda: None)
    try:
        while (left := end - time.monotonic()) > 0 and not (stop and stop.is_set()):
            try:
                block = blocks.get(timeout=left)
            except queue.Empty:
                break
            on_level(audio.level(block))
            word = command.add(block, room.add(block))
            if word is not None and len(word):
                return word
    finally:
        stream.close()
    raise TimeoutError("RT did not hear anything. Please check the microphone and try again.")
