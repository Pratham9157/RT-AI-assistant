"""Decides whether somebody just called RT. Everything here runs on this PC.

There are two kinds of wake word:

Typed words, such as "RT", use two stages (docs/decisions/003-two-stage-wake-word.md). Vosk is
very light, so it listens to every sentence, but it knows only the wake words and wakes too
easily. When it hears one, the slower and more careful Whisper checks the same sound.

Recorded words are said by the user a few times and can be in any language. RT compares the
pattern of the sound itself, so no speech model has to know the word.
"""

import difflib
import functools
import hashlib
import json
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from rt.voice import audio, models, speaker

# How the speech models write "RT". People's names such as Artie are included because they sound
# exactly the same, so somebody talking about an Artie can wake RT.
# "RP" is left out on purpose. Whisper writes it for "RT" in a noisy room, but also for "आरती".
RT_SPELLINGS = {"rt", "rti", "rd", "artie", "arty", "arthi", "artee", "आरटी", "आर्टी", "આરટી", "આર્ટી"}
# आरती is a common word, so it never wakes RT. But once RT is awake, a sentence that starts with it
# was really "RT", so it can be removed from the command.
AARTI = {"arti", "aarti", "aarthi", "arati", "आरती", "આરતી"}
# Words people put before a name.
GREETINGS = {
    "hey",
    "hay",
    "hi",
    "hello",
    "ok",
    "okay",
    "oh",
    "o",
    "arey",
    "are",
    "हे",
    "अरे",
    "ओ",
    "હે",
    "અરે",
    "ઓ",
}

# A word, including Hindi and Gujarati vowel signs, which Python's \w leaves out.
_WORD = re.compile(r"[\w\u0900-\u0963\u0966-\u097f\u0a80-\u0aff]+")

START_WITHIN = 1.3  # Seconds. The wake word must come this early in a sentence.
GIVE_UP = 3.5  # Seconds after which a sentence can no longer start with a wake word.


# ---------- Comparing text ----------


@dataclass(frozen=True)
class TypedWord:
    """A wake word the user typed."""

    text: str
    spellings: frozenset[str]  # Without spaces, in lower case.

    def matches(self, heard: str) -> bool:
        """Compare with some heard letters, also without spaces."""
        if heard in self.spellings:
            return True
        # Longer words may differ slightly, such as "Jervis" for "Jarvis", but must begin with the
        # same letter. Short ones may not differ, and neither may RT, because "aarti" is only one
        # letter away from "artie".
        return (
            self.spellings != RT_SPELLINGS
            and len(self.text) >= 5
            and any(
                heard[0] == s[0] and difflib.SequenceMatcher(None, heard, s).ratio() >= 0.8
                for s in self.spellings
            )
        )


def _joined(text: str) -> str:
    """Return text in lower case without spaces or punctuation, so "R.T." and "rt" are equal."""
    return "".join(_WORD.findall(text)).lower()


def typed_word(text: str) -> TypedWord:
    """Prepare a wake word for comparing."""
    joined = _joined(text)
    return TypedWord(text, frozenset(RT_SPELLINGS if joined in RT_SPELLINGS else {joined}))


def after_wake_word(text: str, words: Iterable[TypedWord]) -> str | None:
    """Return the text that follows a wake word at the start, or None if it does not start with one."""
    words = list(words)
    found = list(_WORD.finditer(text))
    # Try from the first word, and from the second if the first is a greeting.
    greeted = bool(found) and found[0].group().lower() in GREETINGS
    for first in (0, 1) if greeted else (0,):
        # "R T" and "hey computer" are several words, so join up to four before comparing.
        for last in range(first, min(first + 4, len(found))):
            heard = "".join(word.group() for word in found[first : last + 1]).lower()
            if any(word.matches(heard) for word in words):
                return text[found[last].end() :].lstrip(" ,.!?।:;-–—'\"")
    return None


def remove_wake_word(text: str, words: Iterable[TypedWord]) -> str:
    """Take the wake word off the start of a command. Only for speech that already woke RT."""
    words = list(words)
    if any(word.spellings == RT_SPELLINGS for word in words):
        words.append(TypedWord("aarti", frozenset(AARTI)))
    rest = after_wake_word(text, words)
    return text.strip() if rest is None else rest


# ---------- Typed words ----------


def _vosk_words(text: str, vosk: Any) -> list[str] | None:
    """Return a wake word as words Vosk knows, or None if it cannot listen for it."""
    if _joined(text) in RT_SPELLINGS:
        return ["r", "t"]
    known = []
    for word in _WORD.findall(text.lower()):
        if vosk.vosk_model_find_word(word) >= 0:
            known.append(word)
        elif word.isascii() and word.isalpha() and len(word) <= 4:
            known += list(word)  # Probably initials, which are said letter by letter.
        else:
            return None
    return known or None


# ---------- Recorded words ----------

WORDS_FOLDER = models.MODELS_FOLDER.parent / "wake_words"
MIN_SAMPLES, MAX_SAMPLES = 3, 5
FRAME = 320  # Samples described by one row of a sound pattern: 20 ms.


@functools.cache
def _mel() -> Any:
    """Return the tool that splits sound into 80 pitch bands. faster-whisper already includes one."""
    from faster_whisper.feature_extractor import FeatureExtractor

    return FeatureExtractor()


def sound_pattern(pcm: np.ndarray) -> np.ndarray:
    """Describe sound as 13 numbers for every 20 ms, following its shape and not its loudness.

    These are MFCCs, a long-established way to compare speech.
    """
    bands = _mel()(pcm.astype(np.float32) / 32768)
    count = bands.shape[0]
    # A cosine transform keeps the broad shape of the bands and drops fine detail such as pitch.
    waves = np.cos(np.pi * np.arange(1, 14)[:, None] * (np.arange(count) + 0.5) / count)
    pattern = (waves @ bands).T[::2]
    # Remove the constant colour of the microphone and room, which would hide the word.
    return (pattern - pattern.mean(axis=0)) / (pattern.std(axis=0) + 1e-6)


def _distance(sample: np.ndarray, heard: np.ndarray) -> tuple[float, int]:
    """Look for a sample anywhere in some speech. Returns the difference and where the best fit ends.

    This is dynamic time warping. It stretches or squeezes time to find the best fit, because
    nobody says a word at exactly the same speed twice.
    """
    apart = np.sqrt(((sample[:, None] - heard[None]) ** 2).sum(axis=-1))
    best = [0.0] * (len(heard) + 1)  # Zero everywhere, because the word may start at any point.
    for row in apart.tolist():
        previous, best = best, [np.inf]
        for j, cost in enumerate(row):
            best.append(cost + min(previous[j], previous[j + 1], best[j]))
    end = int(np.argmin(best))
    return best[end] / len(sample), end


@dataclass(frozen=True)
class RecordedWord:
    """A wake word the user recorded. It holds sound patterns, not the recordings."""

    name: str
    patterns: list[np.ndarray]
    limit: float  # The largest difference that still counts as this word.

    def find(self, pcm: np.ndarray) -> tuple[float, int] | None:
        """Look for the word at the end of some speech. Returns the difference and where it ended."""
        results = []
        for pattern in self.patterns:
            # Only look at slightly more than the word's length, because the speech around it would
            # change the average that sound_pattern() removes.
            start = max(0, len(pcm) - int(1.3 * len(pattern) * FRAME))
            if len(pcm) - start < 0.6 * len(pattern) * FRAME:
                continue  # Not enough speech yet.
            difference, end = _distance(pattern, sound_pattern(pcm[start:]))
            results.append((difference, start + end * FRAME))
        best = min(results, default=None)
        return best if best and best[0] <= self.limit else None


def learn_word(name: str, samples: list[np.ndarray]) -> RecordedWord:
    """Turn 3 to 5 recordings of a word into a wake word.

    Raises ValueError with a message for the user if the recordings are not good enough.
    """
    if not MIN_SAMPLES <= len(samples) <= MAX_SAMPLES:
        raise ValueError(f"Please record the word {MIN_SAMPLES} to {MAX_SAMPLES} times.")
    trimmed = [sample[slice(*audio.speech_part(sample))] for sample in samples]
    if min(len(sample) for sample in trimmed) < 0.4 * audio.MIC_RATE:
        raise ValueError(
            "That word is very short, so other speech could wake RT. Please choose a longer one."
        )
    patterns = [sound_pattern(sample) for sample in trimmed]
    # See how much the user's own recordings differ, and allow slightly more than that. In our tests
    # other speech never came below 3.2, so the limit always stays under that.
    closest = [
        min(_distance(other, pattern)[0] for j, other in enumerate(patterns) if j != i)
        for i, pattern in enumerate(patterns)
    ]
    if max(closest) > 2.6:
        raise ValueError("The recordings sound too different. Please say the same word clearly each time.")
    return RecordedWord(name, patterns, limit=min(2.9, 1.2 * max(closest) + 0.1))


def _word_file(name: str) -> Path:
    """Return where a word is kept. A code is used as the file name, so no name can be unsafe."""
    return WORDS_FOLDER / f"{hashlib.sha256(name.encode()).hexdigest()[:16]}.npz"


def save_recorded_word(name: str, samples: list[np.ndarray]) -> None:
    """Learn a word and keep it. This is what the Settings screen calls after recording."""
    word = learn_word(name, samples)
    WORDS_FOLDER.mkdir(parents=True, exist_ok=True)
    np.savez(_word_file(name), *word.patterns, name=name, limit=word.limit)


def recorded_words() -> list[RecordedWord]:
    """Load every word the user recorded. A damaged file is skipped, so the others still work."""
    words = []
    for file in sorted(WORDS_FOLDER.glob("*.npz")):
        try:
            with np.load(file, allow_pickle=False) as saved:  # Pickled files could run code.
                patterns = [saved[key] for key in saved.files if key.startswith("arr_")]
                words.append(RecordedWord(str(saved["name"]), patterns, float(saved["limit"])))
        except (OSError, EOFError, ValueError, KeyError, zipfile.BadZipFile):
            continue
    return words


def delete_recorded_word(name: str) -> None:
    """Forget a recorded word."""
    _word_file(name).unlink(missing_ok=True)


# ---------- Listening ----------


class WakeDetector:
    """Checks one sentence at a time for a wake word."""

    def __init__(
        self, typed: list[str], recorded: list[RecordedWord], progress: models.Progress | None = None
    ) -> None:
        """Load what is needed. This can take minutes the first time, because of the downloads."""
        self._recorded = recorded
        self.unusable: list[str] = []  # Typed words Vosk does not know.
        self.typed: list[TypedWord] = []
        self._phrases: list[list[str]] = []
        if typed:
            self._vosk = models.vosk_model("en", progress)
            for text in typed:
                phrase = _vosk_words(text, self._vosk)
                if phrase is None:
                    self.unusable.append(text)
                else:
                    self.typed.append(typed_word(text))
                    self._phrases.append(phrase)
        if self._phrases:
            self._whisper = models.whisper_model(progress)
            # "[unk]" stands for all other speech.
            words = {" ".join(phrase) for phrase in self._phrases} | {"hey", "hello", "okay", "[unk]"}
            self._grammar = json.dumps(sorted(words))
        self.begin()

    def begin(self, echo: bool = False) -> None:
        """Get ready for a new sentence. echo means RT is speaking, so its own voice will be heard."""
        self._echo = echo
        self._heard: list[np.ndarray] = []
        self._length = 0  # Samples so far.
        self._recognizer: Any = None
        self._finished = False  # True once this sentence cannot contain a wake word any more.
        self._refused = False  # True once Whisper found that Vosk was wrong about this sentence.
        self._since_check = 0  # Blocks since the recorded words were last compared.
        self._best: tuple[float, int] | None = None  # The best match with a recorded word so far.

    def hear(self, block: np.ndarray, last: bool = False) -> np.ndarray | None:
        """Take the next bit of the sentence.

        Returns None until a wake word is confirmed, and then the sound that came after it, which
        may already be part of the command. Set last at a pause, to decide without waiting.
        """
        if self._finished:
            return None
        self._heard.append(block)
        self._length += len(block)
        end = self._check_typed(block, last) if self._phrases and not self._refused else None
        # The typed check may have ended this sentence, and then there is nothing left to compare.
        if end is None and self._recorded and self._heard:
            end = self._check_recorded(last)
        if end is not None:
            rest = np.concatenate(self._heard)[end:]
            self.begin(self._echo)
            return rest
        # Stop spending effort on a long sentence. While RT speaks there are no clear sentences,
        # so start again instead, which also keeps the memory use small.
        if self._length > GIVE_UP * audio.MIC_RATE:
            if self._echo:
                # Keep the last part, so that a wake word across the join is still heard whole.
                recent = np.concatenate(self._heard)[-int(1.5 * audio.MIC_RATE) :]
                self.begin(echo=True)
                return self.hear(recent)
            self._finished = True
        return None

    def _check_typed(self, block: np.ndarray, last: bool) -> int | None:
        """Stage one: ask Vosk. Returns where the wake word ended, if stage two agrees."""
        if self._recognizer is None:
            from vosk import KaldiRecognizer

            self._recognizer = KaldiRecognizer(self._vosk, audio.MIC_RATE, self._grammar)
            self._recognizer.SetWords(True)  # Adds the time of each word.
            self._recognizer.SetPartialWords(True)
        complete = self._recognizer.AcceptWaveform(block.tobytes())
        if last:
            answer = json.loads(self._recognizer.FinalResult())
        elif complete:
            answer = json.loads(self._recognizer.Result())
        else:
            answer = json.loads(self._recognizer.PartialResult())
        words = answer.get("result") or answer.get("partial_result") or []

        for phrase in self._phrases:
            for i in range(len(words) - len(phrase) + 1):
                group = words[i : i + len(phrase)]
                if [word["word"] for word in group] != phrase:
                    continue
                if self._echo or group[0]["start"] <= START_WITHIN:
                    return self._confirm(group[0]["start"], group[-1]["end"])
        return None

    def _confirm(self, start: float, end: float) -> int | None:
        """Stage two: ask Whisper to write down the same sound, and check how it starts."""
        pcm = np.concatenate(self._heard)
        if self._echo:
            # RT may be saying its own name. What it is saying is known, so compare with that.
            if any(self._mentions(sentence) for sentence in list(speaker.recently_said)):
                self.begin(echo=True)
                return None
            # The call can come in the middle of RT's sentence, and RT's voice would confuse
            # Whisper, so cut closely around it.
            pcm = pcm[max(0, int((start - 0.15) * audio.MIC_RATE)) : int((end + 0.4) * audio.MIC_RATE)]
        # English is fixed because it halves the time, and it wrote "RT" correctly more often than
        # letting Whisper guess the language, even with Hindi and Gujarati speakers.
        segments, _ = self._whisper.transcribe(
            pcm.astype(np.float32) / 32768,
            language="en",
            beam_size=1,
            temperature=0,
            condition_on_previous_text=False,
            without_timestamps=True,
            max_new_tokens=12,  # Only the first words matter.
        )
        if after_wake_word(" ".join(segment.text for segment in segments), self.typed) is not None:
            return int(end * audio.MIC_RATE)
        if self._echo:
            self.begin(echo=True)
        else:
            self._refused = True  # One check per sentence, because each takes about half a second.
        return None

    def _mentions(self, sentence: str) -> bool:
        """Say whether a sentence RT is speaking contains a wake word."""
        found = _WORD.findall(sentence)
        return any(after_wake_word(" ".join(found[i:]), self.typed) is not None for i in range(len(found)))

    def _check_recorded(self, last: bool) -> int | None:
        """Compare with the recorded words four times a second. Returns where the word ended."""
        self._since_check += 1
        if not last and self._since_check < 5:
            return None
        self._since_check = 0
        pcm = np.concatenate(self._heard)
        found = min((match for word in self._recorded if (match := word.find(pcm))), default=None)
        # The first match can come before the word is complete. So wait until it stops improving,
        # or the rest of the word would be taken for the start of the command.
        if found and (self._best is None or found[0] < self._best[0]):
            self._best = found
            if not last:
                return None
        return self._best[1] if self._best else None
