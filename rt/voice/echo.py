"""Takes RT's own voice out of what the microphone hears, so the user can be heard while RT speaks.

RT knows exactly what it plays. But the room changes it on the way from the speakers to the microphone, so it
cannot simply be subtracted. Two steps remove it (docs/decisions/006-interrupting-rt.md has the measurements):

1. A filter learns what the room does to RT's voice, and subtracts the result. This does not touch the voice
   of the user, so speech to text gets this sound.
2. Small speakers also distort, and the filter cannot learn that. WebRTC's echo canceller, the one in Chrome
   and Edge, removes the rest. It blurs the user's voice as well, so its result only tells WHETHER somebody
   speaks.

Each time the speakers start, the echo arrives a few thousandths of a second earlier or later than before. For
the filter that is another room. So at the start of each reply it looks for the new place first.
"""

import threading
from collections import deque

import numpy as np

from rt.voice import audio

STEP = 160  # Samples the filter works on at a time: 10 ms.
PARTS = 50  # So it covers echoes that arrive up to 0.5 s after RT played the sound.
KEEP = 0.999  # How well it trusts what it learned 10 ms ago. The rest lets it follow changes in the room.
LEARN = 60  # Blocks of RT's voice until the filter is good enough: 3 s. It keeps this for later replies.
CHECK = 20  # At a new start of RT's voice, it first compares for up to 1 s whether that still fits.
QUIET = 10  # After 0.5 s without RT's voice, the speakers may have been started anew.
COMPARE = 6  # Blocks of echo that it needs for this: 0.3 s.
MOVED = 1600  # Samples the echo can arrive earlier or later than before: 0.1 s.
LOUDER = 3  # If the echo gets even louder than this, it is better to learn everything again.
AUDIBLE = 0.01  # Anything quieter is only noise, such as the voice services leave in their pauses.

# Turns the 24,000 samples a second that RT plays into the 16,000 of the microphone. It leaves out the high
# sounds that do not fit in there, which would come back as wrong low ones.
_WIDTH = 24
_PLACES = np.arange(-_WIDTH, _WIDTH + 1)
_SMOOTH = (np.sinc(_PLACES / 3) * np.hanning(2 * _WIDTH + 3)[1:-1] * 2 / 3).astype(np.float32)


def is_audible(sound: np.ndarray) -> bool:
    """Say whether RT's voice can be heard in something it played, or in its echo."""
    return bool(np.abs(sound).max(initial=0) > AUDIBLE)


def _to_16_bit(sound: np.ndarray) -> np.ndarray:
    """Write sound in the way the microphone does."""
    return (sound.clip(-1, 1) * 32767).astype(np.int16)


class EchoRemover:
    """Removes RT's voice, block by block. One lasts as long as RT runs, because it learns the room."""

    def __init__(self) -> None:
        """Start without knowing the room. Raises an error if WebRTC's part cannot be loaded."""
        self._lock = threading.Lock()  # The listener's old thread may still run while a new one begins.
        self._before = np.zeros(_WIDTH, np.float32)  # The end of what was played last.
        self._last = np.zeros(STEP, np.float32)
        self._quiet = 0  # Blocks since RT's voice was last heard.
        # The filter works on pitches instead of samples, which is much faster. Each row stands for the sound
        # that was played one step earlier than the row before.
        self._played = np.zeros((PARTS, STEP + 1), np.complex64)  # What RT played.
        self._other = np.zeros(STEP + 1, np.float32)  # How loud everything is that is not RT's voice.
        self._start_over()

    def _start_over(self) -> None:
        """Forget the room."""
        from pywebrtc_audio import EchoCanceller

        self._webrtc = EchoCanceller(sample_rate=audio.MIC_RATE)
        self._learned = 0  # Blocks of RT's voice so far.
        self._to_check = 0  # Blocks of it to wait for a comparison that fits.
        self._room = np.zeros_like(self._played)  # What the room does to RT's voice.
        self._doubt = np.full(self._room.shape, 0.1, np.float32)  # How unsure that is.
        # The last sound with RT's voice: what the microphone heard, and what the filter took out of it.
        self._lately: deque[tuple[np.ndarray, np.ndarray]] = deque(maxlen=COMPARE)

    @property
    def ready(self) -> bool:
        """Say whether it knows the room well enough to remove RT's voice."""
        return self._learned >= LEARN and self._to_check <= 0

    def clean(self, block: np.ndarray, played: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Return the block for speech to text, and once more to find out whether somebody speaks."""
        with self._lock:
            # It learns only while RT's voice comes out. If RT is stopped, the speakers throw away what they
            # still hold, and the filter must not take the missing echo for a change in the room.
            learn = is_audible(played)
            if learn and self._quiet >= QUIET:
                self._check_again()
            self._learned += learn
            self._to_check -= learn
            self._quiet = 0 if learn else self._quiet + 1
            played = self._at_mic_rate(played)
            heard = block.astype(np.float32) / 32768
            steps = [slice(i, i + STEP) for i in range(0, len(block), STEP)]
            rest = np.concatenate([self._subtract(heard[step], played[step], learn) for step in steps])
            echo = heard - rest
            if learn and is_audible(echo):  # With headphones there is only noise to compare.
                self._lately.append((heard, echo))
                self._follow()
            words = _to_16_bit(rest)
            return words, self._webrtc.process(words, _to_16_bit(played))

    def _check_again(self) -> None:
        """Do not trust the filter for a moment, but keep what it knows."""
        self._to_check = CHECK
        self._lately.clear()

    def _follow(self) -> None:
        """Notice that the echo comes earlier, later, louder or quieter than before, and change the filter.

        Alone the filter would need seconds for that, and meanwhile RT would interrupt itself.
        """
        if self._learned < LEARN or len(self._lately) < COMPARE:
            return
        heard, echo = (np.concatenate(each) for each in zip(*self._lately, strict=True))
        # Compare what was heard with the echo that the filter expected, at every place at once.
        size = 2 * len(heard)
        alike = np.fft.irfft(np.fft.rfft(heard, size) * np.fft.rfft(echo, size).conj())
        alike = np.append(alike[-MOVED:], alike[: MOVED + 1])
        best = int(alike.argmax())
        louder = alike[best] / (echo @ echo + 1e-6)
        # What would be left after such a change. While the user speaks, a change does not make that less.
        left = heard @ heard - louder * alike[best]
        if left > 0.5 * np.square(heard - echo).sum():
            self._to_check = 0  # It still fits.
            return
        if left > 0.5 * (heard @ heard) or louder > LOUDER:
            # For example other speakers, or headphones. But a pause can look like that too, so wait and see.
            if self._to_check <= 0:
                self._check_again()
            elif self._to_check <= 3:
                self._start_over()
            return
        room = louder * np.fft.irfft(self._room, axis=1)[:, :STEP].ravel()
        room = np.roll(np.append(room, np.zeros(MOVED)), best - MOVED)[: len(room)]
        self._room = np.fft.rfft(room.reshape(PARTS, STEP), 2 * STEP, axis=1).astype(np.complex64)
        self._doubt += 0.1 * np.abs(self._room) ** 2
        self._check_again()

    def _at_mic_rate(self, played: np.ndarray) -> np.ndarray:
        """Turn 3 samples into 2. For that, put a zero after each one, smooth it, and keep every third."""
        doubled = np.zeros(2 * (_WIDTH + len(played)), np.float32)
        doubled[::2] = np.append(self._before, played)
        self._before = played[-_WIDTH:]
        return np.convolve(doubled, _SMOOTH, "valid")[: 2 * len(played)][::3]

    def _subtract(self, heard: np.ndarray, played: np.ndarray, learn: bool) -> np.ndarray:
        """Subtract RT's voice as the room changes it, and learn from what is left.

        This is a well-known method, a Kalman filter for each pitch (Enzner and Vary, 2006). It learns only
        while RT is the loudest, so it does not mistake the voice of the user for an echo.
        """
        self._played = np.roll(self._played, 1, axis=0)
        self._played[0] = np.fft.rfft(np.append(self._last, played))
        self._last = played
        echo = np.fft.irfft((self._room * self._played).sum(axis=0))[STEP:]
        rest = (heard - echo).astype(np.float32)
        if not learn:
            return rest

        error = np.fft.rfft(np.append(np.zeros(STEP, np.float32), rest))
        self._other = 0.8 * self._other + 0.2 * np.abs(error) ** 2
        unsure = (self._doubt * np.abs(self._played) ** 2).sum(axis=0)
        speed = self._doubt * self._played.conj() / (unsure + 2 * self._other + 1e-6)
        change = np.fft.irfft(speed * error, axis=1)
        change[:, STEP:] = 0  # Each row stands for 10 ms only.
        better = (1 - 0.5 * speed * self._played).real
        self._doubt = KEEP**2 * better * self._doubt + (1 - KEEP**2) * np.abs(self._room) ** 2
        self._room = (KEEP * (self._room + np.fft.rfft(change, axis=1))).astype(np.complex64)
        return rest
