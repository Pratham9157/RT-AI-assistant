"""Tests for RT's own window. Windows is replaced, so nothing on the real screen moves."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from rt import __main__ as main
from rt import own_window
from rt.own_window import FULL, SMALL, OwnWindow
from rt.tools import system
from rt.tools.registry import TOOLS
from rt.tools.system import Window


class Screen:
    """Stands in for Windows: one screen at 150 %, with a taskbar and RT's window on it."""

    def __init__(self):
        """Open RT's window."""
        self.place, self.on_top, self.maximised, self.calls = (100, 50, 1200, 900), False, False, []

    def IsZoomed(self, handle):  # noqa: N802  (these names are chosen by Windows)
        """Say whether the window fills the screen."""
        return self.maximised

    def ShowWindow(self, handle, how):  # noqa: N802
        """Maximise or restore the window."""
        self.maximised = how == own_window.MAXIMISE

    ShowWindowAsync = ShowWindow

    def GetWindowRect(self, handle, rect):  # noqa: N802
        """Say where the window is."""
        x, y, width, height = self.place
        rect._obj.left, rect._obj.top, rect._obj.right, rect._obj.bottom = x, y, x + width, y + height

    def MonitorFromWindow(self, handle, which):  # noqa: N802
        """Name the only screen."""
        return 1

    def MonitorFromRect(self, area, which):  # noqa: N802
        """Name the only screen if a place is on it."""
        assert which == 0  # Otherwise Windows names the nearest screen, however far away.
        return int(area._obj.left < 2880 and area._obj.top < 1800)

    def GetMonitorInfoW(self, monitor, info):  # noqa: N802
        """Describe the screen: 2,880 x 1,800 with a taskbar of 72 at the bottom."""
        free = info._obj.free
        free.left, free.top, free.right, free.bottom = 0, 0, 2880, 1728

    def GetDpiForWindow(self, handle):  # noqa: N802
        """Return the number for 150 %."""
        return 144

    def SetWindowPos(self, handle, order, x, y, width, height, how):  # noqa: N802
        """Move the window. RT must never take the cursor away from the app the user is in."""
        assert how & own_window.KEEP_CURSOR
        self.on_top = order.value == 2**64 - 1  # This is -1 on a 64-bit PC.
        self.calls.append(self.on_top)
        if not how & 3:  # 3 means: keep the size and place.
            self.place = (x, y, width, height)


@pytest.fixture
def pc(monkeypatch):
    """Replace Windows. The other window belongs to another program and must never be touched."""
    here = Screen()
    monkeypatch.setattr(system, "_user32", here)
    windows = [Window(5, "Chat", "chat", False), Window(7, "RT", "python", False)]
    monkeypatch.setattr(system, "_windows", lambda: windows)
    monkeypatch.setattr(system, "is_rt", lambda window: window.handle == 7)
    here.windows = windows
    return here


def test_the_small_window_is_in_the_corner_and_on_top(pc):
    """It sits above the taskbar, and its size follows the scale of the screen."""
    window, before = OwnWindow(), pc.place
    window.resize(True)
    width, height = (round(length * 1.5) for length in SMALL)
    assert pc.place == (2880 - width - 24, 1728 - height - 24, width, height) and pc.on_top
    window.resize(False)
    assert pc.place == before and not pc.on_top


def test_a_maximised_window_is_maximised_again(pc):
    """Going small and back leaves everything as it was."""
    window, pc.maximised = OwnWindow(), True
    window.resize(True)
    assert not pc.maximised
    window.resize(True)  # The user dragged it bigger, and pressed the button again.
    window.resize(False)
    assert pc.maximised and pc.place == (100, 50, 1200, 900)


def test_the_window_does_not_return_to_an_unplugged_screen(pc):
    """The user could not see RT's questions there, or that it is listening."""
    window, pc.place = OwnWindow(), (6000, 50, 1200, 900)
    window.resize(True)
    window.resize(False)
    assert pc.place == (480, 264, FULL[0] * 1.5, FULL[1] * 1.5)


def test_a_window_made_small_by_hand_becomes_full(pc):
    """There is no earlier place then, so it goes to the middle and always fits the screen."""
    pc.place = (0, 0, 500, 500)
    OwnWindow().resize(False)
    x, y, width, height = pc.place
    assert (width, height) == (FULL[0] * 1.5, FULL[1] * 1.5) and x == 480 and y == 264
    pc.GetDpiForWindow = lambda handle: 288
    OwnWindow().resize(False)
    assert pc.place == (0, 0, 2880, 1728)


@pytest.mark.parametrize(("small", "orders"), [(False, [True, False]), (True, [True])])
def test_coming_forward_keeps_the_size_and_the_cursor(pc, small, orders):
    """A question must be seen. The small window stays on top afterwards, and the full one does not."""
    window = OwnWindow()
    if small:
        window.resize(True)
    pc.calls.clear()
    place = pc.place
    window.show()
    assert pc.calls == orders and pc.place == place


def test_the_ai_cannot_reach_the_window():
    """Otherwise a web page could ask RT to hide or cover something."""
    assert not [name for name, each in TOOLS.items() if each.run.__module__ == own_window.__name__]


@pytest.mark.parametrize("console", [True, False])
@pytest.mark.parametrize("problem", [SystemExit("The window is not built."), RuntimeError("deep trouble")])
def test_problems_are_visible_without_a_console(monkeypatch, tmp_path, capsys, console, problem):
    """RT started from an icon has nowhere to print, so a box says what happened."""
    boxes = []
    monkeypatch.setattr(main, "tell", boxes.append)
    monkeypatch.setattr(own_window, "LOG_FILE", tmp_path / "RT" / "rt.log")
    monkeypatch.setattr(main, "LOG_FILE", tmp_path / "RT" / "rt.log")

    def run():
        """Fail while starting."""
        own_window.explain_without_console()
        raise problem

    monkeypatch.setattr(main, "run", run)
    if not console:
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(SystemExit):
        main.main()
    if console:
        assert boxes == [] and not (tmp_path / "RT").exists()
        assert "deep trouble" in capsys.readouterr().err or isinstance(problem, SystemExit)
    elif isinstance(problem, SystemExit):
        assert boxes == ["The window is not built."]
    else:
        sys.stderr.close()
        assert "rt.log" in boxes[0] and "deep trouble" in (tmp_path / "RT" / "rt.log").read_text("utf-8")


@pytest.mark.parametrize("minimised", [True, False])
def test_a_second_click_on_the_icon_shows_the_running_rt(monkeypatch, minimised):
    """An error would be no help, because the user only wants to see RT."""
    done = []
    windows = SimpleNamespace(
        ShowWindowAsync=lambda window, how: done.append((window.value, how)),
        SetForegroundWindow=lambda window: done.append(window.value) or 1,
    )
    monkeypatch.setattr(system, "_user32", windows)
    # Other programs can have windows with the same title.
    others = [Window(3, "RT", "explorer", False), Window(4, "RT notes", "python", False)]
    monkeypatch.setattr(system, "_windows", lambda: [*others, Window(7, "RT", "pythonw", minimised)])
    monkeypatch.setattr(main, "is_first", lambda: False)
    monkeypatch.setattr(Path, "is_file", lambda self: True)  # The window may not be built here.
    monkeypatch.setattr(main, "Core", lambda *args: pytest.fail("A second RT started"))
    monkeypatch.setattr(sys, "argv", ["rt"])
    main.main()
    assert done == ([(7, own_window.RESTORE)] if minimised else []) + [7]


def test_a_second_rt_explains_itself_if_there_is_no_window(monkeypatch):
    """The first one may still be starting."""
    monkeypatch.setattr(system, "_windows", lambda: [Window(3, "RT", "explorer", False)])
    assert not own_window.show_first()
