"""Tests for RT's voice. Fake speakers are used, so nothing makes a sound."""

import asyncio
import threading
import time
from typing import get_args

import numpy as np
import pytest

from rt.config import Settings, VoiceName
from rt.voice import audio, speaker
from rt.voice.speaker import NoVoiceError, Piece, Speaker, split

ONLINE_VOICE = speaker._online_voice  # The tests replace it with a fake.


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Done. Chrome is open!", [("Done.", "en"), ("Chrome is open!", "en")]),
        ("मैंने Chrome खोल दिया।", [("मैंने Chrome खोल दिया।", "hi")]),
        ("Chrome ખોલું છું.", [("Chrome ખોલું છું.", "gu")]),
        ("ठीक है। હવે શું કરું?", [("ठीक है।", "hi"), ("હવે શું કરું?", "gu")]),
        ("नमस्ते કેમ છો", [("नमस्ते", "hi"), ("કેમ છો", "gu")]),
        ("File 3.5 notes.txt", [("File 3.5 notes.txt", "en")]),
        ("समय है 10:30", [("समय है 10:30", "hi")]),
        (
            "उसने कहा I will call you back tomorrow",
            [("उसने कहा", "hi"), ("I will call you back tomorrow", "en")],
        ),
        ("... 👍", []),
        ("", []),
    ],
)
def test_each_part_gets_the_right_voice(text, expected):
    """The letters decide the voice, and a few English words do not interrupt a Hindi sentence."""
    assert split(text) == [Piece(*part) for part in expected]


class FakeSpeakers:
    """Takes sound like real speakers would, and remembers it."""

    latency = 0.0

    def __init__(self, fill, pause):
        """Start taking sound on another thread."""
        self.played, self.on = [], False
        self._fill, self._pause = fill, pause
        self.start()

    def start(self):
        """Take sound, for the first time or after abort()."""
        assert not self.on
        self.on = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        """Ask for sound again and again."""
        while self.on:
            out = np.zeros(2400, np.float32)
            self._fill(out)
            if self.on:
                self.played.append(out)
            time.sleep(self._pause)

    def abort(self):
        """Go silent at once."""
        self.on = False

    close = abort

    def values(self):
        """Return the different sounds that were heard, in order."""
        heard = [round(float(v), 2) for block in self.played for v in block[:1] if v]
        return [v for i, v in enumerate(heard) if i == 0 or heard[i - 1] != v]


@pytest.fixture
def world(monkeypatch):
    """Replace the speakers, the online voice and the Windows voice."""

    class World:
        """What the tests can change and check."""

        pause = 0.001  # Seconds between requests for sound.
        speakers: list[FakeSpeakers] = []
        levels: list[float] = []

    here = World()
    here.speakers, here.levels = [], []

    def open_speakers(fill):
        """Open fake speakers."""
        here.speakers.append(FakeSpeakers(fill, here.pause))
        return here.speakers[-1]

    async def online(piece, voice):
        """Return sound whose strength is the number in the text, such as "say 0.3"."""
        await asyncio.sleep(0.01)
        return np.full(6000, float(piece.text.split()[1].rstrip(".")), np.float32)

    monkeypatch.setattr(audio, "open_speakers", open_speakers)
    monkeypatch.setattr(speaker, "_online_voice", online)
    monkeypatch.setattr(speaker, "RETRY_DELAY", 0)
    speaker.recently_said.clear()
    return here


def speaker_with_signal():
    """Return a Speaker, and an event that is set when its first sound comes out."""
    playing, loop = asyncio.Event(), asyncio.get_running_loop()
    return Speaker(lambda level: loop.call_soon_threadsafe(playing.set), Settings()), playing


def test_sentences_play_in_order_and_speaking_is_set(world):
    """All sentences are heard in order, and speaking is only true while there is sound."""

    async def go():
        """Speak three sentences, and note the state when the first sound comes out."""
        states = []
        rt = Speaker(lambda level: states.append((rt.speaking, level)), Settings())
        assert rt.speaking is False
        await rt.say("Say 0.1 now. Say 0.2 now. Say 0.3 now.")
        assert rt.speaking is False
        assert all(speaking for speaking, level in states[:-1]) and states[-1] == (False, 0.0)

    asyncio.run(go())
    assert world.speakers[0].values() == [0.1, 0.2, 0.3]
    assert not world.speakers[0].on
    assert list(speaker.recently_said) == ["Say 0.2 now.", "Say 0.3 now."]


def test_stop_is_immediate_and_drops_waiting_replies(world):
    """After stop, no more sound is played, and the reply that was waiting is never spoken."""
    world.pause = 0.05

    async def go():
        """Queue two replies and stop during the first."""
        rt, playing = speaker_with_signal()
        first = asyncio.create_task(rt.say("Say 0.1 now. Say 0.2 now."))
        second = asyncio.create_task(rt.say("Say 0.3 now."))
        await playing.wait()
        rt.stop()
        assert not world.speakers[0].on
        await asyncio.wait_for(asyncio.gather(first, second), 1)
        assert rt.speaking is False
        # RT can speak again afterwards.
        world.pause = 0.001
        await rt.say("Say 0.4 now.")

    asyncio.run(go())
    assert world.speakers[0].values() in ([], [0.1])
    assert [s.values() for s in world.speakers[1:]] == [[0.4]]


def test_pause_is_silent_at_once_and_resume_goes_on(world, monkeypatch):
    """The user speaks for longer than any time limit, and then hears the rest from just before."""
    assert 0 < speaker.STEP_BACK <= 0.3  # The user hears a little again, but no whole sentence.
    monkeypatch.setattr(speaker, "STEP_BACK", 0.15)
    world.pause = 0.02
    ramp = np.arange(24_000, dtype=np.float32) / 24_000 + 0.01  # Each moment has its own strength.

    async def online(piece, voice):
        """Return one second of sound."""
        return ramp

    async def impatient(waiting, limit, wait_for=asyncio.wait_for):
        """Give up after a short time instead of four seconds."""
        await wait_for(waiting, 0.4)

    monkeypatch.setattr(speaker, "_online_voice", online)

    async def go():
        """Pause in the middle."""
        monkeypatch.setattr(speaker.asyncio, "wait_for", impatient)
        rt, playing = speaker_with_signal()
        assert rt.resume() is False
        rt.pause()  # Both may be called at any time.
        task = asyncio.create_task(rt.say("One. Two."))
        await playing.wait()
        await asyncio.sleep(0.07)
        assert not rt.paused
        await asyncio.to_thread(rt.pause)
        assert rt.speaking is False and rt.paused
        assert not world.speakers[0].on
        heard = len(world.speakers[0].played)
        assert 0 < heard < 10
        await asyncio.sleep(1)
        assert not task.done() and len(world.speakers[0].played) == heard
        assert rt.resume() is True and rt.speaking is True
        assert rt.resume() is False and not rt.paused
        monkeypatch.undo()
        await asyncio.wait_for(task, 5)
        assert rt.speaking is False and rt.resume() is False
        return heard

    heard = asyncio.run(go())
    played = np.concatenate(world.speakers[0].played)
    # All of both sentences was played, and what came just before the pause was played twice.
    before, after = played[heard * 2400 - 1], played[heard * 2400]
    # The speakers may have taken one more block of 0.1 seconds, which nobody heard.
    assert before - 0.16 < after < before - 0.04
    assert np.isclose(played, ramp[-1]).sum() == 2


def test_stop_ends_a_paused_reply(world):
    """After an interruption the user usually says something new, and the old reply never comes back."""
    world.pause = 0.02

    async def go():
        """Pause, stop, and speak again."""
        rt, playing = speaker_with_signal()
        task = asyncio.create_task(rt.say("Say 0.1 now. Say 0.2 now."))
        await playing.wait()
        rt.pause()
        rt.stop()
        await asyncio.wait_for(task, 1)
        assert rt.resume() is False and rt.speaking is False
        await rt.say("Say 0.4 now.")

    asyncio.run(go())
    assert [s.values() for s in world.speakers[1:]] == [[0.4]]


def test_a_pause_between_two_sentences_holds(world, monkeypatch):
    """The next sentence may arrive while RT is paused. It must wait too."""
    more = asyncio.Event()

    async def slow(piece, voice):
        """Let the second sentence arrive when the test wants."""
        if "0.2" in piece.text:
            await more.wait()
        return np.full(600, float(piece.text.split()[1]), np.float32)

    monkeypatch.setattr(speaker, "_online_voice", slow)

    async def go():
        """Pause after the first sentence."""
        rt, playing = speaker_with_signal()
        task = asyncio.create_task(rt.say("Say 0.1 now. Say 0.2 now."))
        await playing.wait()
        await asyncio.sleep(0.05)
        rt.pause()
        more.set()
        await asyncio.sleep(0.1)
        assert rt.speaking is False and world.speakers[0].values() == [0.1]
        assert rt.resume() is True
        await task

    asyncio.run(go())
    assert world.speakers[0].values() == [0.1, 0.2]


def test_speakers_that_were_unplugged_during_a_pause(world, monkeypatch):
    """RT gives up this reply instead of staying paused forever."""
    world.pause = 0.02

    async def go():
        """Unplug them while RT is paused."""
        rt, playing = speaker_with_signal()
        task = asyncio.create_task(rt.say("Say 0.1 now."))
        await playing.wait()
        rt.pause()
        monkeypatch.setattr(FakeSpeakers, "start", lambda self: 1 / 0)
        assert rt.resume() is False
        await asyncio.wait_for(task, 1)
        assert rt.speaking is False

    asyncio.run(go())


def test_cancelling_say_also_silences(world):
    """If the lead cancels the task that is speaking, the voice does not carry on by itself."""
    world.pause = 0.05

    async def go():
        """Cancel in the middle of a sentence."""
        rt, playing = speaker_with_signal()
        task = asyncio.create_task(rt.say("Say 0.1 now."))
        await playing.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not world.speakers[0].on

    asyncio.run(go())


def test_at_most_three_requests_at_once_and_retries(world, monkeypatch):
    """The service is never flooded, and a dropped request is tried again."""
    now, most, calls = 0, 0, {}

    async def flaky(piece, voice):
        """Fail the first time for every sentence, and count how many run together."""
        nonlocal now, most
        now += 1
        most = max(most, now)
        await asyncio.sleep(0.005)
        now -= 1
        calls[piece.text] = calls.get(piece.text, 0) + 1
        if calls[piece.text] == 1:
            raise ConnectionResetError
        return np.full(100, 0.5, np.float32)

    monkeypatch.setattr(speaker, "_online_voice", flaky)
    monkeypatch.setattr(speaker, "_windows_voice", lambda *_: pytest.fail("the retry should have worked"))
    asyncio.run(Speaker(lambda level: None, Settings()).say(" ".join(f"Number {i} here." for i in range(9))))
    assert most == 3 and set(calls.values()) == {2}


def test_the_chosen_voice_speaks(world, monkeypatch):
    """A change in Settings is heard from the next reply on, and works in all three languages."""
    used, settings = [], Settings()

    async def online(piece, name):
        """Record which voice was asked for."""
        used.append(name)
        return np.full(100, 0.5, np.float32)

    monkeypatch.setattr(speaker, "_online_voice", online)
    rt = Speaker(lambda level: None, settings)
    three = "Hello there. नमस्ते। કેમ છો?"
    for settings.voice in ("brian", "swara", "madhur"):
        asyncio.run(Speaker(lambda level: None, settings).say(three))
    asyncio.run(Speaker(lambda level: None, settings).say("Hello.", "emma"))  # Trying one in Settings.
    assert used == [
        *["en-US-BrianMultilingualNeural"] * 3,
        "en-IN-NeerjaExpressiveNeural", "hi-IN-SwaraNeural", "gu-IN-DhwaniNeural",
        "en-IN-PrabhatNeural", "hi-IN-MadhurNeural", "gu-IN-NiranjanNeural",
        "en-US-EmmaMultilingualNeural",
    ]  # fmt: skip
    assert rt.speaking is False
    assert set(speaker.VOICES) == set(get_args(VoiceName))


def test_sarvams_voices_have_a_partner_for_bad_days(world, monkeypatch):
    """Sarvam reads what it can, and a Microsoft voice of the same gender the rest. RT never goes silent."""
    asked, used = [], []

    class Service:
        """Stands in for Sarvam, which reads everything but Gujarati today."""

        def __init__(self, on_problem):
            """Tell the user something, to see that it arrives."""
            on_problem("Sarvam is tired.")

        async def read(self, text, language, name):
            """Return some sound."""
            asked.append((text, language, name))
            return None if language == "gu" else np.full(100, 0.4, np.float32)

    async def online(piece, name):
        """Record which voice was asked for."""
        used.append(name)
        return np.full(100, 0.5, np.float32)

    monkeypatch.setattr(speaker, "Sarvam", Service)
    monkeypatch.setattr(speaker, "_online_voice", online)
    told = []
    for name in ("priya", "ratan"):
        rt = Speaker(lambda level: None, Settings(voice=name), told.append)
        asyncio.run(rt.say("Hello there. કેમ છો?"))
        assert world.speakers.pop().values() == [0.4, 0.5]
    assert asked[:2] == [("Hello there.", "en", "priya"), ("કેમ છો?", "gu", "priya")]
    assert used == ["gu-IN-DhwaniNeural", "gu-IN-NiranjanNeural"] and told == ["Sarvam is tired."] * 2


def test_gujarati_is_written_in_letters_the_voice_can_read(world, monkeypatch):
    """The conversation voices skip Gujarati letters, so they get the Hindi letters for the same sounds."""
    sent = []

    class Service:
        """Stands in for Microsoft's service."""

        def __init__(self, text, name, **options):
            """Keep what it should read."""
            sent.append(text)

        async def stream(self):
            """Send nothing."""
            yield {"type": "WordBoundary"}

    monkeypatch.setattr(speaker, "_online_voice", ONLINE_VOICE)
    monkeypatch.setattr(speaker.edge_tts, "Communicate", Service)
    monkeypatch.setattr(speaker, "_windows_voice", lambda piece, gender: np.zeros(10, np.float32))
    monkeypatch.setattr(speaker, "RETRY_DELAY", 0)
    asyncio.run(Speaker(lambda level: None, Settings(voice="ava")).say("Chrome ખોલું છું."))
    # The last try goes to Microsoft's Gujarati voice, which reads its own letters.
    assert sent == ["Chrome खोलुं छुं.", "Chrome खोलुं छुं.", "Chrome ખોલું છું."]
    # A voice that takes it for Hindi would skip some letters, and read the number in Hindi.
    sent.clear()
    asyncio.run(Speaker(lambda level: None, Settings(voice="ava")).say("બૅટરી 27% છે, દુઃખ મળી ગયું."))
    assert sent[0] == "बैटरी सत्तावीस टका छे, दुख मली गयुं."
    assert speaker.in_hindi_letters("मुंबई का टिळक रोड") == "मुंबई का टिळक रोड"  # Hindi stays as it is.


def test_windows_voice_is_the_backup(world, monkeypatch):
    """When the service keeps failing, Windows speaks if it can. If not, the lead is told."""

    async def broken(piece, voice):
        """Fail every time."""
        raise ConnectionResetError

    def windows(piece, voice):
        """Act like this PC, which only has English voices."""
        if piece.language != "en":
            raise NoVoiceError(piece.language)
        return np.full(100, 0.7, np.float32)

    monkeypatch.setattr(speaker, "_online_voice", broken)
    monkeypatch.setattr(speaker, "_windows_voice", windows)
    asyncio.run(Speaker(lambda level: None, Settings()).say("Hello there."))
    assert world.speakers[0].values() == [0.7]

    rt = Speaker(lambda level: None, Settings())
    with pytest.raises(NoVoiceError, match="No Gujarati voice is available") as problem:
        asyncio.run(rt.say("કેમ છો?"))
    assert problem.value.language == "gu" and rt.speaking is False


def test_unplugged_speakers_do_not_leave_rt_deaf(world, monkeypatch):
    """If the speakers stop taking sound, speaking becomes false again and an error is raised."""

    class Dead:
        """Speakers that never ask for sound."""

        latency = 0.0

        def abort(self):
            """Do nothing."""

        close = abort

    async def no_patience(waiting, limit):
        """Give up straight away instead of after three seconds."""
        waiting.close()
        raise TimeoutError

    monkeypatch.setattr(audio, "open_speakers", lambda fill: Dead())
    monkeypatch.setattr(speaker.asyncio, "wait_for", no_patience)
    rt = Speaker(lambda level: None, Settings())
    with pytest.raises(RuntimeError, match="speakers stopped"):
        asyncio.run(rt.say("Say 0.1 now."))
    assert rt.speaking is False


def test_silence_around_a_sentence_is_shortened():
    """The online service adds almost a second after each sentence, which made RT slow to answer."""
    second = audio.VOICE_RATE
    word = np.full(second, 0.5, np.float32)
    word[second // 2] = 0  # Silence inside the sentence must stay.
    quiet = np.full(second, 0.001, np.float32)
    kept = speaker._without_silence(np.concatenate([quiet, word, quiet]))
    assert len(kept) / second == pytest.approx(0.05 + 1 + speaker.PAUSE, abs=0.01)
    assert np.count_nonzero(kept == 0.5) == second - 1  # No part of the words is lost.
    assert len(speaker._without_silence(quiet)) == second
