"""The keyboard shortcut that makes RT listen from inside any app: Ctrl + Win + R.

Why these keys: Ctrl+Alt types letters on Indian keyboards, and Alt+Shift changes the keyboard
language, so both would get in the way of people who write Hindi or Gujarati.
"""

import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes

NAME = "Ctrl + Win + R"

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32")

# Numbers from Windows: Ctrl is 2 and Win is 8. 0x4000 ignores repeats while the keys are held.
_KEYS = 2 | 8 | 0x4000
_PRESSED, _QUIT = 0x0312, 0x0012


class Shortcut:
    """Waits for the keys in its own thread, because Windows reports them only to the thread that asked."""

    def __init__(self, on_press: Callable[[], object], on_taken: Callable[[], object]) -> None:
        """Remember what to do when pressed, and when another app already uses these keys."""
        self._on_press, self._on_taken = on_press, on_taken
        self._thread_id = 0
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._wait, name="rt-shortcut", daemon=True)

    def start(self) -> None:
        """Begin waiting. Returns once Windows has accepted or refused the keys."""
        self._thread.start()
        self._ready.wait(5)

    def stop(self) -> None:
        """Stop waiting, so other apps can use the keys again."""
        _user32.PostThreadMessageW(self._thread_id, _QUIT, 0, 0)
        self._thread.join(2)

    def _wait(self) -> None:
        """Ask Windows for the keys, then react to each press until stop() is called."""
        self._thread_id = _kernel32.GetCurrentThreadId()
        message = wintypes.MSG()
        # Looking for a message once makes Windows create this thread's message queue. Without it, a
        # stop() that comes very early would be lost.
        _user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
        accepted = _user32.RegisterHotKey(None, 1, _KEYS, ord("R"))
        self._ready.set()
        if not accepted:
            self._on_taken()
            return
        try:
            while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:  # 0 means stop.
                if message.message == _PRESSED:
                    self._on_press()
        finally:
            _user32.UnregisterHotKey(None, 1)
