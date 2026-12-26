"""Tests for the wake word. The speech models are replaced with fakes, so no download is needed."""

import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from rt.voice import audio, models, speaker, wake

RT = [wake.typed_word("RT")]


@pytest.mark.parametrize(
    ("heard", "rest"),
    [
        ("R.T.", ""),
        ("Hey RT!", ""),
        ("Rt open the downloads folder.", "open the downloads folder."),
        ("Artie, Open Chrome", "Open Chrome"),
        ("Arthi, open it", "open it"),
        ("RT, I want music", "I want music"),
        ("आर टी, क्रोम खोलो।", "क्रोम खोलो।"),
        ("अरे आरटी, गाना बंद करो", "गाना बंद करो"),
        ("આર ટી, ક્રોમ ખોલો.", "ક્રોમ ખોલો."),
    ],
)
def test_calls_are_recognised(heard, rest):
    """RT and its sound-alikes count, in all three scripts, and the command after it is kept exactly."""
    assert wake.after_wake_word(heard, RT) == rest


@pytest.mark.parametrize(
    "heard",
    [
        "",
        "Hey",
        "Article five is important.",
        "Artificial intelligence",
        "Art is hard to teach.",
        "The party starts at 8.",
        "It was an RT.",
        "Aarti is ready",
        "R.P. Bahen",
        "Arati, come here.",
        "आरती की थाली लाओ।",
        "આરતીનો સમય થયો.",
        "આરતી બહેન આવ્યા છે.",
    ],
)
def test_near_misses_are_refused(heard):
    """Similar words, the common word आरती, and RT later in a sentence do not wake RT."""
    assert wake.after_wake_word(heard, RT) is None


def test_other_typed_words():
    """Longer words may be misheard slightly, and a greeting may be part of the wake word."""
    words = [wake.typed_word("Jarvis"), wake.typed_word("hello computer"), wake.typed_word("AI")]
    assert wake.after_wake_word("Jervis, open Chrome", words) == "open Chrome"
    assert wake.after_wake_word("Hello computer, stop", words) == "stop"
    assert wake.after_wake_word("A.I. stop", words) == "stop"
    assert wake.after_wake_word("Harvest the wheat", words) is None
    assert wake.after_wake_word("Air is free", words) is None
    assert wake.after_wake_word("Artie, open Chrome", [wake.typed_word("Parties")]) is None


def test_removing_the_wake_word_from_a_command():
    """Once awake, आरती at the start was really RT. None means that there is no wake word."""
    assert wake.without_wake_word("आरती, क्रोम खोलो", RT) == "क्रोम खोलो"
    assert wake.without_wake_word("RT", RT) == ""
    assert wake.without_wake_word(" yes ", RT) is None
    assert wake.without_wake_word("आरती बजाओ", [wake.typed_word("Jarvis")]) is None


# ---------- Two stages ----------


@pytest.fixture
def heard(monkeypatch):
    """Replace Vosk and Whisper. The tests decide what each of them hears."""
    here = SimpleNamespace(vosk=[], whisper="", checks=[], fed=0)
    known = {"r", "t", "hey", "jarvis", "good", "morning"}

    class Recognizer:
        """Acts like Vosk's listener."""

        def __init__(self, model, rate, grammar):
            """Keep the list of words it was told to listen for."""
            here.grammar = json.loads(grammar)

        def SetWords(self, on):  # noqa: N802 - this is Vosk's own name
            """Do nothing."""

        SetPartialWords = SetWords

        def AcceptWaveform(self, data):  # noqa: N802
            """Count the sound received."""
            here.fed += len(data) // 2
            return False

        def PartialResult(self):  # noqa: N802
            """Return the words chosen by the test."""
            return json.dumps({"partial_result": here.vosk})

        def FinalResult(self):  # noqa: N802
            """Return the same words at a pause."""
            return json.dumps({"result": here.vosk})

    def transcribe(pcm, **options):
        """Act like Whisper, and remember how much sound was checked."""
        here.checks.append(len(pcm))
        return [SimpleNamespace(text=here.whisper)], None

    vosk = SimpleNamespace(vosk_model_find_word=lambda word: 1 if word in known else -1)
    monkeypatch.setitem(sys.modules, "vosk", SimpleNamespace(KaldiRecognizer=Recognizer))
    monkeypatch.setattr(models, "vosk_model", lambda progress=None: vosk)
    monkeypatch.setattr(models, "whisper_model", lambda progress=None: SimpleNamespace(transcribe=transcribe))
    speaker.recently_said.clear()
    return here


def said(*words):
    """Describe words the way Vosk does. Each is (word, start, end)."""
    return [{"word": word, "start": start, "end": end} for word, start, end in words]


CALL = said(("r", 0.3, 0.5), ("t", 0.5, 0.75))
SECOND = np.zeros(audio.MIC_RATE, np.int16)


def test_both_stages_must_agree(heard):
    """Whisper is only asked when Vosk hears the word, and Whisper has the last say."""
    detector = wake.WakeDetector(["RT"], [])
    assert detector.hear(SECOND) is None and heard.checks == []

    heard.vosk, heard.whisper = CALL, "The party starts"
    assert detector.hear(SECOND) is None and len(heard.checks) == 1
    # One check per sentence, because each one is slow.
    assert detector.hear(SECOND) is None and len(heard.checks) == 1

    detector.begin()
    heard.whisper = "R.T. open"
    # The sound after the word is handed back, because it can be the start of the command.
    assert len(detector.hear(SECOND)) == round(0.25 * audio.MIC_RATE)


def test_what_follows_the_wake_word_is_known(heard):
    """The listener needs it to understand a short "RT off", also if Whisper misspelt the name."""
    detector = wake.WakeDetector(["RT"], [])
    heard.vosk, heard.whisper = CALL, "RT off."
    assert detector.hear(SECOND, last=True) is not None
    assert detector.said == "off."
    detector.begin()
    assert detector.said == "" and detector.maybe is None
    heard.whisper = "Artio."
    assert detector.hear(SECOND, last=True) is None
    assert detector.said == "" and detector.maybe == round(0.75 * audio.MIC_RATE)


def test_the_word_must_start_the_sentence(heard):
    """RT in the middle of a sentence is ignored, and long speech stops being examined."""
    detector = wake.WakeDetector(["RT"], [])
    heard.vosk, heard.whisper = said(("r", 2.0, 2.2), ("t", 2.2, 2.4)), "RT"
    for _ in range(10):
        assert detector.hear(SECOND) is None
    assert heard.checks == [] and heard.fed <= 5 * audio.MIC_RATE


def test_words_vosk_does_not_know_are_reported(heard):
    """Such a word cannot work by typing, so the user is told, and the other words still work."""
    detector = wake.WakeDetector(["good morning", "Zyxxy", "जागो", "RT"], [])
    assert detector.unusable == ["Zyxxy", "जागो"]
    detector.hear(SECOND)
    assert "good morning" in heard.grammar and "r t" in heard.grammar


def test_rt_saying_its_own_name_does_not_wake_it(heard):
    """While RT speaks, a call is only believed if RT is not saying the name itself."""
    detector = wake.WakeDetector(["RT"], [])
    heard.vosk, heard.whisper = CALL, "RT"
    detector.begin(echo=True)
    speaker.recently_said.append("नमस्ते, मैं RT हूँ।")
    assert detector.hear(SECOND) is None and heard.checks == []

    speaker.recently_said.clear()
    speaker.recently_said.append("Your party starts at eight.")
    assert detector.hear(np.concatenate([SECOND, SECOND])) is not None
    # Only the call itself was checked, without the rest of RT's voice.
    assert heard.checks == [round((0.75 + 0.4 - 0.15) * audio.MIC_RATE)]


# ---------- Recorded words ----------


def word(pitches, speed=1.0, seed=0):
    """Make a sound with the given pitches one after another, like a word with several vowels."""
    rng, parts = np.random.default_rng(seed), []
    for pitch in pitches:
        t = np.arange(int(0.2 * speed * audio.MIC_RATE)) / audio.MIC_RATE
        parts.append(np.sin(2 * np.pi * pitch * t) + 0.5 * np.sin(2 * np.pi * 2 * pitch * t))
    sound = np.concatenate([np.zeros(4000), *parts, np.zeros(4000)])
    return (sound * 6000 + rng.normal(0, 40, len(sound))).astype(np.int16)


HELLO = (300, 900, 2000)


@pytest.fixture
def folder(monkeypatch, tmp_path):
    """Keep recorded words in a temporary folder. A stand-in for Whisper tells pitches apart."""
    here = SimpleNamespace(words=tmp_path / "words", agrees=True, asked=0)

    def encode(bands):
        """Describe every 20 ms by its strongest pitches, or by nonsense if Whisper should disagree."""
        here.asked += 1
        view = np.exp(3 * (bands.T[None, ::2] - bands.max()))
        return view if here.agrees else np.random.default_rng(here.asked).normal(size=view.shape)

    monkeypatch.setattr(wake, "WORDS_FOLDER", here.words)
    monkeypatch.setattr(models, "whisper_model", lambda progress=None: SimpleNamespace(encode=encode))
    return here


def wakes(detector, sound):
    """Feed a sentence in small blocks, ending with a pause. Returns whether RT woke."""
    detector.begin()
    blocks = [sound[i : i + audio.BLOCK] for i in range(0, len(sound), audio.BLOCK)]
    results = [detector.hear(block, last=i == len(blocks) - 1) for i, block in enumerate(blocks)]
    return any(result is not None for result in results)


def test_recorded_word_wakes_in_any_language(folder):
    """After three samples, the same word at another speed wakes RT, and other sounds do not."""
    wake.save_recorded_word("सुनो / ../x", [word(HELLO, s, i) for i, s in enumerate((0.9, 1.0, 1.15))])
    (learned,) = wake.recorded_words()
    assert learned.name == "सुनो / ../x"
    detector = wake.WakeDetector([], [learned])

    assert wakes(detector, word(HELLO, 1.05, 9))
    assert not wakes(detector, word((2000, 900, 300), 1.05, 9))
    assert not wakes(detector, word((500, 500, 500), 1.0, 9))

    wake.delete_recorded_word("सुनो / ../x")
    assert wake.recorded_words() == []


def test_short_words_work_beside_others(folder):
    """A word of a quarter of a second is learned like any other, and each word wakes RT."""
    wake.save_recorded_word("go", [word((400, 1500), s, i) for i, s in enumerate((0.55, 0.6, 0.65))])
    wake.save_recorded_word("hello", [word(HELLO, s, i) for i, s in enumerate((0.9, 1.0, 1.15))])
    detector = wake.WakeDetector([], wake.recorded_words())
    assert wakes(detector, word((400, 1500), 0.62, 9)) and wakes(detector, word(HELLO, 1.05, 9))
    assert not wakes(detector, word((1500, 400), 0.62, 9))


def test_whisper_must_agree_about_a_recorded_word(folder):
    """A sound with the right shape is not enough, and Whisper is not asked again and again."""
    wake.save_recorded_word("hello", [word(HELLO, s, i) for i, s in enumerate((0.9, 1.0, 1.15))])
    detector = wake.WakeDetector([], wake.recorded_words())
    folder.agrees, folder.asked = False, 0
    assert not wakes(detector, np.concatenate([word(HELLO, 1.05, 9), word((600,) * 6)]))
    assert folder.asked == 1


def test_a_recorded_word_must_start_the_sentence(folder):
    """The same word in the middle of a sentence is ignored."""
    wake.save_recorded_word("hello", [word(HELLO, s, i) for i, s in enumerate((0.9, 1.0, 1.15))])
    detector = wake.WakeDetector([], wake.recorded_words())
    assert not wakes(detector, np.concatenate([word((600,) * 10), word(HELLO, 1.05, 9)]))


def test_a_recorded_word_interrupts_rt_at_any_moment(folder):
    """While RT speaks, sound is examined in parts of 3.5 seconds. No word is lost between two parts."""
    detector = wake.WakeDetector(
        [], [wake.learn_word("go", [word((400, 1500), s, i) for i, s in enumerate((0.8, 0.85, 0.9))])]
    )
    voice, call = word((600,) * 30)[4000:], word((400, 1500), 0.85, 9)[3000:-3000]
    for blocks in range(25, 77):
        sound = np.concatenate([voice[: blocks * audio.BLOCK], call, voice[: 24 * audio.BLOCK]])
        detector.begin(echo=True)
        parts = range(0, len(sound), audio.BLOCK)
        assert any(detector.hear(sound[i : i + audio.BLOCK]) is not None for i in parts), blocks


def test_a_bad_recording_is_left_out(folder):
    """Three recordings must match. A fourth one makes up for one with a cough."""
    good = [word(HELLO, s, i) for i, s in enumerate((0.9, 1.0, 1.15))]
    cough = word((5000, 200, 6000), 0.7)
    with pytest.raises(wake.RecordAgain, match="quieter room"):
        wake.learn_word("x", [good[0], cough, good[1]])
    assert len(wake.learn_word("x", [good[0], cough, *good[1:]]).patterns) == 3


def test_only_sound_patterns_are_saved(folder):
    """The recordings themselves are never written to disk."""
    samples = [word(HELLO, 1.0, i) for i in range(3)]
    wake.save_recorded_word("hello", samples)
    (file,) = folder.words.iterdir()
    assert file.suffix == ".npz" and file.stem.isalnum()
    with np.load(file) as saved:
        assert sorted(saved.files) == ["name", *(f"{k}{i}" for k in ("pattern", "view") for i in range(3))]
        assert len(saved["pattern0"]) < 60 and saved["pattern0"].shape[1] == 13


def test_damaged_word_does_not_break_the_others(folder):
    """One unreadable file is skipped."""
    wake.save_recorded_word("hello", [word(HELLO, 1.0, i) for i in range(3)])
    (folder.words / "0000.npz").write_bytes(b"damaged")
    (folder.words / "0001.npz").write_bytes(b"")
    assert [w.name for w in wake.recorded_words()] == ["hello"]


def test_bad_recordings_are_explained(folder):
    """The user is told what to do when the samples cannot work."""
    good = word(HELLO)
    with pytest.raises(ValueError, match="3 to 5 times"):
        wake.save_recorded_word("x", [good, good])
    for bad in (word((300,), 0.2), np.zeros(16_000, np.int16)):  # A click, and silence.
        with pytest.raises(wake.RecordAgain):
            wake.save_recorded_word("x", [bad] * 3)
    with pytest.raises(wake.RecordAgain):
        wake.save_recorded_word("x", [good, word((2000, 300, 4000)), word((700, 5000, 200))])
    assert not folder.words.exists()
