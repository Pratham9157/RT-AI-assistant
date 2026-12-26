"""The locked local server that connects the window to the Python core.

Why it is locked: any website open in a browser can try to contact programs on this PC. RT can
control the PC, so three checks keep others out: the address used, the page asking, and a
secret created each time RT starts.
"""

import asyncio
import secrets
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from rt.events import (
    Approval,
    ApprovalClosed,
    Choice,
    ChoiceClosed,
    ClientMessage,
    Error,
    Event,
    NotebookShown,
    PcShown,
    SettingsShown,
    StateChanged,
    Talking,
    parse_client_message,
)

HELLO_TIMEOUT = 5.0  # Seconds a new connection has to send the secret.
REFUSED = 1008  # The standard WebSocket code for "not allowed".


class Hub:
    """Keeps track of open windows and sends events to all of them."""

    def __init__(self) -> None:
        """Start with no windows connected."""
        self._windows: set[WebSocket] = set()
        # What a window needs to catch up if it connects late or reconnects.
        self._state = StateChanged(state="idle")
        # Open questions and when they expire.
        self._questions: dict[str, tuple[Approval | Choice, float]] = {}
        self._settings: SettingsShown | None = None
        self._notebook: NotebookShown | None = None
        self._pc: PcShown | None = None
        self._talking: Talking | None = None
        self._unseen: list[Error] = []  # Problems from while no window was open, such as at the start.

    async def emit(self, event: Event) -> None:
        """Send one event to every window, and forget windows that have closed."""
        match event:
            case StateChanged():
                self._state = event
            case Approval() | Choice():
                self._questions[event.id] = (event, time.monotonic() + event.expires_in)
            case ApprovalClosed() | ChoiceClosed():
                self._questions.pop(event.id, None)
            case SettingsShown():
                self._settings = event
            case NotebookShown():
                self._notebook = event
            case PcShown():
                self._pc = event
            case Talking():
                self._talking = event
            case Error() if not self._windows:
                self._unseen = [*self._unseen, event][-3:]
        for window in list(self._windows):
            try:
                await window.send_text(event.model_dump_json())
            except (WebSocketDisconnect, RuntimeError):  # Raised when that window has just closed.
                self._windows.discard(window)

    async def serve(self, window: WebSocket, on_message: Callable[[ClientMessage], Awaitable[None]]) -> None:
        """Pass one window's messages to RT until it closes."""
        try:
            # Catch up before joining, so older news cannot arrive after newer news.
            unseen, self._unseen = self._unseen, []
            for event in (self._state, self._talking, self._settings, self._notebook, self._pc, *unseen):
                if event:
                    await window.send_text(event.model_dump_json())
            for question, deadline in list(self._questions.values()):
                left = max(0.0, deadline - time.monotonic())
                await window.send_text(question.model_copy(update={"expires_in": left}).model_dump_json())
            self._windows.add(window)
            while True:
                raw = await window.receive_text()
                try:
                    message = parse_client_message(raw)
                except ValidationError:
                    # The details stay out of the reply because they could repeat private text.
                    reply = Error(text="RT did not understand that message.")
                    await window.send_text(reply.model_dump_json())
                    continue
                await on_message(message)
        except WebSocketDisconnect:
            pass  # The window was closed, which is normal.
        finally:
            self._windows.discard(window)


def create_app(
    hub: Hub,
    on_message: Callable[[ClientMessage], Awaitable[None]],
    token: str,
    origins: set[str],
    ui_folder: Path | None = None,
) -> FastAPI:
    """Build the server.

    on_message must return quickly and do long work in a separate task. Otherwise the user could
    not answer a question or press Stop while RT is busy.
    """
    # The automatic API pages are turned off because nobody needs them here.
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # Check 1: refuse other host names, which blocks a trick called DNS rebinding.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.websocket("/ws")
    async def connect(window: WebSocket) -> None:
        """Check a new connection, then serve it."""
        # Check 2: browsers always say which page is connecting, and pages cannot fake it.
        if window.headers.get("origin") not in origins:
            await window.close(REFUSED)
            return
        await window.accept()

        # Check 3: the first message must contain this session's secret.
        try:
            hello = await asyncio.wait_for(window.receive_json(), HELLO_TIMEOUT)
        except WebSocketDisconnect:
            return
        except (TimeoutError, ValueError, KeyError):  # Too slow, not JSON, or not text.
            hello = None
        given = hello.get("token") if isinstance(hello, dict) and hello.get("type") == "hello" else None
        # compare_digest takes the same time for any wrong guess, so timing reveals nothing.
        if not isinstance(given, str) or not secrets.compare_digest(given.encode(), token.encode()):
            await window.close(REFUSED)
            return

        await hub.serve(window, on_message)

    # Serve the built window files. This goes last because "/" would otherwise catch "/ws".
    if ui_folder and ui_folder.is_dir():
        app.mount("/", StaticFiles(directory=ui_folder, html=True))
    return app
