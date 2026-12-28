"""The browser window that is already open: going on in its tab, going back, changing and closing tabs.

Why this exists: Windows can only open an address in a new tab. So "open YouTube", "play a song" and
"search for it" left one more tab each time. RT now goes on in the tab that is there, like a person would.

Safety:
- RT replaces only a page that nobody misses: an empty one, one of the same website, or the one RT opened
  itself. The website is the address that the browser reports, because a page can choose its own title.
- RT types no letters. It puts the whole address into the address bar, and presses Enter only while that bar
  has the cursor. The key goes to this one window, so it can never reach another app.
- If anything is unclear or fails, a normal new tab opens.
"""

import contextlib
import json
import os
import re
import subprocess
import time
import webbrowser
import winreg
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import comtypes

from rt.tools import screen, system
from rt.tools.registry import Risk, tool

# These share one engine, so their windows are built from the same parts. In other browsers, such as
# Firefox, every address opens in a new tab.
APPS = {"chrome", "msedge", "brave"}
# What the browsers show in an empty tab.
START_PAGES = (
    "chrome://newtab", "chrome://new-tab-page", "edge://newtab", "brave://newtab", "https://ntp.msn.com/",
)  # fmt: skip
PLAYING = re.compile(r"\byoutube\.com/(watch|live|shorts)|\bmusic\.youtube\.com/")

# The tab and the website that RT opened last. RT may go on there with any other website.
_opened: tuple[tuple[int, ...], str] | None = None


# ---------- Looking at the browser ----------


@dataclass(frozen=True)
class Tab:
    """One tab at the top of a browser window."""

    id: tuple[int, ...]  # Windows' number for it. It stays the same until the tab is closed.
    title: str
    element: Any  # Windows' own object, used for switching to it.


@dataclass(frozen=True)
class View:
    """What a browser window shows right now."""

    window: system.Window
    bar: Any  # The address bar.
    tabs: list[Tab]
    front: Tab
    address: str  # Of the page in front. Empty if that is unclear.

    @property
    def shown(self) -> dict[str, str]:
        """What a question shows before RT closes this tab."""
        facts = {"window": screen._tidy(self.window.title), "website": _website(self.address)}
        return {name: fact for name, fact in facts.items() if fact} | {"app": self.window.app}


def _look(window: system.Window) -> View | None:
    """Read the tabs, the address bar and the address of the page. None if the window has no tabs."""
    windows, names = screen._automation()
    wanted = (
        names.UIA_NamePropertyId,
        names.UIA_ClassNamePropertyId,
        names.UIA_ValueValuePropertyId,
        names.UIA_RuntimeIdPropertyId,
        names.UIA_SelectionItemIsSelectedPropertyId,
    )
    request = windows.CreateCacheRequest()
    for each in (*wanted, names.UIA_ControlTypePropertyId):
        request.AddProperty(each)

    bar, tabs, front, addresses = None, [], [], []
    waiting = [(windows.ElementFromHandle(window.handle), False)]
    while waiting:
        holder, in_tab = waiting.pop(0)
        parts = holder.FindAllBuildCache(names.TreeScope_Children, windows.ControlViewCondition, request)
        for i in range(parts.Length):
            part = parts.GetElement(i)
            title, name, value, number, selected = (part.GetCachedPropertyValue(each) for each in wanted)
            kind = screen.KINDS.get(part.CachedControlType)
            if kind == "document":
                # RT does not look inside a page. A page could contain a false address bar or tab.
                # Side panels and the sign-in of a browser are pages too, but not the one in the tab.
                if in_tab and value:
                    addresses.append(value)
            elif kind == "tab":
                tabs.append(Tab(tuple(number), title or "", part))
                if selected:
                    front.append(tabs[-1])
            elif name == "OmniboxViewViews":
                bar = part
            elif not kind:
                # It only holds other parts. Buttons and the like are skipped, for speed.
                waiting.append((part, in_tab or name == "MultiContentsView"))
    if not bar or len(front) != 1:
        return None
    # Two pages can be visible side by side, and then it is unclear which one the user means.
    return View(window, bar, tabs, front[0], addresses[0] if len(addresses) == 1 else "")


def _wait(seconds: float, check: Callable[[], Any]) -> Any:
    """Ask until the answer is something or the time is over, because a browser needs a moment for things."""
    end = time.monotonic() + seconds
    while not (answer := check()) and time.monotonic() < end:
        time.sleep(0.03)
    return answer


def _windows() -> list[system.Window]:
    """List the open browser windows, with the most recently used first."""
    return [window for window in system._windows() if system._plain(window.app) in APPS]


def _address_known(window: system.Window) -> View | None:
    """Look at a browser window. None if it does not tell the address of its page."""
    view = _look(window)
    return view if view and view.address else None


def _find() -> View:
    """Look at the browser window that was used last."""
    for window in _windows():
        if window.minimised:
            system.bring_to_front(window)  # A minimised window does not tell which tabs it has.
        view = _look(window)
        if not view:
            continue  # An app that runs in a browser window. It has no tabs.
        # The browser tells the address only after somebody asked once, so the first answer can lack it.
        return view if view.address else _wait(0.7, partial(_address_known, window)) or view
    raise LookupError("No browser window with tabs is open. RT knows Chrome, Edge and Brave.")


def _website(address: str) -> str:
    """Return the website of an address, such as "youtube.com". Empty for the browser's own pages."""
    parts = urlsplit(address.lower())
    if parts.scheme not in ("http", "https"):
        return ""
    site = parts.netloc.removeprefix("www.")
    return "mail.google.com" if site == "gmail.com" else site  # It always leads there.


def _to_front(view: View) -> None:
    """Let the user see the browser. If Windows does not allow that, the action itself still works."""
    with contextlib.suppress(RuntimeError):
        system.bring_to_front(view.window)


# ---------- Opening an address ----------


def show(address: str, new_tab: bool = False) -> str:
    """Show a checked address in the browser. Returns where, as the end of a sentence for the AI."""
    global _opened
    website, parts = _website(address), urlsplit(address)
    only_website = parts.path in ("", "/") and not parts.query
    if not new_tab:
        # Whatever goes wrong here, a new tab still does what the user asked for.
        with contextlib.suppress(Exception):
            view, place = _find(), "in the same tab"
            system.bring_to_front(view.window)
            now = _website(view.address)
            # RT's own page may go, but not the song that is playing there.
            mine = _opened == (view.front.id, now) and not PLAYING.search(view.address)
            free = view.address.startswith(START_PAGES) or mine
            # "Open YouTube" means the tab that already shows it, even if the one in front is free.
            if now != website and (only_website or not free):
                if other := _switch(view, website):
                    view, place = other, "in the tab that already showed this website"
                elif not free:
                    raise LookupError("RT does not replace this page.")
            # The website is there, and nothing else is wanted. Loading it again could lose something.
            if only_website and _website(view.address) == website:
                return (
                    "in a tab that was already there. RT left its page as it was. "
                    "With new_tab the first page of the website opens separately"
                )
            _go(view, address)
            _opened = view.front.id, website
            return place
    _open_new_tab(address, website)
    return "in a new tab"


# What Windows calls the usual browser, its program, and where it keeps its profiles.
_WITH_PROFILES = {
    "ChromeHTML": ("chrome.exe", "Google/Chrome"),
    "MSEdgeHTM": ("msedge.exe", "Microsoft/Edge"),
    "BraveHTML": ("brave.exe", "BraveSoftware/Brave-Browser"),
}
_USUAL = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
_PROGRAMS = r"Software\Microsoft\Windows\CurrentVersion\App Paths"


def _usual_browser() -> tuple[str, Path]:
    """Return the full path of the user's usual browser, and the folder with its profiles."""
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _USUAL) as key:
        kind = winreg.QueryValueEx(key, "ProgId")[0]
    if kind not in _WITH_PROFILES:
        raise LookupError("RT knows the profiles of Chrome, Edge and Brave only.")
    program, folder = _WITH_PROFILES[kind]
    for place in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        with contextlib.suppress(OSError), winreg.OpenKey(place, rf"{_PROGRAMS}\{program}") as key:
            return winreg.QueryValueEx(key, "")[0].strip('"'), Path(
                os.environ["LOCALAPPDATA"], folder, "User Data"
            )
    raise LookupError("RT could not find the browser's program.")


def _profiles(folder: Path) -> dict[str, list[str]]:
    """List the browser's profiles: the folder of each, and the names that a user may call it by."""
    known = json.loads((folder / "Local State").read_text(encoding="utf-8"))["profile"]["info_cache"]
    return {
        place: [about[each] for each in ("name", "gaia_name", "user_name") if about.get(each)] or [place]
        for place, about in known.items()
    }


def show_in_profile(address: str, profile: str) -> str:
    """Open a checked address in one profile of the browser, such as the one for work."""
    program, folder = _usual_browser()
    profiles, wanted = _profiles(folder), system._plain(profile)
    found = [place for place, names in profiles.items() if wanted in map(system._plain, [place, *names])]
    found = found or [
        place for place, names in profiles.items() if any(wanted in system._plain(name) for name in names)
    ]
    if len(found) != 1:
        names = ", ".join(names[0] for names in profiles.values())
        raise LookupError(f"Ask the user which profile. The browser has these: {names}.")
    # The folder's name comes from the browser's own list, and the address was checked.
    subprocess.Popen([program, f"--profile-directory={found[0]}", address])
    return f"in the profile {profiles[found[0]][0]}"


def _switch(view: View, website: str) -> View | None:
    """Go to another tab of this window that shows a website, or return None if there is none."""
    # "whatsapp" in "web.whatsapp.com". Shorter parts are in many titles, and the last one is an ending.
    name = next((part for part in website.split(".")[:-1] if len(part) > 3), "")
    for tab in view.tabs:
        # Websites put their name at the end or the beginning, as in "Cats - YouTube". One or two words, so
        # that a page about YouTube is left out.
        parts = re.split(r"\s[-–—|·•]\s|:\s", screen._lasting(tab.title))
        if tab.id != view.front.id and name and any(name in p and len(p.split()) <= 2 for p in parts):
            break
    else:
        return None
    screen._use(tab.element)

    def arrived() -> View | None:
        """Look again, until the page of that tab is there."""
        now = _address_known(view.window)
        return now if now and now.front.id == tab.id and now.address != view.address else None

    now = _wait(1.0, arrived)
    # A page chooses its own title, so only the address counts.
    if now and _website(now.address) == website:
        return now
    screen._use(view.front.element)  # It was another website, so show again what the user had.
    return None


def _go(view: View, address: str) -> None:
    """Open an address in the tab in front. Raises if the browser did not take exactly this address."""
    names = screen._automation()[1]
    # With a space at its end, the browser does not complete an address to a longer one it knows.
    text = address + " "
    view.bar.SetFocus()
    pattern = view.bar.GetCurrentPattern(names.UIA_ValuePatternId)
    pattern.QueryInterface(names.IUIAutomationValuePattern).SetValue(text)

    def ready() -> bool:
        """Say whether Enter would open exactly this address in exactly this tab."""
        return (
            system._user32.GetForegroundWindow() == view.window.handle
            and view.front.element.GetCurrentPropertyValue(names.UIA_SelectionItemIsSelectedPropertyId)
            and screen._value(view.bar) == text
            and screen._has_focus(view.bar)
        )

    if not _wait(0.4, ready):
        raise RuntimeError("The address bar did not take the address.")
    # Press Enter (13) and let go. Sent to this window alone, unlike a key press.
    system._user32.PostMessageW(view.window.handle, 0x0100, 13, 0x001C0001)
    system._user32.PostMessageW(view.window.handle, 0x0101, 13, 0xC01C0001)
    # The browser then writes the address in its own way, without the space.
    if not _wait(0.5, lambda: screen._value(view.bar) != text):
        raise RuntimeError("The browser did not open the address.")


def _open_new_tab(address: str, website: str) -> None:
    """Open an address in the usual way, and find out which tab it got, so that RT can go on there later."""
    global _opened
    _opened, known = None, None
    with contextlib.suppress(Exception):
        # The numbers of all tabs, and of windows whose tabs are unclear.
        views = [(window.handle, _look(window)) for window in _windows()]
        known = {n for handle, view in views for n in ([tab.id for tab in view.tabs] if view else [handle])}
    if not webbrowser.open(address):
        raise RuntimeError("Windows could not open the browser.")
    if known is None:
        return

    def opened() -> View | None:
        """Look for a tab in front that was not there before."""
        with contextlib.suppress(Exception):  # The browser may still be starting.
            view = _look(_windows()[0])
            if view and known.isdisjoint((view.window.handle, view.front.id)):
                return view
        return None

    # Without knowing the tab, RT opens the next address in a new tab too. It never guesses.
    if view := _wait(1.5, opened):
        _opened = view.front.id, website
        _to_front(view)


# ---------- Actions ----------

# Windows' numbers for the extra keys that some keyboards have, such as "back" and "reload". Browsers
# obey them without having the cursor. RT sends them to one window only.
_COMMANDS = {"back": 1, "forward": 2, "reload": 3, "new_tab": 29, "close_tab": 31}


def _command(view: View, name: str) -> None:
    """Send one of these commands to a browser window."""
    if not system._user32.PostMessageW(view.window.handle, 0x0319, view.window.handle, _COMMANDS[name] << 16):
        raise PermissionError("Windows did not allow it. The browser may be running as administrator.")


# SAFE, because each of these is undone in a moment, and a page that holds unsaved text can ask first.
@tool(Risk.SAFE)
def browser(
    action: Literal["back", "forward", "reload", "new_tab", "next_tab", "previous_tab"],
) -> str:
    """Go back, reload, or change the tab in the browser window used last."""
    view = _find()
    _to_front(view)
    if action in ("next_tab", "previous_tab"):
        if len(view.tabs) == 1:
            raise LookupError("There is only one tab.")
        step = 1 if action == "next_tab" else -1
        screen._use(view.tabs[(view.tabs.index(view.front) + step) % len(view.tabs)].element)
        return "Changed the tab."
    _command(view, action)
    if action in ("back", "forward"):
        # The browser does not say whether there was a page to go to, but the address tells.
        if _wait(1.0, lambda: (now := _address_known(view.window)) and now.address != view.address):
            return f"Went {action}."
        return f"The page has not changed so far. There may be nothing to go {action} to."
    return "Done."


# CHANGES, because a browser can bring a closed tab back, and a page that holds unsaved text can ask first.
@tool(Risk.CHANGES, aim=_find)
def close_tab(target: View) -> str:
    """Close only the tab in front in the browser window used last."""
    now = _look(target.window)
    if not now or (now.front.id, _website(now.address)) != (target.front.id, _website(target.address)):
        raise RuntimeError("The browser shows another tab now, so RT closed nothing.")
    _to_front(target)
    _command(target, "close_tab")

    def closed() -> bool:
        """Say whether the tab is gone."""
        try:
            now = _look(target.window)
        except comtypes.COMError:
            return True  # It was the last tab, so the window closed too.
        return not now or target.front.id not in [tab.id for tab in now.tabs]

    if _wait(1.0, closed):
        return "Closed the tab."
    return "The tab is still open. The page may be asking the user something."
