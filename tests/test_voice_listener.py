"""Tests for hearing: privacy, RT's own voice, when a command ends, and open conversations.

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
from rt.voice import audio, listener, offline, transcribe, wake
from rt.voice.listener import Listener

QUIET, OTHER_TALK, CALL, COMMAND, ECHO = 0, 5000, 9999, 7000, 3000


def sound(strength, seconds):
    """Make blocks of sound with one strength."""
    return [np.full(audio.BLOCK, strength, np.int16)] * round(seconds * audio.MIC_RATE / audio.BLOCK)


class FakeVoices:
    """Counts every sound as a voice, because the blocks of these tests are no real speech."""

    def add(self, block):
        """Say whether there is any sound."""
        return bool(block.max() > 1000)


class FakeDetector:
    """Wakes on a block of CALL, and returns the sound after it, like the real one."""

    unusable: list[str] = []
    said = ""  # What Whisper heard after the wake word.
    maybe = None  # Where Vosk heard a typed wake word.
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
            on_text=lambda text, *others: self.events.append((text, *others) if others else text),
            on_switch=lambda on: self.events.append(on),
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

    def wait(self, count):
        """Wait until that many events have happened and all sound was examined. Returns the events."""
        end = time.monotonic() + 3
        while time.monotonic() < end and (
            len(self.events) < count or (self.rt._queue is not None and not self.rt._queue.empty())
        ):
            time.sleep(0.002)
        time.sleep(0.02)  # Lets the last block finish, so an unwanted event would show up.
        return self.events

    def expect(self, *events):
        """Wait until the events have happened, and check that there are no others."""
        assert self.wait(len(events)) == list(events)


@pytest.fixture
def world(monkeypatch):
    """Start a listener with fakes for the microphone, the models and speech to text."""
    here = World()
    here.transcribed = []

    def fake_transcribe(pcm, language, lately, before, private):
        """Return the text chosen by the test, and remember which sound was used."""
        here.transcribed.append(set(np.unique(pcm).tolist()))
        here.asked.append((lately, private))
        texts = [here.text] if isinstance(here.text, str) else here.text
        return [text for text in texts if text]

    here.asked = []
    here.text = "RT, open Chrome"
    monkeypatch.setattr(audio, "open_microphone", here.open_microphone)
    monkeypatch.setattr(listener, "_Voices", FakeVoices)
    monkeypatch.setattr(wake, "WakeDetector", FakeDetector)
    monkeypatch.setattr(wake, "recorded_words", lambda: [])
    monkeypatch.setattr(transcribe, "prepare_offline", lambda language, progress: None)
    monkeypatch.setattr(transcribe, "transcribe", fake_transcribe)
    monkeypatch.setattr(offline, "ready", lambda language: True)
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
    monkeypatch.setattr(offline, "ready", lambda language: False)  # Still being downloaded.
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

    def slow(*args):
        """Let the user stop RT while this is working."""
        world.rt.stop()
        return ["delete everything"]

    monkeypatch.setattr(transcribe, "transcribe", slow)
    world.rt.listen_now()
    world.hear(sound(QUIET, 0.2), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect()


def test_off_counts_even_if_rt_was_stopped_meanwhile(world, monkeypatch):
    """A question of RT restarts the microphone. The user must not go on being heard after "RT off"."""

    def slow(*args):
        """Let RT restart its ears while this is working."""
        world.rt.stop()
        return ["RT off"]

    monkeypatch.setattr(transcribe, "transcribe", slow)
    world.hear(sound(QUIET, 1), sound(CALL, 0.05), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("wake", False)


def test_after_a_problem_rt_does_not_listen_again(world, monkeypatch):
    """The next sentence would fail in the same way. The user has been told what is wrong."""

    def fail(*args):
        """Act as if the models were still being downloaded."""
        raise transcribe.CannotTranscribeError("not yet")

    monkeypatch.setattr(transcribe, "transcribe", fail)
    world.rt.listen_now()
    world.hear(sound(QUIET, 0.2), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect(("error", "not yet"), "")


# ---------- "RT on" and "RT off" ----------


@pytest.mark.parametrize(
    ("heard", "events"),
    [
        ("RT, on.", ["wake", True]),
        ("आरटी ऑन", ["wake", True]),
        ("આરટી ઓફ", ["wake", False]),
        ("Friday off", ["wake", False]),  # The sound was the wake word, whatever the text makes of it.
        ("RT, turn the wifi off", ["wake", "turn the wifi off"]),
        ("RT, on Friday I am away", ["wake", "on Friday I am away"]),
    ],
)
def test_on_and_off_follow_the_wake_word(world, heard, events):
    """Only the wake word with "on" or "off" and nothing else begins or ends an open conversation."""
    world.text = heard
    world.hear(sound(QUIET, 1), sound(CALL, 0.05), sound(COMMAND, 0.4), sound(QUIET, 1))
    world.expect(*events)


def test_an_open_conversation_needs_no_wake_word(world):
    """Every sentence is a request, silence never ends it, and nothing is sent to an online service."""
    world.rt.talk(True)
    world.text = "open Chrome"
    world.hear(sound(QUIET, 30), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("wake", "open Chrome")
    world.text = "ક્રોમ બંધ કરો"
    world.hear(sound(QUIET, 9), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("wake", "open Chrome", "wake", "ક્રોમ બંધ કરો")
    world.hear(sound(COMMAND, 1), sound(QUIET, 1))
    all_of_them = ["wake", "open Chrome", "wake", "ક્રોમ બંધ કરો", "wake", "ક્રોમ બંધ કરો"]
    world.expect(*all_of_them)
    world.rt.talk(False)
    world.hear(sound(QUIET, 1), sound(OTHER_TALK, 2), sound(QUIET, 2))
    world.expect(*all_of_them)
    # The language of one request helps to understand the next.
    assert world.asked == [(None, True), ("en", True), ("gu", True)]


def test_off_ends_a_conversation_but_a_plain_off_does_not(world):
    """The answer to "on or off?" must not end it, and "RT off" must."""
    world.rt.talk(True)
    world.text = "off"
    world.hear(sound(QUIET, 1), sound(COMMAND, 0.5), sound(QUIET, 1))
    world.expect("wake", "off")
    world.text = "RT off"
    world.hear(sound(QUIET, 1), sound(COMMAND, 0.5), sound(QUIET, 1))
    world.expect("wake", "off", "wake", False)


@pytest.mark.parametrize(
    ("said", "texts", "result"),
    [
        ("", ["hello buddy off"], False),  # A recorded wake word: its text can be anything.
        ("off", ["આ ટી ન", "Ay on it"], False),  # A typed one, misspelt in every language.
        ("", ["આ ટીઓન", "Arie on."], True),
        ("light off", ["આ ટી લાઈટ ઓફ"], "આ ટી લાઈટ ઓફ"),  # That is a request.
        ("'s job", ["આ ટી ઓફ"], False),
        ("off", ["RT us off"], False),
        ("", ["RT us off"], "us off"),
        ("stop", ["આ ટી સ્ટોપ"], ("આ ટી સ્ટોપ", "stop", "સ્ટોપ")),  # app.py looks for "stop" in all of them.
        ("", ["hello buddy yes"], ("hello buddy yes", "yes")),
    ],
)
def test_the_sound_of_the_wake_word_counts_too(world, monkeypatch, said, texts, result):
    """Speech to text easily misspells the name in "RT off". The wake word check knows its sound."""
    monkeypatch.setattr(FakeDetector, "said", said)
    world.rt.talk(True)
    world.text = texts
    world.hear(sound(QUIET, 1), sound(CALL, 0.05), sound(COMMAND, 0.4), sound(QUIET, 1))
    world.expect("wake", result)


@pytest.mark.parametrize(("seconds", "result"), [(0.4, False), (0.9, "Artio off")])
def test_the_first_stage_is_enough_with_off_behind_it(world, monkeypatch, seconds, result):
    """Vosk heard the name and Whisper did not. With exactly one short word behind it, "off" still counts."""
    monkeypatch.setattr(FakeDetector, "maybe", audio.BLOCK * 6)
    world.rt.talk(True)
    world.text = "Artio off"
    world.hear(sound(QUIET, 1), sound(COMMAND, seconds), sound(QUIET, 1))
    world.expect("wake", result)


def test_a_sentence_that_ends_with_off_does_not_end_a_conversation(world):
    """Without the wake word, or with more words behind it, "off" belongs to a request."""
    world.rt.talk(True)
    world.text = "my light off"
    world.hear(sound(QUIET, 1), sound(COMMAND, 0.4), sound(QUIET, 1))
    world.expect("wake", "my light off")
    world.hear(sound(QUIET, 1), sound(CALL, 0.05), sound(COMMAND, 0.9), sound(QUIET, 1))
    world.expect("wake", "my light off", "wake", "my light off")


def test_only_a_short_sentence_is_checked_for_the_sound_of_off(world, monkeypatch):
    """The wake word can also be somewhere in a long one, and the check would slow it down."""
    monkeypatch.setattr(FakeDetector, "said", "off")
    world.rt.talk(True)
    world.text = "Artio off"
    world.hear(sound(QUIET, 1), sound(CALL, 0.05), sound(COMMAND, 2.6), sound(QUIET, 1))
    world.expect("wake", "Artio off")


def test_the_reason_why_rt_is_not_ready(world, monkeypatch):
    """Also begins the download again, in case it was interrupted."""
    began = []
    monkeypatch.setattr(transcribe, "_download_again", began.append)
    monkeypatch.setattr(offline, "ready", lambda language: False)
    assert "still downloading" in world.rt.not_ready() and began == ["auto"]
    monkeypatch.setattr(offline, "ready", lambda language: True)
    assert world.rt.not_ready() == "" and began == ["auto"]


def test_aarti_is_a_person_in_a_conversation(world):
    """Only a sentence that woke RT by its sound surely began with "RT"."""
    world.rt.talk(True)
    world.text = "आरती को फोन करो"
    world.hear(sound(QUIET, 1), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("wake", "आरती को फोन करो")


def test_other_ways_to_write_a_short_answer_are_passed_on(world):
    """ "No" sounds like the word for nine, so app.py gets all of them, without the wake word."""
    world.text = ["આરટી નવ", "RT no"]
    world.hear(sound(QUIET, 1), sound(CALL, 0.05), sound(COMMAND, 0.4), sound(QUIET, 1))
    kind, texts = world.wait(2)
    assert kind == "wake" and texts[0] == "નવ" and set(texts) == {"નવ", "no"}


# The call must be heard in every block, not in every second one.
@pytest.mark.parametrize("before", [1, 1.05])
def test_rt_does_not_talk_to_itself(world, before):
    """In an open conversation RT's own voice is no request. Its wake word still interrupts it."""
    world.rt.talk(True)
    world.hear(sound(QUIET, 0.5))
    world.hear(sound(ECHO, 3), speaking=True)
    world.hear(sound(ECHO, 0.5), sound(QUIET, 2))
    world.expect()
    world.hear(sound(ECHO, before), sound(CALL, 0.05), speaking=True)
    world.expect("wake")


def test_what_the_user_said_before_rt_began_to_speak_is_kept(world):
    """RT may begin to speak while the user talks. The rest of the user's sentence is still a request."""
    world.rt.talk(True)
    world.hear(sound(QUIET, 0.5), sound(COMMAND, 1))
    world.expect("wake")
    world.hear(sound(ECHO, 0.5), speaking=True)
    world.hear(sound(QUIET, 1), sound(COMMAND, 1), sound(QUIET, 1))
    world.expect("wake", "open Chrome")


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

    monkeypatch.setattr(listener, "_Voices", FakeVoices)
    monkeypatch.setattr(audio, "open_microphone", open_microphone)
    word = listener.record_sample(lambda level: None)
    assert set(np.unique(word).tolist()) == {QUIET, COMMAND} and len(word) < 2 * audio.MIC_RATE
    assert Microphone.closed

    monkeypatch.setattr(audio, "open_microphone", lambda on_block, on_lost: Microphone())
    with pytest.raises(TimeoutError, match="did not hear"):
        listener.record_sample(lambda level: None, seconds=0.05)


# ---------- What is a voice ----------


def spoken(pitch=120, seconds=2.0):
    """Make something like "a-a-a", with the three strongest pitches of a mouth that says "a"."""
    times = np.arange(int(audio.MIC_RATE * seconds)) / audio.MIC_RATE
    turns = 2 * np.pi * np.cumsum(pitch * (1 + 0.08 * np.sin(2 * np.pi * 3 * times))) / audio.MIC_RATE
    total = np.zeros(len(times))
    for step in range(1, 40):
        near = [1 / (1 + ((step * pitch - top) / width) ** 2) for top, width in ((700, 90), (1200, 110))]
        total += (sum(near) + 0.02) / step**0.3 * np.sin(step * turns)
    total *= np.clip(np.sin(2 * np.pi * 2.2 * times - 1.2) + 0.6, 0, 1)
    return (total / np.abs(total).max() * 9000).astype(np.int16)


def keyboard():
    """Make three seconds of loud clicks."""
    noise, result = np.random.default_rng(3), np.zeros(audio.MIC_RATE * 3, np.int16)
    for start in range(2000, len(result) - 900, 2400):
        result[start : start + 300] = noise.normal(0, 9000, 300) * np.exp(-np.arange(300) / 50)
    return result


def voices_in(pcm):
    """Return in which part of the blocks the real detector hears a voice."""
    voices = listener._Voices()
    found = [voices.add(block) for block in listener._blocks_of(pcm)]
    return sum(found) / len(found)


def test_a_voice_counts_and_other_sounds_do_not():
    """With the real detector: a keyboard or a fan must not start a command, although they are loud."""
    fan = np.random.default_rng(3).normal(0, 1500, audio.MIC_RATE * 2).astype(np.int16)
    assert voices_in(spoken()) > 0.5
    assert voices_in(keyboard()) == voices_in(fan) == voices_in(np.zeros(audio.MIC_RATE, np.int16)) == 0
