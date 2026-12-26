# 005: Ears for Indian languages

**Status:** Accepted, 2026-12-26. The owner's own voice, microphone and room are still to be tested.

**Context.** The owner reported that RT does not listen properly, and that it answered a Gujarati question in
Hindi. Without a key for Groq or Gemini, RT turned speech into text with small Vosk models. Earlier tests had
used computer-generated voices, and with those Vosk looked good enough. Vosk also wrote much Gujarati in
Hindi letters, and RT answers in the language of the text.

The owner suggested training RT on recordings.

**Why RT does not train its own model.** Training needs thousands of hours of speech and strong graphics
cards. This PC has none that can be used for it. AI4Bharat, a research group in India, has already trained models on such
recordings and gives them away. What was missing in RT was the right model, not training.

**What we tested**, with public recordings of real people:

- 180 spoken commands in Hindi and Gujarati, from AI4Bharat's Rasa set
- 80 sentences read aloud in Hindi and Gujarati, from Google's FLEURS set
- 72 English sentences by Indian speakers, from Common Voice and the LIMMITS set

"Letters wrong" is the share of letters that would have to be changed. "Almost right" is the share of
recordings with at most 1 in 10 letters wrong.

| Commands, on this PC | Letters wrong | Almost right | Time |
|---|---|---|---|
| **Gujarati:** Vosk, as in version 0.3 | 27% | 27% | 3.5 s |
| IndicConformer, language chosen in Settings | 5% | 88% | About 1 s |
| IndicConformer, automatic, same language as before | 4% | 94% | About 1.5 s |
| IndicConformer, automatic, first sentence | 10% | 89% | About 1.5 s |
| **Hindi:** Vosk, as in version 0.3 | 23% | 67% | 3.1 s |
| IndicConformer, language chosen in Settings | 2% | 96% | About 1 s |
| IndicConformer, automatic, same language as before | 6% | 92% | About 1.5 s |
| IndicConformer, automatic, first sentence | 15% | 83% | About 1.5 s |
| **English, Indian speakers:** Vosk, as in version 0.3 | 35% | 14% | 3.7 s |
| FastConformer | 2 to 4% | 92 to 95% | About 1 s |

The first sentence is worse only because RT sometimes picks the wrong one of the three languages.

**Decision.**

- **IndicConformer** by AI4Bharat writes down Hindi and Gujarati, and **FastConformer** by NVIDIA writes down English.
  Both run on the PC, without a graphics card and without a key.
- **Three versions of each sentence.** With automatic language, RT writes the same sound down in all three languages and
  picks one. It compares how sure the models are, looks for small words such as "છે" and "है", and prefers
  the language the user spoke before, a little. That preference is small on purpose: with a stronger one,
  only 76% of the English commands after a Hindi one were right, and now it is 91%.
- **The other two versions are kept** for the shortest answers. "No" sounds like the Hindi and Gujarati words for nine.
  So RT looks for its few fixed phrases ("no", "stop", "yes, do it") in all three.
- **"RT off" is also checked by its sound.** The name is easily misspelt in a short sentence. The wake word check of
  decision 003 knows it better.
- **This PC comes first.** Groq and Gemini are asked only while the models are still being downloaded, or if they do
  not work. So speech normally never leaves the PC, which is better than before in both ways.
- **Silero decides what is a voice.** Before, RT compared only the loudness. Of 20 quiet voices, it noticed 17, and
  now all 20. Loud typing started 3 to 4 false commands a minute, and now none. Silero is part of faster-whisper, which RT
  already used.

**What this costs.** About 1 GB to download once, and about 1.2 GB of memory while RT listens.

**Rejected**

- *Whisper, which people often choose:* the size that is fast enough here (base) recognised Hindi in 97% of
  the commands, but Gujarati only in 26%.
- *Smaller copies of IndicConformer, one for each language:* the ones we found wrote mostly nonsense here. That may be
  a mistake in how they were converted.
- *Vosk for text:* see the table. It stays for the wake word, because it hardly uses the processor.
- *Only online services:* they need a key, and every sentence would leave the PC.

**Limits**

- The models were trained with recordings like some of these. The owner's everyday speech may do worse.
- Mixed sentences such as "मेरा battery percentage" are written in the letters of one language. The AI
  understands them, and they look unusual in the window.
- The copies that RT downloads were converted by other people and not by AI4Bharat or NVIDIA. RT checks that each
  file is exactly the tested one.
- A PC with less than 8 GB of memory may be too small. RT can be started with `--text-only` there.
