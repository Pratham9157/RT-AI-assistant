"""Tests for the ears on this PC: from sound to letters, and which of the three languages it was.

The real models are 900 MB, so small stand-ins take their place here. How well the real ones hear is
measured with recordings of real people, in docs/decisions/005-ears-for-indian-languages.md.
"""

import numpy as np
import pytest

from rt.voice import audio, offline
from rt.voice.offline import Heard

SECOND = audio.MIC_RATE


def tone(hertz, seconds=1.0):
    """Make a pure tone."""
    times = np.arange(int(SECOND * seconds)) / SECOND
    return (np.sin(2 * np.pi * hertz * times) * 8000).astype(np.int16)


# ---------- The picture of the sound ----------


def test_the_picture_has_80_bands_and_100_columns_a_second():
    """The models were trained on this shape."""
    seen = offline.picture(tone(440, 1.5))
    assert seen.shape == (80, 150)
    assert seen.dtype == np.float32


def test_every_band_is_evened_out():
    """The models expect each band around 0, so a quiet voice looks like a loud one."""
    noise = np.random.default_rng(1).normal(0, 2000, SECOND)
    loud, quiet = (offline.picture((noise * strength).astype(np.int16)) for strength in (1, 0.25))
    assert np.allclose(loud.mean(axis=1), 0, atol=1e-3)
    assert np.allclose(loud.std(axis=1), 1, atol=0.02)
    assert np.median(np.abs(loud - quiet)) < 0.02


@pytest.mark.parametrize(("hertz", "row"), [(250, 6), (1000, 26), (4000, 62)])
def test_a_higher_tone_is_in_a_higher_band(hertz, row):
    """The rows follow the ear: 1000 Hz is a third of the way up, although 8000 Hz is the top."""
    # The tone begins in the middle, because evening out hides one that never changes.
    seen = offline.picture(np.append(np.zeros(SECOND // 2, np.int16), tone(hertz, 0.5)))
    assert offline.BANDS_OF_PITCH[:, round(hertz * offline.FFT / SECOND)].argmax() == row
    assert seen[row, 60:].mean() > 0.9
    assert seen[row, :40].mean() < -0.9


def test_complete_silence_gives_no_impossible_numbers():
    """A microphone that is turned off sends only zeros, and their logarithm would be endless."""
    assert np.isfinite(offline.picture(np.zeros(SECOND, np.int16))).all()


# ---------- From the model's belief to words ----------


def belief(*choices, size=5):
    """Make the model's belief: at each moment it is almost sure of one letter."""
    table = np.full((len(choices), size), -9.0)
    table[range(len(choices)), choices] = -0.01
    return table


def test_repeats_are_one_letter_and_a_pause_makes_two():
    """A letter lasts for several moments. Only a pause in between makes it a double letter."""
    letters = ["▁a", "b", "c", "▁d"]  # The fifth choice means "no new letter".
    assert offline._read(belief(0, 0, 4, 1, 1, 4, 1, 3, 4), letters).text == "abb d"


def test_silence_is_no_text_and_no_language_can_win_with_it():
    """The model is very sure of silence, which must not count as being sure of words."""
    heard = offline._read(belief(4, 4, 4), ["a", "b", "c", "d"])
    assert heard == Heard("", float("-inf"), float("-inf"))


def test_how_sure_counts_only_the_letters_of_one_language():
    """share tells how much of the belief is on this language at all."""
    part = belief(0, 1) + np.log(0.25)  # The other three quarters are on letters of other languages.
    heard = offline._read(part, ["a", "b", "c", "d"])
    assert heard.sure == pytest.approx(0, abs=0.02)
    assert heard.share == pytest.approx(np.log(0.25), abs=0.02)


# ---------- Which language ----------

UNSURE = Heard("x", -2.0, -2.0)
SILENT = Heard("", float("-inf"), float("-inf"))


@pytest.mark.parametrize("lately", [None, "hi", "gu", "en"])
def test_a_clear_language_wins_whatever_was_spoken_before(lately):
    """A user who changes the language must be understood at once."""
    hindi, gujarati = Heard("क्रोम खोलो", -0.1, -0.1), Heard("ક્રોમ ખોલો", -0.1, -0.1)
    assert offline.which_language(hindi, UNSURE, UNSURE, lately) == "hi"
    assert offline.which_language(UNSURE, gujarati, UNSURE, lately) == "gu"
    assert offline.which_language(UNSURE, UNSURE, Heard("open chrome", -0.1), lately) == "en"


def test_the_same_sound_goes_on_in_the_same_language():
    """Some commands sound the same in Hindi and Gujarati. Then the last language decides."""
    # As sure of one as of the other, with only the small lead that Gujarati starts with taken away.
    hindi = Heard("वॉल्यूम कम", -0.3, -0.3)
    gujarati = Heard("વોલ્યુમ કમ", -0.3 - offline.GUJARATI_START / offline.SURE, -0.3)
    assert offline.which_language(hindi, gujarati, UNSURE, "hi") == "hi"
    assert offline.which_language(hindi, gujarati, UNSURE, "gu") == "gu"


def test_the_last_language_counts_only_a_little():
    """After a Hindi sentence, many English commands were taken for Hindi when it counted more."""
    hindi, gujarati = Heard("ओपन नोटपैड", -0.4, -0.4), Heard("ઓપન નોટપેડ", -0.4, -0.4)
    assert offline.which_language(hindi, gujarati, Heard("open notepad", -0.3), "hi") == "en"


def test_small_words_tell_hindi_and_gujarati_apart():
    """ "છે" and "है" are the surest signs, more than how sure the model is of the letters."""
    hindi, gujarati = Heard("बैटरी कितनी है", -0.3, -0.3), Heard("બેટરી કિતની હૈ", -0.25, -0.25)
    assert offline.which_language(hindi, gujarati, UNSURE, None) == "hi"
    hindi, gujarati = Heard("बैटरी केटली छे", -0.25, -0.25), Heard("બેટરી કેટલી છે", -0.3, -0.3)
    assert offline.which_language(hindi, gujarati, UNSURE, None) == "gu"


def test_silence_in_all_languages_is_no_mistake():
    """Without words there is nothing to compare."""
    assert offline.which_language(SILENT, SILENT, SILENT, "gu") == "en"
    assert offline.which_language(SILENT, SILENT, Heard("okay", -0.5), None) == "en"


# ---------- The whole way ----------


@pytest.fixture
def ears(monkeypatch):
    """Replace both models, and note which ones were asked."""
    asked = []
    indian = {"hi": Heard("नमस्ते", -0.1, -0.1), "gu": Heard("નમસ્તે", -1.0, -1.0)}
    monkeypatch.setattr(offline, "hear_indian", lambda pcm: asked.append("in") or indian)
    monkeypatch.setattr(offline, "hear_english", lambda pcm: asked.append("en") or Heard("hello", -2.0))
    return asked


@pytest.mark.parametrize(
    ("language", "texts", "models"),
    [
        ("auto", ["नमस्ते", "નમસ્તે", "hello"], {"in", "en"}),
        ("gu", ["નમસ્તે"], {"in"}),
        ("hi", ["नमस्ते"], {"in"}),
        ("en", ["hello"], {"en"}),
    ],
)
def test_only_the_needed_models_are_asked(ears, language, texts, models):
    """A chosen language is final, and the other model is not asked. Otherwise the likeliest is first."""
    assert offline.transcribe(tone(300), language) == texts
    assert set(ears) == models


def test_a_click_is_no_word(ears):
    """The models cannot take less than a moment of sound."""
    assert offline.transcribe(tone(300, 0.05)) == []
    assert ears == []


def test_silence_is_not_offered_as_a_way(ears, monkeypatch):
    """Where a model heard no words, there is nothing to choose."""
    monkeypatch.setattr(offline, "hear_english", lambda pcm: SILENT)
    assert offline.transcribe(tone(300)) == ["नमस्ते", "નમસ્તે"]


def test_ready_needs_both_models_for_automatic(monkeypatch, tmp_path):
    """RT must not say it is ready while half of it is still missing."""
    monkeypatch.setattr(offline.models, "MODELS_FOLDER", tmp_path)
    (tmp_path / "ears-in").mkdir()
    assert [offline.ready(each) for each in ("hi", "gu", "en", "auto")] == [True, True, False, False]
    (tmp_path / "ears-en").mkdir()
    assert offline.ready("auto")
