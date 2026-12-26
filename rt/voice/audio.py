"""The microphone and the speakers.

Why this file exists: it is the only place that touches sound hardware. Tests replace the two
open_ functions, so they never record anyone or make a noise.
"""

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


def open_microphone(on_block: Callable[[np.ndarray], None], on_lost: Callable[[], None]) -> Any:
    """Start recording into memory. Close the returned stream to stop.

    Both functions are called on the sound system's own thread. on_lost also runs after a normal
    close, so the caller must know whether it asked for that.
    """
    # Imported here because loading it searches for sound devices, which tests must not need.
    import sounddevice

    stream = sounddevice.InputStream(
        samplerate=MIC_RATE,
        channels=1,
        dtype="int16",
        blocksize=BLOCK,
        # The sound system reuses its memory after each call, so the block must be copied.
        callback=lambda data, frames, time, status: on_block(data[:, 0].copy()),
        finished_callback=on_lost,
    )
    stream.start()
    return stream


def open_speakers(fill: Callable[[np.ndarray], None]) -> Any:
    """Start playing whatever fill() writes. Calling abort() on the result is silent at once."""
    import sounddevice

    stream = sounddevice.OutputStream(
        samplerate=VOICE_RATE,
        channels=1,
        dtype="float32",
        callback=lambda data, frames, time, status: fill(data[:, 0]),
    )
    stream.start()
    return stream
