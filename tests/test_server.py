"""Tests that only RT's own window can connect to the local server."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from rt.config import Settings
from rt.events import (
    Approval,
    ApprovalClosed,
    Error,
    NotebookShown,
    SendText,
    SettingsShown,
    StateChanged,
)
from rt.server import REFUSED, Hub, create_app

ORIGIN = "http://127.0.0.1:8765"
# The full address matters: the test client otherwise uses a host name that RT refuses.
WS = "ws://127.0.0.1:8765/ws"
HELLO = {"type": "hello", "token": "the-secret"}


@pytest.fixture
def server():
    """Start a test server that reports a state change for every message it accepts."""
    hub, received = Hub(), []

    async def on_message(message):
        """Record the message and send an event back."""
        received.append(message)
        await hub.emit(StateChanged(state="thinking"))

    app = create_app(hub, on_message, "the-secret", {ORIGIN})
    client = TestClient(app, base_url=ORIGIN)
    client.hub = hub  # Lets a test send events directly.
    return client, received


def test_window_with_the_secret_can_talk(server):
    """The normal case: connect, send text, receive an event."""
    client, received = server
    with client.websocket_connect(WS, headers={"origin": ORIGIN}) as window:
        window.send_json(HELLO)
        assert window.receive_json() == {"type": "state", "state": "idle"}
        window.send_json({"type": "text", "text": "ક્રોમ ખોલો"})
        assert window.receive_json() == {"type": "state", "state": "thinking"}
    assert received == [SendText(type="text", text="ક્રોમ ખોલો")]


def test_reconnecting_window_sees_open_questions(server):
    """A window that comes back sees the state and unanswered questions, but not closed ones."""
    client, _ = server

    async def earlier():
        """Ask two questions while no window is connected, and close one."""
        await client.hub.emit(StateChanged(state="acting"))
        for call_id in ("open", "closed"):
            question = Approval(id=call_id, tool="delete", args={}, reason="risky", expires_in=30)
            await client.hub.emit(question)
        await client.hub.emit(ApprovalClosed(id="closed", approved=False))

    asyncio.run(earlier())
    with client.websocket_connect(WS, headers={"origin": ORIGIN}) as window:
        window.send_json(HELLO)
        assert window.receive_json() == {"type": "state", "state": "acting"}
        question = window.receive_json()
        assert question["id"] == "open" and 0 < question["expires_in"] <= 30
        # The next event answers a new message, which proves the closed question was not sent.
        window.send_json({"type": "stop"})
        assert window.receive_json() == {"type": "state", "state": "thinking"}


def test_window_catches_up_with_settings_and_early_problems(server):
    """A late window gets the settings and the notebook, and hears once why something failed."""
    client, _ = server
    shown = SettingsShown(settings=Settings(), ready={}, recorded_words=[], voice=True, first_run=True)

    async def earlier():
        """Report everything while no window is connected."""
        await client.hub.emit(Error(text="No microphone."))
        await client.hub.emit(shown)
        await client.hub.emit(NotebookShown(notes=[], reminders=[]))

    asyncio.run(earlier())
    for expected in (["state", "settings", "notebook", "error"], ["state", "settings", "notebook"]):
        with client.websocket_connect(WS, headers={"origin": ORIGIN}) as window:
            window.send_json(HELLO)
            assert [window.receive_json()["type"] for _ in expected] == expected
            window.send_json({"type": "stop"})
            assert window.receive_json() == {"type": "state", "state": "thinking"}  # Nothing more was sent.


@pytest.mark.parametrize("headers", [{}, {"origin": "https://evil.example"}, {"origin": "null"}])
def test_other_websites_are_refused(server, headers):
    """A page from anywhere else cannot connect, even with the right secret."""
    client, received = server
    with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(WS, headers=headers):
        pass
    # This exact code proves the origin check refused it, not the host name check.
    assert refused.value.code == REFUSED
    assert received == []


def test_other_host_names_are_refused(server):
    """DNS rebinding makes a website's own name point at this PC, so other names are blocked."""
    client, _ = server
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("ws://evil.example/ws", headers={"origin": ORIGIN}),
    ):
        pass


@pytest.mark.parametrize(
    "first",
    [
        '{"type":"hello","token":"wrong"}',
        '{"type":"hello","token":5}',
        '{"type":"hello"}',
        "[]",
        "not json",
        '{"type":"text","text":"open chrome"}',
    ],
)
def test_wrong_secret_is_refused(server, first):
    """Without the secret the connection closes and nothing reaches RT."""
    client, received = server
    with client.websocket_connect(WS, headers={"origin": ORIGIN}) as window:
        window.send_text(first)
        # If the lock were ever removed, this would get a reply, so the test fails instead of hanging.
        window.send_json({"type": "stop"})
        with pytest.raises(WebSocketDisconnect) as refused:
            window.receive_json()
        assert refused.value.code == REFUSED
    assert received == []


@pytest.mark.parametrize("bad", ["not json", '{"type":"run"}', '{"type":"text","text":""}',
                                 '{"type":"stop","extra":1}'])  # fmt: skip
def test_bad_messages_do_not_break_the_connection(server, bad):
    """A bad message gets an error, and the next good one still works."""
    client, received = server
    with client.websocket_connect(WS, headers={"origin": ORIGIN}) as window:
        window.send_json(HELLO)
        assert window.receive_json()["type"] == "state"
        window.send_text(bad)
        assert window.receive_json()["type"] == "error"
        window.send_json({"type": "stop"})
        assert window.receive_json()["type"] == "state"
    assert len(received) == 1
