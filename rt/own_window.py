"""RT's own window: bringing it forward, making it small, and showing problems without a console.

Why this is not in rt/tools/system.py: everything there can be requested by the AI. RT's own window
is only for the user and for RT itself, so the AI must have no way to reach this file.
"""

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path

from rt.tools import system

TITLE = "RT"
SMALL = (380, 440)  # The size of the small window, before Windows' scaling.
FULL = (1280, 800)
MARGIN = 16  # Space between the small window and the edges of the screen.
# Windows' numbers.
ON_TOP, NOT_ON_TOP = -1, -2  # Above all other windows, and ordinary again.
MAXIMISE, RESTORE = 3, 9
KEEP_CURSOR = 0x10  # The cursor stays in the app that the user is working in.
# Errors go here when RT was started from an icon, because then there is no console to read them in.
LOG_FILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RT" / "rt.log"


class _Screen(ctypes.Structure):
    """What Windows tells about one screen."""

    _fields_ = [
        ("size", wintypes.DWORD),
        ("whole", wintypes.RECT),
        ("free", wintypes.RECT),  # Without the taskbar.
        ("flags", wintypes.DWORD),
    ]


class OwnWindow:
    """Moves RT's window. Every method can be called from any thread except the window's own."""

    def __init__(self) -> None:
        """Start with an ordinary window."""
        self._small = False
        # Where the full window was (x, y, width, height), and whether it was maximised.
        self._full: tuple[tuple[int, int, int, int], bool] | None = None

    def show(self) -> None:
        """Put the window above all others, so the user sees a question or that RT is listening."""
        for window in filter(system.is_rt, system._windows()):
            if window.minimised:
                system._user32.ShowWindowAsync(window.handle, RESTORE)
            # Above all others for a moment, and then ordinary again. Windows allows this even when
            # the user is busy in another app. 0x4003 means: keep the size and place, and do not wait.
            for order in (ON_TOP,) if self._small else (ON_TOP, NOT_ON_TOP):
                self._place(wintypes.HWND(window.handle), order, (0, 0, 0, 0), 0x4003 | KEEP_CURSOR)

    def resize(self, small: bool) -> None:
        """Make the window small, in a corner and always on top, or full again."""
        for window in filter(system.is_rt, system._windows()):
            handle = wintypes.HWND(window.handle)
            if small:
                self._make_small(handle)
            else:
                self._make_full(handle)
            self._small = small

    def _make_small(self, handle: wintypes.HWND) -> None:
        """Put the small window in the lower right corner of the screen it is on."""
        user32 = system._user32
        if not self._small:  # Remember the place of the full window.
            maximised = bool(user32.IsZoomed(handle))
            if maximised:
                user32.ShowWindow(handle, RESTORE)
            before = wintypes.RECT()
            user32.GetWindowRect(handle, ctypes.byref(before))
            self._full = (
                (before.left, before.top, before.right - before.left, before.bottom - before.top),
                maximised,
            )
        free, (width, height, margin) = self._screen(handle, *SMALL, MARGIN)
        place = (free.right - width - margin, free.bottom - height - margin, width, height)
        self._place(handle, ON_TOP, place, KEEP_CURSOR)

    def _make_full(self, handle: wintypes.HWND) -> None:
        """Go back to the earlier place. Without one, for example after resizing by hand, use the middle."""
        place, maximised = self._full if self._small and self._full else (None, False)
        if not place or not self._is_visible(place):
            free, (width, height) = self._screen(handle, *FULL)
            width, height = min(width, free.right - free.left), min(height, free.bottom - free.top)
            x, y = (free.left + free.right - width) // 2, (free.top + free.bottom - height) // 2
            place = (x, y, width, height)
        self._place(handle, NOT_ON_TOP, place, KEEP_CURSOR)
        if maximised:
            system._user32.ShowWindow(handle, MAXIMISE)

    @staticmethod
    def _is_visible(place: tuple[int, int, int, int]) -> bool:
        """Say whether a place is on a screen. The user may have unplugged the one it was on."""
        x, y, width, height = place
        area = wintypes.RECT(x, y, x + width, y + height)
        return bool(system._user32.MonitorFromRect(ctypes.byref(area), 0))  # 0: do not take the nearest.

    @staticmethod
    def _screen(handle: wintypes.HWND, *lengths: int) -> tuple[wintypes.RECT, list[int]]:
        """Return the free part of the window's screen, and some lengths in that screen's scale."""
        screen = _Screen(size=ctypes.sizeof(_Screen))
        nearest = wintypes.HMONITOR(system._user32.MonitorFromWindow(handle, 2))  # 2: the nearest one.
        system._user32.GetMonitorInfoW(nearest, ctypes.byref(screen))
        scale = system._user32.GetDpiForWindow(handle) / 96  # 96 is Windows' number for 100 %.
        return screen.free, [round(length * scale) for length in lengths]

    @staticmethod
    def _place(handle: wintypes.HWND, order: int, place: tuple[int, int, int, int], how: int) -> None:
        """Move a window. HWND makes sure that Windows reads -1 correctly on 64-bit PCs."""
        system._user32.SetWindowPos(handle, wintypes.HWND(order), *place, how)


def show_first() -> bool:
    """Bring the window of an RT that already runs forward. Returns False if there is none.

    This is for a second click on RT's icon. Windows lets a program that was just clicked do this.
    """
    # Not by title alone: Windows Explorer has hundreds of hidden windows that are also called "RT".
    running = [each for each in system._windows() if each.title == TITLE and each.app.startswith("python")]
    if not running:
        return False
    window = wintypes.HWND(running[0].handle)
    if running[0].minimised:
        system._user32.ShowWindowAsync(window, RESTORE)
    return bool(system._user32.SetForegroundWindow(window))


def explain_without_console() -> None:
    """If RT was started from an icon, write errors to a file, because Python has nowhere to print them."""
    if sys.stderr is None:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        # Replaced at each start, so it never grows. Opened line by line, so a crash is still written.
        sys.stdout = sys.stderr = LOG_FILE.open("w", encoding="utf-8", buffering=1)


def tell(text: str) -> None:
    """Show a problem before RT's window exists, in a small box from Windows. Waits until it is closed."""
    system._user32.MessageBoxW(None, text, TITLE, 0x10030)  # A warning sign, and in front of other windows.
