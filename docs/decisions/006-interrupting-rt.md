# 006: Interrupting RT while it speaks

**Status:** Accepted, 2026-12-27. The owner's own microphone, speakers and room are still to be tested.

**Context.** The owner said: "if i interrupt and say something in between when its speaking, it doesnt work". That was
on purpose until version 0.4. The microphone also hears RT's own voice from the speakers, and RT must never
answer itself. So while RT spoke, it listened only for the wake word and threw everything else away.

RT knows exactly what it plays. So its voice can be taken out of what the microphone hears. That is called echo
cancelling, and video calls do it too. It cannot simply be subtracted, because the echo arrives later, and the
speakers and the walls change it.

**What we tested.** No microphone was opened and nothing was played. A program mixed RT's voices with
recordings of real people, as a pretend room would: other delays (0.06 to 0.33 seconds), other rooms, small
speakers that distort, noise, and two clocks that do not run equally fast. The delay also changed from one reply to
the next, because the speakers are started anew each time. All of RT's hearing then listened to the result, with
the real models.

| 60 real people interrupt RT, in Hindi, Gujarati and English | Noticed | After (half of them) | Letters wrong | Without RT's voice |
|---|---|---|---|---|
| 5 decibels louder than RT's echo | 15 of 15 | 0.30 s | 11% | 11% |
| As loud | 15 of 15 | 0.35 s | 8% | 11% |
| 5 decibels quieter | 13 of 15 | 0.45 s | 26% | 17% |
| 10 decibels quieter | 14 of 15 | 0.95 s | 32% | 11% |
| With headphones, at all four levels together | 59 of 60 | 0.30 s | 10% | 12% |

RT also spoke alone for 61 minutes, in all three languages, half of it very loud. It interrupted itself once.
12 other sounds over RT's voice (alarms, ring tones, chimes and typing) never interrupted it.

Without an open conversation, the wake word has to come through RT's voice. We tried 48 short calls by four
computer-generated voices, such as "RT, stop", half of them as loud as the echo and half 5 decibels louder:

| Calls over RT's voice | As loud | 5 decibels louder |
|---|---|---|
| Version 0.4 | 1 of 24 | 0 of 24 |
| Now | 4 of 24 | 11 of 24 |

That is better than before, but still only about 3 in 10. The word "no" alone must not interrupt there, and never did in
16 tries. None of 20 sentences that other people said meanwhile did anything.

**Decision.** Two steps, one after the other, in `rt/voice/echo.py`:

1. **A filter of our own learns the room** and subtracts RT's voice. It is a known method, a Kalman filter for
   each pitch (Enzner and Vary, 2006), in about 30 lines. It leaves the user's voice as it is, so speech to text
   gets this sound.
2. **WebRTC's echo canceller removes the rest,** such as the distortion of small speakers. It is the one in
   Chrome and Edge. It blurs the user's voice too, so it only tells WHETHER somebody speaks.

One step alone was not enough. With WebRTC's part alone, 20 to 56% of the letters were wrong, because it also removes
parts of the user's voice. With the filter alone, RT interrupted itself hundreds of times.

**What this means for the listener**

- In an open conversation, and after the button, any speech interrupts RT. The words count from the first syllable.
- Otherwise the wake word interrupts, or a sentence that is nothing but "stop". Everything else that is said in the room
  stays on this PC and is thrown away.
- RT is first "blind", as it always was before: for the first 3 seconds of its voice after a start, and for about a second at
  the beginning of each later reply. It needs that time to learn the room, and to see that the echo comes from the same
  place. Until then only the wake word interrupts.
- A voice that is 4 times quieter than RT's echo does not count. That is nearly always the rest of RT's voice.
- If most of a sentence is what RT has just said, it is dropped.
- A "yes" that began while RT was speaking never allows anything. `app.py` is told so.
- If the echo canceller cannot be loaded, RT works as in version 0.4.

**The library.** [pywebrtc-audio](https://pypi.org/project/pywebrtc-audio/) 0.2.0 by Amazon's Strands Agents team, under the
Apache 2.0 licence, which allows this use. It needs 1.3 MB on the disk and nothing but numpy. There are ready files for
all Python versions that RT supports, so nobody needs a compiler. Together both steps use about a tenth of one
processor core, and only while RT speaks.

**Rejected**

- *livekit:* the same echo canceller, but 27 MB with things that RT does not need.
- *aec-audio-processing:* worked as well in our test. Little is known about who publishes it.
- *webrtc-apm, pyaec, speexdsp:* made for one old Python version, or not maintained any more.
- *Windows' own echo canceller:* the sound library that RT uses cannot reach it.
- *Pausing after each sentence to listen:* RT would speak in pieces, and the user would still have to wait.

**Three mistakes that the measurements found**

- When the delay changes by a few thousandths of a second, everything the filter knows is wrong. RT interrupted itself in
  nearly every second reply. Now it looks for the new place of the echo at the start of each reply.
- With headphones the filter compared noise with noise, and learned the room again and again. RT was blind meanwhile and noticed
  only 47 of 60 people.
- In the first tests one reply followed the other without a pause. That hid most of the false interruptions, because the
  voice detector gets used to RT's quiet rest. With pauses between them, as in real life, there were far more.
  The rule "4 times quieter" removed them.

**Limits**

- Nothing was tried with a real microphone, real speakers or a real room. That is the most important test left.
- **Without an open conversation, RT still misses about 7 of 10 calls made over its voice.** The name "RT" is very
  short. The button and the shortcut always work, and in an open conversation no wake word is needed.
- Quiet users are noticed later, and more of their words are wrong. RT's volume matters: the louder it is, the louder
  the user has to be.
- Bluetooth speakers were not tried. If their sound comes more than about 0.5 seconds late, only the wake word
  interrupts, or RT interrupts itself.
- If the volume is made more than 3 times louder at once, or other speakers are chosen, RT is blind for about 4 seconds.
- A single word over RT's voice, such as "no", counts as the user's even if RT has just said it.
