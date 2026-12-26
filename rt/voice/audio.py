"""The microphone and the speakers.

Why this file exists: it is the only place that touches sound hardware. Tests replace the two
open_ functions, so they never record anyone or make a noise.

The microphone also hears the speakers. So with every bit of sound from the microphone, this file hands over
what RT played in that moment. echo.py needs both to take RT's voice out again.
"""

import threading
import time
from collections.abc import Callable
from typing import Any

import numpy as np

MIC_RATE = 16_000  # Samples per second. All the speech models expect this.
BLOCK = 800  # Samples handed over at a time: 50 ms, short enough to notice pauses quickly.
VOICE_RATE = 24_000  # The online voice service sends this rate, so playback uses it too.


def loudness(samples: np.ndarray) -> float:
    """Return the average strength of some sound, from 0 (silence) to 1 (the loudest possible)."""
    if len(samples) == 0:
        return 0.0
    scale = 32768 if samples.dtype == np.int16 else 1
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)))) / scale


def level(samples: np.ndarray) -> float:
    """Turn sound into a 0 to 1 value for the window's grains.

    Hearing is logarithmic, so this uses decibels. -50 dB (a quiet room) gives 0 and -10 dB
    (a loud voice) gives 1.
    """
    decibels = 20 * np.log10(loudness(samples) + 1e-9)
    return float(np.clip((decibels + 50) / 40, 0, 1))


def speech_part(pcm: np.ndarray) -> tuple[int, int]:
    """Return where the speech starts and ends, leaving out the quiet parts on both sides."""
    if len(pcm) < 400:
        return 0, 0
    strength = np.sqrt(np.convolve((pcm / 32768.0) ** 2, np.ones(400) / 400, "same"))
    # Louder than a tenth of the peak, and clearly louder than the noise in the quietest moments.
    loud = np.flatnonzero(strength > max(0.1 * strength.max(), 2 * np.percentile(strength, 5)))
    return (max(0, int(loud[0]) - 800), int(loud[-1]) + 800) if len(loud) else (0, 0)


class Played:
    """Keeps what the speakers got, until the microphone has heard the same moment."""

    GONE = 0.5  # Seconds. If the microphone sent nothing for longer, it is closed.

    def __init__(self) -> None:
        """Start with silence. The speakers and the microphone use this from two different threads."""
        self._lock = threading.Lock()
        self._sound = np.zeros(0, np.float32)
        self._heard_at = float("-inf")  # When the microphone delivered its last sound.

    def add(self, sound: np.ndarray) -> None:
        """Remember what the speakers just got."""
        with self._lock:
            since = time.monotonic() - self._heard_at
            if since > self.GONE:  # Nobody listens, so nothing needs to be kept.
                self._sound = self._sound[:0]
                return
            if len(self._sound) == 0:
                # The speakers take sound in bigger bits than they play, so only the first one shows when
                # it began. Silence before it keeps the distance to its echo the same in every reply.
                self._sound = np.zeros(int(since * VOICE_RATE), np.float32)
            self._sound = np.append(self._sound, sound)

    def take(self, seconds: float) -> np.ndarray:
        """Return what was played since the last call, filled up with silence."""
        count = round(seconds * VOICE_RATE)
        with self._lock:
            now = time.monotonic()
            if now - self._heard_at > self.GONE:  # The microphone was just opened. This is from before.
                self._sound = self._sound[:0]
            self._heard_at = now
            part, self._sound = self._sound[:count], self._sound[count:]
        return np.append(part, np.zeros(count - len(part), np.float32))

    def forget(self) -> None:
        """Drop what the speakers got but never played, because they were stopped."""
        with self._lock:
            self._sound = self._sound[:0]


_played = Played()


def open_microphone(on_block: Callable[[np.ndarray, np.ndarray], None], on_lost: Callable[[], None]) -> Any:
    """Start recording into memory. Close the returned stream to stop.

    on_block gets a bit of sound, and what RT played in the same moment, at VOICE_RATE. Both functions are
    called on the sound system's own thread. on_lost also runs after a normal close, so the caller must
    know whether it asked for that.
    """
    # Imported here because loading it searches for sound devices, which tests must not need.
    import sounddevice

    stream = sounddevice.InputStream(
        samplerate=MIC_RATE,
        channels=1,
        dtype="int16",
        blocksize=BLOCK,
        # The sound system reuses its memory after each call, so the block must be copied.
        callback=lambda data, frames, _, status: on_block(data[:, 0].copy(), _played.take(frames / MIC_RATE)),
        finished_callback=on_lost,
    )
    stream.start()
    return stream


def open_speakers(fill: Callable[[np.ndarray], None]) -> Any:
    """Start playing whatever fill() writes. Calling abort() on the result is silent at once."""
    import sounddevice

    def play(data: np.ndarray, *_: Any) -> None:
        """Let fill() write the next bit of sound, and remember it."""
        fill(data[:, 0])
        _played.add(data[:, 0])

    stream = sounddevice.OutputStream(
        samplerate=VOICE_RATE,
        channels=1,
        dtype="float32",
        callback=play,
        finished_callback=_played.forget,
    )
    stream.start()
    return stream
