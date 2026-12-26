"""Tests for the installing steps written in Python, and for one function of install.ps1.

Installing and removing everything is tried by hand: see DEVLOG.md.
"""

import os
import struct
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import comtypes.client
import pytest
from comtypes.persist import IPersistFile
from comtypes.shelllink import IShellLinkW, ShellLink

from rt import __main__ as main
from rt import setup
from rt.tools import system

ROOT = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def startup(tmp_path, monkeypatch):
    """Replace the folder of programs that open with Windows, so no test can reach the real one."""
    folder = tmp_path / "પ્રથમ Startup"
    monkeypatch.setattr(setup, "_startup_folder", lambda: folder)
    return folder


def read_link(file):
    """Open a shortcut to see what it starts."""
    link = comtypes.client.CreateObject(ShellLink, interface=IShellLinkW)
    link.QueryInterface(IPersistFile).Load(str(file), 0)
    return link


def test_the_shortcut_starts_this_rt(tmp_path):
    """Folder names in the user's own language must survive."""
    file = tmp_path / "પ્રથમ प्रथम RT.lnk"
    setup.make_shortcut(file)
    link = read_link(file)
    assert Path(link.GetPath(4)) == Path(sys.executable).with_name("pythonw.exe")
    assert link.GetArguments() == "-I -m rt"
    assert Path(link.GetIconLocation()[0]) == setup.ICON
    # The name that connects the shortcut with the window. Shortcuts keep text as UTF-16.
    assert setup.APP_ID.encode("utf-16-le") in file.read_bytes()


def in_new_thread(work):
    """Run something the way RT does, in a thread that has not used COM yet. Return its error, if any."""
    problems = []

    def go():
        """Keep the error, because a thread cannot raise it here."""
        try:
            work()
        except Exception as error:
            problems.append(error)

    thread = threading.Thread(target=go)
    thread.start()
    thread.join()
    return problems[0] if problems else None


def test_rt_can_start_with_windows(startup):
    """Turning it on twice or off twice is fine, and other programs in the folder stay."""
    startup.mkdir()
    other = startup / "Other program.lnk"
    other.write_bytes(b"x")
    for on in (True, True, False, False):
        assert in_new_thread(lambda on=on: setup.start_with_windows(on)) is None
        file = startup / "RT assistant.lnk"
        assert file.exists() == setup.starts_with_windows() == on
        if on:
            link = read_link(file)
            assert Path(link.GetPath(4)) == Path(sys.executable).with_name("pythonw.exe")
            assert link.GetArguments() == "-I -m rt --minimised"
    assert list(startup.iterdir()) == [other]


def test_rt_understands_its_own_shortcut(startup, tmp_path, monkeypatch):
    """Otherwise RT would end at every start of Windows, or cover what the user is about to do."""
    startup.mkdir()
    setup.start_with_windows(True)
    options = read_link(startup / "RT assistant.lnk").GetArguments().split(" -m rt ")[1]
    (tmp_path / "index.html").touch()
    windows = []
    core = SimpleNamespace(url="", start=lambda: None, stop=lambda: None)
    shown = SimpleNamespace(create_window=lambda *_, **how: windows.append(how), start=lambda **_: None)
    # Everything real is replaced, so no window opens and nothing outside the test folder changes.
    monkeypatch.setattr(sys, "argv", ["rt", *options.split()])
    monkeypatch.setattr(main, "UI_FOLDER", tmp_path)
    monkeypatch.setattr(main, "is_first", lambda: True)
    monkeypatch.setattr(main, "join_shortcut", lambda: None)
    monkeypatch.setattr(main, "explain_without_console", lambda: None)
    monkeypatch.setattr(main, "Core", lambda text_only: core)
    monkeypatch.setattr(main, "webview", shown)
    main.run()
    assert [how["minimized"] for how in windows] == [True]


def test_a_shortcut_that_cannot_be_made_is_an_error(startup):
    """The setting then stays off, instead of promising something that does not happen."""
    startup.write_text("a file where the folder should be")
    assert in_new_thread(lambda: setup.start_with_windows(True)) is not None


def test_windows_names_the_real_folder(monkeypatch):
    """Only the name is looked at. Nothing is written there."""
    monkeypatch.undo()
    assert setup._startup_folder().is_absolute()


@pytest.mark.parametrize(
    ("folder", "removed"),
    [("RT assistant", True), ("RT test", False), ("RT", False), ("damaged", False)],
)
def test_removing_rt_only_takes_its_own_shortcut(startup, tmp_path, monkeypatch, folder, removed):
    """Another copy of RT uses the same name for its shortcut, and must still open with Windows.

    A damaged shortcut stays too, and does not stop the removal of RT halfway.
    """
    startup.mkdir()
    programs = tmp_path / "प्रथम Programs"
    monkeypatch.setattr(sys, "executable", str(programs / "RT assistant" / "Scripts" / "python.exe"))
    setup.start_with_windows(True)
    if folder == "damaged":
        (startup / "RT assistant.lnk").write_bytes(b"not a shortcut")
    # Reads install.ps1 without running it, then runs only this one function. RT_ names carry the
    # values, so nothing is joined into a command.
    script = """
        $ErrorActionPreference = 'Stop'  # Both as in install.ps1.
        Set-StrictMode -Version 3
        $problems = $null
        $file = [Management.Automation.Language.Parser]::ParseFile($env:RT_FILE, [ref]$null, [ref]$problems)
        if ($problems) { throw "$problems" }
        $found = $file.Find({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] -and
            $args[0].Name -eq 'Remove-FromStartup' }, $true)
        . ([scriptblock]::Create($found.Extent.Text))
        # Removing RT must really use that function.
        $used = $file.Find({ $args[0] -is [Management.Automation.Language.CommandAst] -and
            $args[0].GetCommandName() -eq 'Remove-FromStartup' }, $true)
        if (-not $used) { throw 'install.ps1 never calls Remove-FromStartup.' }
        $folder = $env:RT_FOLDER
        Remove-FromStartup $env:RT_STARTUP
        Remove-FromStartup $env:RT_STARTUP  # Without a shortcut it does nothing.
    """
    values = {
        "RT_FILE": str(ROOT / "install.ps1"),
        "RT_FOLDER": str(programs / folder).upper(),  # Windows ignores capitals in paths.
        "RT_STARTUP": str(startup / "RT assistant.lnk"),
    }
    done = subprocess.run(
        [system._POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
        env=os.environ | values, capture_output=True, timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    assert (startup / "RT assistant.lnk").exists() != removed


def test_removing_rt_forgets_every_key(monkeypatch):
    """No key may stay behind, whichever AI it belongs to."""
    forgotten = {}
    monkeypatch.setattr(setup, "set_key", forgotten.__setitem__)
    setup.forget_keys()
    assert {"gemini", "groq", "xai", "sarvam"} <= set(forgotten) and set(forgotten.values()) == {""}


def test_the_icon_has_plain_small_pictures():
    """The library that shows the window misreads compressed ones, and RT would get no icon."""
    data = setup.ICON.read_bytes()
    count = struct.unpack_from("<H", data, 4)[0]
    for number in range(count):
        width, start = data[6 + 16 * number], struct.unpack_from("<I", data, 6 + 16 * number + 12)[0]
        assert (data[start : start + 4] == b"\x89PNG") == (width == 0)  # 0 means 256 pixels wide.


def test_the_installer_looks_for_the_same_lock():
    """install.ps1 must not replace RT's files while it runs, and it recognises RT by this name."""
    assert main.LOCK in (ROOT / "install.ps1").read_text(encoding="ascii")
