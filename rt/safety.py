"""The safety gate: the only way an action can run.

Why this exists: an AI can misunderstand, mishear, or be tricked by text on a web page. So
the AI only *requests* actions. This file checks each request, asks the user when needed, and
only then runs it. The rules are in docs/PLAN.md, sections 4 and 10.
"""

import asyncio
import inspect
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from rt.events import Action, Approval, ApprovalClosed, Event
from rt.language import one_of
from rt.tools.registry import TOOLS, Risk, Tool

# The only words that count as a spoken answer. A fixed list means the AI can never decide that the
# user agreed, and the whole answer must match, so "yes but wait" is not a yes.
# A yes must be a phrase. A lone "ha", "okay" or "yeah" is common in laughter, songs and small talk,
# and speech recognition also hears it in noise. "yes do" is how "yes, do it" is often heard.
YES = {
    "yes do it", "yes do", "do it", "please do it", "okay do it", "ok do it", "yes please do it",
    "go ahead", "yes go ahead", "allow it", "yes allow", "yes allow it", "i allow it",
    "permission granted",
    "हाँ कर दो", "जी कर दो", "कर दो", "यह कर दो", "हाँ करो", "कर दीजिए", "हाँ कर दीजिए", "ठीक है कर दो",
    "इजाज़त है", "हाँ इजाज़त है", "परमिशन है", "हाँ परमिशन है", "अलाउ करो", "haan kar do", "kar do",
    "હા કરી દો", "હાં કરી દો", "આ કરી દો", "કરી દો", "હા કરો", "હા કરી દે", "કરી દે", "કરી નાખો", "હા કરી નાખો",
    "ઠીક છે કરી દો", "મંજૂરી છે", "હા મંજૂરી છે", "પરમિશન છે", "હા પરમિશન છે", "ha kari do", "kari do",
    # English words that were taken for Hindi or Gujarati.
    "यस डू इट", "डू इट", "गो अहेड", "યસ ડુ ઇટ", "યસ ડૂ ઇટ", "ડુ ઇટ", "ગો અહેડ",
}  # fmt: skip
# A no may be short, because stopping by mistake is harmless.
NO = {
    "no", "nope", "nah", "stop", "cancel", "don't", "dont", "do not", "no don't", "no dont",
    "नहीं", "नही", "ना", "न", "मत करो", "नहीं मत करो", "रुको", "रहने दो", "नो", "स्टॉप", "कैंसल", "nahi",
    "nahin",
    "ના", "ન", "નહીં", "નહિ", "ના કરો", "ન કરો", "રહેવા દો", "ઊભા રહો", "નો", "સ્ટોપ", "કેન્સલ",
}  # fmt: skip


# A note goes along with every later request. So in an open conversation, where RT also hears a TV or a
# video, the user has to confirm that they want it.
CONFIRM_OVERHEARD = {"remember"}


def yes_or_no(*texts: str) -> bool | None:
    """Return True for a clear spoken yes, False for a clear no, and None for anything else.

    texts are the ways in which one sound can be written, likeliest first. A no counts in any of them. A yes
    needs more, because an unlikely one can turn other words into it.
    """
    if any(one_of(text, NO) for text in texts):
        return False
    # With a question mark somebody is asking, not agreeing. Only one language may have noticed that.
    if any("?" in text for text in texts):
        return None
    # The likeliest text must be about as short. Otherwise somebody said a longer sentence.
    words = len(texts[0].split())
    return True if any(one_of(text, YES) and words <= len(text.split()) + 1 for text in texts) else None


@dataclass
class Turn:
    """What RT knows about the request it is working on."""

    tainted: bool = False  # True once text from a web page, file or screen has been read.
    overheard: bool = False  # Said in an open conversation, so it may not come from the user.


@dataclass(frozen=True)
class ToolResult:
    """What the AI is told after requesting an action."""

    ok: bool
    text: str
    untrusted: bool = False  # The agent loop must drop this text from memory when the turn ends.
    forbidden: str = ""  # Why RT's rules or Windows do not allow it. The user is always told this.


class SafetyGate:
    """Checks, asks about, and runs actions."""

    def __init__(self, emit: Callable[[Event], Awaitable[None]], timeout: float = 60.0) -> None:
        """Remember how to reach the window and how long to wait for an answer.

        A minute, because RT needs up to 10 seconds to ask aloud, and may have to ask twice.
        """
        self._emit = emit
        self._timeout = timeout
        self._waiting: dict[str, asyncio.Future[bool]] = {}  # Questions that have no answer yet.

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

        # 4. Ask first when the rules require it.
        if reason and not (approved := await self._ask(call_id, name, shown_args, reason)):
            # A "no" and silence have the same effect, but the user should hear which one it was.
            silence = "Nobody answered in time." if approved is None else ""
            await self._emit(Action(id=call_id, tool=name, args=shown_args, status="denied", result=silence))
            why = silence or "The user said no."
            return ToolResult(False, f"The user did not approve this. {why} Do not try it again another way.")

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
        if not quiet:
            await self._emit(Action(id=call_id, tool=name, args=shown_args, status="done", result=text))
        return ToolResult(True, text, tool.untrusted_output)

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

    async def _ask(self, call_id: str, name: str, args: dict[str, Any], reason: str) -> bool | None:
        """Show the question and wait. None means that nobody answered, which counts as no."""
        answer = asyncio.get_running_loop().create_future()
        self._waiting[call_id] = answer
        approved = None
        try:
            await self._emit(
                Approval(id=call_id, tool=name, args=args, reason=reason, expires_in=self._timeout)
            )
            approved = await asyncio.wait_for(answer, self._timeout)
        except TimeoutError:
            pass  # approved is still None.
        finally:
            # Also runs when the user presses Stop, so an old question can never be answered later.
            del self._waiting[call_id]
            await self._emit(ApprovalClosed(id=call_id, approved=bool(approved)))
        return approved

    def answer(self, call_id: str, approved: bool) -> bool:
        """Record a click on yes or no. Returns False if that question is no longer open."""
        waiting = self._waiting.get(call_id)
        if waiting is None or waiting.done():
            return False
        waiting.set_result(approved)
        return True
