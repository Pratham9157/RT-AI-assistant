"""Tests for speech to text. The internet and the speech models are replaced with fakes."""

import json
import threading

import httpx
import numpy as np
import pytest

from rt.voice import offline, transcribe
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
    # The models of this PC are still being downloaded, or an online service would never be asked.
    monkeypatch.setattr(offline, "ready", lambda language: False)
    monkeypatch.setattr(offline, "transcribe", lambda pcm, language, lately: ["offline text"])
    here.prepared = []
    monkeypatch.setattr(offline, "prepare", lambda language, progress=None: here.prepared.append(language))
    monkeypatch.setattr(transcribe.models, "remove_old", lambda: None)
    transcribe._resting.clear()
    return here


def test_this_pc_is_used_first(online, monkeypatch):
    """Once the models are there, no speech leaves the PC, even with keys."""
    monkeypatch.setattr(offline, "ready", lambda language: True)
    assert transcribe.transcribe(SPEECH) == ["offline text"]
    assert online.requests == []


def test_private_speech_never_leaves_the_pc(online):
    """What an open conversation hears is not sent, not even while the models are still being downloaded."""
    with pytest.raises(CannotTranscribeError, match="still downloading"):
        transcribe.transcribe(SPEECH, private=True)
    assert online.requests == []


def test_the_sound_before_the_command_stays_here(online, monkeypatch):
    """It helps the models of this PC. Other people may be heard in it, so no service gets it."""
    before, heard = np.full(8_000, 1234, np.int16), []
    transcribe.transcribe(SPEECH, before=before)
    assert before[:10].tobytes() not in online.requests[0].content
    monkeypatch.setattr(offline, "ready", lambda language: True)
    monkeypatch.setattr(offline, "transcribe", lambda pcm, *args: heard.append(len(pcm)) or ["text"])
    transcribe.transcribe(SPEECH, before=before)
    assert heard == [24_000]


def test_a_broken_model_is_replaced_by_a_service(online, monkeypatch):
    """A damaged file must not make RT deaf if there is another way."""

    def broken(*args):
        """Fail like a damaged model."""
        raise RuntimeError("damaged")

    monkeypatch.setattr(offline, "ready", lambda language: True)
    monkeypatch.setattr(offline, "transcribe", broken)
    assert transcribe.transcribe(SPEECH) == ["open chrome"]
    with pytest.raises(CannotTranscribeError, match="damaged"):
        transcribe.transcribe(SPEECH, private=True)


def test_groq_is_the_first_service(online):
    """With a Groq key, the speech goes to Groq only, and the chosen language is passed on."""
    assert transcribe.transcribe(SPEECH, "hi") == ["open chrome"]
    (request,) = online.requests
    assert request.url == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert request.headers["authorization"] == "Bearer groq-secret"
    assert b"whisper-large-v3" in request.content and b'name="language"\r\n\r\nhi' in request.content
    assert b"RIFF" in request.content


def test_gemini_is_next_and_must_not_keep_the_speech(online):
    """A failure at Groq moves on to Gemini, which is told not to store the request."""
    online.groq = httpx.Response(429)
    assert transcribe.transcribe(SPEECH) == ["ક્રોમ ખોલો"]
    body = json.loads(online.requests[-1].content)
    assert body["store"] is False and body["model"] == "gemini-transcribe-1"
    # Groq is left alone for a while, so the next command is not delayed.
    transcribe.transcribe(SPEECH)
    assert [r.url.host.split(".")[1] for r in online.requests] == ["groq", "googleapis", "googleapis"]


@pytest.mark.parametrize(
    "problem", [httpx.ConnectError("no internet"), httpx.Response(200, json={"new": "format"}), None]
)
def test_a_command_never_waits_for_the_download(online, problem):
    """It would be carried out minutes later, when nobody expects it. RT says so at once, and downloads on."""
    online.groq = online.gemini = problem
    if problem is None:
        online.keys.clear()
    with pytest.raises(CannotTranscribeError, match="Please type for now"):
        transcribe.transcribe(SPEECH, "gu")
    transcribe._download.join(3)
    assert online.prepared == ["gu"]
    assert len(online.requests) == (2 if problem else 0)  # No key means no online request at all.


def test_one_download_at_a_time(online, monkeypatch):
    """Ten commands during the download must not begin ten of them."""
    begun, go_on = [], threading.Event()

    def slow(language, progress=None):
        """Take until the test is over, then fail like a lost connection."""
        begun.append(language)
        go_on.wait(3)
        raise httpx.ConnectError("no internet")

    monkeypatch.setattr(offline, "prepare", slow)
    for _ in range(3):
        with pytest.raises(CannotTranscribeError):
            transcribe.transcribe(SPEECH, "hi", private=True)
    go_on.set()
    transcribe._download.join(3)
    assert begun == ["hi"]
    with pytest.raises(CannotTranscribeError):  # After a failure, the next command begins another one.
        transcribe.transcribe(SPEECH, "hi", private=True)
    transcribe._download.join(3)
    assert begun == ["hi", "hi"]


def test_noise_does_not_become_words(online):
    """Whisper may invent "Okay" from noise. That must not count as approving an action."""
    online.groq = httpx.Response(
        200, json={"text": "Okay.", "segments": [{"text": " Okay.", "no_speech_prob": 0.9}]}
    )
    assert transcribe.transcribe(SPEECH) == []


def test_hindi_in_urdu_letters_is_asked_again(online):
    """Whisper sometimes writes Hindi in Urdu letters, which would not match RT's yes and no words."""

    def groq(request):
        """Use Hindi letters only when asked for Hindi."""
        asked = b'name="language"\r\n\r\nhi' in request.content
        return httpx.Response(200, json={"text": "हाँ" if asked else "ہاں"})

    online.groq = groq
    assert transcribe.transcribe(SPEECH) == ["हाँ"]
    assert len(online.requests) == 2


def test_failure_everywhere_is_reported(online, monkeypatch):
    """If nothing works, the caller gets one clear kind of error, without any key in it."""

    def broken(pcm, language, lately):
        """Fail like a missing model."""
        raise OSError("model missing")

    online.groq = online.gemini = httpx.Response(401)
    monkeypatch.setattr(offline, "ready", lambda language: True)
    monkeypatch.setattr(offline, "transcribe", broken)
    with pytest.raises(CannotTranscribeError, match="model missing") as problem:
        transcribe.transcribe(SPEECH)
    assert "secret" not in str(problem.value)
