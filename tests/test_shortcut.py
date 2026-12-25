"""Tests for the keyboard shortcut. Presses are sent as messages, so no key is really pressed."""

import threading

import pytest

from rt import shortcut
from rt.shortcut import Shortcut


@pytest.fixture
def windows(monkeypatch):
    """Use Windows' real messages, but never reserve the real keys. Records what RT asked for."""
    real, calls = shortcut._user32, []

    class Fake:
        """Passes messages on to Windows, and answers the rest itself."""

        accept = True
        PeekMessageW, GetMessageW, PostThreadMessageW = (
            real.PeekMessageW,
            real.GetMessageW,
            real.PostThreadMessageW,
        )

        def RegisterHotKey(self, window, number, keys, key):  # noqa: N802
            """Act as Windows reserving the keys."""
            calls.append(("reserve", keys & 0xF, chr(key)))
            return self.accept

        def UnregisterHotKey(self, window, number):  # noqa: N802
            """Act as Windows giving the keys back."""
            calls.append("release")

    fake = Fake()
    fake.calls = calls
    monkeypatch.setattr(shortcut, "_user32", fake)
    return fake


def test_each_press_is_reported_until_stopped(windows):
    """RT reacts to every press, and gives the keys back at the end."""
    pressed = threading.Semaphore(0)
    keys = Shortcut(pressed.release, pytest.fail)
    keys.start()
    for _ in range(2):
        windows.PostThreadMessageW(keys._thread_id, 0x0312, 1, 0)
        assert pressed.acquire(timeout=2)
    windows.PostThreadMessageW(keys._thread_id, 0x0400, 0, 0)  # Another kind of message is ignored.
    keys.stop()
    assert not keys._thread.is_alive() and not pressed.acquire(blocking=False)
    assert windows.calls == [("reserve", 2 | 8, "R"), "release"]


def test_taken_keys_are_reported(windows):
    """If another app has the shortcut, the user is told, and stopping still works."""
    windows.accept, told = False, []
    keys = Shortcut(pytest.fail, lambda: told.append(True))
    keys.start()
    keys.stop()
    assert told == [True] and windows.calls == [("reserve", 2 | 8, "R")]
