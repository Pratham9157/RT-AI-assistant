"""Tests for the shared web adapter, using pretend servers. No network and no real keys."""

import asyncio
import base64
import json
from pathlib import Path

import httpx
import pytest

from rt.brain.chat_api import NO_SIGNATURE, SERVICES, ChatAPI
from rt.brain.loop import Brain
from rt.brain.provider import ProviderFailed
from rt.config import Settings
from rt.notebook import Notebook
from rt.safety import SafetyGate
from rt.tools import registry
from rt.tools.registry import Risk, tool

KEY = "secret-key-123"


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    """Use a pretend key for every service, and one harmless action."""
    monkeypatch.setattr("rt.brain.chat_api.get_key", lambda name: KEY)
    monkeypatch.setattr(registry, "TOOLS", {})
    monkeypatch.setattr("rt.safety.TOOLS", registry.TOOLS)
    monkeypatch.setattr("rt.brain.loop.TOOLS", registry.TOOLS)

    @tool(Risk.SAFE)
    def open_app(name: str):
        """Open an app."""
        return "opened"


def answer(content=None, calls=None):
    """Build a successful answer the way these services send it."""
    message = {"role": "assistant", "content": content, "tool_calls": calls}
    return httpx.Response(200, json={"choices": [{"message": message}]})


def request_action(arguments='{"name": "chrome"}', **more):
    """Build one requested action the way these services send it."""
    return {"id": "1", "type": "function", "function": {"name": "open_app", "arguments": arguments}, **more}


def ask(server, name="gemini", messages=None):
    """Send one question to a pretend server."""

    async def go():
        """Use the adapter with the pretend server instead of the network."""
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            question = messages or [{"role": "user", "content": "hi"}]
            return await ChatAPI(name, client).ask("Be RT.", question, list(registry.TOOLS.values()))

    return asyncio.run(go())


@pytest.mark.parametrize("name", list(SERVICES))
def test_request_and_reply(name):
    """Every service gets the right address, model, key and actions."""
    seen = []

    def server(request):
        """Record the request and ask for an action."""
        seen.append(request)
        return answer("Opening.", [request_action()])

    reply = ask(server, name)
    assert (reply.text, reply.calls[0].name, reply.calls[0].args) == (
        "Opening.",
        "open_app",
        {"name": "chrome"},
    )
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == f"{SERVICES[name].base_url}/chat/completions"
    assert body["model"] == SERVICES[name].model
    assert body["messages"][0] == {"role": "system", "content": "Be RT."}
    assert body["tools"][0]["function"]["name"] == "open_app"
    assert body["tools"][0]["function"]["parameters"]["required"] == ["name"]
    assert seen[0].headers.get("authorization") == f"Bearer {KEY}"


def fail_with(error):
    """Build a pretend server that raises a network error."""

    def server(request):
        """Fail instead of answering."""
        raise error

    return server


FAILURES = {
    "timeout": (fail_with(httpx.ReadTimeout("slow")), "too long"),
    "no connection": (fail_with(httpx.ConnectError(f"refused {KEY}")), "could not be reached"),
    # Real services repeat part of the key in this message, so it must never be passed on.
    "wrong key": (lambda r: httpx.Response(401, json={"error": f"Incorrect API key: {KEY}"}), "API key"),
    "forbidden": (lambda r: httpx.Response(403), "API key"),
    "limit reached": (lambda r: httpx.Response(429), "usage limit"),
    "server down": (lambda r: httpx.Response(503), "503"),
    "refused": (lambda r: httpx.Response(400, text=KEY), "400"),
    "redirect": (lambda r: httpx.Response(302, headers={"location": "https://example.com"}), "302"),
    "not json": (lambda r: httpx.Response(200, text="<html>"), "could not use"),
    "wrong shape": (lambda r: httpx.Response(200, json={"choices": []}), "could not use"),
    "empty": (lambda r: answer("  "), "could not use"),
    "nameless action": (lambda r: answer(None, [{"function": {"name": None}}]), "could not use"),
}


@pytest.mark.parametrize("case", FAILURES)
def test_each_failure_moves_to_the_next_ai(case):
    """Every kind of failure reaches the next AI, and the key appears in no event."""
    server, reason = FAILURES[case]
    events = []

    async def emit(event):
        """Store one event."""
        events.append(event)

    async def go():
        """Let Gemini fail and Groq answer."""
        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(server)) as broken,
            httpx.AsyncClient(transport=httpx.MockTransport(lambda r: answer("Hello."))) as working,
        ):
            ais = {"gemini": ChatAPI("gemini", broken), "groq": ChatAPI("groq", working)}
            settings = Settings(provider_order=["gemini", "groq"])
            notebook = Notebook(Path("never-written.json"))
            return await Brain(SafetyGate(emit), emit, settings, notebook, None, ais).handle("hi")

    assert asyncio.run(go()) == "Hello."
    sent = " ".join(event.model_dump_json() for event in events)
    assert reason in sent and KEY not in sent


def test_unusable_key_does_not_leak(monkeypatch):
    """A key with odd characters breaks the request itself. The error must not carry the key."""
    monkeypatch.setattr("rt.brain.chat_api.get_key", lambda name: "ключ-secret")
    with pytest.raises(ProviderFailed) as failure:
        ask(lambda r: answer("never reached"))
    assert "secret" not in str(failure.value) and failure.value.__suppress_context__


def test_whole_answer_has_a_time_limit(monkeypatch):
    """A server that never finishes cannot block RT."""
    monkeypatch.setitem(SERVICES, "gemini", type(SERVICES["gemini"])("https://x.test", "m", timeout=0.05))

    async def server(request):
        """Never answer."""
        await asyncio.Event().wait()

    with pytest.raises(ProviderFailed, match="too long"):
        ask(server)


def test_broken_arguments_are_kept_for_the_gate():
    """Arguments that are not JSON are passed on as text, and the gate refuses them."""
    assert ask(lambda r: answer(None, [request_action("{broken")])).calls[0].args == "{broken"


def test_signatures_go_only_to_gemini():
    """Gemini needs a signature on the first action of each answer. Other services never see one."""
    signed = {"google": {"thought_signature": "abc"}}
    messages = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [request_action(extra_content=signed), request_action()],
        },
        {"role": "assistant", "content": None, "tool_calls": [request_action()]},  # From another AI.
    ]
    bodies = []

    def server(request):
        """Record the request."""
        bodies.append(json.loads(request.content))
        return answer("ok")

    ask(server, "gemini", messages)
    ask(server, "groq", messages)
    sent = [[c.get("extra_content") for m in b["messages"] for c in m.get("tool_calls", [])] for b in bodies]
    assert sent == [[signed, None, NO_SIGNATURE], [None, None, None]]
    # The adapter works on copies, so the loop's own conversation is unchanged.
    assert messages[1]["tool_calls"][0]["extra_content"] == signed


def test_ready_needs_a_key(monkeypatch):
    """A service without a saved key is skipped."""
    assert asyncio.run(ChatAPI("gemini", None).ready()) is True
    monkeypatch.setattr("rt.brain.chat_api.get_key", lambda name: None)
    assert asyncio.run(ChatAPI("gemini", None).ready()) is False


@pytest.mark.parametrize(
    ("name", "picture", "start", "model"),
    [
        ("gemini", b"\x89PNG\r\n", "data:image/png;base64,", SERVICES["gemini"].model),
        ("xai", b"\xff\xd8\xff", "data:image/jpeg;base64,", SERVICES["xai"].model),
        # Groq's usual model reads only text.
        ("groq", b"\xff\xd8\xff", "data:image/jpeg;base64,", "qwen/qwen3.8-27b"),
    ],
)
def test_a_picture_goes_to_a_model_that_can_see(name, picture, start, model):
    """The picture travels inside the request, to the right model and without any actions."""
    seen = []

    def server(request):
        """Record the request and describe the picture."""
        seen.append(json.loads(request.content))
        return answer(" A cat. ")

    async def look(server):
        """Ask about the picture."""
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            return await ChatAPI(name, client).look("Be eyes.", "What is this?", picture)

    assert asyncio.run(look(server)) == "A cat."
    assert seen[0]["model"] == model and "tools" not in seen[0]
    assert seen[0]["messages"][0] == {"role": "system", "content": "Be eyes."}
    text, image = seen[0]["messages"][1]["content"]
    assert text == {"type": "text", "text": "What is this?"} and image["type"] == "image_url"
    assert image["image_url"]["url"].startswith(start)
    assert base64.b64decode(image["image_url"]["url"].removeprefix(start)) == picture
    # An empty answer or an error lets the next AI try.
    for bad in (answer(" "), httpx.Response(429)):
        with pytest.raises(ProviderFailed):
            asyncio.run(look(lambda request, bad=bad: bad))
