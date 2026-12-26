"""Speech to text on this PC, in Hindi, Gujarati and English.

Two models do the work. IndicConformer by AI4Bharat hears Hindi and Gujarati, and a smaller one by
NVIDIA hears English. Both were trained on thousands of hours of real people, so RT needs no training
of its own. docs/decisions/005-ears-for-indian-languages.md has the comparison with other models.

How the language is found: both models write down the same sound, and each has its own idea of it. RT
compares how sure they are, looks for small words that only one language has, and remembers which
language the user spoke just before.
"""

import functools
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal, NamedTuple

import numpy as np

from rt.voice import audio, models

Language = Literal["hi", "gu", "en"]

# ---------- From sound to the picture that the models look at ----------
# These numbers are part of how both models were trained (NVIDIA's NeMo toolkit), so none can be changed.

FFT, WINDOW, STEP, BANDS = 512, 400, 160, 80


def _bands() -> np.ndarray:
    """Return how much each pitch counts for each of the 80 bands. Low ones are narrow, as in the ear."""
    top = 15 + np.log(audio.MIC_RATE / 2 / 1000) * 27 / np.log(6.4)
    marks = np.linspace(0, top, BANDS + 2)
    hertz = np.where(marks < 15, marks * 200 / 3, 1000 * np.exp((marks - 15) * np.log(6.4) / 27))
    pitches = np.linspace(0, audio.MIC_RATE / 2, FFT // 2 + 1)
    low, middle, high = hertz[:-2, None], hertz[1:-1, None], hertz[2:, None]
    rising, falling = (pitches - low) / (middle - low), (high - pitches) / (high - middle)
    return (np.maximum(0, np.minimum(rising, falling)) * 2 / (high - low)).astype(np.float32)


BANDS_OF_PITCH = _bands()
SHAPE = np.pad(np.hanning(WINDOW), (FFT - WINDOW) // 2).astype(np.float32)


def picture(pcm: np.ndarray) -> np.ndarray:
    """Turn sound into 80 rows of loudness, one for each band of pitch, with 100 columns a second."""
    sound = pcm.astype(np.float32) / 32768
    # Makes the high sounds, such as "s", clearer.
    sound = np.append(sound[:1], sound[1:] - 0.97 * sound[:-1])
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(sound, FFT // 2), FFT)[::STEP]
    strength = np.abs(np.fft.rfft(windows * SHAPE)).T ** 2
    rows = np.log(BANDS_OF_PITCH @ strength[:, : len(sound) // STEP].astype(np.float32) + 2.0**-24)
    spread = rows.std(axis=1, ddof=1, keepdims=True) + 1e-5
    return ((rows - rows.mean(axis=1, keepdims=True)) / spread).astype(np.float32)


# ---------- The models ----------


class Heard(NamedTuple):
    """What a model wrote down for one language."""

    text: str
    sure: float  # How sure it is of the letters it wrote. 0 is completely sure, and lower is less.
    share: float = 0  # How much of the model's belief is on letters of this language, also up to 0.


# Where the letters of a language are among those of all 22 languages. The last one means "no new letter".
LETTERS = {"hi": [*range(1536, 1792), 5632], "gu": [*range(1280, 1536), 5632]}


def _session(file: Path) -> Any:
    """Load one model file."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    # Otherwise it keeps the processor busy while it waits for the next sound.
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return onnxruntime.InferenceSession(str(file), options, providers=["CPUExecutionProvider"])


@functools.cache
def _indian(folder: Path) -> tuple[Any, Any, dict[str, list[str]]]:
    """Load the model for Hindi and Gujarati, and its letters."""
    letters = json.loads((folder / "vocab.json").read_text(encoding="utf-8"))
    return _session(folder / "encoder.onnx"), _session(folder / "ctc_decoder.onnx"), letters


@functools.cache
def _english(folder: Path) -> tuple[Any, list[str]]:
    """Load the model for English, and its letters."""
    lines = (folder / "tokens.txt").read_text(encoding="utf-8").splitlines()
    return _session(folder / "model.int8.onnx"), [line.rsplit(" ", 1)[0] for line in lines]


def ready(language: str) -> bool:
    """Say whether the models for a language are downloaded."""
    names = {"auto": ("ears-in", "ears-en"), "en": ("ears-en",)}.get(language, ("ears-in",))
    return all((models.MODELS_FOLDER / name).is_dir() for name in names)


def prepare(language: Language, progress: models.Progress | None = None) -> None:
    """Download and load the model for a language, which takes a few seconds even without a download."""
    if language == "en":
        _english(models.ensure("ears-en", progress))
    else:
        _indian(models.ensure("ears-in", progress))


def _read(belief: np.ndarray, letters: list[str]) -> Heard:
    """Take the most likely letter at each moment, and join them into words.

    A letter lasts for several moments, so repeats are one letter. The last choice means "no new letter".
    """
    total = np.logaddexp.reduce(belief, axis=1)
    best, sure = belief.argmax(axis=1), belief.max(axis=1) - total
    written = best != belief.shape[1] - 1
    if not written.any():
        return Heard("", float("-inf"), float("-inf"))
    new = np.append(True, best[1:] != best[:-1]) & written
    text = "".join(letters[i] for i in best[new]).replace("▁", " ")
    return Heard(" ".join(text.split()), float(sure[written].mean()), float(total.mean()))


def hear_indian(pcm: np.ndarray) -> dict[str, Heard]:
    """Write down the speech in Hindi and in Gujarati. Both come from one look at the sound."""
    ears, writer, letters = _indian(models.ensure("ears-in"))
    seen = picture(pcm)[None]
    found = ears.run(["outputs"], {"audio_signal": seen, "length": np.array([seen.shape[2]])})[0]
    belief = writer.run(["logprobs"], {"encoder_output": found})[0][0]
    return {each: _read(belief[:, places], letters[each]) for each, places in LETTERS.items()}


def hear_english(pcm: np.ndarray) -> Heard:
    """Write down the speech in English."""
    ears, letters = _english(models.ensure("ears-en"))
    seen = picture(pcm)[None]
    belief = ears.run(["logprobs"], {"audio_signal": seen, "length": np.array([seen.shape[2]])})[0][0]
    return _read(belief, letters)


# ---------- Which language was it? ----------

# Small words that one of the two languages has and the other has not.
HINDI = set(
    "है हैं को का की के में से और नहीं मुझे मेरा मेरी मेरे क्या कैसे कैसा कैसी कब कहाँ कहां कौन दो दीजिए दें यह ये वह वो "
    "इस उस पर भी एक मैं हम तुम आप आपका ने था थी थे हो हूँ हूं रहा रही रहे गया गई करें करना कितना कितनी कितने कोई कुछ "
    "अभी फिर लिए वाला सकते सकता जो कि तक अपना अपनी अपने बताओ बताएँ बताएं".split()
)
GUJARATI = set(
    "છે છું છો ને નો ની નું ના નાં માં થી અને નહીં નથી મને મારે મારું મારી મારો મારા શું કેવી કેવું કેવો રીતે ક્યારે ક્યાં "
    "કોણ કેટલા કેટલી કેટલું આપો આ એ તે જે પણ પર હું તમે તમારું તમારી તમારા હતો હતી હતું હતા થયું થયો કરી કરવું કરવાનું માટે વિશે "
    "સાથે કોઈ હવે પછી કહો બતાવો આપી જોઈએ તેને તેની".split()
)
# In Gujarati many of them are written at the end of the word before.
GUJARATI_ENDS = ("માં", "નો", "ની", "નું", "ને", "ના", "થી")

# How much each sign counts. They were fitted to 230 recordings of real people, and checked on parts that
# were left out.
SURE, SHARE, SMALL_WORDS, GUJARATI_START = 10.8, 2.6, 7.0, 1.2
ENGLISH_SURE, ENGLISH_START = 12.3, 0.7
# People mostly go on in the same language, and "party beach" sounds the same in all three. How often the
# language of a short command was right with this strength: 88 to 100 % without knowing the last one, 94 to
# 100 % if it stays the same, and 84 to 93 % after a change. With 1.2, only 76 % of the English ones were
# right after a change.
LATELY = 0.5


def _small_words(text: str, words: set[str], ends: tuple[str, ...] = ()) -> float:
    """Return which part of the words are small words of one language."""
    all_words = text.split()
    found = [word in words or (len(word) > 3 and word.endswith(ends)) for word in all_words]
    return sum(found) / max(1, len(all_words))


def which_language(hindi: Heard, gujarati: Heard, english: Heard, lately: str | None) -> Language:
    """Decide which of three ways to write down the same sound is what the user said."""
    if not (hindi.text or gujarati.text or english.text):
        return "en"

    def extra(language: str) -> float:
        """Return the advantage of the language that the user spoke just before."""
        return LATELY if language == lately else 0

    is_english = ENGLISH_SURE * (english.sure - max(hindi.sure, gujarati.sure)) + ENGLISH_START
    if is_english + extra("en") - max(extra("hi"), extra("gu")) > 0:
        return "en"
    small = _small_words(gujarati.text, GUJARATI, GUJARATI_ENDS) - _small_words(hindi.text, HINDI)
    is_gujarati = (
        SURE * (gujarati.sure - hindi.sure)
        + SHARE * (gujarati.share - hindi.share)
        + SMALL_WORDS * small
        + GUJARATI_START
    )
    return "gu" if is_gujarati + extra("gu") - extra("hi") > 0 else "hi"


def transcribe(pcm: np.ndarray, language: str = "auto", lately: str | None = None) -> list[str]:
    """Return what was said in up to three ways, the likeliest one first, or nothing if there were no words.

    lately is the language the user spoke before. The other ways are what it would be in the other languages.
    They matter for the shortest answers: "no" also sounds like the Hindi and Gujarati words for nine.
    """
    if len(pcm) < audio.MIC_RATE // 10:  # Too short for a word, and the models need a little sound.
        return []
    if language == "en":
        texts = [hear_english(pcm).text]
    elif language != "auto":
        texts = [hear_indian(pcm)[language].text]
    else:
        # Side by side, so that English costs no extra time.
        with ThreadPoolExecutor(1) as pool:
            other = pool.submit(hear_english, pcm)
            indian = hear_indian(pcm)
            heard = {**indian, "en": other.result()}
        best = which_language(heard["hi"], heard["gu"], heard["en"], lately)
        texts = [heard.pop(best).text, *(each.text for each in heard.values())]
    return [text for text in texts if text]
