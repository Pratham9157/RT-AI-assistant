"""The safety gate: the only way an action can run.

Why this exists: an AI can misunderstand, mishear, or be tricked by text on a web page. So
the AI only *requests* actions. This file checks each request, asks the user when needed, and
only then runs it. rt/danger.py says which ones are dangerous. The rules are in docs/PLAN.md, sections 4
and 10.
"""

import asyncio
import inspect
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from rt.config import Settings
from rt.danger import (
    WRITES,
    can_start_sound,
    in_browser_itself,
    in_terminal,
    is_dangerous,
    is_search,
    readable,
    serious_button,
)
from rt.events import Action, Approval, ApprovalClosed, Event
from rt.language import plain
from rt.tools.registry import TOOLS, Risk, Tool

# A note goes along with every later request. So in an open conversation, where RT also hears a TV or a
# video, the user has to confirm that they want it.
CONFIRM_OVERHEARD = {"remember"}


# ---------- What one yes covers ----------

TYPING = ("type_text", "type_and_enter")
ON_SCREEN = ("click", *TYPING)


def _place(facts: dict[str, Any]) -> str:
    """Name the website or the window of a button or box."""
    return f"{facts.get('app')} {facts.get('website') or facts.get('window')}"


def _same_task(tool: str, facts: dict[str, Any]) -> str:
    """Name the website or window that a yes to this step also covers. Empty if it needs its own yes.

    In a longer task, such as filling in a form, RT asks once for each website or window, and then goes on
    there.
    facts are what the question shows, and Windows itself reports those. So the AI cannot choose them.
    """
    control = str(facts.get("control", ""))
    if tool not in ON_SCREEN or not readable(plain(control)):
        return ""
    if in_browser_itself(facts) or in_terminal(facts):
        return ""
    if tool == "click" and serious_button(facts, small_too=True):
        return ""
    # In a chat, Enter sends the message. In the search of an app, such as Windows' own, it can start one.
    if tool == "type_and_enter" and not (facts.get("website") and is_search(control)):
        return ""
    return _place(facts)


def _source(window: str, website: str) -> str:
    """Name where a text was read: the website, because a page can choose the title of its window.

    Other windows are named by "title [app]". Without numbers, because the count of unread messages changes.
    """
    return website or "".join(c for c in window if not c.isdigit())


@dataclass
class Turn:
    """What RT knows about the request it is working on."""

    tainted: bool = False  # True once text from a web page, file or screen has been read.
    overheard: bool = False  # Said in an open conversation, so it may not come from the user.
    allowed: set[str] = field(default_factory=set)  # Websites and windows where RT may go on by itself.
    # What the AI has read, and where the windows among it belong. A page could make the AI type the content
    # of a file or of another window into it. So a yes covers typing only while the user knows what was read.
    read: set[str] = field(default_factory=set)
    windows: dict[str, str] = field(default_factory=dict)
    may_type: dict[str, set[str]] = field(default_factory=dict)  # What was read when they agreed, by place.
    said: str = ""  # The user's own words.
    seen: list[str] = field(
        default_factory=list
    )  # The texts that were read, as long as RT wrote none itself.
    wrote: bool = False  # True once RT has written something that it could read again.
    sound: bool = False  # True once RT, after reading outside text, may have started a sound without asking.
    place = staticmethod(_place)

    def read_elsewhere(self, place: str) -> set[str]:
        """List what the AI has read that is not from this website or window."""
        return {source for source in self.read if self.windows.get(source) != place}

    def covers(self, tool: str, place: str) -> bool:
        """Say whether an earlier yes also allows this step."""
        if not place or place not in self.allowed:
            return False
        return tool not in TYPING or self.read_elsewhere(place) <= self.may_type.get(place, set())

    def allow(self, tool: str, place: str) -> None:
        """Remember what a yes covers."""
        self.allowed.add(place)
        if tool in TYPING:
            self.may_type[place] = self.read_elsewhere(place)

    def note_reading(self, tool: Tool, call_id: str, text: str) -> None:
        """Remember where a text came from. The titles of all windows say too little to matter.

        Neither does a public web page, because everybody can read it.
        """
        if tool.name == "read_web_page" or tool.name in ("read_screen", "read_document") and not self.wrote:
            self.seen.append(text)
        if tool.name == "read_screen":  # It begins with "Window: title [app]", and maybe "Website: address".
            first, second = (text + "\n\n").split("\n")[:2]
            website = second.removeprefix("Website: ") if second.startswith("Website: ") else ""
            self.read.add(_source(first.removeprefix("Window: "), website))
        elif tool.untrusted_output and tool.name not in (*ON_SCREEN, "list_windows", "read_web_page"):
            self.read.add(call_id)


@dataclass(frozen=True)
class ToolResult:
    """What the AI is told after requesting an action."""

    ok: bool
    text: str
    untrusted: bool = False  # The agent loop must drop this text from memory when the turn ends.
    forbidden: str = ""  # Why RT's rules or Windows do not allow it. The user is always told this.
    over: bool = False  # The user said no, or nothing. The AI may only report back, and not ask again.


class SafetyGate:
    """Checks, asks about, and runs actions."""

    def __init__(
        self,
        emit: Callable[[Event], Awaitable[None]],
        timeout: float = 60.0,
        settings: Settings | None = None,
    ) -> None:
        """Remember how to reach the window, how long to wait for an answer, and what the user chose.

        A minute, because RT needs up to 10 seconds to ask aloud, and may have to ask twice.
        """
        self._emit = emit
        self._timeout = timeout
        self._settings = settings or Settings()
        # Questions that have no answer yet. The answer is yes or no, and what the user said with a no.
        self._waiting: dict[str, asyncio.Future[tuple[bool, str]]] = {}

    async def run(self, name: str, raw_args: dict[str, Any], turn: Turn, quiet: bool = False) -> ToolResult:
        """Run one requested action, or explain to the AI why it did not run.

        `quiet` is for the dials in the window: the user sees the dial move, so a card for each small
        step would only be in the way. A problem is always reported, and so is anything not marked SAFE.
        """
        # 1. Only actions we wrote can run.
        tool = TOOLS.get(name)
        if tool is None:
            return ToolResult(
                False, f"There is no action called {name!r}.", forbidden="RT has no action for this"
            )

        # 2. Arguments must match the action's type hints exactly.
        try:
            checked = tool.arguments.model_validate(raw_args)
        except ValidationError as error:
            problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
            return ToolResult(False, f"Wrong arguments for {name}: {problems}")
        # The values the function receives, and a simple copy of the same values to show the user.
        call_args = {field: getattr(checked, field) for field in type(checked).model_fields}
        shown_args = checked.model_dump(mode="json")

        quiet = quiet and tool.risk is Risk.SAFE
        call_id = uuid.uuid4().hex
        reason = self._reason_to_ask(tool, turn)

        # 3. Some actions affect one thing on the screen, which can change while the user is reading
        #    the question. So RT finds it first, shows what it really found instead of what the AI
        #    wrote, and the action then uses that same thing or nothing.
        if tool.aim:
            turn.tainted = turn.tainted or tool.untrusted_output  # Finding it already reads the screen.
            try:
                target = await asyncio.to_thread(tool.aim, **call_args)
            except Exception as error:
                return await self._failed(tool, call_id, shown_args, error)
            call_args["target"] = target
            shown_args = target.shown | {k: v for k, v in shown_args.items() if k not in target.shown}

        # 4. Ask first when the rules require it. The user can choose to be asked only about dangerous things.
        #    Otherwise one yes covers the harmless steps in the same place.
        if name in ON_SCREEN:
            window = f"{shown_args.get('window')} [{shown_args.get('app')}]"
            turn.windows[_source(window, shown_args.get("website", ""))] = _place(shown_args)
        dangerous = is_dangerous(tool, shown_args, turn)
        # What came from a TV is for the user to confirm, although it is not dangerous.
        if self._settings.only_ask_if_dangerous and not dangerous and reason != "overheard":
            reason = None
        # Typing is only dangerous because of what was read, and Turn.covers looks at that itself.
        place = "" if dangerous and name != "type_text" else _same_task(name, shown_args)
        if reason and not turn.covers(name, place):
            approved, words = await self._ask(
                call_id, name, shown_args, reason, bool(place), dangerous, by_click=dangerous and turn.sound
            )
            if not approved:
                return await self._refused(call_id, name, shown_args, silent=approved is None, words=words)
            if place:
                turn.allow(name, place)
        elif turn.tainted and can_start_sound(name, shown_args):
            turn.sound = True
        turn.wrote = turn.wrote or name in WRITES  # Even if it fails halfway.

        # 5. Run it, reporting progress. The turn is marked before running, because even an
        #    error message can contain text from a web page.
        turn.tainted = turn.tainted or tool.untrusted_output
        if not quiet:
            await self._emit(Action(id=call_id, tool=name, args=shown_args, status="running"))
        try:
            if inspect.iscoroutinefunction(tool.run):
                output = await tool.run(**call_args)
            else:
                # Ordinary functions run in a thread so a slow one does not freeze RT.
                output = await asyncio.to_thread(tool.run, **call_args)
        except asyncio.CancelledError:
            # The user pressed Stop. Say so honestly: ordinary actions cannot be interrupted halfway.
            text = "Stopped. This may already have happened."
            await self._emit(Action(id=call_id, tool=name, args=shown_args, status="failed", result=text))
            raise
        except Exception as error:  # A broken action must not crash RT, so report it instead.
            return await self._failed(tool, call_id, shown_args, error)

        text = "Done." if output is None else str(output)
        turn.note_reading(tool, call_id, text)
        if not quiet:
            await self._emit(Action(id=call_id, tool=name, args=shown_args, status="done", result=text))
        return ToolResult(True, text, tool.untrusted_output)

    async def _refused(
        self, call_id: str, name: str, args: dict[str, Any], silent: bool, words: str
    ) -> ToolResult:
        """Tell the window and the AI that the user did not allow it."""
        # A "no" and silence have the same effect, but the user should hear which one it was.
        silence = "Nobody answered in time." if silent else ""
        await self._emit(Action(id=call_id, tool=name, args=args, status="denied", result=silence))
        if words:
            return ToolResult(
                False, f'The user did not allow this, and said: "{words}". Do what they say now.'
            )
        why = silence or "The user said no."
        return ToolResult(False, f"The user did not allow this. {why} It is over for now.", over=True)

    async def _failed(self, tool: Tool, call_id: str, args: dict[str, Any], error: Exception) -> ToolResult:
        """Tell the user and the AI what went wrong."""
        text = f"{type(error).__name__}: {error}"
        await self._emit(Action(id=call_id, tool=tool.name, args=args, status="failed", result=text))
        # RT's own rules raise PermissionError, and so does Python when Windows refuses something.
        forbidden = str(error) if isinstance(error, PermissionError) else ""
        return ToolResult(False, text, tool.untrusted_output, forbidden)

    @staticmethod
    def _reason_to_ask(tool: Tool, turn: Turn) -> str | None:
        """Say why the user must be asked, or None if the action can run straight away."""
        if tool.risk is Risk.SAFE:
            return None
        # Checked first, so that the most dangerous questions also carry the stronger warning.
        if turn.tainted:
            return "after_untrusted_text"
        if tool.risk is Risk.RISKY:
            return "risky"
        return "overheard" if turn.overheard and tool.name in CONFIRM_OVERHEARD else None

    async def _ask(
        self,
        call_id: str,
        name: str,
        args: dict[str, Any],
        reason: str,
        whole_task: bool,
        dangerous: bool,
        by_click: bool,
    ) -> tuple[bool | None, str]:
        """Show the question and wait. None means that nobody answered, which counts as no.

        The second value is what the user said with a no, as in "no, take the other one".
        """
        answer = asyncio.get_running_loop().create_future()
        self._waiting[call_id] = answer
        approved, words = None, ""
        try:
            await self._emit(
                Approval(
                    id=call_id,
                    tool=name,
                    args=args,
                    reason=reason,
                    whole_task=whole_task,
                    dangerous=dangerous,
                    by_click=by_click,
                    expires_in=self._timeout,
                )
            )
            approved, words = await asyncio.wait_for(answer, self._timeout)
        except TimeoutError:
            pass  # approved is still None.
        finally:
            # Also runs when the user presses Stop, so an old question can never be answered later.
            del self._waiting[call_id]
            await self._emit(ApprovalClosed(id=call_id, approved=bool(approved)))
        return approved, words

    def answer(self, call_id: str, approved: bool, words: str = "") -> bool:
        """Record a yes or no, and what was said with a no. Returns False if that question is not open."""
        waiting = self._waiting.get(call_id)
        if waiting is None or waiting.done():
            return False
        waiting.set_result((approved, words))
        return True
