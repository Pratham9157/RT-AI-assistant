"""The two steps of installing and removing RT that PowerShell cannot do well. Used by install.ps1.

    python -m rt.setup shortcut <file>   creates the shortcut for the Start menu
    python -m rt.setup forget-keys       deletes the saved API keys

Why not in PowerShell: its simple way to create a shortcut damages folder names in Hindi or Gujarati
and cannot set APP_ID. The keys are found with the same code that saved them.
"""

import ctypes
import sys
from pathlib import Path
from typing import get_args

from rt.config import ProviderName, set_key

ICON = Path(__file__).parent / "icon.ico"
# Windows uses this name to see that the shortcut and the window belong together. Without it, "Pin to
# taskbar" would pin Python instead of RT.
APP_ID = "RT.Assistant"


def join_shortcut() -> None:
    """Tell Windows that this program is what the shortcut starts. Must run before the window opens."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def make_shortcut(file: Path) -> None:
    """Create a shortcut that starts the RT belonging to this Python, without a console."""
    import comtypes.client
    from comtypes import GUID
    from comtypes.automation import VT_LPWSTR
    from comtypes.persist import IPersistFile
    from comtypes.shelllink import IShellLinkW, ShellLink
    from pycaw.api.mmdeviceapi.depend import IPropertyStore
    from pycaw.api.mmdeviceapi.depend.structures import PROPERTYKEY, PROPVARIANT

    link = comtypes.client.CreateObject(ShellLink, interface=IShellLinkW)
    link.SetPath(str(Path(sys.executable).with_name("pythonw.exe")))
    # -I makes Python ignore other folders and settings, so only the installed RT can be loaded.
    link.SetArguments("-I -m rt")
    link.SetWorkingDirectory(sys.prefix)
    link.SetIconLocation(str(ICON), 0)
    link.SetDescription("Voice and text assistant")

    key = PROPERTYKEY(GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)  # Windows' key for app names.
    name = PROPVARIANT(vt=VT_LPWSTR)
    name.union.pwszVal = APP_ID
    properties = link.QueryInterface(IPropertyStore)
    properties.SetValue(key, name)
    properties.Commit()
    link.QueryInterface(IPersistFile).Save(str(file), True)


def forget_keys() -> None:
    """Delete every API key that RT saved."""
    for provider in get_args(ProviderName):
        set_key(provider, "")


if __name__ == "__main__":
    if sys.argv[1] == "shortcut":
        make_shortcut(Path(sys.argv[2]))
    elif sys.argv[1] == "forget-keys":
        forget_keys()
