"""Talks to Ollama, which runs an AI model on this PC: free, private and without internet.

Why it is not in chat_api.py: Ollama also offers the style of API used there, but only its own API
(https://docs.ollama.com/api/chat, checked 2026-12-25) can give the model more room. A normal PC
gets 4,096 tokens (parts of words) by default. RT's instructions alone take most of that, so little
would be left for the conversation.

Measured on a laptop without a graphics card, with llama3.2:3b: 42 seconds for the first answer,
because the model first reads RT's instructions, and 1.5 to 4 seconds for each one after that.
"""

import json
import re
from typing import Any

import httpx

from rt.brain.chat_api import describe, post
from rt.brain.provider import Call, ProviderFailed, Reply
from rt.tools.registry import Tool

ADDRESS = "http://127.0.0.1:11434/api"
MODEL = "qwen3:4b"
ROOM = 8_192  # Tokens. Twice as much would need about 1 GB more memory.
KEEP_LOADED = "30m"  # Reading the instructions again after a short break would be slow.
TIMEOUT = 180.0  # Seconds for a whole answer. The first one is slow.
# A running Ollama answers at once. A longer wait would delay users who do not have it.
CHECK_TIMEOUT = 1.0


class Ollama:
    """Asks the model on this PC."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        """Prepare the connection. Tests replace the transport."""
        # trust_env=False ignores the proxy set in Windows. Otherwise the conversation could leave
        # the PC on its way from RT to Ollama, although both run here.
        self._client = httpx.AsyncClient(trust_env=False, transport=transport)
        self._model = MODEL

    async def ready(self) -> bool:
        """Say whether Ollama is running and has a model that runs on this PC."""
        try:
            response = await self._client.get(f"{ADDRESS}/tags", timeout=CHECK_TIMEOUT)
            # Ollama also lists models that run on its own servers. RT promises privacy, so it skips them.
            installed = [
                model["name"]
                for model in response.json()["models"]
                if not model.get("remote_host") and not model["name"].endswith("cloud")
            ]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return False  # Not running, or something else is using its address.
        # Use what the user already downloaded instead of failing because our default is missing.
        if installed and self._model not in installed:
            self._model = installed[0]
        return bool(installed)

    async def ask(self, system: str, messages: list[dict[str, Any]], tools: list[Tool]) -> Reply:
        """Send the conversation and return the answer, or raise ProviderFailed."""
        body = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, *map(_convert, messages)],
            "tools": [describe(tool) for tool in tools],
            "stream": False,
            "think": False,  # Thinking first can take minutes without a graphics card.
            "keep_alive": KEEP_LOADED,
            "options": {"num_ctx": ROOM},
        }
        answer = await post(self._client, f"{ADDRESS}/chat", body, {}, TIMEOUT)
        schemas = {tool.name: tool.schema()["properties"] for tool in tools}
        try:
            message = answer["message"]
            calls = [
                Call(name, _fix_types(call["function"]["arguments"], schemas.get(name, {})))
                for call in message.get("tool_calls") or []
                if (name := call["function"]["name"])
            ]
            text = (message.get("content") or "").strip()
        except (KeyError, TypeError, AttributeError):
            raise ProviderFailed("sent an answer RT could not use") from None
        if not text and not calls:
            raise ProviderFailed("sent an empty answer")
        return Reply(text, calls)


def _convert(message: dict[str, Any]) -> dict[str, Any]:
    """Rewrite one message of the conversation the way Ollama expects it."""
    converted = {"role": message["role"], "content": message.get("content") or ""}
    if "tool_calls" in message:
        converted["tool_calls"] = [
            {
                "function": {
                    "name": call["function"]["name"],
                    "arguments": _read(call["function"]["arguments"]),
                }
            }
            for call in message["tool_calls"]
        ]
    return converted


def _read(arguments: str) -> dict[str, Any]:
    """Decode earlier arguments. Ollama only takes an object, so broken ones become an empty one."""
    try:
        decoded = json.loads(arguments)
    except ValueError:
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _fix_types(arguments: Any, schema: dict[str, Any]) -> Any:
    """Turn "30" into 30 and "true" into True where the action needs that.

    Small models often write numbers as text. This happens before the safety gate, which then
    checks and shows the final values as usual.
    """
    if not isinstance(arguments, dict):
        return arguments
    fixed = dict(arguments)
    for name, value in arguments.items():
        wanted = schema.get(name, {}).get("type")
        if not isinstance(value, str):
            continue
        if wanted == "integer" and re.fullmatch(r"-?\d{1,9}", value.strip()):
            fixed[name] = int(value)
        elif wanted == "boolean" and value.strip().lower() in ("true", "false"):
            fixed[name] = value.strip().lower() == "true"
    return fixed
