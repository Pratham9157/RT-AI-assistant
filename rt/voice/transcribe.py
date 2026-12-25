"""Speech to text: turns a spoken command into written text.

Order: Groq, then Gemini, then the Vosk models on this PC. An online service is used only if the
user saved a key for it. When one fails, the next one gets the same speech.

Privacy: this is the only file that sends speech anywhere. Only the listener calls it, and only
after RT has woken or the user pressed the button.
"""

import base64
import io
import json
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import httpx
import numpy as np

from rt import config
from rt.voice import audio, models

SpokenLanguage = Literal["auto", "hi", "gu", "en"]

TIMEOUT = httpx.Timeout(10, connect=3)
# The Gujarati model gives lower scores than the Hindi one to all speech, and more so to longer speech.
# Without this correction Gujarati was recognised as Hindi in 34 of 36 test sentences. With it, both
# languages were right about 5 times in 6. Choosing one language in Settings avoids the guess.
GUJARATI_LOWER = 17.0  # Points per second of speech.
REST = 60.0  # Seconds to skip a service after it failed, so the next command is not slow as well.

_resting: dict[str, float] = {}  # When each failed service may be tried again.


class CannotTranscribeError(RuntimeError):
    """No service and no offline model could turn the speech into text."""


def transcribe(pcm: np.ndarray, language: SpokenLanguage = "auto") -> str:
    """Return what was said, or "" if there were no words."""
    for name, service in (("groq", _groq), ("gemini", _gemini)):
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
            return text
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            # No connection, a refused key, a used-up free limit, or an answer in a new format.
            _resting[name] = time.monotonic() + REST
    try:
        return _offline(pcm, language)
    except Exception as error:  # A missing download, or a model that cannot be loaded.
        raise CannotTranscribeError(f"RT could not turn that into text: {error}") from error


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
    """Download the offline models ahead of time, because they are needed when there is no internet."""
    for each in ("en", "hi", "gu") if language == "auto" else (language,):
        models.ensure(f"vosk-{each}", progress)
        # Without an online service these are used for every command. Loading them took about 4
        # seconds, so do it now and not while the user is waiting.
        if not config.get_key("groq") and not config.get_key("gemini"):
            models.vosk_model(each)


def _offline(pcm: np.ndarray, language: SpokenLanguage) -> str:
    """Transcribe with Vosk, working out the language if it is not fixed.

    Every model scores how well its best sentence fits the sound, and the best score wins. This is a
    guess: in tests, English with an Indian accent was taken for Hindi in 4 of 16 sentences, and short
    commands such as "क्रोम खोलो" and "ક્રોમ ખોલો" sound the same in Hindi and Gujarati.
    """
    # Silence is cut off because the models score background noise too, and that made RT pick
    # English for Hindi speech.
    start, stop = audio.speech_part(pcm)
    pcm = pcm[start:stop]
    if language != "auto":
        return _vosk(language, pcm)[1]

    # The Gujarati model takes about three times as long as the others, so all run side by side
    # and English speakers do not wait for it.
    pool = ThreadPoolExecutor(3)
    try:
        jobs = {each: pool.submit(_vosk, each, pcm) for each in ("en", "hi", "gu")}
        english, hindi = jobs["en"].result(), jobs["hi"].result()
        if english[1] and english[0] >= hindi[0]:
            return english[1]
        gujarati, seconds = jobs["gu"].result(), len(pcm) / audio.MIC_RATE
        return (gujarati if gujarati[0] + GUJARATI_LOWER * seconds > hindi[0] else hindi)[1]
    finally:
        pool.shutdown(wait=False)


def _vosk(language: str, pcm: np.ndarray) -> tuple[float, str]:
    """Return one model's score and text. A higher score is a better fit."""
    from vosk import KaldiRecognizer

    recognizer = KaldiRecognizer(models.vosk_model(language), audio.MIC_RATE)
    recognizer.SetMaxAlternatives(1)  # Without this Vosk does not give a score for the sentence.
    recognizer.AcceptWaveform(pcm.tobytes())
    best = json.loads(recognizer.FinalResult())["alternatives"][0]
    text = best["text"].strip()
    return (best["confidence"] if text else float("-inf")), text
