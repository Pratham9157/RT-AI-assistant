# 003: Two-stage wake word

**Status:** Accepted, 2026-12-25. To be re-tested with real voices.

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
