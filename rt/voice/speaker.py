"""RT's voice: turns text into speech in Hindi, Gujarati and English.

How it works: the reply is split into sentences. Each is sent to Microsoft's online voices, a few
at a time, and playing starts as soon as the first one is ready. If the service fails, a voice
installed in Windows is used instead.

Which voices: Ava, Emma, Andrew and Brian were made for conversations and speak many languages, so RT stays
the same person when the language changes. They skip Gujarati letters, though. Those are written in Hindi
letters for them, which stand for the same sounds. Swara and Madhur are Microsoft's voices for India, with a
partner for each other language. Priya, Ritu, Shubh and Ratan sound the most natural in Hindi and Gujarati.
They come from Sarvam and need the user's own key. See sarvam.py.
"""

import asyncio
import io
import itertools
import re
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, get_args

import aiohttp  # Used by edge-tts, and needed here to recognise its "no connection" error.
import edge_tts
import numpy as np
import soundfile

from rt.config import MALE_VOICES, SarvamVoice, Settings, VoiceName
from rt.voice import audio
from rt.voice.sarvam import Sarvam
from rt.voice.spoken import spoken

Language = Literal["hi", "gu", "en"]

INDIAN_WOMAN: dict[Language, str] = {
    "hi": "hi-IN-SwaraNeural",
    "gu": "gu-IN-DhwaniNeural",
    "en": "en-IN-NeerjaExpressiveNeural",
}
INDIAN_MAN: dict[Language, str] = {
    "hi": "hi-IN-MadhurNeural",
    "gu": "gu-IN-NiranjanNeural",
    "en": "en-IN-PrabhatNeural",
}
VOICES: dict[VoiceName, dict[Language, str]] = {
    **{  # One voice for all languages.
        name: dict.fromkeys(("hi", "gu", "en"), f"en-US-{name.title()}MultilingualNeural")
        for name in ("ava", "emma", "andrew", "brian")
    },
    "swara": INDIAN_WOMAN,
    "madhur": INDIAN_MAN,
    # These read for Sarvam's voices when Sarvam cannot.
    **{name: INDIAN_MAN if name in MALE_VOICES else INDIAN_WOMAN for name in get_args(SarvamVoice)},
}
# Windows language codes, best match first. English prefers India, then Britain, then the US.
WINDOWS_CODES: dict[Language, list[str]] = {"hi": ["439"], "gu": ["447"], "en": ["4009", "809", "409"]}
LANGUAGE_NAMES: dict[Language, str] = {"hi": "Hindi", "gu": "Gujarati", "en": "English"}

MAX_REQUESTS = 3  # The service closed connections when 22 requests were sent at once.
TRIES = 3
PAUSE = 0.25  # Seconds of silence after a sentence. The service adds about 0.9, which made RT slow.
RETRY_DELAY = 0.5  # Seconds before the second try. The third waits twice as long.
# Seconds to go back after a pause. The speakers take sound early, so the last bit before it was never heard.
STEP_BACK = 0.3

# The sentences RT is saying now and said just before. The listener reads this, so that RT saying
# its own name does not wake it. Two are kept because the listener runs slightly behind.
recently_said: deque[str] = deque(maxlen=2)


class NoVoiceError(RuntimeError):
    """No voice can speak this language right now, so the reply should be shown as text."""

    def __init__(self, language: Language) -> None:
        """Remember the language, and explain the problem in words the user can read."""
        self.language = language
        super().__init__(
            f"No {LANGUAGE_NAMES[language]} voice is available. The online voice service did not "
            f"answer, and Windows has no {LANGUAGE_NAMES[language]} voice installed."
        )


# ---------- Choosing the voice ----------


@dataclass(frozen=True)
class Piece:
    """Some text to be read by one voice."""

    text: str
    language: Language


def _script(word: str) -> Language | None:
    """Return the language of a word from its letters, or None if it has none, such as "10:30"."""
    for letter in word:
        if "\u0900" <= letter <= "\u097f":
            return "hi"
        if "\u0a80" <= letter <= "\u0aff":
            return "gu"
        if letter.isalpha():
            return "en"
    return None


def split(text: str) -> list[Piece]:
    """Split a reply into sentences, and choose a voice for each.

    A few English words inside a Hindi or Gujarati sentence stay with that sentence's voice, as in
    "मैंने Chrome खोल दिया". Changing voice for one word would sound broken. Five or more in a row
    are probably a quote or a title, so they get the English voice.
    """
    pieces: list[Piece] = []
    # Split after punctuation only when a space follows, so "3.5" and "notes.txt" stay whole.
    for sentence in re.split(r"(?<=[.!?।॥])\s+|\n+", text):
        words = sentence.split()
        scripts = [_script(word) for word in words]
        indian = Counter(script for script in scripts if script in ("hi", "gu"))
        # Words without letters follow the voice that is already speaking.
        language = pieces[-1].language if pieces else "en"
        if indian:
            language = indian.most_common(1)[0][0]
        elif "en" in scripts:
            language = "en"

        voices: list[Language] = []
        for is_indian, group in itertools.groupby(scripts, key=lambda script: script in ("hi", "gu")):
            run = list(group)
            if is_indian:
                voices += run
            elif indian and run.count("en") < 5:
                voices += [voices[-1] if voices else language] * len(run)
            else:
                voices += ["en" if "en" in run else language] * len(run)

        # Join neighbouring words that share a voice.
        for voice, pairs in itertools.groupby(zip(voices, words, strict=True), key=lambda pair: pair[0]):
            joined = " ".join(word for _, word in pairs)
            # The service fails on text with nothing to say, such as "..." or an emoji.
            if any(letter.isalnum() for letter in joined):
                pieces.append(Piece(joined, voice))
    return pieces


# ---------- Making the sound ----------


# The voices take the text for Hindi, which has no such letters, and skipped them: "મળી" (found) became "મી",
# and "બૅટરી" (battery) became "ડરી". So each is replaced by the closest one that Hindi has.
CLOSEST = str.maketrans({"ळ": "ल", "ॅ": "ै", "ऍ": "ऐ", "ः": None})


def in_hindi_letters(text: str) -> str:
    """Write Gujarati with Hindi letters. Unicode keeps both alphabets in the same order, 384 places apart."""
    if not any("\u0a80" <= c <= "\u0aff" for c in text):
        return text  # Hindi stays as it is.
    return "".join(chr(ord(c) - 384) if "\u0a80" <= c <= "\u0aff" else c for c in text).translate(CLOSEST)


async def _online_voice(piece: Piece, name: str) -> np.ndarray:
    """Ask one of Microsoft's voices to read some text."""
    text = in_hindi_letters(piece.text) if "Multilingual" in name else piece.text
    # Its own retries are off because Speaker._fetch already retries every kind of failure.
    request = edge_tts.Communicate(text, name, connect_timeout=5, receive_timeout=10, max_retries=0)
    mp3 = b"".join([chunk["data"] async for chunk in request.stream() if chunk["type"] == "audio"])
    samples, rate = soundfile.read(io.BytesIO(mp3), dtype="float32")
    if rate != audio.VOICE_RATE:  # Playing it anyway would change the pitch.
        raise ValueError(f"Expected sound at {audio.VOICE_RATE} Hz but received {rate} Hz")
    return _without_silence(samples)


def _without_silence(samples: np.ndarray) -> np.ndarray:
    """Cut off silence before the first word, and all but a short pause after the last one."""
    loud = np.flatnonzero(np.abs(samples) > 0.01)
    if len(loud) == 0:
        return samples
    # Start slightly early, because words such as "help" begin with a very quiet sound.
    first = max(0, loud[0] - audio.VOICE_RATE // 20)
    return samples[first : loud[-1] + int(PAUSE * audio.VOICE_RATE)]


def _windows_voice(piece: Piece, wanted: str) -> np.ndarray:
    """Read some text with a voice installed in Windows. Raises NoVoiceError if none matches."""
    import comtypes.client

    # Windows needs this once per thread. It is not undone, because these threads are reused.
    comtypes.CoInitialize()
    voice = None
    # Windows keeps its older and newer voices in two separate lists.
    lists = [rf"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\{name}\Voices" for name in ("Speech_OneCore", "Speech")]
    for code, folder in itertools.product(WINDOWS_CODES[piece.language], lists):
        category = comtypes.client.CreateObject("SAPI.SpObjectTokenCategory")
        category.SetId(folder, False)
        found = [t for t in category.EnumerateTokens() if code in t.GetAttribute("Language").split(";")]
        if found:
            # The other voice is better than none.
            voice = next((t for t in found if t.GetAttribute("Gender").lower() == wanted), found[0])
            break
    if voice is None:
        raise NoVoiceError(piece.language)

    # Speak into memory instead of the speakers, so stopping and the grains work the same way.
    memory = comtypes.client.CreateObject("SAPI.SpMemoryStream")
    memory.Format.Type = 26  # Windows' number for 24 kHz, 16-bit, mono, which matches VOICE_RATE.
    speaker = comtypes.client.CreateObject("SAPI.SpVoice")
    speaker.Voice = voice
    speaker.AudioOutputStream = memory
    speaker.Speak(piece.text, 16)  # 16 means plain text, so "<" is never treated as a command.
    return np.frombuffer(bytes(memory.GetData()), np.int16).astype(np.float32) / 32768


# ---------- Playing it ----------


class _Playback:
    """Sends sound to the speakers and says when it has been handed over."""

    def __init__(self, on_level: Callable[[float], None]) -> None:
        """Open the speakers."""
        self.paused = False
        self._was_paused = False  # Whether that happened since play() last looked at the time.
        self._on_level = on_level
        self._loop = asyncio.get_running_loop()
        self._sound, self._place = np.zeros(0, np.float32), 0  # What to play, and how far it is.
        self._used_up = asyncio.Event()
        self._silent = False
        self._stream = audio.open_speakers(self._fill)

    def _fill(self, out: np.ndarray) -> None:
        """Copy the next bit of sound into the speakers. Runs on the sound system's thread."""
        chunk = self._sound[self._place : self._place + len(out)]
        if self._silent or self.paused or len(chunk) == 0:
            out[:] = 0
            return
        out[: len(chunk)] = chunk
        out[len(chunk) :] = 0
        self._place += len(chunk)
        self._on_level(audio.level(chunk))
        if self._place == len(self._sound):
            self._loop.call_soon_threadsafe(self._used_up.set)

    async def play(self, samples: np.ndarray) -> None:
        """Play some sound and wait until the speakers have taken all of it."""
        self._used_up.clear()
        self._sound, self._place = samples, 0
        # If the speakers are unplugged they stop asking for sound. Without a limit RT would
        # believe it is still speaking, and would ignore the user from then on.
        while True:
            self._was_paused = self.paused
            try:
                await asyncio.wait_for(self._used_up.wait(), len(samples) / audio.VOICE_RATE + 3)
                return
            except TimeoutError:
                if not self._was_paused:  # A pause takes as long as the user speaks, so wait again.
                    raise RuntimeError("The speakers stopped responding.") from None

    def pause(self) -> None:
        """Go silent at once, including what the speakers already hold, and keep the place."""
        self.paused = self._was_paused = True
        self._stream.abort()

    def resume(self) -> None:
        """Go on from about there."""
        self._place = max(0, self._place - int(STEP_BACK * audio.VOICE_RATE))
        self.paused = False
        self._stream.start()

    async def finish(self) -> None:
        """Wait until the last sound has really been heard, not only handed over."""
        await asyncio.sleep(self._stream.latency + 0.05)

    def silence(self) -> None:
        """Stop the sound at once, including what the speakers already hold."""
        self.paused = False
        self._silent = True
        self._stream.abort()

    def close(self) -> None:
        """Release the speakers."""
        self._stream.close()


class Speaker:
    """Speaks RT's replies.

    on_level receives the loudness of RT's voice, from 0 to 1. It is called from the sound
    system's thread, so it must return quickly and must not touch asyncio directly.
    """

    speaking: bool  # True while sound is coming out, so not during a pause. The listener needs to know.

    def __init__(
        self,
        on_level: Callable[[float], None],
        settings: Settings,
        on_problem: Callable[[str], None] = lambda text: None,
    ) -> None:
        """Prepare to speak. Nothing is opened until there is something to say.

        The settings are shared, so another voice is used from the next reply on. on_problem receives a
        sentence for the user when the chosen voice cannot speak and another one takes over.
        """
        self.speaking = False
        self._sarvam = Sarvam(on_problem)
        self._on_level, self._settings = on_level, settings
        self._requests = asyncio.Semaphore(MAX_REQUESTS)
        self._turn = asyncio.Lock()  # One reply at a time, in the order they were requested.
        self._replies: set[asyncio.Task[None]] = set()  # Replies being spoken or waiting.
        self._playback: _Playback | None = None

    async def say(self, text: str, voice: VoiceName | None = None) -> None:
        """Speak some text. Returns when it is finished or stopped. Without a voice, the chosen one speaks.

        Raises NoVoiceError if no voice can speak it. The text is then only shown.
        """
        pieces = [Piece(spoken(piece.text, piece.language), piece.language) for piece in split(text)]
        reply = asyncio.create_task(self._speak(pieces, voice or self._settings.voice))
        self._replies.add(reply)
        try:
            await asyncio.wait({reply})
        finally:
            # Also reached if the caller is cancelled, in which case the voice must stop too.
            self._replies.discard(reply)
            if not reply.done():
                self._quiet()
                reply.cancel()
        if not reply.cancelled():
            reply.result()  # Passes on any error.

    def stop(self) -> None:
        """Go silent at once, and drop replies that are waiting. Can be called from any thread."""
        self._quiet()
        for reply in list(self._replies):
            reply.get_loop().call_soon_threadsafe(reply.cancel)

    def pause(self) -> None:
        """Go silent at once, and keep the place. Can be called from any thread, and at any time.

        Does nothing if no sound is coming out. A reply that is still being prepared begins as usual.
        """
        playback = self._playback
        if playback and self.speaking:
            playback.pause()
            self.speaking = False
            self._on_level(0.0)

    @property
    def paused(self) -> bool:
        """Whether RT is in the middle of a sentence, and waits for resume() or stop()."""
        return self._playback is not None and self._playback.paused

    def resume(self) -> bool:
        """Go on after pause(). Returns False if nothing was left to say, or RT was not paused."""
        playback = self._playback
        if playback is None or not playback.paused:
            return False
        self.speaking = True  # Before any sound comes out, so the listener is never late.
        try:
            playback.resume()
        except Exception:  # The speakers were unplugged in the meantime.
            self.stop()
            return False
        return True

    def _quiet(self) -> None:
        """Cut off the current sound."""
        if self._playback:
            self._playback.silence()

    async def _speak(self, pieces: list[Piece], voice: VoiceName) -> None:
        """Prepare all sentences side by side, and play them in order."""
        async with self._turn:
            sounds = [asyncio.create_task(self._fetch(piece, voice)) for piece in pieces]
            try:
                for piece, sound in zip(pieces, sounds, strict=True):
                    samples = await sound
                    if self._playback is None:
                        self._playback = _Playback(self._on_level)
                    # These are set before any sound comes out, so the listener is never late.
                    recently_said.append(piece.text)
                    self.speaking = not self._playback.paused  # The user can interrupt between two sentences.
                    await self._playback.play(samples)
                if self._playback:
                    await self._playback.finish()
            finally:
                for sound in sounds:
                    sound.cancel()
                # Collect the results, so that asyncio does not warn about ignored errors.
                await asyncio.gather(*sounds, return_exceptions=True)
                if self._playback:
                    self._playback.close()
                    self._playback = None
                self.speaking = False
                self._on_level(0.0)

    async def _fetch(self, piece: Piece, voice: VoiceName) -> np.ndarray:
        """Get the sound for one sentence, from an online service or else from Windows."""
        is_male = voice in MALE_VOICES
        async with self._requests:
            if voice in get_args(SarvamVoice):
                samples = await self._sarvam.read(piece.text, piece.language, voice)
                if samples is not None:
                    return _without_silence(samples)
            for attempt in range(1, TRIES + 1):
                # The last try goes to the other kind of voice, in case the service has a problem with one.
                names = VOICES[voice] if attempt < TRIES else INDIAN_MAN if is_male else INDIAN_WOMAN
                try:
                    return await _online_voice(piece, names[piece.language])
                except (aiohttp.ClientConnectorError, TimeoutError):
                    break  # The service cannot be reached at all, so more tries only add a delay.
                except Exception:  # Refused, cut off, or damaged sound. Usually works next time.
                    if attempt < TRIES:
                        await asyncio.sleep(RETRY_DELAY * attempt)
        return await asyncio.to_thread(_windows_voice, piece, "male" if is_male else "female")
