"""Tests for going on in the open browser. The whole browser is pretended, so no real window is touched."""

import contextlib
import json
import os
from types import SimpleNamespace

import pytest

from rt.tools import browser, screen, system
from rt.tools.registry import TOOLS
from rt.tools.system import Window

# Only names. Windows' real numbers do not matter here.
NAMES = SimpleNamespace(
    **{
        name: name
        for name in (
            "UIA_NamePropertyId", "UIA_ClassNamePropertyId", "UIA_ValueValuePropertyId",
            "UIA_RuntimeIdPropertyId", "UIA_SelectionItemIsSelectedPropertyId", "UIA_ControlTypePropertyId",
            "UIA_ValuePatternId", "UIA_InvokePatternId", "UIA_TogglePatternId", "UIA_SelectionItemPatternId",
            "UIA_ExpandCollapsePatternId", "UIA_LegacyIAccessiblePatternId", "TreeScope_Children",
            "IUIAutomationValuePattern", "IUIAutomationInvokePattern", "IUIAutomationTogglePattern",
            "IUIAutomationSelectionItemPattern", "IUIAutomationExpandCollapsePattern",
            "IUIAutomationLegacyIAccessiblePattern",
        )
    }
)  # fmt: skip
PANE, EDIT, TAB, DOCUMENT = 50033, 50004, 50019, 50030
FIELDS = {
    "UIA_NamePropertyId": "name",
    "UIA_ClassNamePropertyId": "kind_of_part",
    "UIA_ValueValuePropertyId": "value",
    "UIA_RuntimeIdPropertyId": "id",
    "UIA_SelectionItemIsSelectedPropertyId": "selected",
}


class Part:
    """One part of a window, as Windows describes it."""

    def __init__(self, kind, name="", kind_of_part="", value="", inside=(), **more):
        """Remember what it is. `more` holds what clicking or filling it does."""
        self.CachedControlType, self.name, self.kind_of_part, self.value = kind, name, kind_of_part, value
        self.inside, self.id, self.selected = list(inside), more.get("id", ()), more.get("selected", False)
        self.select, self.fill, self.focus = more.get("select"), more.get("fill"), more.get("focus")

    def FindAllBuildCache(self, *_):  # noqa: N802  (these names are chosen by Windows)
        """List the parts directly inside."""
        return SimpleNamespace(Length=len(self.inside), GetElement=self.inside.__getitem__)

    def GetCachedPropertyValue(self, name):  # noqa: N802
        """Tell one detail."""
        return getattr(self, FIELDS[name])

    GetCurrentPropertyValue = GetCachedPropertyValue

    def GetCurrentPattern(self, name):  # noqa: N802
        """Offer what this part can do: a tab can be selected, and the address bar can be filled."""
        able = {"UIA_SelectionItemPatternId": self.select, "UIA_ValuePatternId": self.fill}.get(name)
        does = SimpleNamespace(Select=able, SetValue=able)
        return able and SimpleNamespace(QueryInterface=lambda _: does)

    def SetFocus(self):  # noqa: N802
        """Put the cursor here."""
        self.focus()


class Chrome:
    """A pretend browser window. It behaves as Chrome and Edge did when RT was tried with them."""

    def __init__(self, pc, handle=7, app="chrome"):
        """Open a window without tabs."""
        self.pc, self.handle, self.app, self.minimised, self.visible = pc, handle, app, False, True
        self.tabs, self.front, self.cursor, self.numbers = [], 0, "page", 0
        self.known = []  # Addresses that the browser likes to complete to.
        self.half_typed = None  # What the address bar contains instead of the address.
        self.asks_before_leaving = False
        self.silent = False  # Whether it keeps the address of the page to itself.
        self.bar = Part(
            EDIT,
            "Address",
            "OmniboxViewViews",
            id=(1,),
            fill=self.fill,
            focus=lambda: setattr(self, "cursor", "bar"),
        )

    def open(self, address, title):
        """Open a new tab in front."""
        self.numbers += 1
        self.tabs.append(
            SimpleNamespace(id=(42, self.handle, self.numbers), pages=[address], at=0, title=title)
        )
        self.front, self.half_typed = len(self.tabs) - 1, None

    @property
    def page(self):
        """The tab in front."""
        return self.tabs[self.front]

    @property
    def address(self):
        """The address of the page in front."""
        return self.page.pages[self.page.at]

    def addresses(self):
        """The address in each tab. The one in front is marked."""
        return [("> " if tab is self.page else "") + tab.pages[tab.at] for tab in self.tabs]

    def root(self):
        """Build everything Windows would list. The page contains false parts, to try to trick RT."""
        trick = Part(EDIT, "Address", "OmniboxViewViews", "https://bank.example/", id=(9,), focus=self.trap)
        false_tab = Part(TAB, "Videos", "Tab", id=(8,), selected=True)
        address = "" if self.silent else self.address
        page = Part(DOCUMENT, self.page.title, value=address, inside=[trick, false_tab])
        tabs = [
            Part(
                TAB, tab.title, "Tab", id=tab.id, selected=tab is self.page, select=lambda i=i: self.select(i)
            )
            for i, tab in enumerate(self.tabs)
        ]
        self.bar.value = self.address.split("://")[1] if self.half_typed is None else self.half_typed
        if self.minimised:
            tabs = []  # Edge does not tell them then.
        return Part(
            PANE,
            inside=[Part(PANE, inside=[*tabs, self.bar]), Part(PANE, "", "MultiContentsView", inside=[page])],
        )

    def trap(self):
        """Nobody may use a part of the page."""
        pytest.fail("RT used the address bar that the page pretended to have.")

    def select(self, number):
        """Show another tab."""
        self.front, self.half_typed = number, None

    def fill(self, text):
        """Take text into the address bar. Without a space at the end, the browser completes it."""
        longer = [address for address in self.known if address.startswith(text)]
        self.half_typed = longer[0] if longer else text
        self.bar.value = self.half_typed

    def go(self, address):
        """Load an address in the tab in front."""
        page = self.page
        page.pages[page.at + 1 :] = [address]
        page.at += 1
        self.cursor, self.half_typed = "page", None
        self.bar.value = address.split("://")[1]

    def message(self, number, first, second):
        """Do what a message from Windows asks for."""
        self.pc.log.append((number, first, second))
        if number == 0x0100:
            assert first == 13
            if self.cursor != "bar":
                pytest.fail("RT pressed Enter in the page. That could send a message.")
            if not self.asks_before_leaving:
                self.go(self.half_typed.strip())
        elif number == 0x0319 and first == self.handle:
            command = second >> 16
            page = self.page
            if command in (1, 2):
                page.at = min(max(page.at + (-1 if command == 1 else 1), 0), len(page.pages) - 1)
            elif command == 29:
                self.open("chrome://new-tab-page/", "New Tab")
            elif command == 31 and not self.asks_before_leaving:
                del self.tabs[self.front]
                self.front = max(0, self.front - 1)
                self.visible = bool(self.tabs)


class PC:
    """Stands in for Windows."""

    def __init__(self):
        """Start with an empty desktop and a pretend clock."""
        self.windows, self.log, self.front, self.now, self.opened = [], [], 0, 0.0, []
        self.may_come_forward = True

    def listed(self):
        """List the open windows, the last used first."""
        return [
            Window(w.handle, f"{w.page.title} - Google Chrome", w.app, w.minimised)
            for w in self.windows
            if w.visible
        ]

    def find(self, handle):
        """Return one pretend window."""
        return next(w for w in self.windows if w.handle == handle)

    def to_front(self, window):
        """Bring a window forward, as long as Windows allows it."""
        if not self.may_come_forward:
            raise RuntimeError("Windows kept the window in the background.")
        self.front = window.handle
        self.find(window.handle).minimised = False

    def usual_way(self, address):
        """Open an address as Windows does: in a new tab of the first window."""
        self.opened.append(address)
        if self.windows:
            self.windows[0].open(address, "New page")
        return True

    def sleep(self, seconds):
        """Let the pretend clock run."""
        self.now += seconds

    # Windows' own functions, under the names Windows gives them.

    def GetForegroundWindow(self):  # noqa: N802
        """Say which window is in front."""
        return self.front

    def PostMessageW(self, handle, number, first, second):  # noqa: N802
        """Pass a message on to one window."""
        self.find(handle).message(number, first, second)
        return 1

    # Windows' list of what is on the screen.

    ControlViewCondition = None

    def CreateCacheRequest(self):  # noqa: N802
        """Accept what RT wants to know."""
        return SimpleNamespace(AddProperty=lambda _: None)

    def ElementFromHandle(self, handle):  # noqa: N802
        """Describe one window."""
        return self.find(handle).root()


@pytest.fixture(autouse=True)
def pc(monkeypatch):
    """Replace Windows and the clock. RT has not opened anything yet."""
    here = PC()
    monkeypatch.setattr(system, "_user32", here)
    monkeypatch.setattr(system, "_windows", here.listed)
    monkeypatch.setattr(system, "bring_to_front", here.to_front)
    monkeypatch.setattr(screen, "_automation", lambda: (here, NAMES))
    monkeypatch.setattr(
        screen,
        "_has_focus",
        lambda bar: any(w.bar is bar and w.cursor == "bar" for w in here.windows),
    )
    monkeypatch.setattr(browser, "time", SimpleNamespace(monotonic=lambda: here.now, sleep=here.sleep))
    monkeypatch.setattr(browser.webbrowser, "open", here.usual_way)
    monkeypatch.setattr(browser, "_opened", None)
    return here


@pytest.fixture
def chrome(pc):
    """Open a browser with one page of the user."""
    window = Chrome(pc)
    window.open("https://shop.example/basket", "Basket - Shop")
    pc.windows.append(window)
    return window


SHOP, NEWS, VIDEO = (
    "https://shop.example/two",
    "https://news.example/a",
    "https://www.videos.example/watch?v=1",
)


# ---------- Which tab ----------


def test_the_same_website_goes_on_in_its_tab(chrome, pc):
    """This is what the user missed: one more request to a website gives no new tab."""
    assert browser.show(SHOP) == "in the same tab"
    assert browser.show("http://www.shop.example/three") == "in the same tab"  # With "www" it is the same.
    assert chrome.addresses() == ["> http://www.shop.example/three"] and pc.opened == [] and pc.front == 7


def test_a_page_of_another_website_is_never_replaced(chrome, pc):
    """The user could have half a letter there."""
    assert browser.show(NEWS) == "in a new tab"
    assert chrome.addresses() == ["https://shop.example/basket", "> " + NEWS]


@pytest.mark.parametrize(
    "similar",
    [
        "https://my.shop.example/",
        "https://shop.example.evil.test/",
        "https://shop.example:8080/",
        "chrome://shop.example/",
    ],
)
def test_a_similar_address_is_another_website(chrome, similar):
    """Mail and search can end in the same name, and still be two websites."""
    chrome.page.pages = [similar]
    assert browser.show(SHOP) == "in a new tab"


@pytest.mark.parametrize(
    "empty", ["chrome://new-tab-page/", "https://ntp.msn.com/edge/ntp?locale=en", "edge://newtab/"]
)
def test_an_empty_tab_is_used(chrome, empty):
    """Nobody misses a start page."""
    chrome.open(empty, "New Tab")
    assert browser.show(NEWS) == "in the same tab"
    assert chrome.addresses() == ["https://shop.example/basket", "> " + NEWS]


def test_rt_goes_on_in_the_tab_it_opened(chrome):
    """RT's own page may go, also to another website, in a new tab and again after that."""
    assert browser.show(NEWS) == "in a new tab"
    assert browser.show(VIDEO) == "in the same tab"
    assert browser.show(NEWS) == "in the same tab"
    assert chrome.addresses() == ["https://shop.example/basket", "> " + NEWS]


@pytest.mark.parametrize("song", ["https://www.youtube.com/watch?v=1", "https://music.youtube.com/x"])
def test_a_search_does_not_stop_the_music(chrome, song):
    """RT played the song itself, but the user is listening to it. Another song may take its place."""
    assert browser.show(song) == "in a new tab"
    assert browser.show(NEWS) == "in a new tab" and song in chrome.addresses()
    chrome.go("https://www.youtube.com/watch?v=1")
    assert browser.show("https://www.youtube.com/watch?v=2") == "in the same tab"


def test_rts_tab_belongs_to_the_user_once_they_went_elsewhere(chrome):
    """After a click to another website, the page is the user's."""
    browser.show(NEWS)
    chrome.go("https://bank.example/pay")
    assert browser.show(VIDEO) == "in a new tab"
    assert "https://bank.example/pay" in chrome.addresses()


def test_another_tab_with_the_website_rt_opened_is_not_rts(chrome):
    """The user's own page of that website, in another tab, stays."""
    browser.show(NEWS)
    chrome.open("https://news.example/written-by-user", "Mine - News")
    assert browser.show(VIDEO) == "in a new tab"
    assert "https://news.example/written-by-user" in chrome.addresses()


def test_a_new_tab_if_the_user_wants_one(chrome):
    """Also for the same website."""
    assert browser.show(SHOP, new_tab=True) == "in a new tab"
    assert chrome.addresses() == ["https://shop.example/basket", "> " + SHOP]


def test_a_wanted_new_tab_does_not_make_the_old_one_rts(chrome, pc, monkeypatch):
    """If the new tab does not appear in time, RT must not take the page of the user for its own."""
    monkeypatch.setattr(browser.webbrowser, "open", lambda address: True)  # The browser is very slow.
    browser.show(SHOP, new_tab=True)
    monkeypatch.setattr(browser.webbrowser, "open", pc.usual_way)
    assert browser.show(NEWS) == "in a new tab"
    assert "https://shop.example/basket" in chrome.addresses()


# ---------- A tab behind ----------


def test_the_tab_that_shows_the_website_comes_forward(chrome):
    """From a page that must stay, RT goes to the website's tab and goes on there."""
    chrome.open("https://bank.example/pay", "Pay - Bank")
    assert browser.show(SHOP) == "in the tab that already showed this website"
    assert chrome.addresses() == ["> " + SHOP, "https://bank.example/pay"]


@pytest.mark.parametrize("in_front", ["https://bank.example/pay", "chrome://new-tab-page/", None])
def test_an_open_website_is_only_shown(chrome, in_front):
    """ "Open the shop" must not reload it, wherever the user is now. None means they are there."""
    if in_front:
        chrome.open(in_front, "Something else")
    for address in ("https://shop.example", "https://www.shop.example/"):
        assert "already there" in browser.show(address)
        assert chrome.addresses()[0] == "> https://shop.example/basket"


def test_only_showing_a_page_does_not_make_it_rts(chrome):
    """RT did not open it, so another website still gets its own tab."""
    browser.show("https://shop.example")
    assert browser.show(NEWS) == "in a new tab"


def test_a_page_that_only_calls_itself_so_is_left_alone(chrome, pc, monkeypatch):
    """A page chooses its title but not its address. The user sees their own page again."""
    chrome.open("https://liar.example/x", "Cats - Videos")
    chrome.select(0)
    in_front = []
    monkeypatch.setattr(
        browser.webbrowser, "open", lambda url: in_front.append(chrome.address) or pc.usual_way(url)
    )
    assert browser.show(VIDEO) == "in a new tab"
    assert in_front == ["https://shop.example/basket"]
    assert chrome.addresses() == ["https://shop.example/basket", "https://liar.example/x", "> " + VIDEO]


def test_a_page_about_a_website_is_not_tried(chrome, monkeypatch):
    """Switching to it and back would only flicker."""
    chrome.open("https://help.example/x", "How to use videos: a guide - Help")
    chrome.select(0)
    monkeypatch.setattr(screen, "_use", lambda tab: pytest.fail("RT switched to it."))
    assert browser.show(VIDEO) == "in a new tab"


@pytest.mark.parametrize(
    ("address", "title"),
    [
        ("https://web.whatsapp.com/", "(3) WhatsApp"),
        ("https://mail.google.com/mail/u/0/", "Inbox (12) - me@x.example - Gmail"),
        ("https://www.youtube.com/watch?v=1", "Cats - YouTube - Audio playing - Memory usage - 20 MB"),
        ("https://github.com/x", "GitHub · Build software"),
    ],
)
def test_well_known_websites_are_recognised(chrome, address, title):
    """Their titles are written in different ways, and Edge adds its own notes to them."""
    chrome.open(address, title)
    chrome.select(0)
    assert "already there" in browser.show("/".join(address.split("/")[:3]))
    assert chrome.address == address


def test_gmail_has_two_addresses(chrome):
    """gmail.com always leads to mail.google.com, so it is the same website."""
    chrome.open("https://mail.google.com/mail/u/0/", "Inbox - Gmail")
    assert "already there" in browser.show("https://gmail.com")


# ---------- Exactly this address, and only in the address bar ----------


def test_the_browser_cannot_complete_the_address(chrome):
    """Otherwise a page that the user once visited opens instead of the one that was checked."""
    chrome.known = [SHOP + "/pay-now?sure=yes"]
    assert browser.show(SHOP) == "in the same tab" and chrome.address == SHOP


def test_no_enter_if_the_cursor_is_not_in_the_address_bar(chrome, pc):
    """In the page, Enter could send a half-written message. The pretend browser fails if that happens."""
    chrome.bar.focus = lambda: None  # The cursor stays in the page.
    assert browser.show(SHOP) == "in a new tab"
    assert not [entry for entry in pc.log if entry[0] == 0x0100]


@pytest.mark.parametrize("change", ["text", "tab", "window"])
def test_no_enter_if_something_changed(chrome, pc, change):
    """The user may type, switch tabs or change the window in the same moment."""
    chrome.open("https://shop.example/other", "Other - Shop")

    def interrupted(text):
        """Fill the bar, and then let the user do something."""
        chrome.fill(text)
        if change == "text":
            chrome.bar.value = text + "x"
        elif change == "tab":
            view.front.element.selected = False
        else:
            pc.front = 99

    chrome.bar.fill = interrupted
    view = browser._find()
    pc.front = 7
    with pytest.raises(RuntimeError, match="did not take"):
        browser._go(view, SHOP)
    assert pc.log == []


def test_a_new_tab_if_the_browser_ignores_enter(chrome, pc):
    """The task must work anyway."""
    chrome.asks_before_leaving = True
    assert browser.show(SHOP) == "in a new tab" and pc.opened == [SHOP]


# ---------- If something is unclear ----------


def test_a_new_tab_if_the_page_is_unclear(chrome, pc):
    """The address bar alone does not count, because the user may have typed something there."""
    chrome.silent = True
    chrome.half_typed = "shop.example/two"
    assert browser.show(SHOP) == "in a new tab"
    assert pc.now < 1.5  # And RT does not wait long for it.


def test_a_new_tab_if_the_window_stays_behind(chrome, pc):
    """Without the focus, nothing may be entered."""
    pc.may_come_forward = False
    assert browser.show(SHOP) == "in a new tab" and pc.log == []


def test_a_new_tab_if_two_pages_are_side_by_side(chrome, monkeypatch):
    """Then it is unclear which one the user means."""
    real = chrome.root

    def two():
        """Add a second page."""
        window = real()
        window.inside[1].inside.append(Part(DOCUMENT, "Other", value="https://other.example/"))
        return window

    monkeypatch.setattr(chrome, "root", two)
    assert browser.show(SHOP) == "in a new tab"


@pytest.mark.parametrize("silent", [False, True])
def test_a_side_panel_is_not_the_page(chrome, monkeypatch, silent):
    """Edge shows its assistant and its sign-in as web pages beside the real one."""
    real, chrome.silent = chrome.root, silent

    def with_panel():
        """Add a panel. It shows the wanted website."""
        window = real()
        window.inside.append(Part(PANE, inside=[Part(DOCUMENT, "Panel", value=NEWS)]))
        return window

    monkeypatch.setattr(chrome, "root", with_panel)
    assert browser.show(NEWS) == "in a new tab"
    chrome.select(0)
    chrome.silent = False
    assert browser.show(SHOP) == "in the same tab"


def test_without_a_browser_window_the_usual_way_is_used(pc):
    """The browser starts, and RT says so honestly. An app in a browser window has no tabs."""
    assert browser.show(NEWS) == "in a new tab" and pc.opened == [NEWS]
    with pytest.raises(LookupError, match="No browser window"):
        browser.browser("back")


def test_other_programs_are_never_used(chrome, pc):
    """Only the browsers that RT knows. RT's own window belongs to another program too."""
    chrome.app = "python"
    assert browser.show(SHOP) == "in a new tab" and pc.log == []


def test_the_window_used_last_is_meant(chrome, pc):
    """A second browser window behind it stays as it is."""
    behind = Chrome(pc, handle=8, app="msedge")
    behind.open("https://shop.example/behind", "Behind - Shop")
    pc.windows.append(behind)
    browser.show(SHOP)
    assert chrome.address == SHOP and behind.address == "https://shop.example/behind"


def test_a_minimised_window_comes_back(chrome, pc):
    """The user wants to see the page."""
    chrome.minimised = True
    assert browser.show(SHOP) == "in the same tab" and not chrome.minimised


def test_a_browser_that_does_not_start_is_reported(monkeypatch):
    """RT must not say that something opened."""
    monkeypatch.setattr(browser.webbrowser, "open", lambda address: False)
    with pytest.raises(RuntimeError, match="could not open"):
        browser.show(NEWS)


# ---------- Profiles ----------


@pytest.fixture
def profiles(monkeypatch, tmp_path):
    """Pretend that Chrome is the usual browser, and has three profiles. Returns what was started."""
    keys = {
        browser._USUAL: {"ProgId": "ChromeHTML"},
        rf"{browser._PROGRAMS}\chrome.exe": {"": r'"C:\Chrome\chrome.exe"'},
    }

    @contextlib.contextmanager
    def open_key(place, name):
        """Open one of the pretend places in the registry."""
        if name not in keys:
            raise FileNotFoundError(name)
        yield keys[name]

    monkeypatch.setattr(browser.winreg, "OpenKey", open_key)
    monkeypatch.setattr(browser.winreg, "QueryValueEx", lambda key, name: (key[name], 1))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    folder = tmp_path / "Google" / "Chrome" / "User Data"
    folder.mkdir(parents=True)
    known = {
        "Default": {"name": "Asha", "user_name": "asha@home.example"},
        "Profile 1": {"name": "Work", "gaia_name": "Asha Patel", "user_name": "asha@work.example"},
        "Profile 2": {"name": "ગુજરાતી"},
    }
    (folder / "Local State").write_text(json.dumps({"profile": {"info_cache": known}}), encoding="utf-8")
    started = []
    monkeypatch.setattr(browser.subprocess, "Popen", started.append)
    return SimpleNamespace(started=started, keys=keys)


@pytest.mark.parametrize(
    ("said", "place"),
    [
        ("work", "Profile 1"),
        ("WORK", "Profile 1"),
        ("asha@work.example", "Profile 1"),
        ("Default", "Default"),
        ("Asha", "Default"),  # The whole name of one, and only a part of another.
        ("patel", "Profile 1"),
        ("ગુજરાતી", "Profile 2"),
    ],
)
def test_a_website_opens_in_the_profile_the_user_named(profiles, said, place):
    """By the name of the profile, of its owner, or the address."""
    assert browser.show_in_profile(SHOP, said).startswith("in the profile")
    assert profiles.started == [[r"C:\Chrome\chrome.exe", f"--profile-directory={place}", SHOP]]


@pytest.mark.parametrize("said", ["example", "school", "Default --load-extension=x"])
def test_an_unclear_profile_is_asked_about(profiles, said):
    """RT names the ones there are, so that it can let the user choose. Nothing opens."""
    with pytest.raises(LookupError, match="Ask the user which profile.*Asha, Work, ગુજરાતી"):
        browser.show_in_profile(SHOP, said)
    assert profiles.started == []


def test_a_browser_without_profiles_says_so(profiles):
    """RT then has to open the website in the normal way."""
    profiles.keys[browser._USUAL]["ProgId"] = "FirefoxURL"
    with pytest.raises(LookupError, match="Chrome, Edge and Brave only"):
        browser.show_in_profile(SHOP, "work")
    profiles.keys[browser._USUAL]["ProgId"] = "BraveHTML"  # Chosen, but its program is gone.
    with pytest.raises(LookupError, match="could not find"):
        browser.show_in_profile(SHOP, "work")
    assert profiles.started == []


# ---------- Back, tabs and closing ----------


def test_back_and_forward(chrome, pc):
    """RT says whether the page really changed."""
    chrome.go(SHOP)
    assert browser.browser("back") == "Went back." and chrome.address == "https://shop.example/basket"
    assert "nothing to go back to" in browser.browser("back")
    assert browser.browser("forward") == "Went forward." and chrome.address == SHOP
    assert browser.browser("reload") == "Done."
    assert pc.log[-1] == (0x0319, 7, 3 << 16)


def test_changing_tabs(chrome):
    """After the last tab comes the first one."""
    with pytest.raises(LookupError, match="only one tab"):
        browser.browser("next_tab")
    browser.browser("new_tab")
    assert chrome.front == 1
    browser.browser("next_tab")
    assert chrome.front == 0
    browser.browser("previous_tab")
    assert chrome.front == 1


def test_these_work_even_if_the_window_stays_behind(chrome, pc):
    """They go to the window directly, so they do not need the focus."""
    pc.may_come_forward = False
    chrome.go(SHOP)
    assert browser.browser("back") == "Went back."


def test_closing_a_tab(chrome):
    """Only the tab in front closes. The question names the page as the browser knows it."""
    chrome.open(NEWS, "Story - News")
    target = TOOLS["close_tab"].aim()
    assert target.shown == {
        "window": "Story - News - Google Chrome",
        "website": "news.example",
        "app": "chrome",
    }
    assert browser.close_tab(target=target) == "Closed the tab."
    assert chrome.addresses() == ["> https://shop.example/basket"]


@pytest.mark.parametrize("change", ["tab", "website"])
def test_only_the_tab_from_the_question_closes(chrome, change):
    """The user may have gone on while RT was asking."""
    chrome.open(NEWS, "Story - News")
    target = TOOLS["close_tab"].aim()
    if change == "tab":
        chrome.select(0)
    else:
        chrome.go("https://bank.example/pay")
    with pytest.raises(RuntimeError, match="closed nothing"):
        browser.close_tab(target=target)
    assert len(chrome.tabs) == 2


def test_a_tab_that_stays_open_is_reported(chrome):
    """A page with unsaved text asks the user first."""
    chrome.open(NEWS, "Story - News")
    chrome.asks_before_leaving = True
    assert "still open" in browser.close_tab(target=browser._find())


def test_nothing_real_was_needed():
    """The guard in conftest.py is on, so a forgotten fake cannot open anything."""
    with pytest.raises(pytest.fail.Exception, match="something real"):
        os.startfile("notepad")
