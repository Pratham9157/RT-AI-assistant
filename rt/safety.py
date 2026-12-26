"""The safety gate: the only way an action can run.

Why this exists: an AI can misunderstand, mishear, or be tricked by text on a web page. So
the AI only *requests* actions. This file checks each request, asks the user when needed, and
only then runs it. The rules are in docs/PLAN.md, sections 4 and 10.
"""

import asyncio
import inspect
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from rt.events import Action, Approval, ApprovalClosed, Event
from rt.language import plain
from rt.tools.registry import TOOLS, Risk, Tool

# A note goes along with every later request. So in an open conversation, where RT also hears a TV or a
# video, the user has to confirm that they want it.
CONFIRM_OVERHEARD = {"remember"}


# ---------- What one yes covers ----------

# In a longer task, such as filling in a form, RT asks once for each website or window, and then goes on
# there. These names on a button always need their own yes. Each also counts as the beginning of a word.
GRAVE = tuple(
    "send resend post repost share publish submit upload download reply comment forward schedule "
    "buy pay purchase order check checkout book reserve donate transfer deposit withdraw sell trade bid tip "
    "redeem gpay phonepe paytm upi wallet renew upgrade delete remove trash erase clear discard empty "
    "overwrite replace uninstall install run confirm continue proceed accept agree allow approve authori "
    "grant sign log account register create subscribe unsubscribe join leave follow unfollow like vote call "
    "invite block cancel shut turn reset format restart enable disable activate deactivate apply save yes ok "
    "finish place get start "
    "भेज सेंड सेन्ड पोस्ट शेयर साझा प्रकाशित सबमिट जमा अपलोड डाउनलोड जवाब टिप्पणी कमेंट फॉरवर्ड फ़ॉरवर्ड "
    "खरीद भुगतान पे ऑर्डर आर्डर चेक बुक दान ट्रांसफर ट्रान्सफर हटा मिटा डिलीट रिमूव निकाल इंस्टॉल पुष्टि कन्फर्म "
    "जारी स्वीकार सहमत अनुमति साइन लॉग अकाउंट खाता रजिस्टर सब्सक्राइब सदस्य फॉलो लाइक छोड़ कॉल रद्द कैंसल बंद "
    "रीसेट बदल हाँ ठीक ओके सेव "
    "મોકલ સેન્ડ પોસ્ટ શેર પ્રકાશિત સબમિટ જમા અપલોડ ડાઉનલોડ જવાબ ટિપ્પણી કોમેન્ટ કમેન્ટ ફોરવર્ડ ફૉરવર્ડ "
    "ખરીદ ચૂકવ ચુકવ પે ઓર્ડર ચેક બુક દાન ટ્રાન્સફર કાઢ દૂર ડિલીટ રિમૂવ હટાવ ભૂંસ ઇન્સ્ટોલ પુષ્ટિ "
    "કન્ફર્મ ચાલુ સ્વીકાર સંમત મંજૂરી સાઇન લૉગ લોગ એકાઉન્ટ ખાતું રજિસ્ટર સબ્સ્ક્રાઇબ ફોલો ફૉલો લાઇક છોડ "
    "કૉલ કોલ રદ કેન્સલ બંધ રીસેટ બદલ હા ઠીક ઓકે સેવ".split()
)
# In a box of a website whose name begins or ends like this, Enter only searches: "Search YouTube".
SEARCH = {"search", "find"}
SEARCH_BEGINNINGS = ("खोज", "ढूंढ", "सर्च", "શોધ", "સર્ચ")  # Endings differ, as in खोजें and खोजिए.
MESSAGE = tuple("message chat reply comment write मैसेज मेसेज संदेश चैट મેસેજ સંદેશ ચેટ".split())
# Outside a website, their buttons and boxes belong to the browser itself. Its address bar opens anything.
BROWSERS = {"chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "iexplore"}
TYPING = ("type_text", "type_and_enter")
ON_SCREEN = ("click", *TYPING)


def _place(facts: dict[str, Any]) -> str:
    """Name the website or the window of a button or box."""
    return f"{facts.get('app')} {facts.get('website') or facts.get('window')}"


def _same_task(tool: str, facts: dict[str, Any]) -> str:
    """Name the website or window that a yes to this step also covers. Empty if it needs its own yes.

    facts are what the question shows, and Windows itself reports those. So the AI cannot choose them.
    """
    if tool not in ON_SCREEN:
        return ""
    website = facts.get("website")
    if not website and str(facts.get("app", "")).lower() in BROWSERS:
        return ""
    name = plain(str(facts.get("control", "")))
    words = name.split()
    # RT cannot judge a button in another alphabet, and one without a name shows only what kind it is.
    known = all(c < "\u0250" or "\u0900" <= c <= "\u097f" or "\u0a80" <= c <= "\u0aff" for c in name)
    if not known or not name or name in ("button", "link", "image"):
        return ""
    if tool == "click" and any(word.startswith(_GRAVE) for word in words):
        return ""
    if tool == "type_and_enter":
        # In a chat, Enter sends the message. In the search of an app, such as Windows' own, it can start one.
        searches = any(word in SEARCH or word.startswith(SEARCH_BEGINNINGS) for word in (words[0], words[-1]))
        if not website or not searches or any(word.startswith(_MESSAGE) for word in words):
            return ""
    return _place(facts)


_GRAVE, _MESSAGE = tuple(map(plain, GRAVE)), tuple(map(plain, MESSAGE))


def _window(line: str) -> str:
    """Name a window, from "title [app]". Without numbers, because the count of unread messages changes."""
    return "".join(c for c in line if not c.isdigit())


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
    may_type: dict[str, set[str]] = field(
        default_factory=dict
    )  # What was read when the user agreed, by place.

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
        """Remember where a text came from. The titles of all windows say too little to matter."""
        if tool.name == "read_screen":  # Its first line is "Window: title [app]".
            self.read.add(_window(text.partition("\n")[0].removeprefix("Window: ")))
        elif tool.untrusted_output and tool.name not in (*ON_SCREEN, "list_windows"):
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

    def __init__(self, emit: Callable[[Event], Awaitable[None]], timeout: float = 60.0) -> None:
        """Remember how to reach the window and how long to wait for an answer.

        A minute, because RT needs up to 10 seconds to ask aloud, and may have to ask twice.
        """
        self._emit = emit
        self._timeout = timeout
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

        # 4. Ask first when the rules require it. One yes covers the harmless steps in the same place.
        place = _same_task(name, shown_args)
        if name in ON_SCREEN:
            window = _window(f"{shown_args.get('window')} [{shown_args.get('app')}]")
            turn.windows[window] = _place(shown_args)
        if reason and not turn.covers(name, place):
            approved, words = await self._ask(call_id, name, shown_args, reason, whole_task=bool(place))
            if not approved:
                return await self._refused(call_id, name, shown_args, silent=approved is None, words=words)
            if place:
                turn.allow(name, place)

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
        self, call_id: str, name: str, args: dict[str, Any], reason: str, whole_task: bool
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
