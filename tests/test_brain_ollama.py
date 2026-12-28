"""Tests for the AI on this PC, using a pretend Ollama."""

import asyncio
import base64
import json
from pathlib import Path

import httpx
import pytest

from rt.brain import ollama
from rt.brain.ask_user import ASK_USER
from rt.brain.cannot import CANNOT_DO
from rt.brain.loop import Brain
from rt.brain.ollama import MODEL, Ollama
from rt.brain.provider import ProviderFailed, Reply
from rt.config import Settings
from rt.notebook import Notebook
from rt.safety import SafetyGate
from rt.tools import registry
from rt.tools.registry import TOOLS, Risk, tool

EMPTY = Notebook(Path("never-written.json"))  # No test here adds a note, so there is no such file.


@pytest.fixture
def actions(monkeypatch):
    """Provide one action with several kinds of arguments."""
    monkeypatch.setattr(registry, "TOOLS", {})

    @tool(Risk.SAFE)
    def play(title: str, volume: int, loop: bool = False):
        """Play a song."""

    return list(registry.TOOLS.values())


def run(use, server):
    """Use an Ollama adapter with a pretend server."""

    async def go():
        """Run inside one event loop."""
        return await use(Ollama(httpx.MockTransport(server)))

    return asyncio.run(go())


def answer(**message):
    """Build an answer the way Ollama sends it."""
    return httpx.Response(
        200, json={"message": {"role": "assistant", "content": "", **message}, "done": True}
    )


def test_the_model_gets_enough_room_and_a_clean_conversation(actions):
    """RT's instructions fill Ollama's default space, so RT must ask for more."""
    seen, volumes = [], [" 30", "--5"]

    def server(request):
        """Record the question and ask for an action, with numbers as text like small models do."""
        seen.append(json.loads(request.content))
        arguments = {"title": "7", "volume": volumes.pop(0), "loop": "True", "made_up": "5"}
        return answer(tool_calls=[{"function": {"name": "play", "arguments": arguments}}])

    past = {"id": "1", "type": "function", "extra_content": {"google": 1}}
    messages = [
        {"role": "user", "content": "play 7"},
        {"role": "assistant", "content": None, "tool_calls": [
            {**past, "function": {"name": "play", "arguments": '{"title": "x"}'}},
            {**past, "function": {"name": "play", "arguments": "{broken"}},
        ]},
        {"role": "tool", "tool_call_id": "1", "content": "ok"},
    ]  # fmt: skip
    reply = run(lambda ai: ai.ask("Be RT.", messages, actions), server)
    # Only values that must be a number or yes/no are changed. A song called "7" stays text.
    assert reply.calls[0].args == {"title": "7", "volume": 30, "loop": True, "made_up": "5"}
    # Not a number, so it stays as it is, and the safety gate explains the mistake to the AI.
    assert run(lambda ai: ai.ask("", messages, actions), server).calls[0].args["volume"] == "--5"
    body = seen[0]
    assert body["options"]["num_ctx"] >= 8192 and body["think"] is False and body["stream"] is False
    assert body["messages"] == [
        {"role": "system", "content": "Be RT."},
        {"role": "user", "content": "play 7"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "play", "arguments": {"title": "x"}}},
            {"function": {"name": "play", "arguments": {}}},
        ]},
        {"role": "tool", "content": "ok"},
    ]  # fmt: skip


def test_words_and_problems(actions):
    """An ordinary answer is returned. Anything unusable lets the next AI try."""

    def ask(response):
        """Ask one question."""
        return run(lambda ai: ai.ask("", [{"role": "user", "content": "hi"}], actions), lambda r: response)

    assert ask(answer(content=" Hello. ")).text == "Hello."
    odd = [answer(), answer(tool_calls=[{"function": {}}]), httpx.Response(200, json=[]), httpx.Response(200)]
    for response in (*odd, httpx.Response(500)):
        with pytest.raises(ProviderFailed):
            ask(response)
    # Arguments that are not even an object are kept, and the safety gate refuses them.
    assert ask(answer(tool_calls=[{"function": {"name": "play", "arguments": "x"}}])).calls[0].args == "x"


def test_ready_needs_a_running_ollama_with_a_model():
    """RT uses any model the user already has, but prefers the one it was tested with."""

    async def check(ai):
        """Return whether it is ready, and with which model."""
        return await ai.ready(), ai._model

    def models(*names):
        """Build Ollama's list of downloaded models."""
        return lambda r: httpx.Response(200, json={"models": [{"name": name} for name in names]})

    def online(request):
        """List two models that run on Ollama's servers, in the two ways Ollama marks them."""
        ours = {"name": "small", "remote_host": ""}
        theirs = [{"name": "gpt-oss:120b-cloud"}, {"name": "big", "remote_host": "https://ollama.com:443"}]
        return httpx.Response(200, json={"models": theirs + [ours] * include_ours})

    def off(request):
        """Act as if Ollama is not running."""
        raise httpx.ConnectError("off")

    assert run(check, models("other", MODEL)) == (True, MODEL)
    assert run(check, models("other")) == (True, "other")
    assert run(check, models())[0] is False and run(check, off)[0] is False
    # The user chose Ollama for privacy, so an online model is worse than none.
    include_ours = True
    assert run(check, online) == (True, "small")
    include_ours = False
    assert run(check, online)[0] is False


def test_a_proxy_never_sees_the_conversation(actions, monkeypatch):
    """Windows can send all connections through another PC. Ollama runs here, so RT connects directly."""

    async def go():
        """Run a small Ollama and a small proxy, both real servers on this PC."""
        proxied = []

        async def ollama_server(reader, writer):
            """Give one answer."""
            await reader.readuntil(b"\r\n\r\n")
            body = answer(content="Hello.").content
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body))
            await writer.drain()
            writer.close()

        async def proxy_server(reader, writer):
            """Record that something arrived."""
            proxied.append(await reader.read(100))
            writer.close()

        here = await asyncio.start_server(ollama_server, "127.0.0.1", 0)
        proxy = await asyncio.start_server(proxy_server, "127.0.0.1", 0)
        for name in ("HTTP_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.sockets[0].getsockname()[1]}")
        monkeypatch.delenv("NO_PROXY", raising=False)
        address = f"http://127.0.0.1:{here.sockets[0].getsockname()[1]}"
        monkeypatch.setattr(ollama, "ADDRESS", address)
        ai = Brain(SafetyGate(None), None, Settings(), EMPTY, None)._ais["ollama"]
        reply = await ai.ask("", [{"role": "user", "content": "hi"}], actions)
        # An ordinary client does use the proxy, so this test can really fail.
        async with httpx.AsyncClient() as ordinary:
            with pytest.raises(httpx.HTTPError):
                await ordinary.post(address)
        return reply.text, len(proxied)

    assert asyncio.run(go()) == ("Hello.", 1)


@pytest.mark.parametrize(("order", "warmed"), [(["ollama", "gemini"], 1), (["gemini", "ollama"], 0)])
def test_ollama_reads_the_instructions_early_only_if_it_answers_first(order, warmed):
    """The first answer is slow, so RT prepares it. Otherwise the memory is not worth using."""
    asked = []

    class AI:
        """An AI that is always ready and records every question."""

        async def ready(self):
            """Be ready."""
            return True

        async def ask(self, system, messages, tools):
            """Record the question, then fail, which nobody should notice."""
            asked.append(tools)
            raise ProviderFailed("is slow")
            return Reply("", [])

    settings = Settings(provider_order=order)
    ais = {"ollama": AI(), "gemini": AI()}
    asyncio.run(Brain(SafetyGate(None), None, settings, EMPTY, None, ais).warm_up())
    # The same list as in a real request, or Ollama would have to read everything again.
    offered = [*(tool for tool in TOOLS.values() if tool.name != "look_at_window"), ASK_USER, CANNOT_DO]
    assert asked == [offered] * warmed


def test_the_action_list_stays_short():
    """Every question includes all actions, so a much longer list would slow RT down for everyone."""
    from rt.brain.chat_api import describe
    from rt.tools import files, memory, screen, system, web

    assert files and memory and screen and system and web  # Importing them is what registers the actions.
    assert len(json.dumps([describe(each) for each in TOOLS.values()])) < 16_000
    assert "title" not in TOOLS["set_volume"].schema() and ollama.ROOM >= 8192


def test_a_picture_goes_to_a_model_that_can_see():
    """The model for words often cannot see, so RT asks Ollama which one can."""
    abilities = {"small": ["completion"], "eyes": ["completion", "vision"], "more eyes": ["vision"]}
    seen = []

    def server(request):
        """Pretend to have these models."""
        if request.url.path.endswith("/tags"):
            # The first one runs on Ollama's own servers, and "abilities" does not know it. So the test
            # fails if RT even considers it for a picture.
            models = [{"name": "eyes:cloud"}, *({"name": name} for name in abilities)]
            return httpx.Response(200, json={"models": models})
        body = json.loads(request.content)
        if request.url.path.endswith("/show"):
            return httpx.Response(200, json={"capabilities": abilities[body["model"]]})
        seen.append(body)
        return answer(content="A cat.")

    async def look(ai):
        """Ask about a picture, the way RT does: first check that the AI is ready."""
        await ai.ready()
        return await ai.look("Be eyes.", "What is this?", b"picture")

    assert run(look, server) == "A cat."
    assert seen[0]["model"] == "eyes" and seen[0]["tools"] == []
    picture = base64.b64encode(b"picture").decode()
    assert seen[0]["messages"][1] == {"role": "user", "content": "What is this?", "images": [picture]}
    # A model that is already in memory and can see is not replaced by another one.
    abilities["small"].append("vision")
    run(look, server)
    assert seen[1]["model"] == "small"
    # Very old versions of Ollama do not say what a model can do.
    abilities.clear()
    abilities["small"] = None
    with pytest.raises(ProviderFailed, match="no model that can see"):
        run(look, server)
