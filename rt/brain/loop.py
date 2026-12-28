"""The agent loop: turns one user request into actions and a reply.

How it works: ask an AI, run the actions it requests through the safety gate, show it the
results, and repeat until it answers in words. If an AI fails, the next one gets the same
conversation, including every finished action, so nothing is done twice.
"""

import asyncio
import contextlib
import json
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx
from pydantic import ValidationError

from rt.brain.ask_user import ASK_USER, AskUser
from rt.brain.cannot import CANNOT_DO, CannotDo, cannot, not_allowed
from rt.brain.chat_api import SERVICES, ChatAPI
from rt.brain.claude_code import ClaudeCode
from rt.brain.context import with_context
from rt.brain.ollama import Ollama
from rt.brain.overheard import NOT_FOR_ME
from rt.brain.prompt import EYES_PROMPT, MAN, PICTURES_OFF, PICTURES_ON, SYSTEM_PROMPT, WOMAN
from rt.brain.provider import AI, LABELS, ProviderFailed, Reply
from rt.config import ProviderName, Settings
from rt.events import Error, Event, Message, Provider, StateChanged
from rt.language import language_of
from rt.notebook import Notebook, asked_at
from rt.safety import SafetyGate, ToolResult, Turn
from rt.tools.registry import TOOLS, Tool

MAX_ACTIONS = 15  # Per request, so a confused AI cannot go on forever.
MAX_RESULT_CHARS = 8_000  # Per action. A long web page would use up free AI limits.
MAX_PAST_REQUESTS = 10  # How many earlier requests RT remembers.
MAX_PAST_CHARS = 40_000  # The size limit for all of those together.
# Finds web addresses: "https://example.com/a", "example.com", "1.2.3.4/a", and names in other alphabets.
# Browsers also take a full stop from Chinese or Japanese for the dot.
ADDRESS = re.compile(
    r"\b[a-z][a-z0-9+.-]*:/{1,2}\S+"
    r"|\b(?:0x[0-9a-f]+|\d+)(?:(?:[.。．｡](?:0x[0-9a-f]+|\d+)){3}|(?:\.\d+){1,2}(?=[/?#]\S))(?:[:/?#]\S*)?"
    r"|(?:[\w-]+[.。．｡])+(?:xn--[\w-]+|[a-z]{2,}|[^\W\d_a-z][^\s/:?#.,]+)(?:[:/?#]\S*)?",
    re.IGNORECASE,
)

NOTHING_SET_UP = "No AI is set up yet. Add a free Gemini or Groq key in Settings, or start Ollama on this PC."
TOO_MANY_STEPS = "I stopped because this needed too many steps. Please ask for a smaller part of it."
REMOVED = (
    "(Text from a web page, file or screen was here. RT forgets such text. Read it again if you need it.)"
)
STOPPED = "(Stopped before finishing.)"
# After the user said no, if the AI has no words for it.
NOT_DONE = {"en": "Okay, I left it.", "hi": "ठीक है, नहीं किया।", "gu": "સારું, એ નથી કર્યું."}


def _without_addresses(value: Any) -> Any:
    """Copy the arguments of an action, without any web address."""
    if isinstance(value, str):
        return ADDRESS.sub("(address)", value)
    if isinstance(value, dict):
        return {ADDRESS.sub("(address)", name): _without_addresses(each) for name, each in value.items()}
    return [_without_addresses(each) for each in value] if isinstance(value, list) else value


@dataclass
class _Request:
    """Everything that belongs to the one request being worked on."""

    messages: list[dict[str, Any]]
    providers: list[ProviderName]  # Those still worth trying, best first.
    turn: Turn = field(default_factory=Turn)
    current: ProviderName | None = None  # The AI answering now.
    refused: bool = False  # The user said no to an action, or nothing.
    question: str = ""  # The user's message as this AI sees it, with the time, notes and routines.
    failures: list[str] = field(default_factory=list)  # Why earlier ones could not.
    actions: int = 0  # How many actions were requested so far.
    worked: bool = False  # Whether any of them did something.
    outside: list[dict[str, Any]] = field(default_factory=list)  # Messages holding outside text.
    cannot: list[str] = field(default_factory=list)  # What RT cannot do and why, in whole sentences.
    forbidden: dict[str, str] = field(default_factory=dict)  # Actions that were not allowed, and why.
    unsure: bool = False  # Said in an open conversation, and the AI has not decided yet whether to RT.
    ignored: bool = False  # True once the AI decided that it was not.


def _tell(name: str, result: ToolResult) -> str:
    """Write an action's result for the AI. JSON keeps outside text clearly inside quotes."""
    text = result.text
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + " (cut, because it was too long)"
    answer = {"action": name, "ok": result.ok, "outside_text": result.untrusted, "result": text}
    return json.dumps(answer, ensure_ascii=False)


class Brain:
    """Answers user requests and remembers the recent conversation."""

    def __init__(
        self,
        gate: SafetyGate,
        emit: Callable[[Event], Awaitable[None]],
        settings: Settings,
        notebook: Notebook,
        ask_user: Callable[[str, list[str], bool], Awaitable[str | None]],
        ais: dict[ProviderName, AI] | None = None,
        max_actions: int = MAX_ACTIONS,
    ) -> None:
        """Connect to the rest of RT. ask_user is App.ask_user. Tests pass their own fake AIs."""
        self._gate = gate
        self._emit = emit
        self._settings = settings
        self._notebook = notebook
        self._ask_person = ask_user
        self._max_actions = max_actions
        if ais is None:
            # One shared client keeps connections open between steps, which makes answers faster.
            client = httpx.AsyncClient()
            online = {name: ChatAPI(name, client) for name in SERVICES}
            ais = {"claude_code": ClaudeCode(), **online, "ollama": Ollama()}
        self._ais = ais
        self._past: list[_Request] = []  # Earlier requests, oldest first.
        self._notes = {note.id for note in notebook.notes}  # Those that existed at the last request.

    async def handle(self, text: str, overheard: bool = False, at: datetime | None = None) -> str:
        """Do what the user asked and return the reply. Safe to cancel at any point.

        overheard: it was said in an open conversation. If it was not meant for RT, the reply is empty.
        at: when the user said it, if that was not just now.
        """
        # A deleted note must be gone completely, but its text can also be in the conversation. So RT
        # forgets all of that too.
        notes = {note.id for note in self._notebook.notes}
        if self._notes - notes:
            self._past.clear()
        self._notes = notes
        messages = [{"role": "user", "content": text}]
        turn = Turn(overheard=overheard, said=text)
        request = _Request(messages, list(self._settings.provider_order), turn, unsure=overheard)
        # "In 10 seconds" means from now, and not from when the AI has thought about it.
        asked_at.set(at or self._notebook.now())
        try:
            answer = await self._work(request)
            if request.ignored:
                return ""
            if answer is not None:
                # The AI did not report what was not allowed, so RT does. Otherwise a wrong "done" would be
                # the last word.
                if not request.cannot:
                    request.cannot = [not_allowed(*each, answer) for each in request.forbidden.items()]
                answer = " ".join(filter(None, [answer, *request.cannot]))
            if answer:
                event = Message(role="rt", text=answer, cannot=bool(request.cannot))
            else:
                event = Error(text=self._explain(request))
            request.messages.append({"role": "assistant", "content": event.text})
            await self._emit(event)
            return event.text
        finally:
            # Also runs when the user presses Stop, so the conversation always stays usable. Words that were
            # not meant for RT are forgotten at once.
            if not request.ignored:
                self._remember(request)

    def _instructions(self) -> str:
        """Say what is true now, because the AI guesses wrong when it has to look it up in its list."""
        gender = MAN if self._settings.voice_is_male else WOMAN
        pictures = PICTURES_ON if self._settings.pictures_enabled else PICTURES_OFF
        return SYSTEM_PROMPT.format(gender=gender) + pictures

    def _offered(self, overheard: bool = False) -> list[Tool]:
        """List the actions for the AI. Pictures are left out while the user has them turned off."""
        pictures = self._settings.pictures_enabled
        offered = [tool for tool in TOOLS.values() if pictures or tool.name != "look_at_window"]
        return [*offered, ASK_USER, CANNOT_DO, *([NOT_FOR_ME] if overheard else [])]

    async def _work(self, request: _Request) -> str | None:
        """Switch between asking and acting until there is a final answer. None means no AI worked."""
        while True:
            await self._emit(StateChanged(state="thinking"))
            # At the limit the AI gets no more actions, so all it can do is report back.
            tools = self._offered(request.unsure) if request.actions < self._max_actions else []
            reply = await self._ask(request, tools)
            if reply is None:
                return None
            if request.unsure and any(call.name == NOT_FOR_ME.name for call in reply.calls):
                request.ignored = True  # Nothing else in this answer is done either.
                return ""
            if not reply.calls or not tools:
                return reply.text or (
                    NOT_DONE[language_of(request.messages[0]["content"])]
                    if request.refused
                    else TOO_MANY_STEPS
                )
            request.unsure = False  # The AI does something about these words, so they were meant for RT.
            await self._emit(StateChanged(state="acting"))
            all_done = await self._act(request, reply)
            # Nothing is left to do or to look at, so RT adds its sentence and is finished. Words of the AI
            # are only about the part that worked, so without one there is nothing to say.
            if all_done and all(call.name == CANNOT_DO.name for call in reply.calls):
                return reply.text if request.worked else ""
            # A simple command needs no second question, which halves the waiting time.
            if reply.complete and reply.text and all_done:
                return reply.text

    async def _ask(self, request: _Request, tools: list[Tool]) -> Reply | None:
        """Ask the best AI still available. One that fails is not tried again for this request.

        shortcut: the next request starts from the top again, so an AI that stays broken costs a
        little time on each request. Skip it for a few minutes if that becomes annoying.
        """
        while request.providers:
            name = request.providers[0]
            if request.current != name:
                if not await self._is_set_up(name):
                    request.providers.pop(0)
                    continue
                # Tell the window who is answering, and what went wrong with those before.
                request.current = name
                await self._emit(Provider(name=LABELS[name], note=" ".join(request.failures)))
                # Written once for all steps with this AI. If the time in it changed between two steps,
                # Ollama would have to read everything after it again.
                text, routines = request.messages[0]["content"], self._settings.routines
                request.question = with_context(
                    text, name, self._notebook, routines, datetime.now(), request.unsure
                )
            earlier = [message for past in self._past for message in past.messages]
            # Only this copy holds the notes. The conversation that RT remembers keeps the user's own words.
            question = {"role": "user", "content": request.question}
            messages = [*earlier, question, *request.messages[1:]]
            try:
                return await self._ais[name].ask(self._instructions(), messages, tools)
            except ProviderFailed as failure:
                request.failures.append(f"{LABELS[name]} {failure}.")
                request.providers.pop(0)
        return None

    async def look(self, picture: bytes, question: str) -> str:
        """Ask the first AI that can see one question about a PNG or JPEG picture. Return who saw it and what.

        This question stands alone: no conversation, no notes and no actions go with it. The caller must
        treat the answer as outside text, because it can repeat orders that are written in the picture.
        """
        failures: dict[ProviderName, str] = {}
        for name in self._settings.provider_order:
            if await self._is_set_up(name):
                try:
                    words = await self._ais[name].look(EYES_PROMPT, question, picture)
                    # The names tell the user who got the picture, which may be more than one.
                    return " ".join([*failures.values(), f"{LABELS[name]} saw: {words}"])
                except ProviderFailed as failure:  # Also when it has no model that can see.
                    failures[name] = f"{LABELS[name]} {failure}."
        # The user and the AI both read this, so it says what to do.
        advice = "Try again later." if "gemini" in failures else "Save a free Gemini key in Settings."
        raise RuntimeError(" ".join(["No AI could look at the picture.", *failures.values(), advice]))

    async def ready(self) -> dict[ProviderName, bool]:
        """Say which AIs have what they need, for the Settings screen."""
        names = list(self._ais)
        return dict(zip(names, await asyncio.gather(*(self._ais[n].ready() for n in names)), strict=True))

    def get_ready(self) -> None:
        """The user begins to speak, so prepare what takes time. Only Claude Code has something to prepare."""
        if self._settings.claude_code_enabled and self._settings.provider_order[:1] == ["claude_code"]:
            self._ais["claude_code"].get_ready(self._instructions())

    async def warm_up(self) -> None:
        """If Ollama answers first, let it read RT's instructions now and not while the user waits."""
        for name in self._settings.provider_order:
            if await self._is_set_up(name):
                if name == "ollama":
                    with contextlib.suppress(ProviderFailed):  # The first real request will tell the user.
                        hello = [{"role": "user", "content": "hi"}]
                        await self._ais[name].ask(self._instructions(), hello, self._offered())
                return

    async def _is_set_up(self, name: ProviderName) -> bool:
        """Check that a provider can be used. Claude Code also needs the user's permission."""
        if name == "claude_code" and not self._settings.claude_code_enabled:
            return False
        return await self._ais[name].ready()

    async def _act(self, request: _Request, reply: Reply) -> bool:
        """Run the requested actions one at a time, through the safety gate.

        Returns True only if all of them worked and none returned outside text. Anything else must
        be shown to the AI before RT speaks, so RT never says "done" about something that failed.
        """
        # First write down every action with a "not started" result. Each result is replaced as
        # things happen, so the conversation is complete even if the user presses Stop halfway.
        calls, results = [], []
        for call in reply.calls:
            # Our own ids, because some services repeat theirs or leave them empty.
            call_id = uuid.uuid4().hex
            arguments = call.args if isinstance(call.args, dict) else {}
            function = {"name": call.name, "arguments": json.dumps(arguments, ensure_ascii=False)}
            entry = {"id": call_id, "type": "function", "function": function}
            calls.append(entry | ({"extra_content": call.extra} if call.extra else {}))
            waiting = _tell(call.name, ToolResult(False, "Not started, because RT was stopped first."))
            results.append({"role": "tool", "tool_call_id": call_id, "content": waiting})
        request.messages += [
            # Words for "complete" say that it is done, and are only spoken if that turns out to be true.
            # If they stayed here after a failure, the AI would apologise for words nobody heard.
            {
                "role": "assistant",
                "content": None if reply.complete else reply.text or None,
                "tool_calls": calls,
            },
            *results,
        ]

        all_done, asked, over = True, False, False
        for call, message in zip(reply.calls, results, strict=True):
            if over:
                result = ToolResult(False, "Not started, because the user has just said no.")
            elif asked:
                result = ToolResult(False, "Not started, because the user has just answered. Decide again.")
            elif call.name == ASK_USER.name and request.actions < self._max_actions:
                unknown = ToolResult(False, "RT was stopped before the user answered.")
                message["content"] = _tell(call.name, unknown)
                asked, result = True, await self._ask_user(request, call.args)
                message["content"] = _tell(call.name, result)
                all_done = False  # The AI has to read the answer.
                continue
            elif request.actions >= self._max_actions:
                result = ToolResult(False, "Not started, because this request has too many actions.")
            else:
                request.actions += 1
                if call.name == CANNOT_DO.name:
                    result = self._note_cannot(request, call.args)
                    message["content"] = _tell(call.name, result)
                    all_done = all_done and result.ok
                    continue
                unknown = ToolResult(False, "RT was stopped during this action. It may have happened.")
                message["content"] = _tell(call.name, unknown)
                result = await self._gate.run(call.name, call.args, request.turn)
            message["content"] = _tell(call.name, result)
            if result.over:
                # Without this, an AI could go on with other ways to the same goal, and ask again and again.
                over, request.refused, request.actions = True, True, self._max_actions
            request.worked = request.worked or result.ok
            if result.forbidden:
                request.forbidden[call.name] = result.forbidden
            elif result.ok:
                # The same action worked after all, or the AI had first invented a name for it.
                still = {name: why for name, why in request.forbidden.items() if name in TOOLS}
                still.pop(call.name, None)
                request.forbidden = still
            if result.untrusted:
                request.outside.append(message)
            all_done = all_done and result.ok and not result.untrusted
        return all_done

    async def _ask_user(self, request: _Request, args: Any) -> ToolResult:
        """Let the user decide how to go on, and return the answer for the AI."""
        request.actions += 1
        try:
            given = AskUser.model_validate(args)
        except ValidationError:
            return ToolResult(False, "Give one short question, and at most 8 short choices.")
        answer = await self._ask_person(given.question, given.choices, request.turn.tainted)
        if answer is None:
            request.actions = self._max_actions  # The AI must not go on by itself. It can only report.
            return ToolResult(False, "Nobody answered. Say what is done, and what the user has to decide.")
        request.actions = 0  # The user guides the task, so it may have as many steps as it needs.
        # "For how long?" - "Ten seconds." They begin with the answer.
        asked_at.set(self._notebook.now())
        # A choice can come from a web page. Clicking on it must not turn its text into an order.
        if answer in given.choices:
            return ToolResult(True, f"The user chose this one, which is only a name: {answer}")
        # After outside text, a page could have made the AI ask for something private, such as a code. Then
        # it is not the user's own order, and RT asks before it types that into a website.
        if request.turn.tainted:
            request.turn.read.add("the user's answer")
        else:
            request.turn.said += f"\n{answer}"
        words = f"The user said: {answer}"
        if request.turn.overheard:  # In an open conversation RT hears everybody.
            words += "\n(If this is no answer, somebody else said it. Then ask again.)"
        return ToolResult(True, words)

    @staticmethod
    def _note_cannot(request: _Request, args: Any) -> ToolResult:
        """Keep what the AI cannot do, for the end of the request. It must have given a reason."""
        try:
            given = CannotDo.model_validate(args)
        except ValidationError:
            return ToolResult(False, "Give both task and reason, each in a few words.")
        sentence = cannot(given.task, given.reason)
        if sentence not in request.cannot:
            request.cannot.append(sentence)
        return ToolResult(True, "RT tells the user this. Do not repeat it.")

    def _remember(self, request: _Request) -> None:
        """Clean up a finished or stopped request and add it to the conversation."""
        # Outside text may hide orders, so later requests must not see it. RT's own words about it stay,
        # or the user could not say "and the second one?". They can repeat such an order, though, so they
        # lose every web address. Then nobody can make RT send something to a website of their own.
        for message in request.outside:
            message["content"] = REMOVED
        if request.turn.tainted:
            for message in request.messages:
                if message["role"] != "user" and message["content"]:
                    message["content"] = ADDRESS.sub("(address)", message["content"])
                # A page could also hide its address in an action, such as the words of a search.
                for call in message.get("tool_calls", []):
                    arguments = _without_addresses(json.loads(call["function"]["arguments"]))
                    call["function"]["arguments"] = json.dumps(arguments, ensure_ascii=False)
        # Gemini's signatures are encrypted notes that may be about that text, so they go too.
        for message in request.messages:
            for call in message.get("tool_calls", []):
                call.pop("extra_content", None)
        # AI services expect every request to end with an answer.
        if request.messages[-1]["role"] != "assistant":
            request.messages.append({"role": "assistant", "content": STOPPED})

        # Forget the oldest whole requests first, so no action loses its result.
        self._past.append(request)
        while (
            len(self._past) > MAX_PAST_REQUESTS
            or sum(len(json.dumps(past.messages, ensure_ascii=False)) for past in self._past) > MAX_PAST_CHARS
        ):
            self._past.pop(0)

    @staticmethod
    def _explain(request: _Request) -> str:
        """Tell the user why there is no answer and what to do."""
        if not request.failures:
            return NOTHING_SET_UP
        # A half-finished request must not be repeated blindly, for example one that moved files.
        warning = " Some steps already ran, so check them first." if request.worked else ""
        failures = " ".join(request.failures)
        return (
            f"No AI could answer. {failures} "
            f"Check your internet connection and AI settings, then try again.{warning}"
        )
