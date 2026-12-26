# 003: Two-stage wake word

**Status:** Accepted, 2026-12-25. Recorded words were changed on 2026-12-26, see the end. The typed
word "RT" is still to be tested with real voices.

**Context.** The owner chose "RT" as the name. It is two short sounds, close to "arty",
"article" and the common word "आरती / આરતી".

**What we tested**, with computer-generated voices in all three languages:

| Method | Real calls heard | Wrong wakes |
|---|---|---|
| Vosk listening only for "RT", with a start-of-sentence rule, on new sentences | 7 of 9 | 7 of 10 |
| Vosk with its full vocabulary | 0 of 19 | 1 of 22 |
| Whisper "base", exact "RT" spelling only | 11 of 19 | 1 of 22 |

The wrong-wake sentences were chosen to be difficult. Everyday speech should do better,
but that has not been measured.

**Decision.** Vosk listens all the time because it is very light. When it hears something
like "RT", Whisper "base" checks the same audio on the PC. RT responds only if both agree.
Sound-alike spellings such as "Artie" are accepted. Users can record their own wake words,
and a keyboard shortcut always works.

**Rejected**
- *Vosk alone:* too many wrong wakes.
- *Sending all audio to an online service:* more accurate, but not private.

## Change of 2026-12-26: recorded words also use two stages

**Context.** The owner could not record a wake word. RT answered "say the same word clearly" or "that
word is very short", although they spoke well. The limits came from computer-generated voices, which say
a word almost the same way each time. People do not.

**What we tested**, with public recordings of real people who said a one-syllable word such as "go" or
"yes" at least three times, and of other people reading aloud:

| Method | Calls heard | A sentence read aloud wakes RT |
|---|---|---|
| The old rules | Only 38 of 508 sets of recordings were accepted at all | Not measured |
| The shape of the sound alone, limit 3.2 | 68% | 0.19% |
| The shape of the sound alone, limit 3.3 | 77% | 0.90% |
| Shape and Whisper's view together | 81% | 0.07% |
| The same, without recordings that do not match each other | 92% | under 0.1% |

The first three measurements took every set of three recordings, good or bad. There were 107 words, 129 calls
and 2,675 sentences. The finished code was then tried with 115 sets: it heard 100 of 110 calls, woke for 3 of
557 other words of the same person and for none of 528 words of other people, and woke once in 1.4 hours of reading.

**Decision.**
- Whisper's first half describes a sound with numbers, before any language is involved. RT compares these
  for the recordings and the call, together with the shape of the sound. Whisper only runs if the shape
  is close.
- The word must come at the start of a sentence, like a typed one.
- There is no smallest length. Words shorter than 0.45 seconds worked as well as longer ones.
- A recording counts if it is like at least one other. If fewer than three count, RT asks for one more, up
  to five.

**What this costs.** About 3% of one processor core while somebody talks nearby, and none in silence.
Whisper is loaded even if only recorded words are used.

**Limits.** Somebody else who says the same word wakes RT in about 1 of 10 tries. The recordings were
in English, so Hindi and Gujarati words are expected to work but were not measured.

**Rejected**
- *Only loosening the old limits:* either many calls are missed, or talk in the room wakes RT.
- *Whisper's view alone:* no better than the shape alone, and it would have to run all the time.
