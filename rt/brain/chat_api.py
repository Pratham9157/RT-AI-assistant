"""One adapter for every AI service that offers an OpenAI-style chat API.

Why there is only one: Gemini, Groq and Grok all accept the same request and send the same kind of
answer. They differ only in the small table below. Ollama has its own file, rt/brain/ollama.py.
"""

import asyncio
import base64
import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from rt.brain.provider import Call, ProviderFailed, Reply, explain_status, picture_type
from rt.config import ProviderName, get_key
from rt.tools.registry import Tool


@dataclass(frozen=True)
class Service:
    """The differences between one service and another."""

    base_url: str
    model: str
    timeout: float = 30.0  # Seconds to wait for a whole answer.
    # What a question about a picture needs to be different, for a service whose usual model cannot see.
    eyes: dict[str, str] = field(default_factory=dict)


# Addresses, model names and tool calling were checked on 2026-12-25 in the official pages:
# gemini: https://aistudio.google.com/docs/openai (address, model, tools)
#         https://aistudio.google.com/docs/pricing (this model has a free tier)
# groq:   https://console.groq.com/docs/openai (address)
#         https://console.groq.com/docs/tool-use and /docs/deprecations (model, tools)
# xai:    https://docs.grok.com/developers/rest-api-reference/inference (address)
#         https://docs.grok.com/docs/models and /docs/guides/function-calling (model, tools)
#         xAI calls this API style deprecated in favour of its Responses API, with no end date:
#         https://docs.grok.com/developers/model-capabilities/text/comparison
#
# Which models can see, and how a picture is sent, was checked on 2026-12-26 in the official pages:
# gemini: https://aistudio.google.com/docs/openai#image-understanding (the same model, "image_url")
# groq:   https://console.groq.com/docs/model/openai/gpt-oss-120b (the usual model reads only text)
#         https://console.groq.com/docs/vision (the model below, "image_url")
#         https://console.groq.com/docs/models calls it a preview, so it may disappear at short notice.
#         https://console.groq.com/docs/reasoning ("none", or its thoughts would be in the answer)
# xai:    https://docs.grok.com/developers/models/grok-4.7 (the same model takes images)
#         https://docs.grok.com/developers/model-capabilities/legacy/chat-completions ("image_url")
SERVICES: dict[ProviderName, Service] = {
    "gemini": Service("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-helium"),
    "groq": Service(
        "https://api.groq.com/openai/v1",
        "openai/gpt-oss-120b",
        eyes={"model": "qwen/qwen3.8-27b", "reasoning_effort": "none"},
    ),
    "xai": Service("https://api.grok.com/v1", "grok-4.7"),
}

# Connecting should be quick, even when the answer itself takes long.
CONNECT_TIMEOUT = 5.0

# Gemini signs each action it requests and rejects a conversation where the signature is missing.
# Actions requested by another AI have none, and Google documents this value for that case:
# https://aistudio.google.com/docs/thought-signatures?generate-content=true (FAQ 1). Its place in
# the message comes from
# https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/thinking/thought-signatures
NO_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}


def describe(tool: Tool) -> dict[str, Any]:
    """Describe one action in the format these services expect."""
    # Gemini documents only part of the schema format, and this field is not in that part. Nothing
    # is lost, because the safety gate still refuses made-up arguments.
    parameters = {key: value for key, value in tool.schema().items() if key != "additionalProperties"}
    return {
        "type": "function",
        "function": {"name": tool.name, "description": tool.description, "parameters": parameters},
    }


def _read_arguments(raw: Any) -> Any:
    """Decode an action's arguments. Broken text is returned as it is, so the gate refuses it."""
    try:
        return json.loads(raw or "{}")
    except (TypeError, ValueError):
        return raw


def _read_reply(body: Any) -> Reply:
    """Pick the words and requested actions out of a service's answer."""
    message = body["choices"][0]["message"]
    text = message.get("content") or ""
    calls = [
        Call(
            call["function"]["name"],
            _read_arguments(call["function"].get("arguments")),
            call.get("extra_content"),
        )
        for call in message.get("tool_calls") or []
    ]
    # An answer with nothing in it, or with the wrong types, is of no use to the user.
    if not isinstance(text, str) or not all(isinstance(call.name, str) for call in calls):
        raise ValueError("wrong types")
    if not text.strip() and not calls:
        raise ValueError("empty answer")
    return Reply(text.strip(), calls)


async def post(
    client: httpx.AsyncClient, address: str, body: dict[str, Any], headers: dict[str, str], limit: float
) -> Any:
    """Send one question and return the decoded answer. Every problem becomes a ProviderFailed."""
    # "from None" drops the original error, which could contain the key.
    try:
        # httpx limits each network step. asyncio.timeout limits the whole answer.
        async with asyncio.timeout(limit):
            timeout = httpx.Timeout(limit, connect=CONNECT_TIMEOUT)
            response = await client.post(address, headers=headers, json=body, timeout=timeout)
    except (TimeoutError, httpx.TimeoutException):
        raise ProviderFailed("took too long to answer") from None
    except (httpx.HTTPError, ValueError):  # ValueError: the key has characters a header cannot hold.
        raise ProviderFailed("could not be reached") from None
    if response.status_code != 200:
        raise ProviderFailed(explain_status(response.status_code))
    try:
        return response.json()
    except ValueError:
        raise ProviderFailed("sent an answer RT could not use") from None


class ChatAPI:
    """Talks to one service from the table."""

    def __init__(self, name: ProviderName, client: httpx.AsyncClient) -> None:
        """Remember which service this is. The client is shared, so connections are reused."""
        self._name = name
        self._service = SERVICES[name]
        self._client = client

    async def ready(self) -> bool:
        """Say whether there is a saved key."""
        return bool(get_key(self._name))

    async def ask(self, system: str, messages: list[dict[str, Any]], tools: list[Tool]) -> Reply:
        """Send the conversation and return the answer, or raise ProviderFailed."""
        body: dict[str, Any] = {
            "model": self._service.model,
            "messages": [{"role": "system", "content": system}, *self._fix_signatures(messages)],
        }
        if tools:
            body["tools"] = [describe(tool) for tool in tools]
        return await self._send(body)

    async def look(self, system: str, question: str, picture: bytes) -> str:
        """Answer one question about a picture, or raise ProviderFailed."""
        # The picture travels inside the request, so it is never stored at an address of its own.
        address = f"data:{picture_type(picture)};base64,{base64.b64encode(picture).decode()}"
        content = [
            {"type": "text", "text": question},
            {"type": "image_url", "image_url": {"url": address}},
        ]
        messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
        body = {"model": self._service.model, "messages": messages, **self._service.eyes}
        return (await self._send(body)).text

    async def _send(self, body: dict[str, Any]) -> Reply:
        """Send one request with the user's key and read the answer."""
        # The key goes in a header and never in the address, because addresses end up in logs.
        headers = {"Authorization": f"Bearer {(get_key(self._name) or '').strip()}"}
        address = f"{self._service.base_url}/chat/completions"
        answer = await post(self._client, address, body, headers, self._service.timeout)
        try:
            return _read_reply(answer)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ProviderFailed("sent an answer RT could not use") from None

    def _fix_signatures(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Give Gemini the signatures it needs, and hide them from every other service.

        Works on copies, because the same conversation may go to another provider next.
        """
        fixed = []
        for message in messages:
            if "tool_calls" in message:
                calls = [dict(call) for call in message["tool_calls"]]
                for position, call in enumerate(calls):
                    signature = call.pop("extra_content", None)
                    # Gemini signs only the first action of each answer, so only that one needs it.
                    if self._name == "gemini" and (signature or position == 0):
                        call["extra_content"] = signature or NO_SIGNATURE
                message = {**message, "tool_calls": calls}
            fixed.append(message)
        return fixed
