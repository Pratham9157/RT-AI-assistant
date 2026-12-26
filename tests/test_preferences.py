"""Tests for the Settings screen's side of the core. Nothing touches the real settings, keys or microphone."""

import asyncio
import json
import threading
import time

import pytest

from rt.config import Settings, load_settings
from rt.events import Error, Recording, SettingsShown, Stop, parse_client_message
from rt.preferences import Preferences
from rt.voice import listener, models, wake


class World:
    """Stand-ins for the window, the app and the voice files, with a log of what happened."""

    def __init__(self, folder):
        """Start with default settings that were never saved."""
        self.settings, self.file = Settings(), folder / "settings.json"
        self.events, self.log, self.keys, self.words = [], [], {}, []
        self.voice = True

    async def emit(self, event):
        """Act as the window. Settings are copied, because the real window gets them as text."""
        self.events.append(event.model_copy(deep=True))

    async def on_message(self, message):
        """Act as the app receiving an ordinary message."""
        self.log.append(message.type)

    async def stop(self):
        """Act as the app going silent."""
        self.log.append("app silent")

    async def close(self):
        """Act as the app shutting down."""
        self.log.append("app closed")

    def close_microphone(self):
        """Act as the app letting go of the microphone."""
        self.log.append("mic free")

    def start(self):
        """Act as the app waiting for the wake word again."""
        self.log.append("mic back")

    def restart_microphone(self):
        """Act as the app using new listening settings."""
        self.log.append("mic restarted")

    async def check_ready(self):
        """Act as the AIs."""
        return {"claude_code": True, "gemini": False, "groq": False, "xai": False, "ollama": False}

    def play(self, steps):
        """Run some steps with a Preferences object, then shut it down."""

        async def go():
            """Run inside one event loop."""
            preferences = Preferences(self, self.settings, self, self.check_ready, self.voice, self.file)

            async def send(**message):
                """Send a message exactly as the window does."""
                await preferences.on_message(parse_client_message(json.dumps(message)))

            await steps(send, preferences)
            await preferences.close()

        asyncio.run(go())

    def last(self, kind):
        """Return the newest event of one kind."""
        return next(event for event in reversed(self.events) if isinstance(event, kind))


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Replace the keys, the recorded words and the microphone."""
    here = World(tmp_path)

    def set_key(provider, key):
        """Act as Windows Credential Manager."""
        here.keys[provider] = key

    def save_word(name, samples):
        """Act as learning a word."""
        here.log.append(f"learned {name} from {samples}")
        here.words.append(name)

    def record(on_level, stop):
        """Act as the user saying the word."""
        here.log.append("recorded")
        on_level(0.5)
        return "sound"

    monkeypatch.setattr("rt.preferences.set_key", set_key)
    monkeypatch.setattr("rt.preferences.get_key", lambda owner: "a key" if owner == "sarvam" else None)
    # Replaced for every test, so none can ever change what starts with the real Windows.
    monkeypatch.setattr("rt.preferences.start_with_windows", lambda on: here.log.append(f"startup {on}"))
    monkeypatch.setattr(listener, "record_sample", record)
    monkeypatch.setattr(models, "whisper_model", lambda: None)
    monkeypatch.setattr(wake, "save_recorded_word", save_word)
    monkeypatch.setattr(wake, "recorded_words", lambda: [wake.RecordedWord(n, [], []) for n in here.words])
    monkeypatch.setattr(wake, "delete_recorded_word", here.words.remove)
    return here


async def finished(world, status):
    """Wait until a recording has ended in one way, and the window was updated."""
    for _ in range(200):
        if any(isinstance(e, Recording) and e.status == status for e in world.events) and isinstance(
            world.events[-1], SettingsShown
        ):
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"The recording never became {status}: {world.events}")


def test_opening_shows_everything(world):
    """The window learns what is ready, and that this is the first run."""

    async def steps(send, preferences):
        """Open Settings."""
        await send(type="open_settings")
        await asyncio.sleep(0.01)

    world.play(steps)
    shown = world.last(SettingsShown)
    assert shown.ready["sarvam"]  # A saved key is enough. Using it would cost the user something.
    assert shown.ready["claude_code"] and shown.first_run and shown.voice and not world.file.exists()


def test_a_change_works_at_once_and_is_kept(world):
    """Every part sees the change, and it is still there next time. Only some need the microphone."""

    async def steps(send, preferences):
        """Change something ordinary, then something about listening."""
        shared = world.settings
        await send(type="save_settings", settings=Settings(voice_replies=False).model_dump())
        assert world.settings is shared and not shared.voice_replies and world.log == []
        await send(type="save_settings", settings=Settings(wake_words=["Jarvis"]).model_dump())
        assert world.log == ["mic restarted"]

    world.play(steps)
    assert load_settings(world.file).wake_words == ["Jarvis"]
    assert world.last(SettingsShown).first_run is False


def test_starting_with_windows(world, monkeypatch):
    """Windows is only asked when this setting changes. If it refuses, the rest is still saved."""

    async def steps(send, preferences):
        """Turn it on, change something else, and then turn it off while Windows refuses."""
        await send(type="save_settings", settings=Settings(start_with_windows=True).model_dump())
        await send(
            type="save_settings", settings=Settings(start_with_windows=True, voice="male").model_dump()
        )
        assert world.log == ["startup True"]
        monkeypatch.setattr("rt.preferences.start_with_windows", lambda on: 1 / 0)
        await send(type="save_settings", settings=Settings(voice_replies=False).model_dump())

    world.play(steps)
    saved = load_settings(world.file)
    assert saved.start_with_windows and not saved.voice_replies
    assert world.last(SettingsShown).settings == saved
    assert "did not let RT change" in world.last(Error).text


def test_a_key_is_kept_but_never_sent_back(world):
    """The window only learns that a key exists."""

    async def steps(send, preferences):
        """Save a key with spaces around it, as happens when copying, then remove it."""
        await send(type="save_key", provider="groq", key="  gsk_secret123\n")
        assert world.keys == {"groq": "gsk_secret123"} and world.last(SettingsShown).ready["groq"]
        await send(type="save_key", provider="groq", key="")
        assert world.keys == {"groq": ""} and not world.last(SettingsShown).ready["groq"]

    world.play(steps)
    assert "secret123" not in str(world.events)


def test_an_older_check_does_not_undo_a_new_key(world):
    """A user can save a key while RT is still looking which AIs are ready."""

    async def steps(send, preferences):
        """Save a key during the first check, and let both that check and a newer one finish."""
        go_on, checks = asyncio.Event(), []

        async def slow_check():
            """Look at the keys first, and answer later."""
            found = {"groq": bool(world.keys.get("groq"))}
            checks.append(found)
            await go_on.wait()
            return found

        preferences._check_ready = slow_check
        await send(type="open_settings")
        await asyncio.sleep(0)
        await send(type="save_key", provider="groq", key="gsk_secret123")
        go_on.set()
        await asyncio.sleep(0.02)
        assert checks == [{"groq": False}, {"groq": True}]
        assert [e.ready["groq"] for e in world.events if isinstance(e, SettingsShown)] == [True, True]

    world.play(steps)


def test_key_problems_do_not_reveal_the_key(world, monkeypatch):
    """Neither a refused key nor a failing Credential Manager puts the key on screen."""

    def broken(provider, key):
        """Fail with the key in the message."""
        raise OSError(f"cannot store {key}")

    async def steps(send, preferences):
        """Paste a sentence, then fail to save a good key."""
        await send(type="save_key", provider="groq", key="my key is secret123")
        assert world.keys == {} and "copy it again" in world.last(Error).text
        monkeypatch.setattr("rt.preferences.set_key", broken)
        await send(type="save_key", provider="groq", key="secret123")

    world.play(steps)
    assert "OSError" in world.last(Error).text and "secret123" not in str(world.events)


def test_recording_a_wake_word(world):
    """The user is asked three times, with the microphone free, and RT then listens for the word."""

    async def steps(send, preferences):
        """Record a word, then delete it."""
        await send(type="record_word", name="जार्विस")
        await finished(world, "saved")
        assert world.last(SettingsShown).recorded_words == ["जार्विस"]
        await send(type="delete_word", name="जार्विस")

    world.play(steps)
    steps_shown = [e.step for e in world.events if isinstance(e, Recording) and e.status == "speak"]
    assert steps_shown == [1, 2, 3] and world.last(SettingsShown).recorded_words == []
    assert world.log == ["app silent", "mic free", "recorded", "recorded", "recorded",
                         "learned जार्विस from ['sound', 'sound', 'sound']", "mic back", "mic restarted",
                         "app closed"]  # fmt: skip


@pytest.mark.parametrize("enough", [4, 5, None])
def test_rt_asks_once_more(world, monkeypatch, enough):
    """If the recordings do not match, RT asks again, up to five times, and then explains."""

    def save_word(name, samples):
        """Need a certain number of recordings."""
        if enough is None or len(samples) < enough:
            raise wake.RecordAgain("Please try a quieter room.")
        world.words.append(name)

    async def steps(send, preferences):
        """Record a word."""
        monkeypatch.setattr(wake, "save_recorded_word", save_word)
        await send(type="record_word", name="go")
        await finished(world, "saved" if enough else "failed")

    world.play(steps)
    asked = [(e.step, e.steps, bool(e.text)) for e in world.events if isinstance(e, Recording) and e.step]
    assert asked == [(1, 3, False), (2, 3, False), (3, 3, False), (4, 4, True), (5, 5, True)][: enough or 5]
    assert world.words == (["go"] if enough else [])
    assert world.last(Recording).text == ("" if enough else "Please try a quieter room.")


def test_missing_speech_model_is_explained_before_recording(world, monkeypatch):
    """Without internet on the first day, the user is not asked to speak for nothing."""

    def offline():
        """Fail as a download does."""
        raise OSError("getaddrinfo failed")

    async def steps(send, preferences):
        """Try to record."""
        monkeypatch.setattr(models, "whisper_model", offline)
        await send(type="record_word", name="x")
        await finished(world, "failed")

    world.play(steps)
    text = world.last(Recording).text
    assert "internet" in text and "getaddrinfo" not in text and "recorded" not in world.log


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        (ValueError("Please choose a longer one."), "longer one"),
        (RuntimeError("PaError -9999"), "microphone"),
    ],
)
def test_failed_recording_is_explained(world, monkeypatch, problem, expected):
    """The user reads advice, not a technical message, and RT listens again."""

    def fail(on_level, stop):
        """Fail as the microphone or the check of the word does."""
        raise problem

    async def steps(send, preferences):
        """Try to record."""
        monkeypatch.setattr(listener, "record_sample", fail)
        await send(type="record_word", name="x")
        await finished(world, "failed")

    world.play(steps)
    text = world.last(Recording).text
    assert expected in text and "-9999" not in text and "mic back" in world.log


@pytest.mark.parametrize("next_message", [{"type": "stop"}, {"type": "listen"}])
def test_anything_else_ends_the_recording(world, monkeypatch, next_message):
    """Stop, or any other action, frees the microphone before RT goes on."""
    recording = threading.Event()

    def wait(on_level, stop):
        """Record until told to stop."""
        recording.set()
        assert stop.wait(3)
        world.log.append("released")
        return "sound"

    async def steps(send, preferences):
        """Interrupt the first repetition."""
        monkeypatch.setattr(listener, "record_sample", wait)
        await send(type="record_word", name="x")
        await asyncio.to_thread(recording.wait, 3)
        await send(**next_message)
        assert world.last(Recording).status == "stopped"

    began = time.monotonic()
    world.play(steps)
    assert "released" in world.log and world.words == [] and time.monotonic() - began < 2
    assert world.log.index("mic back") < world.log.index(next_message["type"])


def test_recording_without_voice_is_refused(world, monkeypatch):
    """With --text-only, RT never opens the microphone."""
    world.voice = False

    async def steps(send, preferences):
        """Try to record."""
        await send(type="record_word", name="x")
        await finished(world, "failed")

    world.play(steps)
    assert "--text-only" in world.last(Recording).text and "recorded" not in world.log


def test_other_messages_reach_the_app(world):
    """Ordinary use does not change."""

    async def steps(send, preferences):
        """Send ordinary messages."""
        await send(type="text", text="hi")
        await preferences.on_message(Stop(type="stop"))

    world.play(steps)
    assert world.log == ["text", "stop", "app closed"] and world.events == []
