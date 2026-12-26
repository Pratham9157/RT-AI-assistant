"""Sarvam's voices, which were made for Indian languages. Only used with the user's own key.

Why: Microsoft's free voices read Gujarati letter by letter, and people hear that. Sarvam is a company in
India whose voices are trained on Hindi, Gujarati and Indian English, also mixed in one sentence. A new
account gets some free credits. See docs/decisions/007-sarvam-voices.md.

RT must always be able to speak. So if anything goes wrong here, read() tells the user once and returns
None, and speaker.py uses one of Microsoft's voices for that sentence.
"""

import asyncio
import base64
import io
import time
from collections.abc import Callable
from typing import Literal

import httpx
import numpy as np
import soundfile

from rt.config import get_key
from rt.voice import audio

ADDRESS = "https://api.sarvam.ai/text-to-speech"
MODEL = "bulbul:v3"
CODES = {"hi": "hi-IN", "gu": "gu-IN", "en": "en-IN"}
# Somebody is waiting for the answer, so a slow service is as bad as none. A sentence is short.
TIMEOUT = httpx.Timeout(8, connect=4)
LONGEST_WAIT = 10.0  # Seconds for one sentence. After that, another voice reads it.
LONGEST_SOUND = 120  # Seconds. One sentence is never that long.
REST = 60  # Seconds without new tries, after a problem that does not go away by itself.
TELL_AGAIN = 600  # Seconds until the user hears of the same problem again.

MEANWHILE = "RT speaks with a Microsoft voice meanwhile."
NO_KEY = f"This voice needs a free Sarvam key. Save one in Settings. {MEANWHILE}"
WRONG_KEY = f"Sarvam did not accept your key. Save a new one in Settings. {MEANWHILE}"
NO_CREDITS = f"Your Sarvam credits are used up. {MEANWHILE}"
NO_ANSWER = f"Sarvam's voices do not answer. {MEANWHILE}"


class Sarvam:
    """Reads sentences with one of Sarvam's voices, and knows when to leave it alone."""

    def __init__(
        self, on_problem: Callable[[str], None], transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        """Remember whom to tell about problems. Tests give a transport that never uses the network."""
        self._on_problem = on_problem
        self._transport = transport
        self._client: httpx.AsyncClient | None = None  # Kept open, because connecting again takes time.
        self._resting: tuple[str, float] = "", 0.0  # The key that does not work, and until when.
        self._told: tuple[str, float] = "", 0.0  # The last problem the user heard of, and when.

    async def read(self, text: str, language: Literal["hi", "gu", "en"], name: str) -> np.ndarray | None:
        """Return the sound of one sentence, or None if another voice has to read it."""
        key = get_key("sarvam")
        if not key:
            self._tell(NO_KEY)
            return None
        resting, until = self._resting
        if key == resting and time.monotonic() < until:
            return None
        try:
            if self._client is None:
                self._client = httpx.AsyncClient(timeout=TIMEOUT, transport=self._transport)
            async with asyncio.timeout(LONGEST_WAIT):  # The other limit is for each part of the answer.
                answer = await self._client.post(
                    ADDRESS,
                    headers={"api-subscription-key": key},
                    json={
                        "text": text,
                        "language_code": CODES[language],
                        "speaker": name,
                        "model": MODEL,
                        "speech_sample_rate": audio.VOICE_RATE,
                        "enable_preprocessing": True,  # Reads "10:30" and English words the usual way.
                    },
                )
            if answer.status_code != 200:
                self._refused(answer, key)
                return None
            wav = b"".join(base64.b64decode(part) for part in answer.json()["audios"][:1])
            samples, rate = soundfile.read(io.BytesIO(wav), dtype="float32")
            if rate != audio.VOICE_RATE or samples.ndim != 1 or not 0 < len(samples) < LONGEST_SOUND * rate:
                raise ValueError("Unexpected sound")
        except Exception:  # No connection, too slow, or damaged sound. The next sentence may work.
            self._tell(NO_ANSWER)
            return None
        self._told = "", 0.0
        return samples

    def _refused(self, answer: httpx.Response, key: str) -> None:
        """Find out why, and stop asking for a while if the next sentence would fail too."""
        try:
            code = str(answer.json()["error"]["code"])
        except Exception:  # No JSON, or another form. The number has to do.
            code = ""
        if code in ("invalid_api_key_error", "authentication_error") or answer.status_code in (401, 403):
            problem = WRONG_KEY
        elif code == "insufficient_quota_error" or answer.status_code == 402:
            problem = NO_CREDITS
        else:  # Too many requests, a sentence it does not like, or its own fault.
            self._tell(NO_ANSWER)
            return
        self._resting = key, time.monotonic() + REST
        self._tell(problem)

    def _tell(self, problem: str) -> None:
        """Tell the user, but not for every sentence."""
        now = time.monotonic()
        last, when = self._told
        if problem != last or now - when > TELL_AGAIN:
            self._told = problem, now
            self._on_problem(problem)
