"""Tests that every action has the agreed risk level, and that odd arguments never reach one.

A new action fails the first test until it is added here, so nobody can add one without
deciding how risky it is.
"""

import pytest
from pydantic import ValidationError

from rt.tools import files, memory, screen, system, web
from rt.tools.registry import TOOLS

# name -> (risk, whether the result may contain text written by someone else)
AGREED = {
    "find_files": ("safe", True),
    "list_folder": ("safe", True),
    "read_document": ("safe", True),
    "preview_organise_folder": ("safe", True),
    "list_windows": ("safe", True),
    "system_status": ("safe", False),
    "open_file": ("changes", False),
    "create_file": ("changes", False),
    "create_folder": ("changes", False),
    "move_or_rename": ("changes", False),
    "copy_file": ("changes", False),
    "open_app": ("changes", False),
    "focus_window": ("safe", False),
    "arrange_window": ("safe", False),
    "set_volume": ("safe", False),
    "change_volume": ("safe", False),
    "mute": ("safe", False),
    "set_brightness": ("safe", False),
    "media_control": ("safe", False),
    "take_screenshot": ("changes", False),
    "lock_pc": ("changes", False),
    "cancel_power": ("safe", False),
    "search_web": ("changes", False),
    "open_website": ("changes", False),
    "play_youtube": ("changes", False),
    "read_web_page": ("changes", True),
    "delete_file": ("risky", False),
    "organise_folder": ("risky", False),
    "close_app": ("risky", False),
    "power": ("risky", False),
    "run_command": ("risky", True),
    "read_screen": ("safe", True),
    "scroll": ("safe", False),
    "type_text": ("risky", True),
    "type_and_enter": ("risky", True),
    "click": ("risky", True),
    "look_at_window": ("changes", True),
    "remember": ("changes", False),
    "forget": ("changes", False),
    "set_reminder": ("changes", False),
    "list_reminders": ("safe", False),
    "remove_reminder": ("changes", False),
    "reminder_done": ("changes", False),
}


def test_every_action_has_the_agreed_risk():
    """The table above and the code must match exactly."""
    modules = {module.__name__ for module in (files, memory, screen, system, web)}
    ours = {n: (t.risk.value, t.untrusted_output) for n, t in TOOLS.items() if t.run.__module__ in modules}
    assert ours == AGREED


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("set_volume", {"percent": 101}),
        ("set_volume", {"percent": "50"}),
        ("set_volume", {"percent": True}),
        ("change_volume", {"by": -101}),
        ("set_brightness", {"percent": -1}),
        ("mute", {"on": "yes"}),
        ("power", {"action": "format"}),
        ("power", {"action": "shut_down", "force": True}),
        ("arrange_window", {"name": "x", "action": "close"}),
        ("open_app", {"name": ""}),
        ("run_command", {"command": "x" * 2001}),
        ("run_command", {"command": "x", "timeout_seconds": 9999}),
        ("find_files", {"kind": "secrets"}),
        ("open_file", {"path": ""}),
        ("remember", {"text": " "}),
        ("remember", {"text": "x" * 201}),
        ("forget", {"text": ""}),
        ("set_reminder", {"text": "x", "in_minutes": -5}),
        ("set_reminder", {"text": "x", "in_minutes": 10_000_000}),
        ("set_reminder", {"text": "x", "in_minutes": 1.5}),
        ("set_reminder", {"text": "x", "in_minutes": 5, "repeat": "hourly"}),
        ("set_reminder", {"text": "x", "in_minutes": 5, "rang": True}),
        ("remove_reminder", {}),
        ("reminder_done", {"text": "x" * 301}),
        ("look_at_window", {"name": "paint"}),
        ("look_at_window", {"question": ""}),
        ("look_at_window", {"question": "x" * 501}),
        ("look_at_window", {"question": "x", "target": "7"}),
    ],
)
def test_odd_arguments_are_refused(name, args):
    """Out-of-range, wrong-type and invented arguments fail before the action runs."""
    with pytest.raises(ValidationError):
        TOOLS[name].arguments.model_validate(args)


def test_every_action_can_be_described_to_the_ai():
    """AI services need each action's arguments as JSON, and a description that is not too long."""
    for name in AGREED:
        assert TOOLS[name].schema()["type"] == "object"
        assert len(TOOLS[name].description) < 200, name
