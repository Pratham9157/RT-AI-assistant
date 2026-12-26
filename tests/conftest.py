"""Keeps every test away from the user's screen. pytest loads this file by itself.

Why this exists: the user works on this PC while the tests run. A forgotten fake must make a test fail,
and never open a window, take the cursor or press a key.
"""

import os
import shutil
import subprocess
import webbrowser
from pathlib import PureWindowsPath

import pytest

from rt.tools import system

# Two kinds of tests start these on purpose. Neither shows a window.
WITHOUT_WINDOW = {"python.exe", "pythonw.exe", "powershell.exe"}


@pytest.fixture(autouse=True)
def nothing_real_opens(monkeypatch):
    """Let everything fail that opens something, moves the focus or sends keys. Tests put fakes there."""

    def refuse(*args, **options):
        """Stand in for one of these functions."""
        pytest.fail(f"A test tried to do something real on this PC: {args}")

    monkeypatch.setattr(webbrowser, "open", refuse)
    monkeypatch.setattr(os, "startfile", refuse)
    for name in ("SetForegroundWindow", "ShowWindowAsync", "PostMessageW", "SendInput", "keybd_event"):
        monkeypatch.setattr(system._user32, name, refuse)

    start = subprocess.Popen.__init__

    def only_without_window(self, args, *more, **options):
        """Start a program only if it is on the list. asyncio uses this too."""
        program = args if isinstance(args, str) else str(args[0])
        # One test starts a program that does not exist. That opens nothing.
        if PureWindowsPath(program).name.lower() not in WITHOUT_WINDOW and shutil.which(program):
            refuse(program)
        start(self, args, *more, **options)

    monkeypatch.setattr(subprocess.Popen, "__init__", only_without_window)
