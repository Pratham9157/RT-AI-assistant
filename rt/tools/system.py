"""PC actions: apps, windows, sound, brightness, media, screenshots, status, power and commands.

Why this exists: these are the things a person does with the keyboard, mouse and power button.
Each one calls Windows directly instead of building a command. run_command is the only action
that takes a command, and the safety gate always asks before it runs.
"""

import asyncio
import contextlib
import ctypes
import difflib
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from collections import Counter
from collections.abc import Iterator
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

import comtypes
import comtypes.client
import psutil
from pycaw.pycaw import AudioUtilities
from pydantic import AfterValidator, Field

from rt.config import one_line
from rt.tools.files import safe_path
from rt.tools.registry import Risk, tool

# Windows' own functions. Tests replace these with fakes, so all calls go through these names.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_powrprof = ctypes.WinDLL("powrprof")

# Full paths, so a program with the same name in another folder can never run instead.
_SYSTEM32 = Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
_SHUTDOWN = str(_SYSTEM32 / "shutdown.exe")
_POWERSHELL = str(_SYSTEM32 / "WindowsPowerShell" / "v1.0" / "powershell.exe")

POWER_DELAY = 30  # Seconds between approving a shutdown and it happening, so it can be cancelled.
LONGEST_SIDE = 1600  # Pixels of a picture for the AI. Text stays readable, and more would cost more quota.
OUTPUT_LIMIT = 10_000  # Characters of command output that are kept. The AI gets less: see rt/brain/loop.py.

Name = Annotated[str, Field(min_length=1, max_length=100)]
Percent = Annotated[int, Field(ge=0, le=100)]


def _start_com() -> None:
    """Get this thread ready for COM, the way Windows shares objects such as the volume control.

    Actions run in worker threads and each needs this. It is never undone, because undoing it
    while Python still holds an object can crash RT. Doing it twice is harmless.
    """
    with contextlib.suppress(OSError):  # Raised when the thread is already set up another way.
        comtypes.CoInitialize()


def _plain(text: str) -> str:
    """Ignore capitals, extra spaces and invisible characters (Edge puts one in its own name)."""
    text = unicodedata.normalize("NFC", text).casefold()
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Cf").split())


# ---------- Apps ----------


def _apps() -> dict[str, str]:
    """List every app in the Start menu as name -> Windows id."""
    _start_com()
    items = comtypes.client.CreateObject("Shell.Application").NameSpace("shell:AppsFolder").Items()
    # Uninstallers also appear here. Opening one by mistake could remove an app.
    return {item.Name: item.Path for item in items if "uninstall" not in item.Name.lower()}


def _pick_app(wanted: str, names: list[str]) -> str:
    """Choose the one app the user means. If that is unclear, raise with the options."""
    wanted = _plain(wanted)
    plain = {name: _plain(name) for name in names}

    def likeness(name: str) -> float:
        """Compare with the whole name and each word, so "crome" finds "Google Chrome"."""
        parts = [plain[name], *plain[name].split()]
        return max(difflib.SequenceMatcher(None, wanted, part).ratio() for part in parts)

    # Try strict rules first, so "Word" opens Word even though WordPad also contains it.
    rules = (
        lambda name: plain[name] == wanted,
        lambda name: set(wanted.split()) <= set(plain[name].split()),
        lambda name: wanted.replace(" ", "") in plain[name].replace(" ", ""),
        lambda name: likeness(name) >= 0.8,
    )
    for rule in rules:
        hits = [name for name in names if rule(name)]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise LookupError(f"Several apps match. Ask the user which one: {', '.join(hits[:8])}.")
    closest = sorted(names, key=likeness, reverse=True)[:5]
    raise LookupError(f"No installed app has that name. The closest are: {', '.join(closest)}.")


@tool(Risk.SAFE)
def open_app(
    name: Name,
    new_window: Annotated[bool, Field(description="Only if the user asks for it")] = False,
) -> str:
    """Open an installed app by its English name, such as 'Chrome' or 'Notepad', or show its open window."""
    apps = _apps()
    chosen = _pick_app(name, list(apps))
    if not new_window:
        # Starting it again would give one more window each time. If showing it fails, that is still the way.
        with contextlib.suppress(LookupError, RuntimeError):
            windows, is_app = _matching_windows(chosen)
            if is_app:
                bring_to_front(windows[0])
                return f"{chosen} was already open, so RT showed its window."

    before = {window.handle for window in _windows()}
    os.startfile("shell:AppsFolder\\" + apps[chosen])  # The id comes from Windows, not from the AI.
    # Wait for the window, because the next step may be to type or click in it.
    for _ in range(30):
        time.sleep(0.1)
        new = [window for window in _windows() if window.handle not in before]
        if new:
            with contextlib.suppress(RuntimeError):
                bring_to_front(new[0])  # Windows sometimes leaves a new window behind the others.
            return f"Opened {chosen}."
    return f"Started {chosen}, but no new window has appeared yet."


@tool(Risk.SAFE)
def open_settings(
    page: Annotated[
        str,
        Field(
            pattern=r"^[a-z][a-z-]{1,40}$",
            description="The part after 'ms-settings:', e.g. 'bluetooth', 'network-wifi', 'display'",
        ),
    ],
) -> str:
    """Open one page of Windows Settings."""
    os.startfile(f"ms-settings:{page}")
    return "Opened. Windows shows its first page if it has none of that name."


@tool(Risk.SAFE)
def search_spotify(query: Annotated[str, Field(min_length=1, max_length=200)]) -> str:
    """Search for a song, artist or playlist in the Spotify app. Then click a 'Play' button to start it."""
    try:
        os.startfile(f"spotify:search:{quote(query, safe='')}")
    except OSError as error:
        raise RuntimeError("Spotify is not installed as an app. open_website can open it instead.") from error
    for _ in range(50):  # Starting Spotify can take some seconds.
        windows = [window for window in _windows() if _plain(window.app) == "spotify"]
        if windows:
            with contextlib.suppress(RuntimeError):
                bring_to_front(windows[0])
            time.sleep(1)  # The results come from the internet.
            return (
                "Spotify shows the results. Use read_screen with 'Spotify', then click Play at the best one."
            )
        time.sleep(0.1)
    return "Spotify is starting. Its window has not appeared yet."


# ---------- Windows ----------

# Arranging windows, sound, brightness and media are marked SAFE although they change something.
# They are undone in a moment and cannot lose data, leak anything or run code. Asking about them
# would only teach people to say yes without reading.


@dataclass(frozen=True)
class Window:
    """One open window that the user can see or has minimised."""

    handle: int
    title: str
    app: str  # The program's file name without ".exe", such as "chrome".
    minimised: bool


def _windows() -> list[Window]:
    """List the user's open windows, with the most recently used first."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        """Keep one window if it is a real app window. Returning True continues the list."""
        title, kind = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(50)
        _user32.GetWindowTextW(handle, title, len(title))
        _user32.GetClassNameW(handle, kind, len(kind))
        # Windows keeps some app windows invisible in the background and calls them "cloaked" (14).
        cloaked = ctypes.c_int()
        _dwmapi.DwmGetWindowAttribute(wintypes.HWND(handle), 14, ctypes.byref(cloaked), 4)
        # "Progman" is the desktop itself. Asking it to close would open the shut-down window.
        if title.value and _user32.IsWindowVisible(handle) and not cloaked and kind.value != "Progman":
            process = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(handle, ctypes.byref(process))
            try:
                app = psutil.Process(process.value).name().removesuffix(".exe")
            except psutil.Error:
                app = "unknown"  # It just closed, or it belongs to the system.
            found.append(Window(handle, title.value, app, bool(_user32.IsIconic(handle))))
        return True

    _user32.EnumWindows(visit, 0)
    return found


def split_name(name: str) -> tuple[str, str]:
    """Split "Report - Word [winword]" into title and app. RT lists windows that way, and the AI copies it."""
    parts = re.fullmatch(r"(\S.*?)\s*\[([^\[\]]+)\]", _plain(name))
    return (parts[1], parts[2]) if parts else (_plain(name), "")


def is_rt(window: Window) -> bool:
    """Say whether a window belongs to RT itself."""
    process = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(window.handle, ctypes.byref(process))
    return process.value == os.getpid()


def _matching_windows(name: str) -> tuple[list[Window], bool]:
    """Find an app's windows. The second value is True if the app matched, not only a title.

    The order matters: "Notepad" must mean the Notepad app before it means a web page whose
    title mentions Notepad.
    """
    wanted, windows = _plain(name), _windows()
    if not wanted:
        raise LookupError("That is not the name of a window.")
    # Checked first, because a web page can call itself "Report - Word [winword]".
    title, app = split_name(name)
    listed = [w for w in windows if app and app == _plain(w.app) and title in _plain(w.title)]
    if listed:
        return listed, False

    def app_name(window: Window) -> str:
        """Get the app's name from a title such as "Report - Word"."""
        return _plain(re.split(r"\s[-–—|]\s", window.title)[-1])

    same_app = [w for w in windows if wanted.replace(" ", "") == _plain(w.app) or wanted == app_name(w)]
    if same_app:
        return same_app, True
    same_title = [w for w in windows if wanted in _plain(w.title)]
    if same_title:
        return same_title, False
    raise LookupError(f"No open window matches '{name}'. Use list_windows to see what is open.")


@tool(Risk.SAFE, untrusted_output=True)
def list_windows() -> str:
    """List the open windows, with the most recently used first."""
    lines = [
        f"{' '.join(w.title.split())[:120]} [{w.app}]{' (minimised)' if w.minimised else ''}"
        for w in _windows()
    ]
    return "\n".join(lines) or "No windows are open."


def bring_to_front(window: Window) -> None:
    """Put a window in front of the others, or raise an error if Windows does not allow it."""
    if window.minimised:
        _user32.ShowWindowAsync(window.handle, 9)  # 9 restores it to its earlier size.
    # Windows lets only the program that had the latest key press bring a window forward. This key
    # code belongs to no real key, so pressing it does nothing else.
    _press(0xE8)
    _user32.SetForegroundWindow(window.handle)
    for _ in range(10):
        if _user32.GetForegroundWindow() == window.handle:
            return
        time.sleep(0.05)
    raise RuntimeError("Windows kept the window in the background. The user can click it in the taskbar.")


@tool(Risk.SAFE)
def focus_window(name: Name) -> str:
    """Bring an open window to the front. Give the app's name or part of the window's title."""
    bring_to_front(_matching_windows(name)[0][0])
    return "The window is in front."


@tool(Risk.SAFE)
def arrange_window(name: Name, action: Literal["minimise", "maximise", "restore"]) -> str:
    """Change the size of an open window. Give the app's name or part of its title."""
    window = _matching_windows(name)[0][0]
    if is_rt(window):
        # A web page could ask for this, to hide what RT is doing or to cover the whole screen.
        raise PermissionError("RT does not change its own window. Only the user can.")
    # "Async" means RT does not wait, so a frozen app cannot freeze RT too.
    _user32.ShowWindowAsync(window.handle, {"minimise": 6, "maximise": 3, "restore": 9}[action])
    return "Done."


@dataclass(frozen=True)
class Closing:
    """The windows that will be closed. They are found before the user is asked."""

    windows: list[Window]
    whole_app: bool  # True if the name was that of a program, so all its windows are meant.

    @property
    def shown(self) -> dict[str, str]:
        """What the question shows. It must be short, because RT also says it aloud."""
        apps = ", ".join(dict.fromkeys(window.app for window in self.windows))
        if self.whole_app:
            return {"name": apps, "windows": f"{len(self.windows)} window(s)"}
        # The name matched a title, and a web page can choose any title. So show it with the real app.
        return {"name": apps, "windows": "; ".join(" ".join(window.title.split()) for window in self.windows)}


def _aim_to_close(name: str) -> Closing:
    """Find the windows to close, before the user is asked."""
    windows, is_app = _matching_windows(name)
    if not is_app and len(windows) > 1:
        raise LookupError(f"{len(windows)} windows match. Use list_windows and give a more exact name.")
    return Closing(windows, all(_plain(name).replace(" ", "") == _plain(window.app) for window in windows))


# Like clicking the X: an app with unsaved work asks by itself. So an order from the user is enough, and RT
# asks only after it has read outside text.
@tool(Risk.CHANGES, aim=_aim_to_close)
def close_app(name: Name, target: Closing) -> str:
    """Close all windows of an app, like clicking their X. For one tab of a browser use close_tab."""
    # Only what the question showed. Titles of a whole app may have changed, but were not shown.
    open_now = {(w.handle, w.app, "" if target.whole_app else w.title) for w in _windows()}
    windows = [
        w for w in target.windows if (w.handle, w.app, "" if target.whole_app else w.title) in open_now
    ]
    if not windows:
        raise LookupError("That window closed or changed while the user was being asked, so RT did nothing.")
    # 0x0010 is the normal "please close" message. RT never ends an app by force.
    refused = [w for w in windows if not _user32.PostMessageW(w.handle, 0x0010, 0, 0)]
    if refused:
        raise PermissionError("Windows did not allow it. The app may be running as administrator.")

    # Give the apps up to 3 seconds, then report what really happened.
    still_open = windows
    for _ in range(30):
        still_open = [w for w in still_open if _user32.IsWindowVisible(w.handle)]
        if not still_open:
            return f"Closed {len(windows)} window(s)."
        time.sleep(0.1)
    return f"{len(still_open)} of {len(windows)} window(s) are still open. They may be asking to save work."


# ---------- Sound, brightness and media ----------


def _speakers() -> Any:
    """Return Windows' volume control for the current speakers or headphones."""
    _start_com()
    return AudioUtilities.GetSpeakers().EndpointVolume


def _apply_volume(speakers: Any, percent: int) -> str:
    """Set the volume and describe the result."""
    speakers.SetMasterVolumeLevelScalar(percent / 100, None)
    return f"The volume is {percent}%.{' The sound is muted.' if speakers.GetMute() else ''}"


@tool(Risk.SAFE)
def set_volume(percent: Percent) -> str:
    """Set the volume to an exact level."""
    return _apply_volume(_speakers(), percent)


@tool(Risk.SAFE)
def change_volume(by: Annotated[int, Field(ge=-100, le=100, description="Such as 10 or -10")]) -> str:
    """Make the sound louder or quieter than it is now. Use 10 if the user gives no amount."""
    speakers = _speakers()
    now = round(speakers.GetMasterVolumeLevelScalar() * 100)
    return _apply_volume(speakers, min(100, max(0, now + by)))


@tool(Risk.SAFE)
def mute(on: Annotated[bool, Field(description="True mutes, False unmutes")]) -> str:
    """Turn all sound off or back on."""
    _speakers().SetMute(on, None)
    return "Muted." if on else "Unmuted."


@tool(Risk.SAFE)
def set_brightness(percent: Percent) -> str:
    """Set the brightness of the laptop's built-in screen."""
    _start_com()
    try:
        screens = list(
            comtypes.client.CoGetObject(r"winmgmts:\\.\root\WMI").InstancesOf("WmiMonitorBrightnessMethods")
        )
        for screen in screens:
            values = screen.Methods_["WmiSetBrightness"].InParameters.SpawnInstance_()
            values.Properties_["Timeout"].Value = 0
            values.Properties_["Brightness"].Value = percent
            screen.ExecMethod_("WmiSetBrightness", values)
    except comtypes.COMError as error:
        raise RuntimeError("This screen does not let Windows change its brightness.") from error
    if not screens:
        raise RuntimeError("This screen does not let Windows change its brightness.")
    return f"The brightness is {percent}%."


@tool(Risk.SAFE)
def change_brightness(by: Annotated[int, Field(ge=-100, le=100, description="Such as 20 or -20")]) -> str:
    """Make the screen brighter or darker than it is now. Use 20 if the user gives no amount."""
    now = None
    with contextlib.suppress(comtypes.COMError):  # Some screens give an error instead of no level.
        now = _brightness()
    if now is None:
        raise RuntimeError("This screen does not let Windows change its brightness.")
    return set_brightness(min(100, max(0, now + by)))


def _press(key: int) -> None:
    """Press and release one key, using its Windows key code."""
    _user32.keybd_event(key, 0, 0, 0)
    _user32.keybd_event(key, 0, 2, 0)  # 2 means release.


@tool(Risk.SAFE)
def media_control(action: Literal["play_pause", "next", "previous"]) -> str:
    """Control the music or video that is playing. play_pause switches between playing and paused."""
    _press({"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}[action])
    return "Pressed the media key."


def dials() -> dict[str, int | bool | None]:
    """Read what the dials in the window show. Not an action, because the AI has no use for it.

    A PC can lack each of these: speakers, a built-in screen, a battery. Then its value is None.
    """
    volume, muted, brightness = None, False, None
    # The sound system and Windows' settings have many error types, and all mean "not here".
    with contextlib.suppress(Exception):
        speakers = _speakers()
        volume, muted = round(speakers.GetMasterVolumeLevelScalar() * 100), bool(speakers.GetMute())
    with contextlib.suppress(Exception):
        brightness = _brightness()
    battery = psutil.sensors_battery()
    return {
        "volume": volume,
        "muted": muted,
        "brightness": brightness,
        "battery": round(battery.percent) if battery else None,
        "charging": bool(battery and battery.power_plugged),
    }


def _brightness() -> int | None:
    """Return the brightness of the built-in screen, or None if there is no such screen."""
    _start_com()
    screens = comtypes.client.CoGetObject(r"winmgmts:\\.\root\WMI").InstancesOf("WmiMonitorBrightness")
    return next((int(screen.Properties_["CurrentBrightness"].Value) for screen in screens), None)


# ---------- Looking at the PC ----------


@contextlib.contextmanager
def _in_scale(scale: int) -> Iterator[None]:
    """Let this thread measure in one kind of pixels, and put back what it used before.

    Windows tells programs that do not know about scaling smaller sizes, so that pictures get cut off.
    """
    _user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    before = _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(scale))
    try:
        yield
    finally:
        _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))


def _save_screen(file: Path) -> None:
    """Save a picture of all monitors as a PNG file."""
    # .NET comes with Windows, and pywebview already installs the bridge to it (pythonnet).
    import clr

    clr.AddReference("System.Drawing")
    from System.Drawing import Bitmap, Graphics
    from System.Drawing.Imaging import ImageFormat

    with _in_scale(-4):  # -4 asks for real pixels.
        # 76 to 79 are the left edge, top edge, width and height of all monitors together.
        left, top, width, height = (_user32.GetSystemMetrics(number) for number in range(76, 80))
        with Bitmap(width, height) as picture:
            with Graphics.FromImage(picture) as painter:
                painter.CopyFromScreen(left, top, 0, 0, picture.Size)
            picture.Save(str(file), ImageFormat.Png)


def window_picture(window: Window) -> bytes:
    """Return a picture of what one window shows, as a JPEG. Not an action: see look_at_window.

    The window draws itself, so nothing that lies in front of it gets into the picture. Nothing is
    written to the disk. An app that does not answer keeps this waiting, so the caller checks that first.
    """
    import clr

    clr.AddReference("System.Drawing")
    from System.Drawing import Bitmap, Graphics
    from System.Drawing.Drawing2D import InterpolationMode
    from System.Drawing.Imaging import ImageFormat, PixelFormat
    from System.IO import MemoryStream

    def encode(picture: Any, form: Any) -> bytes:
        """Turn a picture into the bytes of a file, without making a file."""
        with MemoryStream() as stream:
            picture.Save(stream, form)
            return bytes(stream.ToArray())

    handle, inside = wintypes.HWND(window.handle), wintypes.RECT()
    _user32.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
    # Measured in the window's own scale, because a window also draws itself in that scale.
    with _in_scale(_user32.GetWindowDpiAwarenessContext(handle)):
        _user32.GetClientRect(handle, ctypes.byref(inside))
        width, height = inside.right, inside.bottom  # Without the frame, so left and top are 0.
        if not width or not height:
            raise RuntimeError("That window has no picture to show.")
        smaller = min(1, LONGEST_SIDE / max(width, height))
        size = [max(1, round(length * smaller)) for length in (width, height)]

        # "with" gives everything back to Windows, also after an error.
        colours = PixelFormat.Format24bppRgb
        with Bitmap(width, height, colours) as picture, Bitmap(*size, colours) as small:
            # The first picture of a window is sometimes black, so black counts only after three tries.
            for wait in (0.0, 0.2, 0.5):
                time.sleep(wait)
                with Graphics.FromImage(picture) as painter:
                    place = painter.GetHdc()
                    try:
                        # 1 leaves out the frame. 2 also gets what the graphics card draws, as in browsers.
                        done = _user32.PrintWindow(handle, wintypes.HDC(place.ToInt64()), 1 | 2)
                    finally:
                        painter.ReleaseHdc(place)
                if not done:
                    raise RuntimeError("Windows could not take a picture of that window.")
                with Graphics.FromImage(small) as painter:
                    painter.InterpolationMode = InterpolationMode.HighQualityBicubic
                    painter.DrawImage(picture, 0, 0, *size)
                # In a BMP the plain colours start at byte 54, and black is 0.
                if any(encode(small, ImageFormat.Bmp)[54:]):
                    return encode(small, ImageFormat.Jpeg)
    # Windows gives a black picture of windows that forbid pictures. RT respects that.
    raise RuntimeError("The picture is only black. That app may not allow pictures.")


@tool(Risk.SAFE)
def take_screenshot() -> str:
    """Save a picture of the whole screen in the Pictures\\RT folder. RT does not see the picture."""
    folder = safe_path("Pictures/RT")
    folder.mkdir(parents=True, exist_ok=True)
    # %f adds a fraction of a second, so two quick screenshots never get the same name.
    file = folder / f"Screenshot {datetime.now():%Y-%m-%d %H-%M-%S-%f}.png"
    _save_screen(file)
    return f"Saved as 'Pictures/RT/{file.name}'."


def _biggest_apps() -> str:
    """Name the three apps that use the most memory. An app such as a browser has many processes."""
    # Only the user's own programs. They can close those, and Windows needs seconds to tell about its own.
    user, used = psutil.Process().username(), Counter()
    for process in psutil.process_iter():
        with contextlib.suppress(psutil.Error):  # Protected, or it has just ended.
            if process.username() == user:
                used[re.sub(r"\.exe$", "", process.name(), flags=re.IGNORECASE)] += process.memory_info().rss
    return ", ".join(
        f"{name} {size / 1024**3:.1f} GB" if size >= 1024**3 else f"{name} {size / 1024**2:.0f} MB"
        for name, size in used.most_common(3)
    )


@tool(Risk.SAFE)
def system_status() -> str:
    """Tell the time, battery, free disk space, and what can make the PC slow: processor, memory, big apps."""
    battery = psutil.sensors_battery()  # None on a desktop PC.
    memory = psutil.virtual_memory()
    disk = shutil.disk_usage(Path.home())
    hours = int(time.time() - psutil.boot_time()) // 3600
    power = (
        f"{battery.percent:.0f}%, {'charging' if battery.power_plugged else 'on battery'}"
        if battery
        else "none"
    )
    return "\n".join(
        [
            f"Time: {datetime.now():%A %d %B %Y, %H:%M}",
            f"Battery: {power}",
            f"Processor: {psutil.cpu_percent(interval=0.3):.0f}% in use",
            f"Memory: {memory.percent:.0f}% of {memory.total / 1024**3:.0f} GB in use",
            f"Most memory: {_biggest_apps()}",
            f"Not restarted for: {hours // 24} days and {hours % 24} hours",
            f"Disk: {disk.free / 1024**3:.0f} GB free of {disk.total / 1024**3:.0f} GB",
        ]
    )


# ---------- Power ----------

_waiting_power: threading.Timer | None = None  # The shutdown, restart or sleep that is counting down.


@tool(Risk.SAFE)
def lock_pc() -> str:
    """Lock the PC."""
    if not _user32.LockWorkStation():
        raise ctypes.WinError(ctypes.get_last_error())
    return "Locked."


def _has_modern_standby() -> bool:
    """Say whether this PC sleeps by turning the screen off, as many newer laptops do."""
    abilities = (ctypes.c_ubyte * 76)()  # Windows' SYSTEM_POWER_CAPABILITIES. Byte 20 is "AoAc".
    return bool(_powrprof.GetPwrCapabilities(abilities) and abilities[20])


def _sleep() -> None:
    """Put the PC to sleep in the way it supports."""
    if _powrprof.IsPwrSuspendAllowed():
        _powrprof.SetSuspendState(0, 0, 0)  # The first 0 means sleep, not hibernate.
    else:
        # Tells every window (0xFFFF) to turn the screen off, which starts modern standby.
        _user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)


def _shut_down(option: str) -> None:
    """Shut down ("/s") or restart ("/r") now, letting apps stop it to save work.

    RT does its own waiting because "/t 30" would make Windows close apps by force.
    """
    subprocess.run([_SHUTDOWN, option, "/t", "0"], check=False, creationflags=subprocess.CREATE_NO_WINDOW)


@tool(Risk.RISKY)
def power(action: Literal["sleep", "restart", "shut_down"]) -> str:
    """Put the PC to sleep, restart it or shut it down after 30 seconds. cancel_power can stop it."""
    global _waiting_power
    if action == "sleep" and not (_powrprof.IsPwrSuspendAllowed() or _has_modern_standby()):
        raise RuntimeError("This PC does not support sleep.")
    cancel_power()  # A new choice replaces an earlier one.
    steps = {"sleep": (_sleep, []), "restart": (_shut_down, ["/r"]), "shut_down": (_shut_down, ["/s"])}
    _waiting_power = threading.Timer(POWER_DELAY, *steps[action])
    _waiting_power.daemon = True  # If RT closes during the countdown, nothing happens.
    _waiting_power.start()
    return f"This will happen in {POWER_DELAY} seconds. Tell the user they can say cancel."


# SAFE, because a shutdown is counting down: asking first could use up the time left to cancel it.
@tool(Risk.SAFE)
def cancel_power() -> str:
    """Cancel a sleep, restart or shutdown that is counting down."""
    global _waiting_power
    timer, _waiting_power = _waiting_power, None
    if timer is None or not timer.is_alive():
        return "Nothing was counting down."
    timer.cancel()
    return "Cancelled."


def is_locked() -> bool:
    """Say whether the lock screen or a Windows permission prompt is showing. Not an action.

    Windows moves both to a separate, protected desktop, which ordinary programs cannot open.
    """
    _user32.OpenInputDesktop.restype = wintypes.HANDLE
    desktop = _user32.OpenInputDesktop(0, False, 1)  # 1 asks only for permission to look.
    if not desktop:
        return True
    _user32.CloseDesktop(wintypes.HANDLE(desktop))
    return False


# ---------- Commands ----------

# The AI liked to open apps and websites with a command. RT has to ask before every command, and the actions
# made for it need no question. Private windows are left out, because only a command can open those.
_OPENS = re.compile(
    r"\s*(?:start-process|saps|start|explorer(?:\.exe)?|(?:cmd(?:\.exe)?\s+/c\s+)start)\s(?!.*(?:incognito|inprivate))"
    r".*(?:https?://|spotify|ms-settings:|chrome|msedge|brave|firefox)",
    re.IGNORECASE | re.DOTALL,
)


def _needs_a_command(command: str) -> str:
    """Refuse a command that only opens something."""
    # Several commands in one can do more than opening.
    if _OPENS.match(command) and not re.search(r"[;|&\n]", command):
        raise ValueError(
            "Do not use a command to open things. Use open_website (its 'profile' opens one Chrome profile), "
            "open_app, open_settings or search_spotify, which need no permission."
        )
    return command


def _end_with_children(pid: int) -> None:
    """End a command that RT started, together with every program it started."""
    with contextlib.suppress(psutil.NoSuchProcess):
        parent = psutil.Process(pid)
        # PowerShell goes first. Otherwise it could start the next part of the command.
        # shortcut: misses a program started in this same instant. Use a Windows job object if needed.
        for process in [parent, *parent.children(recursive=True)]:
            with contextlib.suppress(psutil.Error):
                process.kill()


@tool(Risk.RISKY, untrusted_output=True)
async def run_command(
    command: Annotated[str, Field(min_length=1, max_length=2000), AfterValidator(_needs_a_command)],
    purpose: Annotated[
        str,
        Field(min_length=1, max_length=80, description="In the user's language, e.g. 'see your IP address'"),
        AfterValidator(one_line),
    ],
    timeout_seconds: Annotated[int, Field(ge=1, le=120)] = 30,
) -> str:
    """Run a PowerShell command and return its output. Use only when no other action can do the job."""
    # purpose is only for the question that the user hears.
    # The command travels as data in an environment variable, so it runs exactly as the user saw
    # it. The fixed text around it makes the output readable in every language, and passes on the
    # error code of the last program that ran.
    fixed = (
        "$ProgressPreference = 'SilentlyContinue'; "
        "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
        "Invoke-Expression $env:RT_COMMAND; exit $LASTEXITCODE"
    )
    process = await asyncio.create_subprocess_exec(
        _POWERSHELL, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", fixed,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=Path.home(),
        env={**os.environ, "RT_COMMAND": command},
        creationflags=subprocess.CREATE_NO_WINDOW,
    )  # fmt: skip
    output = bytearray()

    async def collect() -> None:
        """Read everything, so the command never gets stuck, but keep only the first part."""
        while chunk := await process.stdout.read(65_536):
            output.extend(chunk[: OUTPUT_LIMIT * 4 - len(output)])  # A letter takes up to 4 bytes.

    try:
        async with asyncio.timeout(timeout_seconds):
            await collect()
            await process.wait()
        ending = f"Exit code {process.returncode}."
    except TimeoutError:
        ending = f"Stopped after {timeout_seconds} seconds."
    finally:
        # Also runs when the user presses Stop, so no command is left running.
        if process.returncode is None:
            _end_with_children(process.pid)
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(2):
                    await process.communicate()  # Lets Python close its side of the connection.

    text = output.decode("utf-8", errors="replace").strip()
    if len(text) > OUTPUT_LIMIT:
        text = text[:OUTPUT_LIMIT] + "\n[The output is longer. Only the first part is shown.]"
    if process.returncode != 0:
        raise RuntimeError(f"{ending}\n{text}")
    return text or "The command finished without any output."
