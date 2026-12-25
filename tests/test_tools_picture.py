"""Tests for taking pictures. Windows itself is real here, but nothing of the user is ever captured.

Each test makes its own small windows far outside the screen. They have no button in the taskbar and
never take the cursor away from what the user is doing.
"""

import ctypes
from ctypes import wintypes

import clr
import pytest

from rt.tools import system
from rt.tools.system import Window

clr.AddReference("System.Drawing")
from System.Drawing import Bitmap  # noqa: E402  (exists only after the line above)
from System.IO import MemoryStream  # noqa: E402

AWAY = -20_000  # Far to the left of and above every screen.
# Windows' numbers for a plain box in one colour. The exact shades differ from PC to PC.
DARK, LIGHT = 4, 6
OWN_SCALE, NO_SCALE = -4, -1  # An app that follows Windows' scaling, and an old one that does not.

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateWindowExW.restype = wintypes.HWND
user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p


@pytest.fixture
def make():
    """Return a function that makes a window in one colour, and close all of them after the test."""
    made = []

    def box(colour, width, height, inside=None, x=AWAY, y=AWAY, scale=OWN_SCALE):
        """Make one window, or a box inside another window."""
        before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(scale))
        # A box inside is 0x50000000. A window of its own has no frame (0x80000000), no button in the
        # taskbar (0x80), and never gets the cursor (0x08000000).
        style, more = (0x50000000, 0) if inside else (0x80000000, 0x08000080)
        handle = user32.CreateWindowExW(
            more, "STATIC", "RT test", style | colour, x, y, width, height,
            wintypes.HWND(inside), None, None, None,
        )  # fmt: skip
        assert handle, ctypes.WinError(ctypes.get_last_error())
        if not inside:
            made.append(handle)
        user32.ShowWindow(wintypes.HWND(handle), 4)  # 4 shows it without giving it the cursor.
        user32.UpdateWindow(wintypes.HWND(handle))  # Paint now. An ordinary app does this by itself.
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))
        return handle

    yield box
    for handle in made:
        user32.DestroyWindow(wintypes.HWND(handle))


def take(handle):
    """Take a picture. Return its size, and the brightness in its four corners."""
    data = system.window_picture(Window(handle, "RT test", "python", False))
    assert data[:3] == b"\xff\xd8\xff"  # Every JPEG starts with this.
    with MemoryStream(data) as stream, Bitmap(stream) as picture:
        right, bottom = picture.Width - 4, picture.Height - 4
        corners = [picture.GetPixel(x, y).G for x, y in ((3, 3), (right, 3), (3, bottom), (right, bottom))]
        return (picture.Width, picture.Height), corners


@pytest.mark.parametrize("scale", [OWN_SCALE, NO_SCALE])
def test_the_whole_window_is_in_the_picture(make, scale):
    """With scaling, a wrong size would cut the picture off or leave an empty edge."""
    window = make(LIGHT, 300, 200, scale=scale)
    make(DARK, 20, 20, inside=window, x=280, y=180, scale=scale)
    size, (*others, last) = take(window)
    assert size == (300, 200) and min(others) > 200 and last < 200


def test_what_lies_in_front_is_not_in_the_picture(make):
    """Another window, such as RT's own small one, could show something private."""
    window = make(LIGHT, 300, 200)
    front = make(DARK, 300, 200)
    # Always on top (-1), without moving it, changing its size, or giving it the cursor (0x13).
    user32.SetWindowPos(wintypes.HWND(front), wintypes.HWND(-1), 0, 0, 0, 0, 0x13)
    assert min(take(window)[1]) > 200 > max(take(front)[1])


@pytest.mark.parametrize(
    ("size", "expected"), [((3200, 1000), (1600, 500)), ((800, 2000), (640, 1600)), ((3300, 1), (1600, 1))]
)
def test_a_large_picture_is_made_smaller(make, size, expected):
    """Large pictures cost a lot of AI quota."""
    window = make(LIGHT, *size)
    data = system.window_picture(Window(window, "RT test", "python", False))
    with MemoryStream(data) as stream, Bitmap(stream) as picture:
        assert (picture.Width, picture.Height) == expected


def test_a_window_that_forbids_pictures_is_respected(make):
    """Windows gives a black picture then. RT says so instead of asking an AI about it."""
    window = make(LIGHT, 300, 200)
    assert user32.SetWindowDisplayAffinity(wintypes.HWND(window), 1)
    with pytest.raises(RuntimeError, match="black"):
        take(window)


def test_problems_are_errors(make):
    """A window without a size or that is gone cannot give a picture."""
    empty = make(LIGHT, 0, 0)
    for handle in (empty, 0x7FFFFFF0):
        with pytest.raises(RuntimeError, match="picture"):
            take(handle)


def test_nothing_stays_open_in_windows(make, monkeypatch):
    """Windows gives a program 10,000 drawing objects. Losing a few per picture would stop RT one day."""
    ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE

    def count():
        """Count the drawing objects that this program holds."""
        return user32.GetGuiResources(wintypes.HANDLE(ctypes.windll.kernel32.GetCurrentProcess()), 0)

    window = make(LIGHT, 300, 200)
    take(window)  # The first picture loads a few things that stay.
    before = count()
    for _ in range(20):
        take(window)
    monkeypatch.setattr(system._user32, "PrintWindow", lambda *args: 0)
    for _ in range(20):
        with pytest.raises(RuntimeError, match="picture"):
            take(window)
    assert count() <= before + 2


def test_a_screenshot_is_saved(tmp_path, monkeypatch):
    """The place is outside the screen, so the picture is empty and shows nothing of the user."""
    monkeypatch.setattr(system._user32, "GetSystemMetrics", {76: AWAY, 77: AWAY, 78: 64, 79: 48}.get)
    file = tmp_path / "ગુજરાતી.png"
    system._save_screen(file)
    with Bitmap(str(file)) as picture:
        assert (picture.Width, picture.Height) == (64, 48)
