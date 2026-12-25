"""Tests for starting RT."""

import subprocess
import sys
from types import SimpleNamespace

from rt import __main__ as main

TRY = "from rt.__main__ import is_first; print(is_first(), flush=True); input()"


def test_only_one_rt_can_run(monkeypatch):
    """Two copies could press each other's "Yes". A copy that ended, even by a crash, does not count."""
    # A different name, so this also passes while RT is really running.
    code = TRY.replace("; print", "; import rt.__main__ as m; m.LOCK += ' test'; print", 1)

    def start():
        """Start a program that takes the lock, and return it with its answer."""
        program = subprocess.Popen(
            [sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        return program, program.stdout.readline().strip()

    first, answer_1 = start()
    second, answer_2 = start()
    for program in (first, second):
        program.kill()
        program.communicate()
    third, answer_3 = start()
    third.communicate("\n")
    assert (answer_1, answer_2, answer_3) == ("True", "False", "True")


def test_a_copy_running_as_administrator_counts(monkeypatch):
    """Windows then refuses to say more than "access denied" (5)."""
    windows = SimpleNamespace(CreateMutexW=lambda *args: 0)
    monkeypatch.setattr(main.ctypes, "WinDLL", lambda *args, **options: windows)
    monkeypatch.setattr(main.ctypes, "get_last_error", lambda: 5)
    assert not main.is_first()
