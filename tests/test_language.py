"""Tests for the words that switch RT, in the ways that speech to text writes them."""

import pytest

from rt.language import is_stop, on_or_off, plain


@pytest.mark.parametrize("text", ["on", "On.", "ऑन", "ओन", "चालू", "ઓન", "ચાલુ", "keep listening"])
def test_on(text):
    """The word can arrive in any of the three scripts."""
    assert on_or_off(text) is True


@pytest.mark.parametrize("text", ["off", "OFF!", "ऑफ", "बंद", "ઑફ", "બંધ", "stop listening"])
def test_off(text):
    """The same for off."""
    assert on_or_off(text) is False


@pytest.mark.parametrize("text", ["", "on Friday", "turn off", "often", "लाइट बंद", "બંધ કરો", "...", "🙂"])
def test_other_words_switch_nothing(text):
    """A request that only contains such a word is an ordinary request."""
    assert on_or_off(text) is None


def test_stop_is_only_the_word_itself():
    """ "Stop the music" is a request for the AI."""
    assert is_stop("Stop.") and is_stop("रुको!") and is_stop("બસ કરો") and is_stop("बस")
    assert not is_stop("stop the music") and not is_stop("बस का टाइम") and not is_stop("")


def test_the_same_word_in_different_spellings():
    """Two ways to write a nasal sound, and a letter with its dot in one or two pieces or without it."""
    assert plain("हाँ") == plain("हां") and plain("હાઁ") == plain("હાં")
    assert plain("इजाज़त") == plain("इजाज\u093cत") == plain("इजाजत")
    assert plain("  Yes,  DO it! ") == "yes do it"
