"""Tests for the installing steps written in Python. install.ps1 itself is tried by hand: see DEVLOG.md."""

import struct
import sys
from pathlib import Path

import comtypes.client
from comtypes.persist import IPersistFile
from comtypes.shelllink import IShellLinkW, ShellLink

from rt import __main__ as main
from rt import setup

ROOT = Path(__file__).parent.parent


def test_the_shortcut_starts_this_rt(tmp_path):
    """Folder names in the user's own language must survive."""
    file = tmp_path / "પ્રથમ प्रथम RT.lnk"
    setup.make_shortcut(file)
    link = comtypes.client.CreateObject(ShellLink, interface=IShellLinkW)
    link.QueryInterface(IPersistFile).Load(str(file), 0)
    assert Path(link.GetPath(4)) == Path(sys.executable).with_name("pythonw.exe")
    assert link.GetArguments() == "-I -m rt"
    assert Path(link.GetIconLocation()[0]) == setup.ICON
    # The name that connects the shortcut with the window. Shortcuts keep text as UTF-16.
    assert setup.APP_ID.encode("utf-16-le") in file.read_bytes()


def test_removing_rt_forgets_every_key(monkeypatch):
    """No key may stay behind, whichever AI it belongs to."""
    forgotten = {}
    monkeypatch.setattr(setup, "set_key", forgotten.__setitem__)
    setup.forget_keys()
    assert {"gemini", "groq", "xai"} <= set(forgotten) and set(forgotten.values()) == {""}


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
