# 007: Voices that are natural in Hindi and Gujarati

**Status:** Accepted, 2026-12-27

**Context.** The owner said twice that RT's voice is robotic. They spoke to "Emma", one of Microsoft's
conversation voices. It was made for English and skips Gujarati letters, so RT writes Gujarati in Hindi
letters for it. That can be understood, but it is not how people speak. The PC has no graphics card that could
run a good voice by itself.

**What we compared**

| Voice | Hindi and Gujarati | Cost | Result |
|---|---|---|---|
| Microsoft through `edge-tts`, as before | Only "Dhwani" and "Niranjan" are real Gujarati voices. The conversation voices are not | Free, no key | Stays, and speaks whenever the other one cannot |
| Sarvam, `bulbul:v3` | Made for 11 Indian languages, also mixed with English in one sentence | 3 rupees for 1,000 characters. A new account got 100 rupees, which is about 500 short replies | Chosen, with the user's own key |
| Gemini's voices | Gujarati and Hindi | The free tier was reported as 10 requests a day | Too few for a conversation |
| ElevenLabs | Gujarati and Hindi | Only a small free amount | Too little for every day |
| A voice on this PC | We found no natural Gujarati one that runs without a graphics card | Free | Not good enough today |

Prices were read on 2026-12-27.
Sources: <https://docs.sarvam.ai/api-reference/text-to-speech/convert.md>,
<https://docs.sarvam.ai/api/getting-started/pricing.md>, <https://www.sarvam.ai/privacy-policy>.

**Decision.** Settings offers four voices from Sarvam: Priya, Ritu, Ratan and Shubh. They need a key that
the user gets from Sarvam and saves in RT. Without a key nothing changes, and nothing is sent to Sarvam.

**How it works**
- `rt/voice/sarvam.py` sends one sentence and gets its sound back. `rt/voice/speaker.py` asks for all
  sentences of a reply side by side, as it does with Microsoft, so the second one is ready in time.
- If Sarvam refuses, is slow or cannot be reached, a Microsoft voice of the same gender reads that sentence.
  RT tells the user why, once and not for every sentence. After a wrong key or used up credits RT waits a
  minute before it asks again. A new key is tried at once.
- The key is kept in Windows Credential Manager, like the keys of the AIs, and never goes to the window.

**What it costs in privacy.** Sarvam gets the text of the replies that RT says. Its privacy policy says that
it may use such text to improve its AI unless the account owner opts out. Settings and the README say this
before anybody enters a key.

**Not tested:** no real key was used here, because creating an account is up to the owner. The code follows
Sarvam's documents and was tested with a pretend service. Nobody has compared the voices by ear yet.
