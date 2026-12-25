"""Tests for speech to text. The internet and the speech models are replaced with fakes."""

import json

import httpx
import numpy as np
import pytest

from rt.voice import audio, transcribe
from rt.voice.transcribe import CannotTranscribeError

SPEECH = np.full(16_000, 7000, np.int16)


@pytest.fixture
def online(monkeypatch):
    """Replace the internet and the saved keys. Returns the requests, the answers and the keys."""

    class Online:
        """What the tests can change and check."""

        requests: list[httpx.Request] = []
        keys = {"groq": "groq-secret", "gemini": "gemini-secret"}
        groq = httpx.Response(200, json={"text": "open chrome"})
        gemini = httpx.Response(
            200,
            json={
                "steps": [
                    {"type": "thought"},
                    {"type": "model_output", "content": [{"type": "text", "text": "ક્રોમ ખોલો"}]},
                ]
            },
        )

    here = Online()
    here.requests, here.keys = [], dict(Online.keys)

    def answer(transport, request):
        """Act as both services."""
        request.read()
        here.requests.append(request)
        reply = here.groq if "groq" in request.url.host else here.gemini
        if isinstance(reply, Exception):
            raise reply
        return reply(request) if callable(reply) else reply

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", answer)
    monkeypatch.setattr(transcribe.config, "get_key", lambda name: here.keys.get(name))
    monkeypatch.setattr(transcribe, "_offline", lambda pcm, language: "offline text")
    transcribe._resting.clear()
    return here


def test_groq_is_used_first(online):
    """With a Groq key, the speech goes to Groq only, and the chosen language is passed on."""
    assert transcribe.transcribe(SPEECH, "hi") == "open chrome"
    (request,) = online.requests
    assert request.url == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert request.headers["authorization"] == "Bearer groq-secret"
    assert b"whisper-large-v3" in request.content and b'name="language"\r\n\r\nhi' in request.content
    assert b"RIFF" in request.content


def test_gemini_is_next_and_must_not_keep_the_speech(online):
    """A failure at Groq moves on to Gemini, which is told not to store the request."""
    online.groq = httpx.Response(429)
    assert transcribe.transcribe(SPEECH) == "ક્રોમ ખોલો"
    body = json.loads(online.requests[-1].content)
    assert body["store"] is False and body["model"] == "gemini-transcribe-1"
    # Groq is left alone for a while, so the next command is not delayed.
    transcribe.transcribe(SPEECH)
    assert [r.url.host.split(".")[1] for r in online.requests] == ["groq", "googleapis", "googleapis"]


@pytest.mark.parametrize(
    "problem", [httpx.ConnectError("no internet"), httpx.Response(200, json={"new": "format"})]
)
def test_offline_is_the_last_resort(online, problem):
    """Without internet, or with an answer in an unknown format, this PC does the work."""
    online.groq = online.gemini = problem
    assert transcribe.transcribe(SPEECH) == "offline text"


def test_without_keys_nothing_is_sent(online):
    """No key means no online request at all."""
    online.keys.clear()
    assert transcribe.transcribe(SPEECH) == "offline text"
    assert online.requests == []


def test_noise_does_not_become_words(online):
    """Whisper may invent "Okay" from noise. That must not count as approving an action."""
    online.groq = httpx.Response(
        200, json={"text": "Okay.", "segments": [{"text": " Okay.", "no_speech_prob": 0.9}]}
    )
    assert transcribe.transcribe(SPEECH) == ""


def test_hindi_in_urdu_letters_is_asked_again(online):
    """Whisper sometimes writes Hindi in Urdu letters, which would not match RT's yes and no words."""

    def groq(request):
        """Use Hindi letters only when asked for Hindi."""
        asked = b'name="language"\r\n\r\nhi' in request.content
        return httpx.Response(200, json={"text": "हाँ" if asked else "ہاں"})

    online.groq = groq
    assert transcribe.transcribe(SPEECH) == "हाँ"
    assert len(online.requests) == 2


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ({"en": 90, "hi": 70, "gu": 95}, "en"),  # Gujarati is only considered when it is not English.
        ({"en": 60, "hi": 80, "gu": 45}, "hi"),
        ({"en": 60, "hi": 80, "gu": 47}, "gu"),  # Two seconds of speech, so 34 points are forgiven.
        ({"en": float("-inf"), "hi": 5, "gu": float("-inf")}, "hi"),
        ({"en": float("-inf"), "hi": float("-inf"), "gu": 1}, "gu"),
    ],
)
def test_offline_language_is_the_best_fit(monkeypatch, scores, expected):
    """The model that fits the sound best decides the language, with a correction for Gujarati."""
    monkeypatch.setattr(audio, "speech_part", lambda pcm: (0, 2 * audio.MIC_RATE))
    monkeypatch.setattr(transcribe, "GUJARATI_LOWER", 17.0)
    # Like the real one, this gives no text when nothing fits.
    monkeypatch.setattr(
        transcribe,
        "_vosk",
        lambda each, pcm: (scores[each], each if scores[each] > float("-inf") else ""),
    )
    speech = np.zeros(3 * audio.MIC_RATE, np.int16)  # One of the three seconds is silence.
    assert transcribe._offline(speech, "auto") == expected


def test_a_chosen_language_is_always_respected(monkeypatch):
    """After choosing Gujarati in Settings, only the Gujarati model is used."""
    monkeypatch.setattr(transcribe, "_vosk", lambda each, pcm: (0, each))
    assert transcribe._offline(SPEECH, "gu") == "gu"


def test_failure_everywhere_is_reported(online, monkeypatch):
    """If nothing works, the caller gets one clear kind of error, without any key in it."""

    def broken(pcm, language):
        """Fail like a missing model."""
        raise OSError("model missing")

    online.groq = online.gemini = httpx.Response(401)
    monkeypatch.setattr(transcribe, "_offline", broken)
    with pytest.raises(CannotTranscribeError, match="model missing") as problem:
        transcribe.transcribe(SPEECH)
    assert "secret" not in str(problem.value)
