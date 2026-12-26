"""Speech to text: turns a spoken command into written text.

Order: the models on this PC (offline.py), then Groq, then Gemini. An online service is used only if the
user saved a key for it, and only while the models are not downloaded yet or do not work.

Privacy: this is the only file that sends speech anywhere. Only the listener calls it, and only
after RT has woken or the user pressed the button.
"""

import base64
import contextlib
import io
import threading
import time
import wave
from typing import Literal

import httpx
import numpy as np

from rt import config
from rt.voice import audio, models, offline

SpokenLanguage = Literal["auto", "hi", "gu", "en"]

TIMEOUT = httpx.Timeout(10, connect=3)
NOT_READY = (
    "RT cannot understand speech yet. It is still downloading what it needs for that, up to 850 MB. "
    "Please type for now, and try again in a few minutes."
)
REST = 60.0  # Seconds to skip a service after it failed, so the next command is not slow as well.

_resting: dict[str, float] = {}  # When each failed service may be tried again.


class CannotTranscribeError(RuntimeError):
    """No service and no offline model could turn the speech into text."""


def transcribe(
    pcm: np.ndarray,
    language: SpokenLanguage = "auto",
    lately: str | None = None,
    before: np.ndarray | None = None,
    private: bool = False,
) -> list[str]:
    """Return what was said, the likeliest way to write it first, or nothing if there were no words.

    lately is the language that the user spoke just before. It helps with short commands, because "volume
    down" can sound the same in Hindi and Gujarati.

    before is the sound just before the command, with the wake word in it. The models on this PC hear short
    commands better with it. It can hold other talk too, so it never leaves this PC, and then the text comes
    without it. With private, nothing at all leaves this PC.
    """
    problem: Exception | None = None
    whole = pcm if before is None else np.concatenate([before, pcm])
    if offline.ready(language):
        try:
            return offline.transcribe(whole, language, lately)
        except Exception as error:  # A damaged model, or not enough memory.
            problem = error
    for name, service in () if private else (("groq", _groq), ("gemini", _gemini)):
        if time.monotonic() < _resting.get(name, 0):
            continue
        key = config.get_key(name)
        if not key:
            continue
        try:
            text = service(pcm, language, key)
            # Whisper sometimes writes Hindi in Urdu letters, or picks another language that
            # sounds similar. Asking again for Hindi fixes the letters.
            if language == "auto" and _unexpected_letters(text):
                text = service(pcm, "hi", key)
            return [text] if text else []
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            # No connection, a refused key, a used-up free limit, or an answer in a new format.
            _resting[name] = time.monotonic() + REST
    if problem is None:
        # Waiting for the download would carry out the command minutes later, when nobody expects it any more.
        _download_again(language)
        raise CannotTranscribeError(NOT_READY)
    raise CannotTranscribeError(f"RT could not turn that into text: {problem}") from problem


def not_ready(language: SpokenLanguage) -> str:
    """Say why RT cannot understand speech on this PC yet, or nothing if it can."""
    if offline.ready(language):
        return ""
    _download_again(language)  # In case it was interrupted.
    return NOT_READY


def _unexpected_letters(text: str) -> bool:
    """Say whether the text has letters from outside English, Hindi and Gujarati."""
    return any(
        c.isalpha() and not (c < "\u0250" or "\u0900" <= c <= "\u097f" or "\u0a80" <= c <= "\u0aff")
        for c in text
    )


def _wav(pcm: np.ndarray) -> bytes:
    """Wrap the speech as a WAV file in memory. Nothing is written to disk."""
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)  # Two bytes per sample, because the speech is 16-bit.
        out.setframerate(audio.MIC_RATE)
        out.writeframes(pcm.tobytes())
    return file.getvalue()


# ---------- Groq ----------
# Address, model names, limits and fields checked 2026-12-25:
#   https://console.groq.com/docs/speech-to-text
#   https://console.groq.com/docs/rate-limits
# Limits listed there: 10 requests a minute and 100 a day. Files up to 25 MB on the free plan.


def _groq(pcm: np.ndarray, language: SpokenLanguage, key: str) -> str:
    """Transcribe with Whisper on Groq."""
    # large-v3 rather than the "turbo" version, because Groq lists it as the more accurate one.
    fields = {"model": "whisper-large-v3", "response_format": "verbose_json", "temperature": "0"}
    if language != "auto":
        fields["language"] = language
    response = httpx.post(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {key}"},
        data=fields,
        files={"file": ("speech.wav", _wav(pcm), "audio/wav")},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    answer = response.json()
    # Whisper can invent words such as "Okay" when it hears only noise. That must never count as
    # approving an action, so parts it marks as probably not speech are dropped.
    parts = answer.get("segments")
    if parts is None:
        return answer["text"].strip()
    return "".join(part["text"] for part in parts if part.get("no_speech_prob", 0) < 0.6).strip()


# ---------- Gemini ----------
# Address, model name, limits and fields checked 2026-12-25:
#   https://aistudio.google.com/docs/transcribe
#   https://aistudio.google.com/docs/rate-limits#gemini-transcribe-1
# Free limits listed there: 30 requests a minute and 300 a day.


def _gemini(pcm: np.ndarray, language: SpokenLanguage, key: str) -> str:
    """Transcribe with Google's speech-to-text model."""
    options = {} if language == "auto" else {"language_codes": [f"{language}-IN"]}
    response = httpx.post(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        headers={"x-goog-api-key": key},
        json={
            "model": "gemini-transcribe-1",
            # Google keeps each request for later retrieval unless this is false.
            "store": False,
            "input": [
                {"type": "audio", "data": base64.b64encode(_wav(pcm)).decode(), "mime_type": "audio/wav"}
            ],
            "generation_config": {"transcription_config": options},
        },
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    # The answer is a list of steps. The text is in the "model_output" ones.
    return "".join(
        part["text"]
        for step in response.json()["steps"]
        if step["type"] == "model_output"
        for part in step["content"]
        if part["type"] == "text"
    ).strip()


# ---------- On this PC ----------


def prepare_offline(language: SpokenLanguage, progress: models.Progress | None = None) -> None:
    """Download and load the models ahead of time, so the user never waits for them after a command."""
    for each in ("en", "hi") if language == "auto" else (language,):  # Hindi and Gujarati share one.
        offline.prepare(each, progress)
    models.remove_old()


_download: threading.Thread | None = None


def _download_again(language: SpokenLanguage) -> None:
    """Make sure that the models are on their way. The first try can have failed without internet."""
    global _download

    def fetch() -> None:
        """Wait for a download that is running already, or begin a new one."""
        with contextlib.suppress(Exception):  # The next command tries it again.
            prepare_offline(language)

    if _download is None or not _download.is_alive():
        _download = threading.Thread(target=fetch, name="rt-voice-models-again", daemon=True)
        _download.start()
