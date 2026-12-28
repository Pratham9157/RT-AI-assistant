"""Tests that settings are saved safely and never contain API keys."""

import contextlib
from pathlib import Path
from typing import get_args

import keyring
import pytest
from pydantic import ValidationError

from rt.config import (
    KEYRING_SERVICE,
    MALE_VOICES,
    Routine,
    Settings,
    VoiceName,
    get_key,
    load_settings,
    replace_file,
    save_settings,
    set_key,
)


def test_settings_survive_saving_and_loading(tmp_path):
    """What is saved is what is loaded, and no temporary file is left behind."""
    path = tmp_path / "RT" / "settings.json"
    chosen = Settings(claude_code_enabled=True, provider_order=["ollama"], colours="moonlight")
    save_settings(chosen, path)
    assert load_settings(path) == chosen
    assert [p.name for p in path.parent.iterdir()] == ["settings.json"]


def test_defaults_for_a_new_user(tmp_path):
    """With no file, everything that needs the user's own choice is off."""
    new = load_settings(tmp_path / "none.json")
    assert not (new.claude_code_enabled or new.wake_word_enabled)
    assert not (new.pictures_enabled or new.start_with_windows or new.only_ask_if_dangerous)


@pytest.mark.parametrize(("old", "new"), [("female", "ava"), ("male", "andrew"), ("madhur", "madhur")])
def test_a_voice_from_an_older_version_still_counts(tmp_path, old, new):
    """Version 0.3 only knew "female" and "male". Such a file must not lose all other settings."""
    path = tmp_path / "settings.json"
    path.write_text(f'{{"voice": "{old}", "language": "gu"}}', encoding="utf-8")
    settings = load_settings(path)
    assert settings.voice == new and settings.language == "gu"
    assert settings.voice_is_male == (new != "ava") and set(MALE_VOICES) < set(get_args(VoiceName))


def test_damaged_file_is_kept_and_defaults_used(tmp_path):
    """RT still starts, and the user's old file is not lost."""
    path = tmp_path / "settings.json"
    path.write_text("{broken", encoding="utf-8")
    assert load_settings(path) == Settings()
    assert (tmp_path / "settings.broken.json").read_text(encoding="utf-8") == "{broken"


@pytest.mark.parametrize(("refusals", "saved"), [(3, "new"), (99, "old")])
def test_a_file_that_is_held_for_a_moment(tmp_path, monkeypatch, refusals, saved):
    """A virus scanner can hold a new file briefly. RT tries again, and gives up without damage."""
    path, left = tmp_path / "file.json", [refusals]
    path.write_text("old", encoding="utf-8")
    swap = Path.replace

    def refuse(self, target):
        """Act as Windows while another program holds the file."""
        if left[0]:
            left[0] -= 1
            raise PermissionError("[WinError 5] Access is denied")
        return swap(self, target)

    monkeypatch.setattr(Path, "replace", refuse)
    monkeypatch.setattr("rt.config.time.sleep", lambda seconds: None)
    with contextlib.nullcontext() if saved == "new" else pytest.raises(PermissionError):
        replace_file(path, "new")
    assert path.read_text(encoding="utf-8") == saved


@pytest.mark.parametrize(
    "hidden",
    [
        "\u202e",
        "\u200b",
        "\U000e0041",
        "\u3164",
        "\u2800",
        "\U000e0101",
        "\ufe00",
        "\u200d" * 3,
        "\u2028",
        "\t",
    ],
)
def test_a_routine_cannot_hide_anything(hidden):
    """A routine copied from a website could otherwise carry an order that the user never sees."""
    for name, steps in ((f"Good{hidden}night", "Lock"), ("Good night", f"Lock\nthe{hidden}PC")):
        with pytest.raises(ValidationError):
            Routine(name=name, steps=steps)


def test_ordinary_routines_are_fine():
    """Several lines, emoji, and the invisible letters that Hindi and Gujarati spelling needs."""
    for text in ("શુભ રાત્રી", "क्\u200dष and रा\u200cम", "Love \u2764\ufe0f\u200d\U0001f525", "C++ (10 %)"):
        assert Routine(name=text, steps=f"{text}\n{text}").name == text


def test_routines_stay_few_and_short():
    """The AI gets them with every request, and small models have little room."""
    ten = [Routine(name="n" * 40, steps="s" * 400)] * 10
    assert len(Settings(routines=ten).routines) == 10
    for wrong in (
        lambda: Settings(routines=[*ten, ten[0]]),
        lambda: Routine(name="n" * 41, steps="s"),
        lambda: Routine(name="n", steps="s" * 401),
    ):
        with pytest.raises(ValidationError):
            wrong()


def test_no_setting_could_hold_a_key():
    """Keys belong in Windows Credential Manager, so no setting may be named like one."""
    assert not [name for name in Settings.model_fields if "key" in name or "token" in name]


def test_keys_can_be_saved_and_removed(monkeypatch):
    """An empty key removes the saved one, and removing twice is fine."""
    vault = {}
    monkeypatch.setattr(keyring, "get_password", lambda *where: vault.get(where))
    monkeypatch.setattr(
        keyring, "set_password", lambda service, name, key: vault.update({(service, name): key})
    )
    monkeypatch.setattr(keyring, "delete_password", lambda *where: vault.pop(where))
    set_key("groq", "abc")
    assert get_key("groq") == "abc" and vault == {(KEYRING_SERVICE, "groq"): "abc"}
    set_key("groq", "")
    set_key("groq", "")
    assert get_key("groq") is None and vault == {}


def test_wake_words_are_tidied_and_limited():
    """Spaces are removed. An empty word would match everything, so it is refused."""
    assert Settings(wake_words=["  Jarvis "]).wake_words == ["Jarvis"]
    for bad in ([" "], ["x" * 41], ["a"] * 11):
        with pytest.raises(ValidationError):
            Settings(wake_words=bad)
