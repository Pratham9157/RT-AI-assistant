"""Tests for hearing: privacy before waking, RT's own voice, and when a command ends.

The microphone is fake. Sound is made of blocks with one fixed strength, so that a test can tell
exactly which block ended up where.
"""

import io
import socket
import threading
import time
import wave

import httpx
import numpy as np
import pytest

from rt.config import Settings
from rt.voice import audio, listener, transcribe, wake
from rt.voice.listener import Listener

QUIET, OTHER_TALK, CALL, COMMAND, ECHO = 0, 5000, 9999, 7000, 3000


def sound(strength, seconds):
    """Make blocks of sound with one strength."""
    return [np.full(audio.BLOCK, strength, np.int16)] * round(seconds * audio.MIC_RATE / audio.BLOCK)


class FakeDetector:
    """Wakes on a block of CALL, and returns the sound after it, like the real one."""

    unusable: list[str] = []
    free = threading.Event()  # Clear it to make the detector slow.
    free.set()

    def __init__(self, typed, recorded, progress=None):
        """Load nothing."""

    def begin(self, echo=False):
        """Do nothing."""

    def hear(self, block, last=False):
        """Look for the call."""
        found = np.flatnonzero(block == CALL)
        self.free.wait(3)
        return block[found[-1] + 1 :] if len(found) else None


class World:
    """A listener with a fake microphone. It records everything that happens."""

    def __init__(self):
        """Create the listener without starting it."""
        self.events, self.closed, self.speaking = [], 0, False
        self.rt = Listener(
            on_wake=lambda: self.events.append("wake"),
            on_text=lambda text: self.events.append(text),
            on_level=lambda level: None,
            is_speaking=lambda: self.speaking,
            settings=Settings(),
            on_error=lambda text: self.events.append(("error", text)),
            on_lost=lambda text: self.events.append(("lost", text)),
        )

    def open_microphone(self, on_block, on_lost):
        """Act as the microphone."""
        self.on_block, self.on_lost = on_block, on_lost
        return self

    def close(self):
        """Close the microphone. Real ones report that they stopped even then."""
        self.closed += 1
        self.on_lost()

    def hear(self, *parts, speaking=False):
        """Send some sound through the microphone."""
        self.speaking = speaking
        for part in parts:
            for block in part:
                self.on_block(block)

    def expect(self, *events):
        """Wait until the events have happened, and check that there are no others."""
        end = time.monotonic() + 3
        while time.monotonic() < end and (
            len(self.events) < len(events) or (self.rt._queue is not None and not self.rt._queue.empty())
        ):
            time.sleep(0.002)
        time.sleep(0.02)  # Lets the last block finish, so an unwanted event would show up.
        assert self.events == list(events)


@pytest.fixture
def world(monkeypatch):
    """Start a listener with fakes for the microphone, the models and speech to text."""
    here = World()
    here.transcribed = []

    def fake_transcribe(pcm, language):
        """Return the text chosen by the test, and remember which sound was used."""
        here.transcribed.append(set(np.unique(pcm).tolist()))
        return here.text

    here.text = "RT, open Chrome"
    monkeypatch.setattr(audio, "open_microphone", here.open_microphone)
    monkeypatch.setattr(wake, "WakeDetector", FakeDetector)
    monkeypatch.setattr(wake, "recorded_words", lambda: [])
    monkeypatch.setattr(transcribe, "prepare_offline", lambda language, progress: None)
    monkeypatch.setattr(transcribe, "transcribe", fake_transcribe)
    here.rt.start()
    while here.rt._detector is None:
        time.sleep(0.001)
    yield here
    here.rt.stop()


def test_nothing_leaves_the_pc_before_waking(world, monkeypatch):
    """Talking near RT sends nothing. After waking, only what was said after the wake word is sent."""
    sent = []

    def answer(transport, request):
        """Act as the internet, and keep the request."""
        request.read()
        sent.append(request.content)
        return httpx.Response(200, json={"text": "open Chrome"})

    # Use the real speech to text code with a key, so that it would send if it were called.
    monkeypatch.undo()
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", answer)
    monkeypatch.setattr(transcribe.config, "get_key", lambda name: "key")
    monkeypatch.setattr(socket.socket, "connect", lambda *args: pytest.fail("something used the network"))
    transcribe._resting.clear()

    world.hear(sound(QUIET, 1), sound(OTHER_TALK, 30), sound(QUIET, 2), sound(OTHER_TALK, 5), sound(QUIET, 1))
    world.expect()
    assert sent == []

    # The call follows other talk directly, which is the hardest case.
    world.hear(sound(OTHER_TALK, 1), sound(CALL, 0.05), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("wake", "open Chrome")
    (request,) = sent
    with wave.open(io.BytesIO(request[request.index(b"RIFF") :])) as file:
        strengths = set(np.unique(np.frombuffer(file.readframes(16_000), np.int16)).tolist())
    assert strengths <= {QUIET, COMMAND}


def test_wake_word_and_command_in_one_breath(world):
    """The command is transcribed once it ends, without the wake word, and RT waits again."""
    world.hear(sound(QUIET, 1), sound(CALL, 0.05), sound(COMMAND, 1), sound(QUIET, 0.5))
    world.expect("wake")  # Half a second of quiet could be a pause for thought.
    world.hear(sound(QUIET, 0.5))
    world.expect("wake", "open Chrome")
    world.hear(sound(OTHER_TALK, 2), sound(QUIET, 2))
    world.expect("wake", "open Chrome")


def test_wake_word_alone_then_command(world):
    """After "RT" and a pause, RT keeps listening for the command."""
    world.hear(sound(QUIET, 1), sound(CALL, 0.05), sound(QUIET, 3), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("wake", "open Chrome")


def test_silence_ends_with_empty_text(world):
    """If nobody speaks, the lead gets "" so that the window does not show "listening" forever."""
    world.rt.listen_now()
    world.hear(sound(QUIET, 7))
    world.expect("")
    assert world.transcribed == []


def test_click_is_not_speech(world):
    """A short noise is not sent to speech to text, which could turn it into words."""
    world.rt.listen_now()
    world.hear(sound(QUIET, 1), sound(COMMAND, 0.1), sound(QUIET, 7))
    world.expect("")
    assert world.transcribed == []


def test_button_skips_the_wake_word(world):
    """The button starts listening straight away, and the wake callback is not used."""
    world.rt.listen_now()
    world.hear(sound(QUIET, 0.2), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("open Chrome")


def test_endless_sound_is_cut(world):
    """A command ends after 20 seconds even if the sound goes on."""
    world.rt.listen_now()
    world.hear(sound(QUIET, 0.2), sound(COMMAND, 21))
    world.expect("open Chrome")


def test_words_without_text_get_a_second_chance(world):
    """If the first sound had no words in it, RT listens once more before giving up."""
    world.text = ""
    world.rt.listen_now()
    world.hear(sound(QUIET, 0.2), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect()
    world.hear(sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("")


def test_rt_never_hears_its_own_yes(world):
    """RT's voice and its echo cannot answer RT's question, but the user can."""
    world.text = "yes"
    world.rt.listen_now()
    world.hear(sound(QUIET, 0.5), sound(ECHO, 2), speaking=True)
    # The echo lasts a moment longer than the voice.
    world.hear(sound(ECHO, 0.5), sound(QUIET, 2))
    world.expect()
    assert world.transcribed == []
    world.hear(sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("yes")
    assert world.transcribed == [{QUIET, COMMAND}]


def test_speaking_is_noted_when_the_sound_arrives(world):
    """RT's voice is recognised even if RT only gets to that sound after it stopped speaking."""
    FakeDetector.free.clear()  # Checking the wake word takes a while.
    world.hear(sound(QUIET, 1), sound(CALL, 0.05))
    world.hear(sound(ECHO, 1), speaking=True)
    world.hear(sound(QUIET, 2))
    FakeDetector.free.set()
    world.expect("wake")
    assert world.transcribed == []


def test_user_can_interrupt(world):
    """The wake word works while RT speaks. What was heard with RT's voice in it is not used."""
    world.hear(sound(ECHO, 1), sound(CALL, 0.05), sound(ECHO, 0.5), speaking=True)
    world.expect("wake")
    world.hear(sound(QUIET, 1), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("wake", "open Chrome")
    assert world.transcribed == [{QUIET, COMMAND}]


def test_rt_voice_after_an_interruption_is_not_a_command(world, monkeypatch):
    """The wake check runs behind, so RT's voice can follow the wake word. It must be thrown away."""
    rest = np.concatenate(sound(ECHO, 1) + sound(QUIET, 1))
    hear = FakeDetector.hear
    monkeypatch.setattr(
        FakeDetector, "hear", lambda *args, **options: rest if hear(*args, **options) is not None else None
    )
    world.hear(sound(QUIET, 1))
    world.hear(sound(ECHO, 1), sound(CALL, 0.05), speaking=True)
    world.expect("wake")
    assert world.transcribed == []


def test_stop_closes_the_microphone_and_drops_the_command(world):
    """After stop, the microphone is closed and an unfinished command never arrives."""
    world.rt.listen_now()
    world.hear(sound(QUIET, 0.2), sound(COMMAND, 1))
    world.rt.stop()
    world.hear(sound(QUIET, 2))
    world.expect()  # Closing on purpose is not reported as a lost microphone either.
    assert world.closed == 1
    with pytest.raises(RuntimeError, match="microphone is off"):
        world.rt.listen_now()


def test_stop_during_transcription_drops_the_text(world, monkeypatch):
    """A command that was still being turned into text when the user pressed stop is not carried out."""

    def slow(pcm, language):
        """Let the user stop RT while this is working."""
        world.rt.stop()
        return "delete everything"

    monkeypatch.setattr(transcribe, "transcribe", slow)
    world.rt.listen_now()
    world.hear(sound(QUIET, 0.2), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect()


def test_lost_microphone_is_reported(world):
    """Unplugging the microphone tells the user, instead of leaving RT silently deaf."""
    world.on_lost()
    kind, text = world.events[0]
    assert kind == "lost" and "microphone stopped" in text


def test_missing_microphone_raises(monkeypatch):
    """Without a microphone, start() fails clearly and can be tried again."""

    def no_microphone(on_block, on_lost):
        """Fail like a PC without a microphone."""
        raise OSError("no input device")

    monkeypatch.setattr(audio, "open_microphone", no_microphone)
    rt = World().rt
    for _ in range(2):
        with pytest.raises(OSError):
            rt.start()


def test_recording_a_sample(monkeypatch):
    """Settings gets the word that was said, and the microphone is closed afterwards."""

    class Microphone:
        """Delivers one word at once."""

        closed = False

        def close(self):
            """Remember that it was closed."""
            Microphone.closed = True

    def open_microphone(on_block, on_lost):
        """Send the whole recording."""
        for block in sound(QUIET, 1) + sound(COMMAND, 0.6) + sound(QUIET, 1):
            on_block(block)
        return Microphone()

    monkeypatch.setattr(audio, "open_microphone", open_microphone)
    word = listener.record_sample(lambda level: None)
    assert set(np.unique(word).tolist()) == {QUIET, COMMAND} and len(word) < 2 * audio.MIC_RATE
    assert Microphone.closed

    monkeypatch.setattr(audio, "open_microphone", lambda on_block, on_lost: Microphone())
    with pytest.raises(TimeoutError, match="did not hear"):
        listener.record_sample(lambda level: None, seconds=0.05)
