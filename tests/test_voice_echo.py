"""Tests for removing RT's own voice, with the real filter and a pretend room. Nothing makes a sound."""

import sys
import types

import numpy as np
import pytest

from rt.voice import audio, echo
from rt.voice.echo import EchoRemover
from tests.test_voice_listener import spoken

SECONDS = 7  # RT speaks all the time, and the user from second 5 to 6.


def voice(pitch, rate, seconds):
    """Make a pretend voice at any rate, from -1 to 1."""
    slow = spoken(pitch, seconds) / 32768
    times = np.arange(round(seconds * rate)) / rate
    return np.interp(times, np.arange(len(slow)) / audio.MIC_RATE, slow).astype(np.float32)


def in_the_room(played, delay=0.18):
    """Return what the microphone hears of RT's voice: later, quieter, and with echoes from the walls."""
    times = np.arange(len(played) * 2 // 3) / audio.MIC_RATE
    heard = np.zeros(len(times))
    for later, strength in ((0, 0.6), (0.004, -0.3), (0.013, 0.2), (0.031, -0.1), (0.07, 0.05)):
        heard += strength * np.interp(
            times - delay - later, np.arange(len(played)) / audio.VOICE_RATE, played
        )
    return heard


def remove(heard, played, remover=None):
    """Send everything through the remover, block by block. Returns the sound for text and for noticing."""
    remover, results = remover or EchoRemover(), []
    # A microphone always makes some noise. WebRTC's part cannot work with perfect silence.
    heard = heard + np.random.default_rng(2).normal(0, 0.0005, len(heard))
    for i in range(len(heard) // audio.BLOCK):
        block = (heard[i * audio.BLOCK :][: audio.BLOCK] * 32767).astype(np.int16)
        results.append(remover.clean(block, played[i * 1200 :][:1200]))
    words, noticing = (np.concatenate(each) / 32767 for each in zip(*results, strict=True))
    return words, noticing


def part(sound, begin, end):
    """Return how loud a part of some sound is."""
    return audio.loudness(sound[int(begin * audio.MIC_RATE) : int(end * audio.MIC_RATE)])


@pytest.fixture(scope="module")
def rt_voice():
    """RT's voice, as it is played. The noise makes it as rich in pitches as a real voice."""
    noise = np.random.default_rng(1).normal(0, 0.02, SECONDS * audio.VOICE_RATE)
    sound = voice(190, audio.VOICE_RATE, SECONDS)
    return (sound + noise * (np.abs(sound) > 0.02)).astype(np.float32)


@pytest.fixture(scope="module")
def user():
    """A quieter voice that begins in second 5."""
    sound = np.zeros(SECONDS * audio.MIC_RATE, np.float32)
    sound[5 * audio.MIC_RATE : 6 * audio.MIC_RATE] = 0.4 * voice(110, audio.MIC_RATE, 1)
    return sound


def test_the_users_voice_stays_and_rts_voice_goes(rt_voice, user):
    """Speech to text must get the words of the user as they are, although RT is louder."""
    room = in_the_room(rt_voice)
    words, noticing = remove(room + user, rt_voice)
    assert part(room, 5, 6) > 1.3 * part(user, 5, 6)
    assert part(words, 4, 5) < 0.2 * part(room, 4, 5)
    assert part(words - user, 5, 6) < 0.35 * part(user, 5, 6)
    # What decides whether somebody speaks is almost silent before, and not while the user speaks.
    assert part(noticing, 4, 5) < 0.1 * part(room, 4, 5)
    assert part(noticing, 5, 6) > 0.3 * part(user, 5, 6)


def test_with_headphones_nothing_is_changed(rt_voice, user):
    """The microphone does not hear RT then, so there is nothing to remove."""
    words, noticing = remove(user, rt_voice)
    assert part(words - user, 5, 6) < 0.2 * part(user, 5, 6)
    assert part(noticing, 5, 6) > 0.3 * part(user, 5, 6)


def test_it_is_ready_after_three_seconds_of_rts_voice(rt_voice):
    """Silence, or the noise in the pauses of a voice, teaches it nothing."""
    remover, block = EchoRemover(), np.zeros(audio.BLOCK, np.int16)
    for _ in range(100):
        remover.clean(block, np.full(1200, 0.005, np.float32))
    for _ in range(echo.LEARN - 1):
        remover.clean(block, np.full(1200, 0.2, np.float32))
    assert not remover.ready
    remover.clean(block, np.full(1200, 0.2, np.float32))
    assert remover.ready


# ---------- The next reply ----------


@pytest.fixture
def knows_the_room(rt_voice):
    """Return a remover that has already heard one reply. Then RT was silent for a second."""
    remover = EchoRemover()
    remove(in_the_room(rt_voice), rt_voice, remover)
    remove(np.zeros(audio.MIC_RATE), np.zeros(audio.VOICE_RATE, np.float32), remover)
    assert remover.ready
    return remover


@pytest.mark.parametrize(("delay", "louder"), [(0.18, 1), (0.171, 1), (0.21, 1), (0.18, 2), (0.19, 0.3)])
def test_it_soon_knows_where_the_echo_of_the_next_reply_is(knows_the_room, rt_voice, delay, louder):
    """The speakers start anew for each reply, and the user can change the volume."""
    room = louder * in_the_room(rt_voice, delay)
    words, _ = remove(room[: audio.BLOCK * 4], rt_voice, knows_the_room)
    assert not knows_the_room.ready  # It could be another place, so RT is not sure yet.
    # A very quiet echo takes the longest, because it cannot be compared all the time.
    words, _ = remove(room[audio.BLOCK * 4 : audio.BLOCK * 40], rt_voice[1200 * 4 :], knows_the_room)
    assert knows_the_room.ready
    assert part(words, 0.6, 1) < 0.5 * part(room, 0.8, 1.2)


@pytest.mark.parametrize("louder", [0, 4])
def test_with_other_speakers_it_learns_everything_again(knows_the_room, rt_voice, louder):
    """For example headphones, which the microphone does not hear at all."""
    room, second = louder * in_the_room(rt_voice), audio.MIC_RATE
    remove(room[:second], rt_voice, knows_the_room)
    assert not knows_the_room.ready
    remove(room[second : 3 * second], rt_voice[audio.VOICE_RATE :], knows_the_room)
    assert not knows_the_room.ready
    words, _ = remove(room[3 * second :], rt_voice[3 * audio.VOICE_RATE :], knows_the_room)
    assert knows_the_room.ready
    assert part(words, 2, 4) < 0.4 * max(louder, 1) * part(in_the_room(rt_voice), 5, 7)


def test_what_is_no_louder_than_noise_is_not_compared(rt_voice):
    """With headphones there is only noise. RT must not learn it again and again, and be blind meanwhile."""
    remover = EchoRemover()
    remove(0.03 * in_the_room(rt_voice), rt_voice, remover)
    remove(np.zeros(audio.MIC_RATE), np.zeros(audio.VOICE_RATE, np.float32), remover)
    remove(np.zeros(2 * audio.MIC_RATE), rt_voice, remover)
    assert remover.ready


def test_a_loud_user_does_not_look_like_a_change(knows_the_room, rt_voice, user):
    """Otherwise RT would stop listening in the moment in which the user begins to speak."""
    room = in_the_room(rt_voice)
    loud = 3 * np.roll(user, -4 * audio.MIC_RATE)  # The user speaks from second 1 to 2.
    remove(room[: audio.MIC_RATE], rt_voice, knows_the_room)
    for i in range(20, 40):
        assert knows_the_room.ready
        remove((room + loud)[i * audio.BLOCK :][: audio.BLOCK], rt_voice[i * 1200 :], knows_the_room)


def test_stopping_rt_does_not_spoil_what_it_knows(knows_the_room, rt_voice):
    """The speakers drop what they still hold, so the echo ends earlier than expected."""
    remove(in_the_room(rt_voice)[: audio.MIC_RATE], rt_voice, knows_the_room)
    before = knows_the_room._room.copy()
    remove(np.zeros(audio.MIC_RATE), np.zeros(audio.VOICE_RATE, np.float32), knows_the_room)
    assert (knows_the_room._room == before).all()
    assert knows_the_room.ready  # The user is speaking now, so RT must not lose the words.


@pytest.mark.parametrize(("pitch", "strength"), [(200, 1), (3000, 1), (6500, 1), (11000, 0)])
def test_rts_voice_is_brought_to_the_rate_of_the_microphone(pitch, strength):
    """A pitch stays the same, also across blocks. One that does not fit in there must not become another."""
    remover, times = EchoRemover(), np.arange(12_000) / audio.VOICE_RATE
    played = np.sin(2 * np.pi * pitch * times).astype(np.float32)
    result = np.concatenate([remover._at_mic_rate(played[i : i + 1200]) for i in range(0, 12_000, 1200)])
    assert len(result) == 8000
    # The method looks 24 of its fine steps ahead, so the result is late by that much.
    wanted = strength * np.sin(2 * np.pi * pitch * (np.arange(8000) / audio.MIC_RATE - 24 / 48_000))
    assert np.abs(result - wanted)[100:].max() < 0.06


# ---------- What RT played, and when ----------


@pytest.fixture
def played(monkeypatch):
    """Return the memory for what RT plays, with a clock that the test sets."""
    memory = audio.Played()
    memory.now = 100.0
    monkeypatch.setattr(audio.time, "monotonic", lambda: memory.now)
    return memory


def sounds(strength, seconds):
    """Make some sound with one strength."""
    return np.full(round(seconds * audio.VOICE_RATE), strength, np.float32)


def test_each_block_comes_with_what_rt_played_meanwhile(played):
    """The speakers take more sound at once than they play. Its place in time must stay the same."""
    assert not played.take(0.05).any()
    played.now += 0.02
    played.add(sounds(0.5, 0.06))
    played.add(sounds(0.7, 0.05))
    played.now += 0.03
    first = played.take(0.05)
    assert np.flatnonzero(first)[0] == pytest.approx(0.02 * audio.VOICE_RATE, abs=1)
    played.now += 0.05
    second = played.take(0.05)
    assert np.isclose(second, 0.5).sum() == pytest.approx(0.03 * audio.VOICE_RATE, abs=2)
    played.now += 0.05
    third = played.take(0.05)
    assert np.isclose(third, 0.7).sum() == pytest.approx(0.03 * audio.VOICE_RATE, abs=2)
    assert len(first) == len(second) == len(third) == 1200
    played.now += 0.05
    assert not played.take(0.05).any()


def test_nothing_is_kept_while_the_microphone_is_closed(played):
    """Old sound would come at the wrong time later, and use more and more memory."""
    played.add(sounds(0.5, 60))
    assert len(played._sound) == 0
    played.take(0.05)
    played.add(sounds(0.5, 60))
    played.now += 1  # The microphone was closed for a moment, and opened again.
    assert not played.take(0.05).any()


def test_what_stopped_speakers_did_not_play_is_forgotten(played):
    """Otherwise RT would wait for an echo that never comes."""
    played.take(0.05)
    played.add(sounds(0.5, 0.3))
    played.now += 0.05
    assert played.take(0.05).any()
    played.forget()
    played.now += 0.05
    assert not played.take(0.05).any()


def test_the_microphone_reports_what_the_speakers_got(monkeypatch):
    """With fake sound hardware: both streams are connected, and RT's voice still reaches the speakers."""
    streams = []

    class Stream:
        """Stands in for both kinds of streams."""

        def __init__(self, **options):
            """Keep the options."""
            self.options = options
            streams.append(self)

        def start(self):
            """Do nothing."""

    fake = types.SimpleNamespace(InputStream=Stream, OutputStream=Stream)
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(audio, "_played", audio.Played())
    heard = []
    audio.open_microphone(lambda block, played: heard.append((block, played)), lambda: None)
    audio.open_speakers(lambda out: out.fill(0.4))
    microphone, speakers = (stream.options["callback"] for stream in streams)

    recorded, out = np.full((audio.BLOCK, 1), 7, np.int16), np.zeros((2400, 1), np.float32)
    microphone(recorded, audio.BLOCK, None, None)
    speakers(out, 2400, None, None)
    recorded[:] = 9  # The sound system uses its memory again.
    microphone(recorded, audio.BLOCK, None, None)
    assert np.allclose(out, 0.4)
    assert (heard[0][0] == 7).all() and not heard[0][1].any()
    assert (heard[1][0] == 9).all() and np.isclose(heard[1][1], 0.4).any()

    speakers(out, 2400, None, None)
    streams[1].options["finished_callback"]()  # They were stopped.
    microphone(recorded, audio.BLOCK, None, None)
    assert not heard[2][1].any()
