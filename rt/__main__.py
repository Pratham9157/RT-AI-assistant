"""Starts RT. Run it with: python -m rt

What happens here: a local server starts in the background with a new secret, the window opens
and connects to it, and closing the window shuts everything down, including the microphone.
"""

import argparse
import asyncio
import contextlib
import ctypes
import secrets
import socket
import sys
import threading
import traceback
import winsound
from pathlib import Path

import uvicorn
import webview

# Importing these files is what registers RT's actions, although the names are not used here.
import rt.tools.files
import rt.tools.memory
import rt.tools.screen
import rt.tools.system
import rt.tools.web  # noqa: F401
from rt.app import App
from rt.brain.loop import Brain
from rt.config import Settings, load_settings
from rt.events import Error, Level, Listen, Message
from rt.notebook import Notebook
from rt.own_window import FULL, LOG_FILE, TITLE, OwnWindow, explain_without_console, show_first, tell
from rt.preferences import Preferences
from rt.server import Hub, create_app
from rt.setup import ICON, join_shortcut, starts_with_windows
from rt.shortcut import NAME, Shortcut

UI_FOLDER = Path(__file__).parent / "page"  # Built from the ui folder. See ui/vite.config.ts.
START_TIMEOUT = 20.0  # Seconds to wait for the server before giving up.
LOCK = "Local\\RT voice assistant"  # Windows gives this name to one program at a time.


NO_VOICE = "RT was started without voice. Restart it without --text-only to talk."


class NoVoice:
    """Stands in for the voice and microphone when RT runs with --text-only."""

    paused = False

    def __init__(self, app: App) -> None:
        """Keep the app, to explain why the microphone button does nothing."""
        self._app = app

    async def say(self, text: str, voice: str | None = None) -> None:
        """Say nothing. The window already shows the text."""

    def start(self) -> None:
        """Do nothing, because there is no microphone."""

    def stop(self) -> None:
        """Do nothing, because nothing is playing or listening."""

    def pause(self) -> None:
        """Do nothing, because RT is not speaking."""

    def resume(self) -> bool:
        """Do nothing, because RT is not speaking."""
        return False

    def talk(self, on: bool) -> None:
        """Do nothing, because not_ready() has already explained it."""

    def not_ready(self) -> str:
        """Explain why there can be no conversation."""
        return NO_VOICE

    def listen_now(self) -> None:
        """Explain why RT is not listening."""
        # Kept in a variable, because asyncio may otherwise drop a task that nobody holds.
        self._telling = asyncio.create_task(self._app.on_microphone_lost(NO_VOICE))


def make_voice(app: App, hub: Hub, settings: Settings):
    """Create the real voice and microphone, and connect them to RT."""
    # Imported here because these libraries are slow to load and --text-only does not need them.
    from rt.voice import models
    from rt.voice.listener import Listener
    from rt.voice.speaker import Speaker

    loop = asyncio.get_running_loop()
    announced: set[str] = set()  # Downloads the user already knows about.

    def on_loop(make_coroutine):
        """Wrap a coroutine function so the sound threads can call it safely."""
        return lambda *args, **more: asyncio.run_coroutine_threadsafe(make_coroutine(*args, **more), loop)

    async def show_download(model: str, part: float) -> None:
        """Explain once per model why voice is not ready yet, and say when it is."""
        size = round(sum(size for _, size, _ in models.MODELS[model]) / 1_000_000)
        if part < 1 and model not in announced:
            announced.add(model)
            text = f"RT is downloading {size} MB to {models.NEEDED_TO[model]}. This happens only once."
            await hub.emit(Message(role="rt", text=text))
        elif part >= 1 and model in announced:
            announced.remove(model)
            text = f"RT now has everything to {models.NEEDED_TO[model]}."
            await hub.emit(Message(role="rt", text=text))

    show_level = on_loop(lambda value: hub.emit(Level(value=value)))
    tell = on_loop(lambda text: hub.emit(Error(text=text)))
    speaker = Speaker(show_level, settings, tell)
    listener = Listener(
        on_wake=on_loop(app.on_wake),
        on_text=on_loop(app.on_speech),
        on_switch=on_loop(app.on_switch),
        on_level=show_level,
        is_speaking=lambda: speaker.speaking,
        settings=settings,
        on_error=on_loop(lambda text: hub.emit(Error(text=text))),
        on_lost=on_loop(app.on_microphone_lost),
        on_progress=on_loop(show_download),
    )
    return speaker, listener


class Core:
    """Runs everything except the window, in its own thread. The window needs the main thread."""

    def __init__(self, text_only: bool) -> None:
        """Choose a free port and a new secret."""
        self._text_only = text_only
        self._token = secrets.token_urlsafe(32)
        # Port 0 lets Windows choose a free port. 127.0.0.1 is reachable only from this PC.
        self._socket = socket.create_server(("127.0.0.1", 0))
        self._window = OwnWindow()
        self._origin = f"http://127.0.0.1:{self._socket.getsockname()[1]}"
        self._server: uvicorn.Server | None = None
        self._started = threading.Event()
        self._thread = threading.Thread(target=lambda: asyncio.run(self._run()), daemon=True)

    @property
    def url(self) -> str:
        """The address for the window. Browsers never send the part after # to any server."""
        return f"{self._origin}/#token={self._token}"

    def start(self) -> None:
        """Start, and return once RT is ready."""
        self._thread.start()
        if not self._started.wait(START_TIMEOUT):
            raise RuntimeError("RT could not start. The messages above say why.")

    def stop(self) -> None:
        """Shut down, and wait for the microphone to be released."""
        if self._server:
            self._server.should_exit = True
        self._thread.join(timeout=10)

    # ---------- What the app needs from Windows ----------

    def show_window(self) -> None:
        """Bring the window in front of the others."""
        self._window.show()

    def resize_window(self, small: bool) -> None:
        """Make the window small and always on top, or full again."""
        self._window.resize(small)

    def is_locked(self) -> bool:
        """Say whether the lock screen is showing."""
        return rt.tools.system.is_locked()

    def cancel_power(self) -> None:
        """Cancel a shutdown, restart or sleep that is counting down, if there is one."""
        rt.tools.system.cancel_power()

    def chime(self) -> None:
        """Play the sound that the user chose in Windows for reminders, and do not wait for its end."""
        with contextlib.suppress(RuntimeError):  # A PC without speakers still shows the reminder.
            winsound.PlaySound("Notification.Reminder", winsound.SND_ALIAS | winsound.SND_ASYNC)

    def dials(self) -> dict[str, int | bool | None]:
        """Read the volume, the brightness and the battery."""
        return rt.tools.system.dials()

    # ---------- Running ----------

    def _make_shortcut(self, hub: Hub, preferences: Preferences) -> Shortcut:
        """Connect the keyboard shortcut to the same code as the microphone button."""
        loop = asyncio.get_running_loop()

        def pressed() -> None:
            """Show the window, because the user must always see when RT is listening."""
            self.show_window()
            asyncio.run_coroutine_threadsafe(preferences.on_message(Listen(type="listen")), loop)

        def taken() -> None:
            """Say why the keys do nothing."""
            text = f"Another program already uses {NAME}, so that shortcut does not work for RT."
            asyncio.run_coroutine_threadsafe(hub.emit(Error(text=text)), loop)

        return Shortcut(pressed, taken)

    async def _run(self) -> None:
        """Build RT from its parts and serve the window until told to stop."""
        settings = load_settings()
        settings.start_with_windows = starts_with_windows()
        hub, notebook = Hub(), Notebook()
        app = App(hub, settings, self, notebook)
        brain = Brain(app.gate, app.emit, settings, notebook, app.ask_user)
        # Actions are plain functions, so the parts they need are handed to them here.
        rt.tools.memory.notebook = notebook
        rt.tools.screen.settings, rt.tools.screen.look = settings, brain.look
        if self._text_only:
            speaker = listener = NoVoice(app)
        else:
            speaker, listener = make_voice(app, hub, settings)
        app.connect(brain, speaker, listener)
        preferences = Preferences(hub, settings, app, brain.ready, voice=not self._text_only)

        web = create_app(hub, preferences.on_message, self._token, {self._origin}, UI_FOLDER)
        # The access log is off because it adds noise and nobody reads it.
        self._server = uvicorn.Server(uvicorn.Config(web, log_level="warning", access_log=False))
        serving = asyncio.create_task(self._server.serve(sockets=[self._socket]))
        shortcut = None if self._text_only else self._make_shortcut(hub, preferences)
        try:
            # The port is already open, so a window that connects early simply waits its turn.
            app.start()
            preferences.start()
            if shortcut:
                shortcut.start()
            beside = [
                asyncio.create_task(job) for job in (brain.warm_up(), app.keep_time(), app.keep_dials())
            ]
            self._started.set()
            await serving
            for task in beside:
                task.cancel()
        finally:
            if shortcut:
                shortcut.stop()
            await preferences.close()


def is_first() -> bool:
    """Say whether no other RT is running. Two could read, and press, each other's buttons."""
    windows = ctypes.WinDLL("kernel32", use_last_error=True)
    # Windows keeps this name reserved until RT ends, even if RT crashes.
    taken = windows.CreateMutexW(None, False, LOCK)
    # 183 means that the name is already taken. RT gets nothing at all if the first one runs as
    # administrator.
    return bool(taken) and ctypes.get_last_error() != 183


def main() -> None:
    """Start RT, and make sure that the user hears about it if that fails."""
    has_console = sys.stderr is not None
    try:
        run()
    except SystemExit as reason:
        if isinstance(reason.code, str) and not has_console:
            tell(reason.code)
        raise
    except Exception:
        traceback.print_exc()  # Written first, so the details are there when the user looks.
        if not has_console:
            tell(f"RT had to stop because of a problem. The details are in {LOG_FILE}")
        raise SystemExit(1) from None


def run() -> None:
    """Read the options, start RT, and show the window until the user closes it."""
    options = argparse.ArgumentParser(prog="rt", description="RT, a voice and text assistant for Windows")
    options.add_argument("--text-only", action="store_true", help="start without the microphone and voice")
    options.add_argument("--minimised", action="store_true", help="start in the taskbar")
    chosen = options.parse_args()
    if not (UI_FOLDER / "index.html").is_file():
        raise SystemExit(
            "The window is not built yet. Run: npm install && npm run build   (in the ui folder)"
        )

    if not is_first():
        if show_first():
            return
        raise SystemExit("RT is already running. Look for its window in the taskbar.")
    join_shortcut()
    explain_without_console()  # Not earlier, or a second copy would empty the log of the first.

    core = Core(chosen.text_only)
    core.start()
    try:
        webview.create_window(
            TITLE,
            core.url,
            width=FULL[0],
            height=FULL[1],
            min_size=(320, 320),
            background_color="#0b070f",
            minimized=chosen.minimised,
        )
        webview.start(icon=str(ICON))  # Returns when the window is closed.
    finally:
        core.stop()


if __name__ == "__main__":
    main()
