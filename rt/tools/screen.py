"""Screen actions: reading what a window shows, clicking its buttons, typing, scrolling and looking.

How it works: Windows keeps a list of every button, text box and word in each window, made for
screen readers. RT uses the same list. It finds buttons by their name instead of guessing a place
in a picture, so it does not click the wrong thing when a window moves.

Safety, on top of the safety gate:
- RT never touches its own window. Otherwise it could press "yes" on its own questions.
- Passwords are never read or typed.
- Clicking and typing always ask first. RT finds the button or box before asking, so the question
  shows the real window, app and website. After the yes, RT uses that same thing or nothing.
- Enter can send a message or run a command, so RT presses it only if the box then holds exactly
  the approved text.
- A picture can show more than the user thinks of, and what was sent cannot be taken back. RT takes one
  only if the user allowed pictures in Settings, and asks each time with the real window in the question.
  It never does so while Windows sees a password box there.
"""

import asyncio
import ctypes
import re
import time
from collections.abc import Awaitable, Callable, Iterable
from ctypes import wintypes
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

import comtypes
import comtypes.client
from pydantic import AfterValidator, Field

from rt.config import Settings, one_line
from rt.tools import system
from rt.tools.registry import Risk, tool

MAX_CONTROLS = 200  # More would cost a lot of AI quota. The user can scroll to see the rest.
MAX_LETTERS = 8_000
MAX_LABEL = 80
MAX_SHOWN = 500  # Letters of a button's name in the question.
SLOW_APP = 5_000  # Milliseconds to wait for an app that does not answer.

# Both are set when RT starts. `look` sends a picture and a question to an AI that can see, and returns
# its answer. The settings are shared, so a change in the window counts at once.
look: Callable[[bytes, str], Awaitable[str]] | None = None
settings: Settings | None = None

# Windows' numbers for the kinds of things RT can read or use.
KINDS = {
    50000: "button",
    50002: "check box",
    50003: "choice",
    50004: "text box",
    50005: "link",
    50006: "picture",
    50007: "list item",
    50011: "menu item",
    50013: "option",
    50019: "tab",
    50020: "text",
    50024: "tree item",
    50029: "row",
    50030: "document",
    50031: "button",
}
ONLY_TO_READ = {"text", "picture"}

# Apps mark password boxes, but not while the password is made visible. The box's name still tells.
PASSWORD = re.compile("pass(w|code|phrase|key)|पासवर्ड|પાસવર્ડ")
# Changes that happen by themselves and mean nothing: "(3)" in "Inbox (3)", and a clock such as 1:23.
UNREAD = re.compile(r"\(\d{1,3}\+?\)(?!\s*\d)")
CLOCK = re.compile(r"\b\d{1,2}(:\d\d)+\b")

WindowName = Annotated[
    str,
    Field(min_length=1, max_length=400, description="From read_screen, with the [app] at its end"),
]
ControlName = Annotated[
    str, Field(min_length=1, max_length=300, description="The exact name from read_screen")
]


OneLine = Annotated[str, Field(min_length=1, max_length=2_000), AfterValidator(one_line)]


# ---------- Reading a window ----------


@dataclass(frozen=True)
class Seen:
    """One thing in a window, as Windows describes it."""

    kind: int
    name: str
    value: str = ""
    read_only: bool = False
    password: bool = False
    enabled: bool = True
    on: bool | None = None  # Whether it is ticked or selected, or None if it cannot be.
    element: Any = None  # Windows' own object, used for clicking.
    # Windows' number for this thing. It stays the same while the thing exists, even if it moves,
    # and a new page gets new numbers.
    id: tuple[int, ...] = ()
    tells_value: bool = True  # Whether the app says what a box contains.


@dataclass(frozen=True)
class Item:
    """One thing in a window, with a name that no other thing in that window has."""

    label: str
    kind: str
    seen: Seen

    def __str__(self) -> str:
        """Write it as one line for the AI."""
        return self.line if self.kind in ONLY_TO_READ else f"[{self.kind}] {self.line}"

    @property
    def line(self) -> str:
        """The name, and what else is worth knowing."""
        if self.kind in ONLY_TO_READ:
            return self.label
        notes = []
        if _is_password(self.seen):
            notes.append("password, RT cannot read or type it")
        elif self.kind in ("text box", "choice") and self.seen.value:
            notes.append(f'contains "{self.seen.value}"')
        if self.seen.on is not None:
            notes.append("on" if self.seen.on else "off")
        if not self.seen.enabled:
            notes.append("greyed out")
        return self.label + (f" ({', '.join(notes)})" if notes else "")


def _is_password(seen: Seen) -> bool:
    """Say whether a box holds a password, visible or not."""
    return seen.password or bool(PASSWORD.search(system._plain(seen.name)))


def _lasting(title: str) -> str:
    """Leave out the number of unread messages, because "Inbox (3)" and "Inbox (4)" are the same window."""
    return system._plain(UNREAD.sub(" ", _tidy(title)))


def _usable(found: list[system.Window]) -> list[system.Window]:
    """Leave out RT's own windows, and explain it if there is nothing else."""
    others = [window for window in found if not system.is_rt(window)]
    if found and not others:
        raise PermissionError("RT does not control its own window. Only the user can.")
    if not others:
        raise LookupError(
            "No window has that name now. Use read_screen without a name for the one used last."
        )
    if others[0].minimised:
        raise RuntimeError("That window is minimised. Use focus_window first.")
    return others


def _exact_window(name: str) -> system.Window:
    """Find the one window with this name. For clicking and typing, RT must never guess."""
    windows, wanted = system._windows(), system._plain(name)
    title, app = system.split_name(name)
    if app:
        found = [w for w in windows if system._plain(w.app) == app and _lasting(w.title) == _lasting(title)]
        found = [w for w in found if system._plain(_tidy(w.title)) == title] or found
    else:
        found = [w for w in windows if wanted in (system._plain(w.app), system._plain(_tidy(w.title)))]
    found = _usable(found)
    if len(found) > 1:
        raise LookupError(
            f"{len(found)} windows match. Use list_windows, and give the full name with its [app]."
        )
    return found[0]


def _find_window(name: str) -> system.Window:
    """Find a window to read or scroll: the best match, or the one used last if there is no name."""
    if not name:
        return _usable(system._windows())[0]
    try:
        return _usable(system._matching_windows(name)[0])[0]
    except LookupError:
        return _exact_window(name)  # This one also knows titles with another number of unread messages.


def _automation() -> tuple[Any, Any]:
    """Connect to Windows' list of what is on the screen. Returns the connection and its names."""
    system._start_com()
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as names

    windows = comtypes.client.CreateObject(names.CUIAutomation8, interface=names.IUIAutomation2)
    windows.ConnectionTimeout = windows.TransactionTimeout = SLOW_APP
    return windows, names


def _look(window: system.Window) -> list[Seen]:
    """Get everything visible in a window, from top to bottom."""
    windows, names = _automation()
    # Asking for all details at once is far faster than asking for each thing separately.
    wanted = [
        names.UIA_NamePropertyId,
        names.UIA_ValueValuePropertyId,
        names.UIA_ValueIsReadOnlyPropertyId,
        names.UIA_IsPasswordPropertyId,
        names.UIA_IsEnabledPropertyId,
        names.UIA_IsTogglePatternAvailablePropertyId,
        names.UIA_ToggleToggleStatePropertyId,
        names.UIA_IsSelectionItemPatternAvailablePropertyId,
        names.UIA_SelectionItemIsSelectedPropertyId,
        names.UIA_RuntimeIdPropertyId,
        names.UIA_IsValuePatternAvailablePropertyId,
    ]
    request = windows.CreateCacheRequest()
    for each in (*wanted, names.UIA_ControlTypePropertyId):
        request.AddProperty(each)
    visible = windows.CreateAndCondition(
        windows.ControlViewCondition, windows.CreatePropertyCondition(names.UIA_IsOffscreenPropertyId, False)
    )

    things: list[Seen] = []
    # Browsers only prepare this list once somebody asks, so the first answer can be almost empty.
    for wait in (0.0, 0.7):
        time.sleep(wait)
        found = windows.ElementFromHandle(window.handle).FindAllBuildCache(
            names.TreeScope_Descendants, visible, request
        )
        things = []
        for i in range(found.Length):
            element = found.GetElement(i)
            (name, value, fixed, password, enabled, can_tick, ticked, can_select, selected, number,
             tells_value) = (element.GetCachedPropertyValue(each) for each in wanted)  # fmt: skip
            on = ticked == 1 if can_tick else bool(selected) if can_select else None
            things.append(
                Seen(element.CachedControlType, name or "", value or "", bool(fixed), bool(password),
                     bool(enabled), on, element, tuple(number or ()), bool(tells_value))
            )  # fmt: skip
        if len(things) > 12:  # An empty browser window has about this many parts.
            break
    return things


def _tidy(text: str) -> str:
    """Put text on one line without invisible characters, which could make a name look different."""
    return " ".join("".join(c for c in text if c.isprintable() or c.isspace()).split())


def _cut(text: str, most: int) -> str:
    """Shorten text, and always show that something is missing."""
    return text if len(text) <= most else text[: most - 1] + "…"


def _items(things: Iterable[Seen]) -> list[Item]:
    """Keep what is useful, and give each thing its own name, such as "Save" and "Save #2"."""
    items: list[Item] = []
    used: set[str] = set()
    for seen in things:
        kind = KINDS.get(seen.kind)
        if kind == "document":
            # Text editors are documents that can be changed. The text of others follows separately.
            kind = None if seen.read_only else "text box"
        name = _cut(_tidy(seen.name), MAX_LABEL)
        if kind == "text box" and not name:
            name = "text box"  # Often has no name, but is too important to leave out.
        if not kind or not name:
            continue
        # Most buttons and links contain their own name again as text.
        if kind == "text" and items and name in items[-1].label:
            continue
        label, number = name, 1
        if kind not in ONLY_TO_READ:
            while system._plain(label) in used:
                number += 1
                label = f"{name} #{number}"
            used.add(system._plain(label))
        items.append(Item(label, kind, seen))
    return items


@tool(Risk.SAFE, untrusted_output=True)
def read_screen(
    window: Annotated[str, Field(max_length=200, description="App name. Empty means the one used last")] = "",
) -> str:
    """Read the text, buttons and text boxes visible in a window. Use this before clicking or typing."""
    chosen = _find_window(window)
    things = _look(chosen)
    lines, letters = [f"Window: {_tidy(chosen.title)} [{chosen.app}]"], 0
    # The first page is the outermost one. rt/safety.py needs its address: a page can choose its title.
    pages = [thing.value for thing in things if KINDS.get(thing.kind) == "document" and thing.value]
    if website := _website(pages[:1]):
        lines.append(f"Website: {website}")
    items, before = _items(things), len(lines)
    for item in items[:MAX_CONTROLS]:
        # One long document must not push out everything after it.
        line = _tidy(str(item))[:2_000]
        letters += len(line)
        if letters > MAX_LETTERS:
            break
        lines.append(line)
    if len(lines) - before < len(items):
        lines.append("There is more that is not listed here.")
    if not items:
        lines.append("This app does not tell Windows what it shows, so RT cannot read it.")
    return "\n".join(lines)


# ---------- Using a window ----------


@dataclass(frozen=True)
class Place:
    """One button or box in one window: exactly what the user is asked about."""

    window: system.Window
    item: Item
    next_to: str  # The text around it, which tells one "Send" or "Delete" from another.
    website: str  # Empty if it is not part of a web page.

    @property
    def shown(self) -> dict[str, str]:
        """What the question shows, as Windows tells it."""
        seen = self.item.seen
        facts = {
            "window": _tidy(self.window.title),
            "app": self.window.app,
            "website": self.website,
            "control": _cut(_tidy(seen.name), MAX_SHOWN) or self.item.kind,
            "now": "" if seen.on is None else "on" if seen.on else "off",
            "next_to": self.next_to,
        }
        return {name: fact for name, fact in facts.items() if fact}

    def matches(self, before: "Place") -> bool:
        """Say whether this is still what the user saw in the question."""
        now, then = self.shown, before.shown
        for facts in (now, then):
            facts["window"] = _lasting(facts.get("window", ""))
            facts["next_to"] = CLOCK.sub("", facts["next_to"])
        return now == then and self.item.kind == before.item.kind


def _pages(element: Any) -> list[str]:
    """List the addresses of the web pages that a thing is in, starting with the outermost one."""
    windows, names = _automation()
    addresses = []
    while element := windows.ControlViewWalker.GetParentElement(element):
        if KINDS.get(element.CurrentControlType) == "document":
            addresses.insert(0, element.GetCurrentPropertyValue(names.UIA_ValueValuePropertyId) or "")
    return addresses


def _website(addresses: list[str]) -> str:
    """Say which website a thing belongs to. A page can choose its title, but not its address.

    A page can contain a part from another website, such as an advert. Then both are named, as in
    "news.example > ads.example".
    """
    sites: list[str] = []
    for address in addresses:
        # Anything that is not an address is the text of an ordinary document.
        if re.match(r"[a-z][a-z0-9+.-]+:\S", address.lower()):
            host = urlsplit(address).hostname if address.lower().startswith(("http:", "https:")) else ""
            site = host or _cut(_tidy(address), MAX_LABEL)
            if site not in sites:
                sites.append(site)
    if len(sites) > 5:
        raise RuntimeError("That is inside too many web pages, so RT cannot say where it belongs.")
    return " > ".join(sites)


def _next_to(items: list[Item], chosen: Item) -> str:
    """Describe where a thing is, so the user can tell one "Send" or "Delete" from another."""
    names = [_tidy(item.seen.name) or item.kind for item in items]
    here = items.index(chosen)
    same = [i for i, name in enumerate(names) if system._plain(name) == system._plain(names[here])]
    # What lies beyond the previous and the next "Delete" belongs to those.
    start = max((i + 1 for i in same if i < here), default=0)
    end = min((i for i in same if i > here), default=len(names))
    left, right = " · ".join(names[start:here]), " · ".join(names[here + 1 : end])
    left = left if len(left) <= MAX_LABEL else "…" + left[-MAX_LABEL:]
    return _tidy(f"{left} [{_cut(names[here], MAX_LABEL)}] {_cut(right, MAX_LABEL)}")


def _place(window: system.Window, items: list[Item], item: Item) -> Place:
    """Put together everything the user should know about one thing."""
    if not item.seen.enabled:
        raise RuntimeError(f"'{item.label}' is greyed out, so it cannot be used now.")
    if not item.seen.id:
        raise RuntimeError("Windows gives that thing no number, so RT could mistake another one for it.")
    return Place(window, item, _next_to(items, item), _website(_pages(item.seen.element)))


def _aim(window: str, control: str, **_: Any) -> Place:
    """Find a thing by its exact name, before the user is asked. Only capitals and spaces may differ."""
    chosen = _exact_window(window)
    everything = _items(_look(chosen))
    items = [item for item in everything if item.kind not in ONLY_TO_READ]
    # The AI may copy the whole line, as in "[check box] News (on)". Real names come first.
    for names in (
        [item.label for item in items],
        [str(item) for item in items],
        [item.line for item in items],
    ):
        for item, name in zip(items, names, strict=True):
            if system._plain(_tidy(name)) == system._plain(control):
                return _place(chosen, everything, item)
    # The user approved one exact name, so something similar is offered and never used.
    wanted = system._plain(control)
    similar = [item.label for item in items if wanted in system._plain(item.label)][:5]
    hint = f" Similar: {', '.join(similar)}." if similar else " Use read_screen to see what is there."
    raise LookupError(f"Nothing in that window is called '{control}'.{hint}")


def _again(before: Place) -> Item:
    """Find the same thing after the user said yes. Refuse if anything they were shown has changed."""
    window = next((w for w in system._windows() if w.handle == before.window.handle), None)
    if window and not window.minimised:
        items = _items(_look(window))
        for item in items:
            # Names and numbers can be used again for something new, so everything is compared.
            if item.seen.id == before.item.seen.id and _place(window, items, item).matches(before):
                return item
    raise RuntimeError(
        "The window changed while the user was being asked, so RT did nothing. "
        "Use read_screen, then try again."
    )


def _use(element: Any) -> None:
    """Do what a click on this thing does, without moving the mouse."""
    names = _automation()[1]
    # Tried in this order. The last one is the older way, which many web pages still need.
    ways = (
        (names.UIA_InvokePatternId, names.IUIAutomationInvokePattern, "Invoke"),
        (names.UIA_TogglePatternId, names.IUIAutomationTogglePattern, "Toggle"),
        (names.UIA_SelectionItemPatternId, names.IUIAutomationSelectionItemPattern, "Select"),
        (names.UIA_ExpandCollapsePatternId, names.IUIAutomationExpandCollapsePattern, "Expand"),
        (
            names.UIA_LegacyIAccessiblePatternId,
            names.IUIAutomationLegacyIAccessiblePattern,
            "DoDefaultAction",
        ),
    )
    for number, interface, method in ways:
        pattern = element.GetCurrentPattern(number)
        if pattern:
            getattr(pattern.QueryInterface(interface), method)()
            return
    raise RuntimeError("That cannot be clicked.")


@tool(Risk.RISKY, untrusted_output=True, aim=_aim)
def click(window: WindowName, control: ControlName, target: Place) -> str:
    """Click a button, link, tab, check box or menu item in a window."""
    item = _again(target)
    try:
        _use(item.seen.element)
    except comtypes.COMError as error:
        # 0x80131505 means "no answer in time". This happens when the click opened another window.
        if error.hresult & 0xFFFFFFFF != 0x80131505:
            raise RuntimeError("The app did not accept the click.") from error
    return f"Clicked {item.label}. Use read_screen to see what changed."


class _Key(ctypes.Structure):
    """One key press or release, in the layout Windows expects."""

    _fields_ = [
        ("type", wintypes.DWORD),  # 1 means keyboard.
        ("_start", ctypes.c_size_t * 0),  # Takes no space. It lines the next part up as Windows does.
        ("code", wintypes.WORD),
        ("letter", wintypes.WORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra", ctypes.c_size_t),
        ("_unused", ctypes.c_ubyte * 8),  # Windows uses one size for mouse and keyboard messages.
    ]


def _send_letters(text: str) -> None:
    """Type letters of any script, whatever keyboard layout is active."""
    units = memoryview(text.encode("utf-16-le")).cast("H")
    # 4 means "this is a letter, not a key". Adding 2 means release.
    keys = [_Key(type=1, letter=unit, flags=flags) for unit in units for flags in (4, 6)]
    if system._user32.SendInput(len(keys), (_Key * len(keys))(*keys), ctypes.sizeof(_Key)) != len(keys):
        raise PermissionError("Windows did not allow typing. The app may be running as administrator.")


def _check_box(item: Item) -> None:
    """Make sure that RT may type here. Outside a text box, single letters are often shortcuts."""
    if item.kind != "text box" or item.seen.read_only:
        raise RuntimeError(f"'{item.label}' is not a text box that can be changed.")
    if _is_password(item.seen):
        raise PermissionError("RT does not type passwords. Please ask the user to do it.")


def _check_box_for_enter(item: Item) -> None:
    """Make sure that RT may replace the text here and press Enter."""
    _check_box(item)
    if not item.seen.tells_value:
        raise RuntimeError("That box does not say what it contains, so RT does not press Enter there.")
    # Replacing a search is fine. Replacing a page of the user's writing is not.
    value = item.seen.value.strip()
    if len(value) > 200 or "\r" in value or "\n" in value:
        raise RuntimeError("That box already contains a longer text, which would be lost.")


def _aim_to_type(**args: Any) -> Place:
    """Find the text box, before the user is asked."""
    place = _aim(**args)
    _check_box(place.item)
    return place


def _aim_to_enter(**args: Any) -> Place:
    """Find the text box in which RT will also press Enter, before the user is asked."""
    place = _aim(**args)
    _check_box_for_enter(place.item)
    return place


def _type(window: system.Window, item: Item, text: str, enter: bool) -> None:
    """Put the cursor in a text box and type, stopping at once if the focus moves elsewhere."""
    system.bring_to_front(window)
    item.seen.element.SetFocus()
    time.sleep(0.1)  # Apps need a moment to move the cursor.

    def check() -> None:
        """Make sure the letters still go where the user expects."""
        if system._user32.GetForegroundWindow() != window.handle or not _has_focus(item.seen.element):
            raise RuntimeError("The cursor moved somewhere else, so RT stopped typing.")

    check()
    if enter and item.seen.value:
        # Replace what is there, so that exactly the approved text is sent.
        system._user32.keybd_event(0x11, 0, 0, 0)  # Hold Ctrl, press A, and let go.
        system._press(0x41)
        system._user32.keybd_event(0x11, 0, 2, 0)
    for start in range(0, len(text), 50):
        check()
        _send_letters(text[start : start + 50])
        time.sleep(0.02)
    if enter:
        # The app may have completed or changed the text, and Enter would send that instead.
        for _ in range(10):  # Up to a second, because some apps are slow.
            if _tidy(_value(item.seen.element)) == _tidy(text):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError(
                "RT typed the text, but the box now contains something else. Enter was not pressed."
            )
        check()
        system._press(0x0D)


def _value(element: Any) -> str:
    """Read what a text box contains right now."""
    return element.GetCurrentPropertyValue(_automation()[1].UIA_ValueValuePropertyId) or ""


def _has_focus(element: Any) -> bool:
    """Say whether the cursor is in this thing, or in something inside it."""
    windows, _ = _automation()
    current = windows.GetFocusedElement()
    for _ in range(5):  # Some text boxes put the cursor in a part a few levels down.
        if not current:
            return False
        if windows.CompareElements(current, element):
            return True
        current = windows.ControlViewWalker.GetParentElement(current)
    return False


@tool(Risk.RISKY, untrusted_output=True, aim=_aim_to_type)
def type_text(window: WindowName, control: ControlName, text: OneLine, target: Place) -> str:
    """Type one line into a text box, without pressing Enter."""
    item = _again(target)
    _check_box(item)
    _type(target.window, item, text, enter=False)
    return f"Typed it into {item.label}. Enter was not pressed."


@tool(Risk.RISKY, untrusted_output=True, aim=_aim_to_enter)
def type_and_enter(window: WindowName, control: ControlName, text: OneLine, target: Place) -> str:
    """Type into a text box and press Enter, for example to send a message or search inside an app."""
    item = _again(target)
    _check_box_for_enter(item)
    _type(target.window, item, text, enter=True)
    return f"Typed it into {item.label} and pressed Enter."


@tool(Risk.SAFE)
def scroll(
    to: Literal["up", "down", "top", "bottom"],
    window: Annotated[str, Field(max_length=400, description="App name. Empty means the one used last")] = "",
) -> str:
    """Scroll a window by about a page, or to its top or bottom."""
    windows, names = _automation()
    places = windows.ElementFromHandle(_find_window(window).handle).FindAll(
        names.TreeScope_Subtree,
        windows.CreatePropertyCondition(names.UIA_ScrollVerticallyScrollablePropertyId, True),
    )
    if not places.Length:
        raise RuntimeError("Nothing in that window can scroll.")

    def area(element: Any) -> int:
        """Measure it, because the largest part is the one the user means."""
        box = element.CurrentBoundingRectangle
        return (box.right - box.left) * (box.bottom - box.top)

    largest = max((places.GetElement(i) for i in range(places.Length)), key=area)
    pattern = largest.GetCurrentPattern(names.UIA_ScrollPatternId).QueryInterface(
        names.IUIAutomationScrollPattern
    )
    if to in ("top", "bottom"):
        pattern.SetScrollPercent(-1, 0 if to == "top" else 100)  # -1 leaves the sideways position alone.
    else:
        page = names.ScrollAmount_LargeDecrement if to == "up" else names.ScrollAmount_LargeIncrement
        pattern.Scroll(names.ScrollAmount_NoAmount, page)
    return "Done."


# ---------- Looking at a picture ----------


@dataclass(frozen=True)
class Subject:
    """The one window that RT takes a picture of. It is found before the user is asked."""

    window: system.Window

    @property
    def shown(self) -> dict[str, str]:
        """What the question shows. The real title replaces the name that the AI wrote."""
        return {"name": _tidy(self.window.title), "app": self.window.app}


def _aim_to_look(name: str, **_: Any) -> Subject:
    """Find the window for the picture, before the user is asked."""
    if look is None or settings is None:
        raise RuntimeError("RT is not ready yet. Try again in a moment.")
    if not settings.pictures_enabled:
        raise PermissionError("Pictures are turned off. Tell the user that Settings can turn them on.")
    return Subject(_find_window(name))


def _take_picture(before: system.Window) -> bytes:
    """Take the picture, unless the window changed since the question or something private is visible."""
    try:
        items = _items(_look(before))
    except comtypes.COMError as error:
        # Taking a picture of a frozen app would also wait until it works again.
        raise RuntimeError("That window is gone or does not answer, so RT did not look at it.") from error
    # Usually only dots are visible there, but many apps can also show the password itself.
    if any(item.kind == "text box" and _is_password(item.seen) for item in items):
        raise PermissionError("That window shows a password box, so RT does not take a picture of it.")

    # Checked last, because reading the window can take seconds.
    now = next((w for w in system._windows() if w.handle == before.handle), None)
    if not now or now.minimised or (now.app, _lasting(now.title)) != (before.app, _lasting(before.title)):
        raise RuntimeError("The window changed or closed, so RT did not look at it. Try again.")
    return system.window_picture(now)


@tool(Risk.RISKY, untrusted_output=True, aim=_aim_to_look)
async def look_at_window(
    question: Annotated[str, Field(min_length=1, max_length=500, description="What to find out")],
    target: Subject,
    name: Annotated[str, Field(max_length=400, description="App name. Empty means the one used last")] = "",
) -> str:
    """Ask an AI that sees a picture of one window. Only for what read_screen cannot tell, such as photos, \
charts or games. Never click a place that was only seen in a picture."""
    picture = await asyncio.to_thread(_take_picture, target.window)  # A thread, because this takes a while.
    window = target.window
    return f"Window: {_tidy(window.title)} [{window.app}]\n{await look(picture, question)}"
