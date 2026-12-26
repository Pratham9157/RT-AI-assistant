"""What the Settings screen can do: change settings, keep API keys, and record wake words.

Safety: only RT's own window can send these requests. The AI has no action for any of them, so a
web page that tricks the AI can neither read a key nor turn a setting off.
"""

import asyncio
import contextlib
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path

from rt.app import NO_MICROPHONE, App
from rt.config import SETTINGS_FILE, KeyOwner, ProviderName, Settings, get_key, save_settings, set_key
from rt.events import (
    ClientMessage,
    DeleteWord,
    Error,
    Level,
    OpenSettings,
    Recording,
    RecordWord,
    SaveKey,
    SaveSettings,
    SettingsShown,
    StateChanged,
)
from rt.server import Hub
from rt.setup import start_with_windows

ONCE_MORE = "One recording sounded different from the others, so once more, please."
NO_MODEL = "RT could not load what it needs to compare recordings. Please check the internet connection."
# A change to one of these only takes effect when the microphone is opened again.
FOR_LISTENING = ("wake_word_enabled", "wake_words", "language")


class Preferences:
    """Answers the Settings screen, and passes every other message on to the app."""

    def __init__(
        self,
        hub: Hub,
        settings: Settings,
        app: App,
        check_ready: Callable[[], Awaitable[dict[ProviderName, bool]]],
        voice: bool,
        file: Path = SETTINGS_FILE,
    ) -> None:
        """Remember the parts. The settings object is shared, so a change reaches every part at once."""
        self._hub, self._settings, self._app = hub, settings, app
        self._check_ready, self._voice, self._file = check_ready, voice, file
        self._ready: dict[KeyOwner, bool] = {}
        self._checking: asyncio.Task[None] | None = None
        self._recording: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Prepare what the window needs to know when it opens."""
        if self._checking:
            self._checking.cancel()
        # In a task, because looking for Ollama can take a second.
        self._checking = asyncio.create_task(self._check())

    async def close(self) -> None:
        """Shut RT down. The recording goes first, because it opens the microphone again when it ends."""
        await self._stop_recording()
        await self._app.close()

    async def on_message(self, message: ClientMessage) -> None:
        """React to the window. Returns quickly, so Stop always gets through."""
        # Whatever the user does next, the microphone must not keep recording.
        await self._stop_recording()
        try:
            match message:
                case OpenSettings():
                    self.start()
                case SaveSettings(settings=new):
                    await self._save(new)
                case SaveKey(provider=provider, key=key):
                    await self._save_key(provider, key.get_secret_value().strip())
                case RecordWord(name=name):
                    await self._app.stop()  # RT's own voice must not end up in the recording.
                    self._recording = asyncio.create_task(self._record(name))
                case DeleteWord(name=name):
                    from rt.voice.wake import delete_recorded_word

                    delete_recorded_word(name)
                    self._app.restart_microphone()
                    await self._show()
                case _:
                    await self._app.on_message(message)
        except Exception as error:  # For example a full disk, or Credential Manager refusing.
            # Only the kind of error is shown, because its text could repeat a key.
            await self._hub.emit(Error(text=f"RT could not do that ({type(error).__name__})."))

    async def _check(self) -> None:
        """Find out which AIs can be used, then update the window."""
        self._ready = {**await self._check_ready(), "sarvam": bool(get_key("sarvam"))}
        await self._show()

    async def _show(self) -> None:
        """Send the window everything it shows."""
        from rt.voice.wake import recorded_words

        await self._hub.emit(
            SettingsShown(
                settings=self._settings,
                ready=self._ready,
                recorded_words=[word.name for word in recorded_words()],
                voice=self._voice,
                first_run=not self._file.exists(),
            )
        )

    async def _save(self, new: Settings) -> None:
        """Use the new settings at once, and keep them for next time."""
        before = self._settings.start_with_windows
        if new.start_with_windows != before:
            try:
                await asyncio.to_thread(start_with_windows, new.start_with_windows)
            except Exception as error:  # Windows has many error types. The other settings are still saved.
                new = new.model_copy(update={"start_with_windows": before})
                text = f"Windows did not let RT change whether it starts by itself ({type(error).__name__})."
                await self._hub.emit(Error(text=text))
        restart = any(getattr(new, name) != getattr(self._settings, name) for name in FOR_LISTENING)
        # Change the shared object instead of replacing it, because the other parts hold it too.
        for name in Settings.model_fields:
            setattr(self._settings, name, getattr(new, name))
        if restart:
            self._app.restart_microphone()
        save_settings(self._settings, self._file)
        await self._show()

    async def _save_key(self, provider: KeyOwner, key: str) -> None:
        """Keep a key in Windows Credential Manager, or remove it if it is empty."""
        # Keys only have plain letters, digits and signs. This catches a sentence pasted by mistake.
        if not (key.isascii() and key.isprintable()) or " " in key:
            await self._hub.emit(Error(text="That does not look like an API key. Please copy it again."))
            return
        set_key(provider, key)
        self._ready[provider] = bool(key)
        await self._show()
        if self._checking and not self._checking.done():
            self.start()  # That check began before the key changed, so its result would be out of date.

    # ---------- Recording a wake word ----------

    async def _stop_recording(self) -> None:
        """Cancel a recording, and wait until the microphone is free again."""
        if self._recording:
            self._recording.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._recording
            self._recording = None

    async def _record(self, name: str) -> None:
        """Ask for the word several times, learn it, and tell the window how it went."""
        from rt.voice.listener import record_sample
        from rt.voice.models import whisper_model
        from rt.voice.wake import MAX_SAMPLES, MIN_SAMPLES, RecordAgain, save_recorded_word

        loop, stop, samples = asyncio.get_running_loop(), threading.Event(), []
        status, text = "stopped", ""

        def show_level(value: float) -> None:
            """Move the meter in the window. Called from the recording thread."""
            asyncio.run_coroutine_threadsafe(self._hub.emit(Level(value=value)), loop)

        self._app.close_microphone()  # Only one part can use it at a time.
        try:
            if not self._voice:
                raise ValueError("RT was started without voice. Restart it without --text-only to record.")
            # Load this first, or a problem with it would only appear after the user has spoken.
            try:
                await asyncio.to_thread(whisper_model)
            except Exception as error:
                raise ValueError(NO_MODEL) from error
            await self._hub.emit(StateChanged(state="listening"))
            while status != "saved":
                step = len(samples) + 1
                more = ONCE_MORE if step > MIN_SAMPLES else ""
                await self._hub.emit(
                    Recording(name=name, status="speak", step=step, steps=max(step, MIN_SAMPLES), text=more)
                )
                samples.append(await asyncio.to_thread(record_sample, show_level, stop=stop))
                if step < MIN_SAMPLES:
                    continue
                try:
                    await asyncio.to_thread(save_recorded_word, name, samples)
                    status = "saved"
                except RecordAgain:
                    # A cough or a cut-off start is normal, so ask again instead of giving up.
                    if step == MAX_SAMPLES:
                        raise
        except (TimeoutError, ValueError) as error:  # These are written for the user.
            status, text = "failed", str(error)
        except Exception:  # The sound system has many error types, and all mean the same to the user.
            status, text = "failed", NO_MICROPHONE
        finally:
            stop.set()  # A thread cannot be cancelled, so it is asked to let go of the microphone.
            await self._hub.emit(StateChanged(state="idle"))
            await self._hub.emit(Recording(name=name, status=status, text=text))
            self._app.start()  # Wait for the wake word again, now including the new one.
            await self._show()
