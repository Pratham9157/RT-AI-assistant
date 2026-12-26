"""Tests for Sarvam's voices. The network is replaced by a stand-in, and no key is real."""

import asyncio
import base64
import io
import json

import httpx
import numpy as np
import pytest
import soundfile

from rt.voice import audio, sarvam
from rt.voice.sarvam import NO_ANSWER, NO_CREDITS, NO_KEY, WRONG_KEY, Sarvam


def sound(rate=audio.VOICE_RATE, seconds=0.1):
    """Make an answer with a short sound, like the real service."""
    wav = io.BytesIO()
    soundfile.write(wav, np.full(int(rate * seconds), 0.5, np.float32), rate, format="WAV")
    return httpx.Response(
        200, json={"request_id": "1", "audios": [base64.b64encode(wav.getvalue()).decode()]}
    )


def refusal(status, code):
    """Make an answer that says no."""
    return httpx.Response(status, json={"error": {"request_id": "1", "message": "private", "code": code}})


@pytest.fixture
def keys(monkeypatch):
    """Pretend that this key is saved. A test can change it."""
    saved = {"sarvam": "key-1"}
    monkeypatch.setattr(sarvam, "get_key", saved.get)
    return saved


def service(*answers):
    """Build the voice with a pretend service. The last answer repeats. Returns requests and problems too."""
    requests, problems, left = [], [], list(answers)

    def answer(request):
        """Give the next answer."""
        requests.append(request)
        now = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(now, Exception):
            raise now
        return httpx.Response(now.status_code, content=now.content)

    return Sarvam(problems.append, httpx.MockTransport(answer)), requests, problems


def test_a_sentence_becomes_sound(keys):
    """The request holds what the service needs, and nothing about the user."""
    voice, requests, problems = service(sound())
    samples = asyncio.run(voice.read("તમારી 10 સેકન્ડ પૂરી થઈ.", "gu", "priya"))
    assert len(samples) == audio.VOICE_RATE // 10 and samples.dtype == np.float32 and problems == []
    [request] = requests
    assert request.url == "https://api.sarvam.ai/text-to-speech"
    assert request.headers["api-subscription-key"] == "key-1"
    assert json.loads(request.content) == {
        "text": "તમારી 10 સેકન્ડ પૂરી થઈ.",
        "language_code": "gu-IN",
        "speaker": "priya",
        "model": "bulbul:v3",
        "speech_sample_rate": 24000,
        "enable_preprocessing": True,
    }


@pytest.mark.parametrize(
    ("answer", "problem", "asked"),
    [
        (refusal(403, "invalid_api_key_error"), WRONG_KEY, 1),
        (httpx.Response(403, text="no JSON"), WRONG_KEY, 1),
        (refusal(402, "insufficient_quota_error"), NO_CREDITS, 1),
        (refusal(429, "insufficient_quota_error"), NO_CREDITS, 1),
        # These can be over in a moment, so the next sentence tries again.
        (refusal(429, "rate_limit_exceeded_error"), NO_ANSWER, 3),
        (httpx.Response(500, text="oh"), NO_ANSWER, 3),
        (httpx.ConnectError("offline"), NO_ANSWER, 3),
        (httpx.ReadTimeout("slow"), NO_ANSWER, 3),
        (httpx.Response(200, json={"audios": []}), NO_ANSWER, 3),
        (httpx.Response(200, json={"audios": ["AAAA"]}), NO_ANSWER, 3),
        (sound(rate=8000), NO_ANSWER, 3),  # It would sound much too high.
        (sound(seconds=0), NO_ANSWER, 3),
    ],
)
def test_a_problem_is_told_once_and_another_voice_speaks(keys, answer, problem, asked):
    """RT never becomes silent because of this service, and does not complain about every sentence."""
    voice, requests, problems = service(answer)

    async def go():
        """Try three sentences."""
        return [await voice.read("Done.", "en", "ratan") for _ in range(3)]

    assert asyncio.run(go()) == [None, None, None]
    assert problems == [problem] and len(requests) == asked
    assert "private" not in problem and "key-1" not in problem


def test_a_new_key_is_tried_at_once(keys):
    """The user has just corrected it and wants to hear the voice."""
    voice, requests, problems = service(refusal(403, "invalid_api_key_error"), sound())

    async def go():
        """Fail, save another key, and try again."""
        assert await voice.read("Done.", "en", "ratan") is None
        keys["sarvam"] = "key-2"
        return await voice.read("Done.", "en", "ratan")

    assert asyncio.run(go()) is not None
    assert [request.headers["api-subscription-key"] for request in requests] == ["key-1", "key-2"]


def test_the_same_problem_is_told_again_after_it_was_solved(keys):
    """Otherwise the voice would change one day without a reason that the user can see."""
    voice, _, problems = service(httpx.ConnectError("offline"), sound(), httpx.ConnectError("offline"))

    async def go():
        """Fail, work, and fail again."""
        for _ in range(3):
            await voice.read("Done.", "en", "ratan")

    asyncio.run(go())
    assert problems == [NO_ANSWER, NO_ANSWER]


def test_without_a_key_nothing_is_sent(keys):
    """The user may have removed the key and kept the voice."""
    keys.clear()
    voice, requests, problems = service(sound())
    assert asyncio.run(voice.read("Done.", "en", "ratan")) is None
    assert requests == [] and problems == [NO_KEY]


def test_a_slow_or_endless_answer_is_given_up(keys, monkeypatch):
    """Every part of it can come in time, and still RT would stay silent for minutes."""
    monkeypatch.setattr(sarvam, "LONGEST_WAIT", 0.05)

    async def never(request):
        """Do not answer."""
        await asyncio.sleep(5)

    problems = []
    voice = Sarvam(problems.append, httpx.MockTransport(never))
    soon = asyncio.wait_for(voice.read("hi", "en", "priya"), 2)
    assert asyncio.run(soon) is None and problems == [NO_ANSWER]
    voice, _, problems = service(sound(seconds=sarvam.LONGEST_SOUND + 1))
    assert asyncio.run(voice.read("hi", "en", "priya")) is None and problems == [NO_ANSWER]
