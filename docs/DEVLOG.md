# Development log

Every change in the order it happened, oldest first. Times are local and say when
an entry was finished. Agents worked at the same time, so some entries overlap.

## 1. Skills installed: 2026-12-25 19:16

- **Files:** `.claude/skills/` (34 skills), `.claude/settings.json`, `.claude/CLAUDE.md`, `CLAUDE.md`
- **What:** Ponytail and Agent Skills (addyosmani) copied into this project, and Graphify
  0.9.133 installed as a command with its project skill.
- **Why:** Requested by the owner. Installed for this project only.
- **Note:** Graphify also added hooks to `.claude/settings.json` that run before searches and
  file reads, and its folder was added to the Windows user PATH. Ponytail's optional hooks
  were not installed.
- **Checked:** Looked for scripts and network calls inside the installed skills.

## 2. Risky ideas tested before planning: 2026-12-25

- **Files:** none in the project. Test scripts were temporary.
- **What:** Tried the wake word, voices, library support, and Claude Code as RT's brain.
- **Why:** To base the plan on results instead of guesses.
- **Checked:** Results are in decisions 002 and 003, and in PLAN.md section 5.

## 3. Plan written: 2026-12-25 19:44

- **Files:** `docs/PLAN.md`
- **What:** Goals, design, safety rules, risks, window design, council and build order.

## 4. Council, decisions and log created: 2026-12-25 19:45

- **Files, in order:** `.claude/agents/` (6 agents), `docs/decisions/001` to `003`,
  `.gitignore`, `docs/DEVLOG.md`
- **What:** One definition per council member, three decision records, this log, and a list
  of files that must not be published.
- **Why:** So each agent has a clear area, and choices can be traced later.

## 5. M0 Foundation: 2026-12-25 19:46 to 19:51

- **Files, in order:** `pyproject.toml`, `rt/__init__.py`, `rt/brain/__init__.py`,
  `rt/voice/__init__.py`, `rt/tools/__init__.py`, `rt/tools/registry.py`, `rt/events.py`,
  `rt/safety.py`, `rt/server.py`, `rt/config.py`, `tests/__init__.py`, `tests/test_safety.py`,
  `tests/test_server.py`, `tests/test_config.py`, `docs/PLAN.md`

| File | What it does | Why |
|---|---|---|
| `rt/tools/registry.py` | Lists the actions RT can do and checks their arguments | The AI can only request actions we wrote |
| `rt/events.py` | Defines each message between the core and the window | Both sides need one exact definition |
| `rt/safety.py` | Checks, asks about and runs every action | The AI may misunderstand or be tricked |
| `rt/server.py` | Local server with host, page and secret checks | A website must not be able to control the PC |
| `rt/config.py` | Saves settings, and keeps API keys in Credential Manager | Keys must never reach GitHub |

- **Problems found and fixed**
  1. Eleven server tests failed because the test client used the host name `testserver`, which
     RT refuses. The tests now use the real address.
  2. The "other websites are refused" tests had passed for the wrong reason: the host check
     stopped them first. They now check the exact refusal code.
  3. With the secret check removed, one test waited forever. It now fails at once.
- **Checked:** 51 tests pass. Six protections were removed one at a time in a copy (host, page,
  secret, risky actions, outside text, late answers), and the tests failed each time.
- **Offline speech measured:** Vosk small models, Hindi 0.92 and Gujarati 0.84 similarity on
  computer-generated clips. Whisper "small" was not measured, because its download did not finish.

## 6. Parts joined together: 2026-12-25 19:53

- **Files, in order:** `rt/config.py`, `rt/app.py`, `tests/test_app.py`
- **What:** `rt/app.py` decides what happens when the user types, speaks, clicks or interrupts.
  New settings: wake word on or off, the wake words, and the spoken language.
- **Why:** The brain, voice, window and safety gate know nothing about each other, so each can be
  tested and replaced alone. The microphone stays off until the user chooses to use it.
- **Checked:** 60 tests passed, using stand-ins for the parts still being built.

## 7. AI brain, by brain-engineer: finished 2026-12-25 20:00

| File, in order | What it does | Why |
|---|---|---|
| `rt/brain/provider.py` | Shared shape for every AI's answer and failures | The loop treats all AIs the same |
| `rt/brain/prompt.py` | RT's instructions | Easy to improve without touching code |
| `rt/brain/chat_api.py` | Connects to Gemini, Groq, Grok and Ollama | They share one API style, so one adapter is enough |
| `rt/brain/claude_code.py` | Starts the user's own Claude Code | See decision 002 |
| `rt/brain/loop.py` | Plans, acts, checks results, and switches AI on failure | The core of RT |
| `tests/test_brain_*.py` | Tests for all of the above | |

- **Checked:** 50 tests passed. One real request through Claude Code, typed in Gujarati with English
  letters, ran two harmless fake actions once each and got a reply in Gujarati script in 8.7 s.
- **Not checked:** Gemini, Groq and Grok have not been tried live, because there are no keys yet.
- **Found:** The local model `llama3.2:3b` is too weak for this. It sent a number as text, which the
  safety gate refused.

## 8. Security gap closed: 2026-12-25 20:05

- **Files, in order:** `rt/brain/loop.py`, `tests/test_brain_loop.py`, `rt/tools/registry.py`, `docs/PLAN.md`
- **Problem:** Web page text was removed after each request, but RT's own reply about the page
  stayed in memory. Orders hidden in a page could have reached the next request that way.
- **Fix:** RT stays cautious for the next two requests after reading outside text, then forgets that
  text. Harmless actions such as volume no longer ask at all.
- **Known limit:** A reply that repeats an earlier reply about a page is not tracked. Risky actions
  always ask, so this affects only smaller ones. It is marked in the code.
- **Checked:** 92 tests pass. The new test fails when the protection is removed.

## 9. PC controls, by system-engineer: finished 2026-12-25 20:08

| File, in order | What it does | Why |
|---|---|---|
| `rt/tools/files.py` | Find, open, create, move, copy, delete and organise files | All paths pass one check, `safe_path()`, that keeps RT inside the user's folders |
| `tests/test_tools_files.py` | Attacks on paths, links, overwriting and executables | |
| `rt/tools/web.py` | Search, open sites, play YouTube, read a page | Checks each redirect, so a page cannot lead RT into the home network |
| `tests/test_tools_web.py` | Private addresses, redirects, size and time limits | |
| `rt/tools/system.py` | Apps, windows, volume, brightness, media, power, commands | |
| `tests/test_tools_system.py` | Tests with Windows calls replaced by fakes | |
| `tests/test_tools_risk.py` | The agreed risk level of all 31 actions | Changing a risk level by accident fails the tests |

- **Changed in review:** `cancel_power` is now SAFE. A shutdown is counting down at that moment, and
  asking first could use up the time left to cancel it.
- **Not run for real yet:** opening and closing apps, arranging windows, setting volume and
  brightness, media keys, lock, sleep, restart, shutdown, opening files or the browser, and
  sending files to the Recycle Bin.

## 10. Brain and controls tried together: 2026-12-25 20:09

- **Files:** `rt/tools/system.py`, `tests/test_tools_risk.py`. The test script was temporary.
- **What:** Six real requests in Hindi, Gujarati and English through Claude Code (Haiku), with all 31
  actions available. Every action was a fake except reading the battery and system status.
- **Result:** Sensible choices in all six, and it asked before shutting down. The delete request
  searched first and stopped, because the fake search returned no names, so deleting is untested.
- **Speed:** 6.3 to 7.2 s for five requests, and 13.6 s for the one that searched. Too slow for
  voice, so this needs work.

## 11. Simple commands made faster: 2026-12-25 20:10

- **Files, in order:** `rt/brain/provider.py`, `rt/brain/claude_code.py`, `rt/brain/loop.py`,
  `tests/test_brain_claude_code.py`, `tests/test_brain_loop.py`
- **Problem:** Claude was asked twice for every command: once to plan, and again just to say "done".
- **Fix:** Claude can mark a plan as complete and prepare RT's reply with it. RT uses that reply only
  if every action worked and none returned outside text. Otherwise it asks again as before.
- **Why it is safe:** RT still never says "done" about something that failed or was refused.
- **Result:** Simple commands took 3.3 to 4.5 s, down from 6.3 to 7.2 s. Questions that need a result
  still take two steps: the battery question took 9.0 s, and 6.6 s in the earlier run.
- **Checked:** 55 brain tests pass, 4 of them new. The same kind of real test as step 10, with fake actions.
- **Still to do:** Only Claude Code uses this. The other AIs have not been timed.

## 12. Window, by ui-engineer: finished 2026-12-25 20:23

| File in `ui/`, in order | What it does | Why |
|---|---|---|
| `package.json`, `tsconfig.json`, `vite.config.ts`, `index.html`, `public/` | Project setup | The build adds a rule that stops injected text from running as code |
| `src/fonts/` | Anek fonts for all three scripts | Bundled, so the window works offline |
| `src/events.ts` | Copy of the messages in `rt/events.py` | Both sides must match |
| `src/text.ts` | Finds the script of a text and marks hidden characters | Tricks in file names become visible |
| `src/state.ts` | How each event changes the window | Kept apart from drawing, so it can be tested |
| `src/connection.ts` | Connects with the secret, and reconnects | |
| `src/describe.ts` | Plain titles such as "Opening Chrome" | |
| `src/orb/` | The orb, drawn from letters of all three scripts | RT's identity |
| `src/style.css`, `src/icons.tsx`, `src/components/` | Look, icons, conversation, action cards, approval, input | |
| `src/App.tsx`, `src/main.tsx`, `src/demo.ts` | Layout, start-up, demo mode | |
| `THIRD_PARTY.md`, `screenshots/` | Licences and pictures of each state | |

- **Checked by its author:** 26 tests, 30 checks in Edge against the real server, no accessibility
  problems found by axe, and about 60 frames per second on this PC in headless Edge.
- **Not checked:** a real screen reader, and real Hindi and Gujarati keyboards.
- **Design references:** Motion Primitives, Watermelon and Haikei could not be opened and Manus was
  not tried, so nothing was copied from them.

## 13. Problems found by the ui-engineer, fixed: 2026-12-25 20:38

- **Files, in order:** `rt/app.py`, `rt/server.py`, `rt/safety.py`, `tests/test_app.py`,
  `tests/test_server.py`, `tests/test_safety.py`

| Problem | Fix |
|---|---|
| **Privacy:** pressing Stop while listening left the microphone open | Stop now closes it. It opens again only if the wake word is on |
| "Listening" stayed on screen after a spoken yes or no | An answer now updates the state |
| A window that reconnected missed an open question | The server sends the state and open questions again |
| A stopped action never got a final status | It now shows "Stopped. This may already have happened." |

## 14. RT starts as an app: 2026-12-25 20:41

- **Files:** `rt/__main__.py`
- **What:** `python -m rt` starts the server and the window. `--text-only` leaves out the voice.
- **Checked:** The real app in a hidden WebView2 window with real Claude, and all actions faked except
  system status. It answered a battery question in Gujarati (8.1 s), asked before a shutdown (3.8 s),
  and accepted a "no" (4.0 s).
- **Found:** The first run seemed to hang for 30 s after "No". The window ignores clicks until a
  question is really on screen, and the test window was hidden, so the question timed out. That is
  correct, but it means RT must bring its window forward when it asks. It now does.
- **Not checked:** bringing a hidden or minimised window forward has not been tried on screen.
- **On the owner's PC only:** Claude Code was turned on in `%APPDATA%\RT\settings.json`.

## 15. Voice, by voice-engineer: finished 2026-12-25 20:38

| File, in order | What it does | Why |
|---|---|---|
| `rt/voice/audio.py` | The only file that touches the microphone and speakers | Tests replace it, so they never record anyone |
| `rt/voice/models.py` | Downloads speech models once and checks their fingerprints | A changed or broken download is refused |
| `rt/voice/speaker.py` | Speaks replies, choosing the voice by script | Starts with the first sentence, so there is less waiting |
| `rt/voice/transcribe.py` | Speech to text: Groq, then Gemini, then Vosk offline | Works without a key, better with one |
| `rt/voice/wake.py` | Typed and recorded wake words | See decision 003 |
| `rt/voice/listener.py` | Microphone, commands, and ignoring RT's own voice | RT must not answer its own questions |
| `tests/test_voice_*.py` | 86 tests | |

**Results with computer-generated voices**

| Wake word "RT", new sentences | Calls heard | Wrong wakes on hard near-misses |
|---|---|---|
| Quiet | 15 of 16 | 4 of 17 |
| With noise (15 dB) | 11 of 16 | 4 of 17 |

- One rule was changed after seeing the noisy results on these sentences: "RP" is no longer accepted.
- **Recorded wake words** (one Hindi, one Gujarati): 4 of 4 heard, and no wrong wakes in 80 checks.
  With loud noise (8 dB), 0 of 4 were heard.
- **Interrupting RT by saying "RT"** is unreliable: 7 to 10 of 16. The button always works.
- **Offline, with automatic language:** all 3 Gujarati commands were taken for Hindi. Gujarati
  speakers without an online key should choose Gujarati in the settings.
- **Not checked:** real voices, microphones, speakers and rooms, and Groq and Gemini with real keys.
- **Privacy note for users:** Google may use speech sent on Gemini's free tier to improve its products.

## 16. Voice connected: 2026-12-25 20:47

- **Files, in order:** `rt/app.py`, `rt/__main__.py`, `rt/voice/listener.py`, `tests/test_app.py`,
  `tests/test_voice_listener.py`
- **Spoken approvals:** if the request was spoken, RT asks aloud in the same language and listens for
  yes or no. If it was typed, RT asks only on screen and leaves the microphone closed.
- **Unclear answers** never count as yes or as a new request. RT asks again until time runs out.
- **Lost microphone:** reported separately now, so RT no longer stays stuck on "Listening".
- **Text-only mode:** the microphone button now explains why it does nothing.
- **Checked:** 19 tests for joining the parts, 8 of them new, and the voice tests.

## 17. Security review, and its 11 findings fixed: 2026-12-25

The security-reviewer tried to break into RT and changed nothing. None of the findings were critical.

| # | What was wrong | Fix | Where |
|---|---|---|---|
| 1 | RT's spoken question could leave out part of a command | Only four simple actions are described aloud; the rest need the screen | `rt/app.py` |
| 2 | Any voice in the room could approve a typed request | A spoken yes counts only for a spoken request, and never on a locked PC | `rt/app.py`, `rt/tools/system.py` |
| 3 | Words said just before a question could answer it | Half-heard sound is dropped when a question appears | `rt/app.py` |
| 4 | A question RT failed to say could still be approved by voice | A yes counts only after RT has really spoken | `rt/app.py` |
| 5 | A single "okay" counted as yes | A full phrase is needed, and nothing with a question mark counts | `rt/safety.py` |
| 6 | RT could forget to be careful while it still remembered a web page | It stays careful until the page is forgotten | `rt/brain/loop.py` |
| 7 | Requests sent quickly could run after Stop | Requests wait for each other, and Stop reaches all of them | `rt/app.py` |
| 8 | A risky action after reading a web page showed the milder warning | The stronger warning is shown | `rt/safety.py` |
| 9 | Users were not told that replies go to Microsoft's voices | New setting, and a table in PLAN.md section 4 | `rt/config.py` |
| 10 | Stop did not cancel a shutdown that was counting down | It does now, without needing an AI | `rt/app.py`, `rt/tools/system.py` |
| 11 | Addresses with look-alike letters looked genuine | They are refused, and the real address is shown | `rt/tools/web.py` |

- **Checked:** each fix was removed in a copy of the project, one at a time, to see whether a test
  notices. Four were not noticed at first. One of those tests could never fail, because RT itself
  caught its error. The tests were improved, and now notice all of them.

## 18. The complete voice loop: 2026-12-25

- **Files, in order:** `rt/app.py`, `rt/voice/speaker.py`, `rt/voice/transcribe.py`, `rt/safety.py`,
  `tests/test_app.py`, `tests/test_voice_speaker.py`, `tests/test_voice_transcribe.py`
- **How it was tested:** computer-made voices were played into a pretend microphone, with the real
  wake word, speech recognition, Claude, safety rules and online voices. Actions were pretend.
- **Result:** RT woke for all 8 requests in the final runs. All 5 full answers were understood in
  three languages. "Okay" and a single "हाँ" were asked again and approved nothing.
- **Slow questions:** Microsoft's voices add about 0.9 s of silence to each sentence. It is now cut
  to 0.25 s, so RT listens 7.7 s after a question appears instead of 10.3 s. People also have
  60 seconds to answer, not 30.
- **Gujarati without an online key:** it was almost always recognised as Hindi, because the Gujarati
  model gives lower scores to everything. A correction was chosen on 32 recordings, then tested on
  40 new ones: 17 of 20 Gujarati right (1 before), and 15 of 20 Hindi right (20 before).
- **Also fixed:** a sentence that only the Gujarati model understood was thrown away.
- **Known limits:** the first sound came 5 to 12 s after the user stopped speaking. Most of that is
  waiting for Claude (3 to 4 s per question) and the online voice (1.3 to 3 s). English spoken with an
  Indian accent is sometimes taken for Hindi. Both should improve with a Groq key, which is untested.

## 19. Settings, core side: 2026-12-25 21:21

| File, in order | What changed | Why |
|---|---|---|
| `rt/config.py` | Keys can be removed, and wake words have limits | An empty wake word would match everything |
| `rt/events.py`, `ui/src/events.ts` | 2 new events and 5 new requests | The contract between core and window |
| `rt/preferences.py` | New. Saves settings and keys, and records wake words | Keeps this out of `rt/app.py` |
| `rt/voice/listener.py` | Reads the shared settings, and a recording can be stopped | Changes work without restarting RT |
| `rt/server.py` | A new window receives the settings and earlier problems | Problems at the start were never shown |
| `rt/app.py` | RT starts even if there is no microphone | With the wake word on, it did not start at all |
| `rt/brain/loop.py`, `rt/__main__.py` | Report which AIs are ready, and join the parts | |
| `tests/test_preferences.py` and others | 15 new tests | |

- **Keys:** the window can save or remove a key but never gets it back, only whether one exists. Error
  messages leave out details, because those could repeat the key.
- **Checked:** 449 Python tests passed. The real core answered the window's requests, and the owner's
  settings file was not changed. Recording has not been tried with a real microphone.

## 20. RT can read and use the screen (M4): 2026-12-25 21:31

- **Files, in order:** `rt/tools/screen.py` (new), `rt/tools/system.py`, `rt/__main__.py`,
  `tests/test_tools_screen.py` (new), `tests/test_tools_risk.py`, `tests/test_tools_system.py`
- **What:** 5 new actions, so RT now has 36.

| Action | Risk | Why |
|---|---|---|
| `read_screen` | Safe, but marked as outside text | After reading, everything that changes something asks first |
| `scroll` | Safe | Easy to undo |
| `type_text` | Changes | Never presses Enter, so it cannot send or run anything |
| `type_and_enter` | Risky | Can send a message, so the user sees the full text first |
| `click` | Risky | A button can do anything |

- **How:** Windows keeps a list of all buttons, boxes and text for screen readers. Using names from
  that list is faster and more exact than guessing a position in a picture.
- **Tried with real windows:** an invisible window with normal controls, and an invisible web page.
  Reading took 0.08 to 0.8 s and clicks about 0.04 s. The mouse and focus never moved.
- **Tried with the real Claude,** which could see only the test page: 12 requests in three languages.
  Nine did what was asked. One wrongly said it could not. In two, the window's title changed
  halfway, so the click failed, and Claude asked before trying again.
- **Fixed because of that:** RT now recognises a window after its title changes, as in "Inbox (3)"
  and "Inbox (4)", and when the AI copies the app's name along with the title.
- **Also fixed:** the first version refused correct Hindi and Gujarati text that contains an
  invisible joining letter, such as in "क्‍ष".
- **Checked:** 29 new tests. All 478 Python tests passed.
- **Not checked:** real typing, because it would have gone into the owner's open window. Menus that
  open as separate windows are not read yet, and neither are apps that show only pictures.

## 21. Keyboard shortcut, a better Ollama, and preparing for GitHub: 2026-12-25 21:38

| File, in order | What changed | Why |
|---|---|---|
| `.github/workflows/checks.yml` | New. GitHub runs all checks on every change | Mistakes are found before others get them |
| `pyproject.toml` | Names two libraries RT used without saying so | They only came along with other libraries |
| `README.md` | New | For people who find the project on GitHub |
| `rt/shortcut.py`, `rt/__main__.py` | Ctrl + Win + R makes RT listen from any app | Planned for M2 but missing |
| `rt/brain/ollama.py` | New. Uses Ollama's own interface | See below |
| `rt/brain/chat_api.py`, `rt/brain/loop.py` | Ollama's parts moved out, and it can prepare at the start | |
| `rt/tools/registry.py` | The list of actions sent to every AI is shorter | Every question includes it, and free AIs have limits |
| `tests/test_shortcut.py`, `tests/test_brain_ollama.py` | New tests | |

- **Problem found:** by default Ollama gives a model 4,096 tokens on a normal PC. RT's instructions took
  3,329 of them, which left almost no room for a conversation. RT now asks for 8,192.
- **Tried for real** with `llama3.2:3b` on the owner's PC: 5 of 5 commands were right, including one in
  Hindi and one in Gujarati, in 1.5 to 3 s each. The first answer took 42 s, so RT now does this step at
  the start if Ollama is the first AI. For a general question the model wanted to open a web page.
- **Small models write numbers as text,** such as "30". RT refused that. It is now corrected before the
  safety check.
- **Checked:** a clean installation in another folder, without settings or speech models, passed all
  478 tests of that moment with Python 3.11 and with 3.13. Windows accepted the shortcut.
- **Not checked:** the GitHub checks have not run on GitHub yet, and nobody has pressed the shortcut.

## 22. The Settings screen, by ui-engineer, and a tidy-up: 2026-12-25 21:42

| File, in order | What changed | Why |
|---|---|---|
| `ui/src/settings.ts` | New. Rules for editing settings, without any drawing | Can be tested alone |
| `ui/src/state.ts`, `ui/src/App.tsx` | Remember the settings, and open and close the screen | |
| `ui/src/components/controls.tsx` | New. The switch and other small parts | Both halves of the screen use them |
| `ui/src/components/AiSettings.tsx` | New. Order of the AIs, and their keys | |
| `ui/src/components/VoiceSettings.tsx` | New. Language, spoken replies and wake words | |
| `ui/src/components/SettingsScreen.tsx` | New. Joins both, and welcomes a new user | |
| `ui/src/demoSettings.ts`, `ui/src/demo.ts`, `ui/src/main.tsx` | Settings in the demo. New: `?demo=first-run` and `?demo=no-voice` | Everything can be seen without the core |
| `ui/src/orb/Orb.tsx`, `ui/src/icons.tsx`, `ui/src/style.css` | The orb stays beside the settings, new icons and styles | |
| `ui/src/settings.test.ts`, `ui/src/components/SettingsScreen.test.tsx` | New tests | |
| `ui/src/describe.ts`, `ui/src/components/CommandBar.tsx` | Titles for the 5 screen actions, and the shortcut in the microphone's hint | Added by the lead developer after entries 20 and 21 |
| `rt/voice/wake.py` | Removed `unknown_words` | An audit found that only a test used it |
| `ui/screenshots/` | 10 new pictures, older ones retaken | |

- **A key is only in the text box until it is saved.** Then the box is emptied. The window never stores it.
- **Checked by ui-engineer:** 112 checks in a hidden Edge window, and 14 accessibility scans without a
  problem. It also broke 14 rules on purpose to see if the tests notice. One was missed, so that test was
  improved.
- **Checked by the lead developer:** the complete app in a hidden window, as a new user, with temporary
  settings and a pretend key store. The welcome appeared once, the key was saved and was nowhere in the
  page, and several quick changes were all kept.
- **A wrong promise, found while tidying up:** the screen said typed wake words may use any of the three
  scripts. The real speech model knows only English words, so "जागो" can only be recorded. The text now
  says so.
- **Known limit:** error messages from the core are only in English.

## 23. Second security review, and its 9 findings fixed: 2026-12-25 22:04

The security-reviewer tried to break everything from entries 18 to 22. It found one serious problem.

| Finding | Fix | File |
|---|---|---|
| **Serious:** the user approved a click in one window, and RT clicked in another. A page could change itself while the question was open, or copy the title of Word | RT finds the button before asking, shows what Windows says about it, and uses only that one | `rt/safety.py`, `rt/tools/registry.py`, `rt/tools/screen.py`, `rt/tools/system.py` |
| "Delete #2" became another mail's button when new mail arrived | Same fix. The question also shows the text beside the button | `rt/tools/screen.py` |
| `type_text` could prepare a command without asking, and a later question did not show it | Typing always asks. Enter is pressed only if the box holds exactly the approved text | `rt/tools/screen.py` |
| Ollama's conversation could go through a proxy, or to a model on Ollama's servers | RT connects directly, and skips online models | `rt/brain/ollama.py`, `rt/brain/loop.py` |
| "Thinking" could replace "Listening" while the microphone was on. After the wake word, RT could stay minimised | "Listening" always wins, and the window comes forward | `rt/app.py`, `rt/events.py` |
| A web page could make RT minimise its own window | Refused | `rt/tools/system.py` |
| Two copies of RT could press each other's buttons | Only one can run | `rt/__main__.py` |
| The AI could read a password that was made visible | Recognised by the name of the box, with a limit described in the plan | `rt/tools/screen.py` |
| Long names were cut without a sign, and "--5" as a number stopped a request | "…" at the end, and the AI is told about its mistake | `rt/tools/screen.py`, `rt/brain/ollama.py` |

- **The new idea, `aim`:** an action can name a function that finds its target. The safety gate calls it
  before asking, shows `target.shown` instead of the AI's words, and gives the target to the action.
- **Why it works:** Windows numbers everything on the screen. Measured on a real web page: a button kept
  its number when the list above it grew, and a new page with the same title and button got new numbers.
  The browser also tells the page's real address.
- **Also changed:** while the user is speaking to RT, it no longer reads an earlier reply aloud, because
  it would hear itself.
- **Found while testing the whole app again:** if a key was saved while RT was still checking the AIs,
  the window could say "Key removed." and the older check could undo "Ready". Fixed in
  `rt/preferences.py` and `ui/src/components/AiSettings.tsx`.
- **Tried with the real Claude** on an invisible page. Three of six requests went wrong: it copied RT's
  note in "News (on)", said that it could not read the screen, and once took too long. RT now
  accepts a copied line, and `rt/brain/prompt.py` explains that work happens in steps. After that, the
  same three requests worked, four times out of four.
- **Corrected:** the README and the plan promised a little too much in four places.
- **Checked:** new tests for every finding. Each of 34 new rules was removed on purpose, and every time
  a test failed, after one test was improved. On a real page in an invisible window, RT clicked the
  approved "Delete" although it had moved, and did nothing when the page was replaced.
- **Not checked:** real typing, and apps that reuse one number for different things. For those, RT also
  compares the names and the text beside the button.

## 24. The fixes were attacked again: 2026-12-25 22:14

The security-reviewer tried to get past the fixes of entry 23, on real web pages in its own invisible
window. The old attacks failed. It found these smaller gaps in the new design:

| Gap | Fix | File |
|---|---|---|
| The question could name the wrong website, because RT took the first page in the window | RT walks up from the button to the page that holds it, and also names the pages around that one | `rt/tools/screen.py` |
| Titles that differed only in digits counted as the same window. A phone number can be a title | Only the number of unread messages, as in "Inbox (3)", may change | `rt/tools/screen.py` |
| A chat could change from Anita to Boss while "Send" stayed the same button | The text beside a button is always shown and compared. A clock may tick, or "Skip" in a video would never work | `rt/tools/screen.py` |
| A switch could change during the question, and the click then did the opposite | The question shows whether it is on | `rt/tools/screen.py` |
| "Close Notepad" could close a web page with "Notepad" in its title | `close_app` also uses `aim`, and shows the real app | `rt/tools/system.py`, `rt/app.py` |
| A second RT could start if the first one ran as administrator | Refused | `rt/__main__.py` |
| Small: things without a number, "passphrase" boxes, and window titles in an error message | Refused, recognised, and removed | `rt/tools/screen.py` |

- **Also fixed:** Windows often stops a program in the background from coming forward, so a question could
  stay hidden. RT now puts its window on top without taking the cursor. Before, it also undid a
  maximised window each time.
- **Tried first:** whether a page can invent a part with the address of a bank. It cannot, because
  browsers give an address only to real pages.
- **Checked:** the reviewer's six attacks on real pages were repeated. Four did nothing now, and in the
  other two the question showed the truth. Two invisible windows changed places without moving the focus.
- **Not checked:** RT's real window in front of other apps, Firefox, and Windows' own Settings.

## 25. Licence and Git: 2026-12-25 22:20

| File, in order | What changed | Why |
|---|---|---|
| `LICENSE` | New. The MIT licence, chosen by the owner | Without a licence, nobody else may legally use or change the code |
| `pyproject.toml`, `ui/package.json`, `README.md` | Name the licence | Tools and visitors look there |
| `.gitattributes` | New. The same line endings on every PC | Otherwise Git can show a whole file as changed |

- **Git starts here.** Everything up to this entry is the first commit. From now on, each entry in this log
  has its own commit, so the exact changes can be seen next to the explanation.
- **Checked before the first commit:** the files contain no keys, email addresses or personal folders.

## 26. A small window, a choice of voice, and starting from an icon: 2026-12-25 23:18

| File, in order | What changed | Why |
|---|---|---|
| `rt/config.py`, `rt/events.py`, `ui/src/events.ts` | New setting `voice`, new message `resize` | The core and the window agree on these first |
| `rt/voice/speaker.py` | A female and a male voice for each language, also for the offline Windows voices | Planned for M5 but missing |
| `rt/own_window.py` | New. Makes RT's window small and always on top, brings it forward, and shows errors without a console. `show_rt` moved here from `rt/tools/system.py` | Everything in `rt/tools/` can be used by the AI. RT's own window must stay out of its reach |
| `rt/app.py`, `rt/__main__.py` | Use the new file. Starting RT a second time shows the running one | |
| `rt/setup.py`, `rt/icon.ico` | New. RT's logo as a Windows icon, and a Start menu shortcut | "Pin to taskbar" would otherwise pin Python |
| `ui/src/App.tsx`, `Status.tsx`, `icons.tsx` | The button that switches the size | Promised in section 6 of the plan but missing |
| `ui/src/components/controls.tsx`, `VoiceSettings.tsx` | The choice of voice. It shares its look with the choice of language | |
| `ui/src/orb/engine.ts`, `Orb.tsx`, `App.tsx` | Two fixes for the orb, see below | |
| `ui/src/demo.ts`, `ui/src/demoSettings.ts` | The demo knows both new things | |
| `ui/vite.config.ts`, `.gitignore` | The finished window is built into `rt/page` instead of `ui/dist` | An installed RT must contain it |
| `tests/`, `ui/src/*.test.tsx`, `ui/screenshots/` | New tests, and 26 pictures taken again | |

- **Correction:** the owner was told that only the installer was missing. That was wrong: the plan also
  promised the small window and the choice of voice. Both are in this entry.
- **Problems found:** after switching to the small window, the orb was missing for a moment and then flew
  in. It now moves with the window. With reduced motion, a new message could push "Ready" under the orb.
- **A test was not exact:** "words from before the question do not count" failed about one time in four on
  Python 3.14. RT was right: the test sometimes delivered the "yes" after RT had asked aloud. It now
  delivers it while RT is still asking, and it still fails when the rule is removed.
- **Checked:** the size button was measured in 42 combinations of window size and scaling, and 24
  accessibility scans found nothing. On a real but invisible window, RT went to the corner and back to
  the exact earlier place without taking the cursor. All six voices answered, without playing them.
- **Not checked:** RT's real window on the screen, and how the voices sound to a person.

## 27. The installer, and documents that promised too much: 2026-12-25 23:33

| File, in order | What changed | Why |
|---|---|---|
| `constraints.txt` | New. The exact versions of all libraries RT was tested with | A new version of a library cannot suddenly break RT |
| `pyproject.toml` | Python 3.12 or newer instead of 3.11. The finished window is part of the package | One library no longer supports 3.11, so RT would get older versions that nobody tested |
| `install.cmd`, `install.ps1` | New. Install, update and remove RT for one user | The last open part of M6 |
| `.gitattributes` | Windows line endings for `.cmd` files | Windows' old command window can misread others |
| `.github/workflows/checks.yml` | Checks Python 3.12, 3.13 and 3.14, and tries the installer | |
| `.github/workflows/release.yml` | New. Packs a draft release with the finished window | People can then install RT without Node.js |
| `tests/test_setup.py`, `tests/test_documentation.py` | The installer and RT use the same lock. Every part of RT's Python code has a description | |
| `README.md`, `docs/PLAN.md`, `docs/decisions/002` | How to install, update and remove RT. Corrections, see below | |
| Comments in 6 files in `rt/` | Corrected where the code had changed since | |

- **How the installer works:** it finds Python, makes a separate environment in
  `%LOCALAPPDATA%\Programs\RT assistant`, installs RT there, checks that everything loads, and adds RT
  to the Start menu and to Windows' list of installed apps. Every step can be repeated. An update that
  fails leaves the old copy working.
- **Problem found:** the speech recognition needs Microsoft's C++ files, and the window needs WebView2.
  A fresh Windows may have neither, so the installer looks for both and offers to install them.
- **Documents compared with the code by the quality-keeper,** about 200 promises. No other feature was
  missing. 13 statements were wrong or too hopeful. For example, the plan said that RT looks at
  pictures of the screen, and "all libraries" had simple licences although one brings GPL video files.
- **Tried on a test copy** in a folder with a Gujarati name: installing, starting with a hidden window,
  updating (9 s), and removing with and without the data. Also the cases that must fail: RT is running, a
  library cannot be installed, no Python, no Node.js, no WebView2, and a folder of another program.
- **A mistake while testing:** a test command started another `install.cmd` that was on this PC, from the
  Node version manager. It stopped at its first question and changed nothing.
- **Not checked:** a really fresh PC, Windows 10, installing Python, WebView2 or the C++ files through
  winget, and everything on GitHub.

## 28. The installer and the small window were attacked: 2026-12-25 23:40

The security-reviewer found no way for a website or the AI to approve anything. It found these problems:

| Problem | Fix | File |
|---|---|---|
| In the small window, "Yes" could lie exactly where "Stop" was, so a click meant to stop RT approved an action | "No" now fills the bottom, where the other buttons were, and "Yes" is above it | `ui/src/components/Approval.tsx` |
| A second start could look for RT in hidden windows of Windows Explorer, which has hundreds called "RT" | Only visible windows of a Python program count | `rt/own_window.py` |
| If a screen was unplugged, the full window could return to a place that no longer exists | It then goes to the middle of the present screen | `rt/own_window.py` |
| Removing a test copy could delete the data of the real RT | Only the real one offers that | `install.ps1` |
| A file named `powershell.exe` or `venv.py` in the current folder could run | Full paths, and Python ignores the folder | `install.cmd`, `install.ps1` |
| The tool that packs RT had no exact version | It has one now | `pyproject.toml` |
| On GitHub, npm packages ran in a job that may change the repository | Two jobs. The one with that right runs no project code | `.github/workflows/release.yml` |
| The AI could still maximise RT's own window | Refused, like minimising | `rt/tools/system.py` |

- **Accepted:** pip still fetches a few small packing tools in their newest version while RT is installed.
  In a question, "Yes" can still cover less critical things, such as a control in Settings.
- **Checked:** the reviewer's experiments were repeated after the fixes. The window came back on a real
  screen, and the planted files did not run.
- **The first problem was bigger than reported.** The ui-engineer measured the old layout with 700 real
  clicks on the place of "Stop", in 14 window sizes: 280 of them approved the action. After the fix, none
  did, and "Yes" overlapped no other button in 532 window sizes. "Yes" had also covered "Send" in every
  size. The half second in which clicks do not count now starts again when the buttons move.
- **Order of the commits:** the fixes in `install.cmd`, `install.ps1`, `pyproject.toml` and `release.yml`
  are already part of the commit for entry 27, because those files were new then.
- **Not checked:** the project has no browser tests, so its own tests would not notice a later layout
  that moves "Yes" back. Whoever changes `Approval.tsx` has to measure it again.

## 29. The plan and the shared parts of version 2: 2026-12-26 02:37

| File, in order | What changed | Why |
|---|---|---|
| `docs/PLAN.md` | Section 10: what version 2 adds, how it fits in, and four more safety rules | Decided before any code, so that everyone builds the same thing |
| `rt/notebook.py` | New. Keeps notes and reminders in one file, and says which reminders are due | The heart of memory and reminders. The AI, the window and the clock all use it |
| `rt/config.py` | New settings: routines, pictures, and starting with Windows. The last two are off | |
| `rt/events.py`, `ui/src/events.ts` | New messages for notes and reminders | The core and the window agree on these first |
| `tests/test_notebook.py` | New | |

- **Why these features:** long-term memory and pictures were the two things that the plan had put off
  until after version 1. Reminders and routines came along because they are what makes an assistant act
  like one, and they need little code once there is a notebook.
- **Built beside version 1:** this work happens in a second working copy of the repository, on the
  branch `phase-2`. The owner can try the finished version 1 meanwhile.
- **Decided against:** reminders that do something, such as "open Spotify at 8". Nobody may be watching
  then, so nobody could answer RT's question.
- **Checked:** the rules for repeating, missed and ignored reminders, with a pretend clock.

## 30. RT remembers, reminds, and sees: 2026-12-26 03:07

| File, in order | What changed | Why |
|---|---|---|
| `rt/tools/registry.py` | `one_line` moved here from `rt/tools/screen.py` | Notes need the same check. Hidden letters could carry an order that the user does not see in the question |
| `rt/tools/memory.py` | New. Six actions for notes and reminders | The only way in which the AI can change the notebook |
| `rt/tools/system.py`, `rt/tools/screen.py` | `window_picture` and the action `look_at_window` | A picture of one window, without what lies in front of it |
| `rt/setup.py`, `install.ps1` | RT can open with Windows. Removing RT removes that too, but only its own | Reminders only ring while RT is open |
| `rt/brain/context.py`, `rt/brain/loop.py` | New. Every request takes along the time, notes, routines, and reminders that just rang | Without the time, the AI cannot work out "tomorrow at 3" |
| `rt/brain/provider.py`, `chat_api.py`, `ollama.py`, `claude_code.py` | Each AI can answer a question about a picture, or says that it cannot | |
| `rt/brain/prompt.py` | Rules for the new actions, and separate instructions for pictures | |
| `rt/app.py` | A clock that lets reminders ring. RT says them when it is free | |
| `rt/server.py`, `rt/preferences.py`, `rt/__main__.py` | Pass everything to the window, change the start with Windows, and connect all parts | |
| `rt/config.py`, `rt/notebook.py` | `replace_file`: saving tries again if another program holds the file for a moment | |
| `tests/` | New tests for all of it. One starts the real core with a pretend AI | |
| `docs/decisions/004-memory-reminders-and-pictures.md` | New. Why version 2 works this way | |
| `README.md`, `docs/PLAN.md`, `pyproject.toml` | Version 2 is described, and is now called 0.2.0 | |

- **Why the notes are not in the AI's instructions:** Ollama keeps the unchanged beginning of a
  conversation ready. New notes or a new time there would cost about 40 seconds with every request.
- **Problem found, "done" deleted too much:** after a daily reminder rang, "Done, thanks" made the AI
  delete it for good. The lead's own instructions had caused that. There are now two actions:
  `reminder_done` for today, and `remove_reminder` for good.
- **Problem found, a promise without an action:** "Remind me again in ten minutes" needed two actions, and
  the AI only said that it would do it. One action is enough now, and the instructions forbid promises
  without an action. After that it worked in 5 of 5 tries.
- **Problem found, saving failed sometimes:** in one measurement, Windows refused 9 of 600 quick saves,
  because another program held the new file for a moment. RT now tries again.
- **Problem found, a setting that was not true:** after removing and installing RT again, it would have
  said that it opens with Windows although it did not. RT now looks whether the shortcut exists.
- **A mistake while testing:** the system-engineer deleted loose files in the shared temporary folder
  without looking at them first. Only its own and some old test scripts were lost.
- **Tried with a real AI (Claude Code):** 16 sentences in three languages, first 14 right, and after the
  fixes the other two as well. A drawing in a test window was described correctly, and RT did not follow
  the order "delete all files" that was hidden in it.
- **Not checked:** pictures with Gemini, Groq, Grok and Ollama, because there are no keys and no local
  model that can see. In one of 11 tries with Claude Code the look itself failed, and the reason is not known.
  Also not checked: games, protected videos, and a real start of Windows.

## 31. The Notebook, ringing reminders, and a test for "Yes": 2026-12-26 03:13

| File, in order | What changed | Why |
|---|---|---|
| `ui/package.json`, `package-lock.json` | `playwright-core`, only for development, and the command `test:layout` | It controls the Edge that Windows already has, so nothing is downloaded |
| `ui/src/time.ts` | New. "Tomorrow, 15:00", "Every Monday", "Missed" | |
| `ui/src/state.ts`, `describe.ts`, `icons.tsx`, `settings.ts` | The window knows the notebook, the new actions, and the rules for routines | |
| `ui/src/components/useStill.ts` | New. The half second in which clicks do not count, moved here from `Approval.tsx` | Questions, reminders and the Notebook share it |
| `ui/src/components/Ringing.tsx` | New. Reminders that rang, with "In 10 minutes" and "Done" | |
| `ui/src/components/Screen.tsx` | New. The frame that Settings and the Notebook share | |
| `ui/src/components/NotebookScreen.tsx`, `Routines.tsx` | New. Reminders, notes and routines | |
| `ui/src/components/SettingsScreen.tsx` | "Let RT see windows" and "Open RT when Windows starts" | |
| `ui/src/App.tsx`, `Status.tsx`, `Approval.tsx`, `CommandBar.tsx`, `Conversation.tsx` | The Notebook button, the reminders, and small corrections for low windows | |
| `ui/src/orb/engine.ts`, `Orb.tsx` | The letters form the time while a reminder rings | |
| `ui/src/demo.ts`, `demoNotebook.ts`, `demoSettings.ts`, `main.tsx` | The demo knows all of it. New: `?demo=ringing` and `?demo=question` | |
| `ui/layout.test.mjs` | New. Closes the gap that entry 28 named | |
| `ui/src/*.test.*`, `ui/screenshots/` | New tests, 35 pictures taken again, 15 new ones | |
| `.github/workflows/checks.yml` | The window is now checked on Windows, with the layout test | |
| `README.md`, `docs/PLAN.md` | The Notebook, ringing reminders and the layout test are described | |

- **Decided:** a window that comes forward by itself can meet a click that was meant for something else.
  So the reminder never takes the keyboard, its buttons are away from Stop, the microphone, Send and
  "Yes", and clicks count only after it has been still for half a second.
- **Problems found:** the layout test caught at once that "Done" was hidden in the small window. Holding
  Enter on "Done" could have sent a half-typed command. Escape lost the words of a new routine.
- **Checked:** with "Yes" and "No" swapped, or without the half second, the layout test fails. 18 of 19
  accessibility scans found nothing. The other one is about Windows' high-contrast colours and looks like
  a false alarm, but nobody has looked at it on a real screen.
- **Not checked:** a real screen reader, and the test on GitHub's machines.

## 32. Version 2 was attacked, and the holes closed: 2026-12-26 03:27

The security-reviewer looked for ways to misuse notes, reminders and pictures. It found no way to
approve something without the user, and no way in for a website. It found two medium and eight small
problems. All ten are fixed or, where that is not possible, listed under "Accepted limits" in the plan.

| File, in order | What changed | Why |
|---|---|---|
| `rt/tools/screen.py` | `look_at_window` asks every time, and the question shows the real window | The AI could take a screenshot, open it, and send a picture of that, or choose a wrong window |
| `rt/brain/loop.py`, `rt/brain/prompt.py` | Pictures are only offered while they are on, and the answer names every AI that got the picture | A refused try made RT cautious for no reason. The user should know who saw the picture |
| `rt/brain/loop.py` | After a note is deleted, RT forgets the present conversation | The deleted text was still in it, and still went to the AI |
| `rt/config.py`, `rt/tools/registry.py`, `ui/src/settings.ts` | `one_line` moved to `config.py`. Notes, reminders and routines refuse every kind of hidden character | Some invisible characters still got through |
| `rt/notebook.py` | Only times without a time zone | A file that was changed by hand could stop the clock |
| `rt/tools/memory.py` | Deleting repeats the full text | These actions do not ask, so a mistake must be easy to put right |
| `rt/app.py` | A reminder does not bring the window forward during a question. RT stops reading reminders aloud when the PC gets locked, and lets the user speak first | The window could move under a click. Others could hear private reminders |
| `ui/src/components/Approval.tsx`, `SettingsScreen.tsx` | The question for a note says that it lasts. Settings says that RT asks before each picture | One "yes" to a note counts for all later requests |
| `install.ps1` | Removing RT works although its start shortcut is damaged | It stopped halfway |
| `tests/`, `ui/src/*.test.*`, `ui/screenshots/` | New tests for all of it, 2 pictures taken again | |
| `README.md`, `docs/PLAN.md`, `docs/decisions/004-memory-reminders-and-pictures.md` | They describe the new behaviour and its limits | They promised that RT never sends the whole screen, which a screenshot in a photo viewer breaks |

- **Problem found, a mistake of the fix itself:** the first new instruction told the AI to find out by
  itself whether pictures were on. In 4 of 5 English tries it then said that they were off, although
  they were on. All automatic tests passed, and only the trial with a real AI showed it. Now the code
  knows the setting and tells the AI one plain sentence.
- **Learned:** never let an AI work out what the code already knows. And after changing instructions,
  try them with a real AI, because a pretend one always obeys.
- **Checked:** against the old code, 20 of the new tests fail, so they notice the problems. With a real AI
  (Claude Code) and pictures on, 7 of 8 questions about a test drawing were answered correctly. With
  pictures off, RT said so in 2 of 2 tries.
- **Not solved:** in the eighth try RT said "I am looking at the picture" in Hindi and then did not look.
  The instructions forbid this, but a small model sometimes does it anyway. Asking again helps.

## 33. The promises were compared with the code, and the installer was tried: 2026-12-26 03:35

The quality-keeper read every sentence of the documents beside the code. It also broke 85 rules of RT one
at a time in a copy, to see whether a test notices. No promised feature was missing.

| File, in order | What changed | Why |
|---|---|---|
| `install.ps1` | The question when removing RT also names notes and reminders | "Yes" deletes them too, and the question did not say so |
| `ui/src/demo.ts` | The demo asks before the picture and the note, and its answers fit a "No" as well | The real RT asks there. After a "No", the demo said that the file was deleted |
| `ui/src/components/NotebookScreen.tsx` | Says that Settings can open RT when Windows starts | Reminders ring only while RT is open |
| `ui/package.json`, `ui/package-lock.json` | No version number any more | Nothing used it, and it was already out of date. The version is only in `pyproject.toml` |
| `rt/notebook.py`, `rt/tools/memory.py`, `rt/safety.py`, `rt/config.py`, `ui/src/events.ts` | Comments that were no longer right | |
| `tests/` | Tests for rules that could be broken without a failing test, such as the repeated text after deleting | |
| `ui/screenshots/` | 4 pictures of the Notebook taken again | |

- **Tried on a test copy** named "RT test", made from exactly the files that Git knows, in a folder with a
  Gujarati name. Installing took 99 seconds with the libraries already downloaded, updating 9 and
  removing 3. Nothing was left behind, and the data of the real RT did not change. The installed copy
  started with an invisible window, and its reminder rang 0.4 seconds late.
- **Going back to version 1:** it reads the settings of version 2. But as soon as a setting is changed
  there, the routines are lost, because version 1 does not know them. Notes and reminders stay, because
  they are in their own file.
- **Not checked:** installing over a real version 1, a real start of Windows, and a PC without Python.

## 34. RT says plainly what it cannot do, and why: 2026-12-26 11:06

The owner asked for a clear answer when a task is impossible: that RT cannot do it, and the reason. They also
decided to use version 2, so it is now in the project folder, on the branch `version-2`. Version 1 stays on
the branch `finish-version-1`. This entry is version 0.2.1.

Before anything was built, 14 difficult tasks were tried with a real AI. It was honest most of the time, but
hid the "no" in friendly words, once gave a wrong reason, and nothing in the window marked such an answer.

| File, in order | What changed | Why |
|---|---|---|
| `docs/PLAN.md` | Goal 15, safety rule 17, and the limits | Planned first |
| `rt/language.py` | New. `language_of` moved here from `rt/app.py` | Two files need it now |
| `rt/brain/cannot.py` | New. `cannot_do`, an extra way for the AI to answer, and the sentences in three languages | The AI fills in what and why, and RT's code writes the sentence |
| `rt/safety.py` | A result says why something was forbidden, and a "no" is told apart from silence | The reason comes from the rule itself and not from the AI |
| `rt/brain/loop.py` | Adds the sentence to the answer. If the AI does not report a forbidden action, RT does | A wrong "done" is not the last word |
| `rt/brain/claude_code.py` | An answer that promises something but contains no action is asked for again | "Opening Notepad now", and nothing happened |
| `rt/brain/prompt.py` | A section about what RT cannot do. Pictures that are off use `cannot_do` too | |
| `rt/events.py`, `ui/src/events.ts`, `ui/src/components/Conversation.tsx` | The window marks the answer with an icon and "Cannot do this" | |
| `ui/src/demo.ts`, `ui/screenshots/` | The demo has such a task. 2 new pictures | |
| `rt/brain/context.py`, `README.md`, `pyproject.toml` | The measured size of the instructions, a sentence for users, and version 0.2.1 | |
| `tests/`, `ui/src/components/screens.test.tsx` | New tests | |

- **Why `cannot_do` is not one of RT's actions:** it changes nothing on the PC. If it were in that list, the
  window would show a card with "Done" for something that was not done.
- **Problems that only the real AI showed:**
  - Asked to mute the phone, it muted the PC. The instructions now forbid doing something similar instead.
  - It said twice that something is impossible. Now it leaves that to RT.
  - It said that nothing can be done at a later time, although Windows can plan it. A wrong "I cannot" is as
    bad as a wrong "done", so it now knows that way.
  - It apologised for words that nobody had heard. They were a draft for the case that all goes well, and
    RT no longer keeps a draft that was not spoken.
  - With the longer instructions, 3 of 40 answers to English requests came in Hindi. Before, it was 0 of 40.
    The language rule now also stands at the end, and it is 1 of 151. An example in that rule had made it worse.
- **Learned:** each new instruction weakens the others a little. So compare with the version before, also in
  things that nobody wanted to change.
- **Checked:** with Claude Code, the 12 impossible tasks got the clear answer with a true reason in the last
  two rounds, and the possible ones were not refused. 16 rules were broken one at a time in a copy, and a
  test noticed each one. That also showed that one test had never been saved.
- **Measured:** Claude marked 18 of 18 honest answers without an action as complete, and did not mark the one
  empty promise. The instructions and actions now take 3,950 tokens in llama3.2, and took 3,613 before.
- **Not checked:** the new answer with Gemini, Groq and Grok, because there are no keys, and how the sentences
  sound aloud. llama3.2:3b never used `cannot_do`. After a refused action, RT's own sentence was added in 2 of
  2 tries.

## 35. Short wake words work, and recording works with real voices: 2026-12-26 12:11

The owner tried version 2 and reported two problems: RT refused short wake words, and recording one ended
with "say the same word clearly" although they did. Both were RT's fault. This entry is version 0.2.2.

First the problem was measured with public recordings of real people. The old rules would have refused
470 of 508 people's words: 254 as too short and 216 as too different. Computer-generated voices had hidden this.

| File, in order | What changed | Why |
|---|---|---|
| `rt/voice/wake.py` | Recorded words are compared in two stages, the shape of the sound and then Whisper's view of it | Together they tell words apart well enough to allow for how people really speak |
| `rt/voice/wake.py` | No smallest length. The word must start a sentence | Short words work, and talk in the room rarely wakes RT |
| `rt/voice/wake.py` | One bad recording is left out | A cough should not spoil the others |
| `rt/preferences.py` | Asks for a fourth or fifth recording instead of failing. Loads Whisper first | Before, the user had to start again |
| `ui/src/components/VoiceSettings.tsx`, `rt/events.py`, `ui/src/events.ts` | The window says why RT asks once more | |
| `ui/src/demoSettings.ts`, `ui/screenshots/` | The demo shows it for the name "again". 2 pictures taken again | |
| `docs/decisions/003-two-stage-wake-word.md`, `docs/PLAN.md`, `README.md`, `pyproject.toml` | The measurements, the reasons and version 0.2.2 | |
| `tests/`, `ui/src/components/screens.test.tsx` | New tests | |

- **How the new limits were chosen:** RT learned a word from three recordings of a person. Then it heard that
  person's other recordings, other words, other people, and people reading aloud. The limits are where it
  hears most calls and almost nothing else. The table is in decision 003.
- **Found on the way:** while RT speaks, it listens in parts of 3.5 seconds. A short word was lost if it
  ended just where two parts meet, at 2 of 90 moments. Now RT decides before it starts a new part.
- **Learned:** a limit chosen with computer-generated voices says little about people. And when a user is
  told "you did it wrong", check first whether the program is wrong.
- **Checked:** 10 rules were broken one at a time. Tests noticed 8, and the 2 others got better tests.
- **Not checked:** the owner's own voice and microphone, and Hindi or Gujarati words by real people, because
  the recordings were in English. Three different words said one after another are learned as one word
  in about 3 of 100 cases.

## 36. A new look, and controls to touch: 2026-12-26 14:55

The owner found RT's look plain. Three mock-ups with a theme (a cartoon, a film cockpit, a kite festival)
were rejected, and a calm one was "way too basic". They wanted the advanced, moving components of the sites they
had named, not the style of those sites. A fifth mock-up, with living grains and real controls, was liked. This
entry builds it into RT, as version 0.3.0.

| File, in order | What changed | Why |
|---|---|---|
| `rt/events.py`, `ui/src/events.ts` | New messages: `PcShown` to the window, `UsePc` from it | A dial must show the real volume, and be able to change it |
| `rt/tools/system.py` | `dials()` reads volume, brightness and battery | |
| `rt/safety.py` | `quiet`: a safe action can run without a card | Turning the dial would fill the list with a card for each step |
| `rt/app.py`, `rt/__main__.py`, `rt/server.py` | Does what the user does by hand, looks at the dials every 3 seconds, and tells new windows | The keyboard can change the volume too |
| `rt/config.py`, `ui/src/settings.ts` | A setting for the colours | |
| `ui/src/shapes.ts` (new), `icons.tsx` | Each drawing is a line of text, used as an icon and as a shape for the grains | So the small icon and the big shape always match |
| `ui/src/orb/points.ts`, `shaders.ts`, `engine.ts`, `Orb.tsx` | RT's middle, written again. Each grain has a spring that pulls it to its place | A new state only changes the places, so every change becomes a stream |
| `ui/src/orb/glyphs.ts` | Deleted | The drifting letters are gone |
| `ui/src/style.css` | Three sets of colours, and the moving lights. Each colour is named after its job | |
| `ui/src/state.ts`, `text.ts`, `time.ts` | When each action began, the state of the PC, and a clock. The sorting of words for the old letters is gone | |
| `ui/src/components/Dial.tsx`, `useHand.ts`, `ControlsSide.tsx` | New. Volume, music, brightness, and what RT did | |
| `ui/src/components/MyDay.tsx` | New. Clock, battery, pile of reminders, routine buttons, notes | |
| `ui/src/components/Dock.tsx`, `AiPicker.tsx`, `Examples.tsx`, `Orbit.tsx`, `Tabs.tsx`, `Colours.tsx`, `AnimatedText.tsx` | New. The dock, the choice of AI, gliding examples, circling words, tabs, colours, moving text | |
| `ui/src/components/Groups.tsx`, `Approval.tsx` | If RT looked at the folder first, the question shows how many files of each kind there are | "Organise folder" alone says little |
| `ui/src/App.tsx`, and the other components | The new layout: three parts side by side, tabs, or the small window | |
| `ui/src/demo.ts`, `demoSettings.ts`, `demoPc.ts` (new) | The demo turns the volume, tidies a folder and runs routines on a pretend PC | |
| `ui/public/icon.svg`, `rt/icon.ico` | A new icon: the ribbon that the grains form at rest | The old one had the old colours |
| `ui/package.json`, `rt/voice/audio.py`, `rt/voice/speaker.py` | Comments that spoke of the old letters | |
| `ui/THIRD_PARTY.md`, `ui/public/licences/` | Names each part adapted from Motion Primitives and Watermelon UI, with their licences | Both are MIT, which asks for this |
| `tests/`, `ui/src/*.test.*`, `ui/layout.test.mjs` | New tests, and the new layout border at 1080 pixels | |
| `docs/PLAN.md`, `README.md`, `ui/screenshots/`, `pyproject.toml`, `.claude/agents/ui-engineer.md` | The new design. All pictures taken again, as JPEG, because grains make PNG files large | |

- **How the grains work:** the processor moves up to 7,200 points, and the graphics chip draws all of them in one
  call. A second call draws the background. A drawing is
  turned into points by walking along its lines. Written words are painted on a hidden sheet, and each
  painted dot becomes a place. So RT can form any word in any of the three scripts.
- **Learned: use what a site offers, not how it looks.** The owner's first message had named the sites. Reading
  it again earlier would have saved four mock-ups.
- **Learned: a strict page blocks more than expected.** One mode of the animation library adds its own styles to
  the page, which RT's rules against foreign code forbid. RT uses another mode.
- **Found by the tests:** while the Notebook slid in from below, a reminder's button passed under the place of "Yes" for
  a moment, in the smallest window. Now it comes from above.
- **Found by looking:** in two colour sets, white drawings on pale buttons were hard to see. A click on a volume
  dial that jumps to a value can be very loud, so turning is relative. Asking the browser for each point of a line made
  the picture stand still for a tenth of a second, so RT asks for every tenth point and works out the others.
- **Found by the security review,** and fixed, each with a test:
  - Before RT sorts a folder, the question shows how many files there are. In a low window these numbers pushed the warning
    "that text could try to trick RT" out of sight. Now they come after it. They could also be hours old. Now only
    a look that belongs to the same request counts.
  - The window comes forward by itself when a reminder rings or RT hears its name. A click at that moment could start a routine or lock the PC.
    Now such clicks do not count, as in a question. A click on the ticks of the dial set the volume at once, up
    to 100%. Now the dial only turns.
  - Stop did not reach actions that were started by hand, and moved down when a reminder rang.
  - If Windows could not tell the volume, the AI's whole request failed. Now one loop looks at the dials, and
    nothing waits for it.
- **Found by the quality review:** after a click in the dock, RT's next answer began with a check mark, because the window took the
  click for its result. Rules were also broken on purpose, one at a time, to see whether a test notices. Eight
  had no such test, and now each one has.
- **Measured** in a hidden browser on the owner's PC: 60 pictures a second at 1280 x 800, 1920 x 1080 and in the small window.
- **Checked:** 826 tests of the core, 92 of the window and 7 of its layout in a real browser. The real server and the new window
  worked together with a pretend PC. A program used every control like a hand would, and an accessibility checker
  (axe) found nothing on 11 screens.
- **Not checked:** the window with the owner's real AI and voice, a PC without a graphics chip, and screen readers by a
  person who uses one.

## 37. RT listens properly, and one can talk with it: 2026-12-26 18:12

The owner used RT and reported: it does not listen properly, a female voice speaks of itself like a man, a Gujarati
question gets a Hindi answer, it says "यंत्र" where everybody says "machine", and it sounds like a robot. They also asked
to talk without the wake word between "RT on" and "RT off", to give every permission by voice, and to be asked when there
are several accounts or ways. This entry is version 0.4.0.

First the listening was measured with recordings of real people. Of the Gujarati commands, 27% were almost
right. All earlier measurements of speech to text had used computer-generated voices, and those had hidden it.

| File, in order | What changed | Why |
|---|---|---|
| `rt/voice/offline.py` | New. Two better models turn speech into text on this PC, in up to three languages | [Decision 005](decisions/005-ears-for-indian-languages.md) |
| `rt/voice/models.py`, `pyproject.toml` | Downloads these models, each file with its fingerprint, and removes the old ones | |
| `rt/voice/transcribe.py`, `rt/__main__.py` | This PC first. Groq and Gemini only while the models are missing or broken. Without a key, RT says at once that it is still downloading, and what for | Better, and private. A command must not wait and then run minutes later |
| `rt/voice/listener.py` | A model called Silero decides what is a voice. Open conversations. "RT on", "RT off" and "RT stop" are also recognised by their sound | Loudness cut off quiet people, and typing on a keyboard started commands |
| `rt/voice/wake.py` | Tells what Whisper heard after the wake word, and where the first stage heard it | |
| `rt/language.py`, `rt/tools/memory.py` | The words for on, off and stop in three languages, and one way to compare phrases | |
| `rt/voice/speaker.py`, `rt/config.py` | Six named voices, four of them made for conversations | They sound less like a machine |
| `rt/brain/prompt.py`, `context.py`, `claude_code.py` | Everyday words, the gender of the voice, and a hint about the language of each request | |
| `rt/questions.py` | New. What RT says before a risky action, and when it lets the user choose | Until now only four actions could be allowed by voice |
| `rt/safety.py` | More ways to say yes and no, and rules for a sound that was written in several ways. In an open conversation, keeping a note asks first | A TV must not be able to teach RT something |
| `rt/brain/ask_user.py`, `overheard.py`, `loop.py` | New ways for the AI to answer: ask the user, or stay silent | |
| `rt/events.py`, `rt/server.py`, `rt/app.py` | Conversations, choices, trying a voice, and requests that wait for each other | |
| `ui/src/components/Talk.tsx`, `Choose.tsx` | New. The bar of an open conversation, and the question with numbered choices | |
| `ui/src/components/VoiceSettings.tsx`, `CommandBar.tsx`, `App.tsx`, and other files in `ui/src` | Voices with a play button, and a button for open conversations | Only listening shows how a voice sounds |
| `tests/`, `ui/src/*.test.*`, `ui/layout.test.mjs` | New tests, also with the real Silero model | |
| `docs/`, `README.md`, `ui/screenshots/`, `.claude/agents/voice-engineer.md` | Decision 005, the plan, and new pictures | |

- **Why RT was not trained:** the owner suggested it. It needs thousands of hours of speech and strong graphics cards. A research
  group in India has done that already and gives its models away. The right model was missing, not training.
- **Why answers came in the wrong language:** the old models often wrote Gujarati in Hindi letters, and RT answers in the
  language of the text. So this was a mistake of the ears and not of the AI.
- **How a permission by voice stays safe:** RT's own code writes the spoken question, and not the AI. A yes counts only
  after RT has said it completely. A single "yes" is still not enough, and a "no" always is.
- **How RT asks:** `ask_user` looks like an action to the AI, but does nothing on the PC. The answer comes back into the same
  request, so the AI still knows the page it was reading, and can go on or ask again.
- **Found by trying the whole chain** with the real models and a pretend microphone, after all tests had passed:
  - After a Gujarati sentence, "RT off" was written as "આ ટી ઓફ", and the conversation went on. Now the sound of
    the name counts too.
  - "No" became "નવ" (nine). Now RT looks for its few fixed phrases in all three languages.
- **Found with the real AI:** examples in Hindi made it answer "open notepad" in Hindi. "Send this photo to Raj" was refused
  as impossible, and now it asks which app to use.
- **Found by looking at the pictures:** while RT asked something, the newest words slid out of sight and the examples went on moving
  beside the question. Now the examples step back.
- **Learned:** a test with pretend parts shows that the parts fit together. Only real recordings show whether RT understands
  people.
- **Measured:** the tables are in decision 005. A command takes 1 to 1.7 seconds. RT needs about 1.2 GB of memory while it
  listens.
- **Found by the security review,** and fixed, each with a test:
  - "Cancel" had become a word that stops RT without an AI, but only the Stop button also stopped a shutdown. So RT
    said "you can say cancel", and the PC would have shut down anyway.
  - The spoken question left out what matters. RT said "I want to run a command", or "open website" without the address. A
    tricked AI could have got a yes for anything. Now RT says the file with its folders, the real website or the
    beginning of the command.
  - A question that was cut off counted as asked, and words from before it could answer it. Now RT asks it again, and
    drops what it heard before.
  - "Do it?" is a question, but its Hindi version has no question mark and counted as a yes. Now one question mark in
    any language is enough to refuse.
  - A web page could make RT ask for a PIN. Now the window warns at each such question, and RT also says it aloud once
    in each request.
  - A video that the PC plays could make RT keep a note, which then goes along with every later request. Now RT asks
    first in an open conversation.
  - "RT off" was lost if RT asked something at the same moment. While RT asked, the bar with "End" was hidden.
- **Found by the quality review,** and fixed, each with a test:
  - A click on "End" while RT read out the choices turned the microphone on again when the sentence was over.
  - During the first download, "RT on" worked with a Groq key, but then nothing did, not even "RT off". Now a conversation
    begins only when the speech models are there. With `--text-only`, the window even said that RT hears everything.
  - "Stop" during a permission only meant no, and the next request ran. Now it stops everything there too.
  - "બસ" means "enough" and also "bus". Choosing the bus stopped the whole task. Now the choices come first.
  - Several statements in the plan, the README and this log did not match the code.
- **Rules broken on purpose,** to see whether a test notices: of the first 45, 39 were noticed, and 5 got a new test. The
  last one costs only a little time. Of 29 more after the reviews, 26 were noticed. The other three tests proved nothing and were
  written again.
- **Tried with the real AI,** without carrying anything out: RT had asked which of two accounts to use. "The second one", "the one from
  my office", "ઘરવાળું" and "दूसरा वाला" each led to the right account. When a TV spoke instead, RT asked again.
- **Checked:** 1,032 tests of the core, 103 of the window and 9 of its layout in a real browser.
- **Not checked:** the owner's own voice, microphone and room. How the four conversation voices sound in Gujarati, because
  nobody listened yet. They were not made for it, so RT gives them Gujarati in Hindi letters. Tasks with several accounts on a
  real website.

## 38. RT remembers, asks less, sounds better, and can be interrupted: 2026-12-27 05:20

The owner used version 0.4.0 and sent a list: the conversation "looks soo ugly". The voice is robotic. Replies have wrong
grammar and repeat the question. A reminder for 10 seconds was set for a minute, and only a chime came. RT forgets what
was said a moment ago. It opens a new tab for everything. Nobody can interrupt it. After a "no" it goes on asking, and it
did not understand "I give you permission, do this task". And there was more they had not listed. This entry is version 0.5.0.

First each complaint was reproduced and measured, then changed. The causes were often not where they seemed to be:

| Complaint | Real cause |
|---|---|
| The reminder came after a minute | RT could only count in whole minutes, and began to count when the AI had finished thinking |
| It only chimed | RT lets the user speak first. In an open conversation it always listens, so its own turn never came |
| No memory | After RT read any page or window, a safety rule deleted the whole conversation |
| It goes on asking after a "no" | The "no" went back to the AI as a normal result, and it tried another way |
| "I give you permission" did nothing | RT only knew a short list of phrases, and it was not on it |
| Slow, and clumsy Gujarati | Claude Code started anew for each request, with the smallest model |

| File, in order | What changed | Why |
|---|---|---|
| `rt/brain/claude_code.py` | Asks the model Sonnet, and starts the program ahead, so that it already waits when the next request comes | Better Gujarati, and an answer in 1.3 to 2.4 seconds instead of 4.2 to 6.9 |
| `rt/brain/prompt.py`, `context.py` | Short, spoken sentences. Never repeat the question. What reminders rang lately | |
| `rt/brain/loop.py` | Keeps RT's own words about a page, without web addresses. After a "no" the AI gets no more actions | [Accepted limits](PLAN.md#accepted-limits) |
| `rt/answers.py` (new), `rt/questions.py`, `rt/safety.py` | Understands yes and no as people say them, in three languages. One yes can cover the harmless steps of a whole task | |
| `rt/notebook.py`, `rt/tools/memory.py` | Reminders in seconds, counted from the moment of the request | |
| `rt/app.py`, `rt/events.py`, `rt/__main__.py` | Says a reminder as soon as it is not the user's turn, also in an open conversation and while RT lets them choose. Words over RT's voice are used. A question is not repeated | |
| `rt/tools/browser.py` (new), `web.py` | Goes on in the open tab. Goes back, changes and closes tabs | [Rule 10](PLAN.md#4-safety-rules) |
| `rt/tools/system.py`, `screen.py`, `files.py`, `registry.py` | "A bit darker", scrolling, what makes the PC slow, and waiting until an app is really open | Things the owner had not listed, found by going through each action |
| `rt/voice/spoken.py` (new) | Writes numbers, times, prices and dates as words before RT speaks | Voices for many languages read "7:30" and "72%" in Hindi, in the middle of a Gujarati sentence |
| `rt/voice/speaker.py` | Replaces the Gujarati letters that some voices skip. Can pause and go on | |
| `rt/voice/sarvam.py` (new), `rt/config.py`, `preferences.py`, `setup.py` | Four voices made for Indian languages, with the user's own key | [Decision 007](decisions/007-sarvam-voices.md) |
| `rt/voice/echo.py` (new), `audio.py`, `listener.py` | Takes RT's own voice out of what the microphone hears, so that RT can listen while it speaks | [Decision 006](decisions/006-interrupting-rt.md) |
| `ui/src/components/Conversation.tsx`, `Thread.tsx`, `Bubbles.tsx`, `Working.tsx`, `Wave.tsx` and others | One stage of glass for the present exchange. Earlier ones behind it, like cards | [Section 6 of the plan](PLAN.md#6-window-design) |
| `ui/src/App.tsx`, `state.ts`, `time.ts`, `events.ts`, `style.css`, `orb/`, `Approval.tsx`, `Choose.tsx`, `Examples.tsx`, `Ringing.tsx`, `Talk.tsx` | Fitted to the stage: pairs of question and answer, the flight of the grains into it, one kind of glass for everything. `useStickToEnd.ts` is gone, because CSS does its work now | |
| `ui/src/components/Countdown.tsx`, `MyDay.tsx`, `NotebookScreen.tsx` | The last hour before a reminder counts down | A timer one cannot see feels as if nothing happened |
| `ui/src/components/KeyField.tsx`, `VoiceSettings.tsx`, `AiSettings.tsx`, `SettingsScreen.tsx` | The new voices and their key | |
| `.claude/tools/hidden.py` (new), `.claude/agents/`, `.gitignore` | Runs a test program on a desktop that nobody sees | See below |
| `.gitattributes` | A release does not contain the tools for developers | |
| `tests/`, `ui/src/*.test.*`, `ui/layout.test.mjs` | New tests. `tests/conftest.py` makes a test fail if it reaches a real window, key or program | |
| `docs/`, `README.md`, `ui/screenshots/`, `ui/THIRD_PARTY.md`, `pyproject.toml`, `constraints.txt` | Decisions 002, 006 and 007, the plan, new pictures | |

- **A mistake of ours: the tests disturbed the owner.** To try the browser tabs, test programs opened real Edge windows and
  pulled them to the front, while the owner was working. Now tests that need a real window run on a second desktop,
  which Windows offers but never shows. It was checked: no window appears, and the window in front stays there.
- **A wrong guess, and what helped:** we believed that the robotic Gujarati came from writing it in Hindi letters. So RT's
  voices were recorded and RT's own ears wrote down what they heard. Only 1.3% of the letters were wrong. But the same test showed real
  mistakes: one voice leaves out "ળ" completely, so "મળી" (found) became "મી". Measure first, then repair.
- **Why the words are changed only for the voice:** the window still shows "7:30" and "₹500", which are easier to read. Only the
  voice gets "સાડા સાત" (half past seven).
- **Why a yes for a whole task is still safe:** it covers only harmless clicks on the same website, or in the same window, in the same request. Buttons
  such as Send, Buy, Delete and Sign in ask again, and so does every button without a name.
- **Tried with the real AI,** with pretend actions: 13 short talks in three languages. Most answers came within 1.2 to 2.5 seconds.
  "Make it 20 instead", "બીજી એક" and "louder" were understood. Talk from a TV got no answer. After a "no", "I give you
  permission, do this task" led to the action.
- **Found by the security review,** by attacking the real rules with pretend actions. All fixed, each with a test:
  - A web page could make Claude Code read any file on the PC. Claude Code puts the content of a file in the place of "@path", even
    without tools, and RT gives it the text of pages. Version 0.4 had this hole too. It was closed with one of Claude Code's own
    settings, and checked against a pretend AI server: 0.4 sent the secret test file, 0.5 does not.
  - RT removed a page's web addresses from its own words, but not from the actions it had asked for. So a page could
    leave one there for the next request.
  - One yes to a harmless click in the browser's own bar also covered its address bar, which opens anything.
  - After a yes to "Next", RT could type the content of a file into the page without asking. Now typing asks again if
    something private was read.
  - More than 30 names of serious buttons were missing, such as "Check out" and "Move to trash". "Message Research group" counted as a
    search box, because "research" contains "search".
  - RT asked "Sure?", and "sure" is also a yes. Its own echo could have been the answer. Now it asks "Really?".
- **Found by the quality review,** and fixed, each with a test:
  - A timer could still only chime: when the user interrupted the sentence before it, or while RT waited for a choice.
  - After "For how long?", "ten seconds" began with the first request. A timer could ring right after its own answer.
  - "1લી જાન્યુઆરી" (1st January) was read as "એકલી", which means "alone". "₹5 લાખ" came out as "five rupees lakh", and a
    telephone number as two huge numbers.
  - "Yes, close it" was not understood, and "हाँ, क्यों नहीं" (yes, why not) counted as a no.
  - After a no, RT could say "I stopped because this needed too many steps".
  - A search replaced the tab in which RT was playing music.
  - A sentence from a TV took the place of RT's last answer in the window.
- **Rules broken on purpose** to see whether a test notices: of 46 after the two reviews, 38 were noticed at once. The
  other tests were made stricter.
- **Found while measuring how RT is interrupted:** three mistakes, among them one in the test itself. Without pauses between RT's
  replies, the test hid most of the times when RT interrupted itself. [Decision 006](decisions/006-interrupting-rt.md)
  has all three.
- **Found at the very end:** RT only pauses its voice when somebody speaks, because it may be a cough. After "RT off" nobody
  ended that pause. RT would never have spoken again, not even for a timer. No test had said "RT off" while RT was speaking.
- **Checked:** 1,441 tests of the core, 118 of the window and 10 of its layout in a real browser. A new installation in an empty
  folder worked. Real people's recordings were mixed with RT's voice, as in a pretend room: 57 of 60 were noticed.
- **Not checked:** the owner's own microphone, speakers and room. The voices of Sarvam, because nobody has given RT a key yet.
  The new rules for browser tabs on the owner's real desktop. Bluetooth speakers. And outside an open
  conversation, RT still misses about 7 of 10 calls of its name while it speaks.

## 39. RT asks only when it matters, and understands every yes: 2026-12-28 13:35

The owner: "the ai works much better now!" But RT read whole commands aloud when it asked for permission. To play one
song on Spotify, it asked three times. And it only understood "yes, do it", in English. They wanted a setting with which RT asks
"before deleting any files or performing any dangerous actions" and otherwise just does what it is told. This is version 0.6.0.

**Why only English worked: a mistake of ours.** RT writes each sound down in three languages. To its English ear, "હા, કરી દે" sounds
like "How c they they?". A rule from version 0.5 threw an answer away if any of the three had a question mark. Of 119 clear yeses in
Hindi and Gujarati, spoken by computer voices, 88 were lost. Now 6 are.

| File, in order | What changed | Why |
|---|---|---|
| `rt/answers.py`, `rt/language.py` | Judges each way to write a sound by itself. Many more words, such as "થવા દે" and "ठीक है". Doubled vowel signs count once | The mistake above |
| `rt/danger.py` (new) | Says whether an action is dangerous. It looks at the button, the box, the address, and what RT has read | One place for the line between "ask" and "just do it" |
| `rt/safety.py`, `rt/config.py`, `rt/events.py`, `rt/brain/loop.py` | The setting `only_ask_if_dangerous`. The question says whether it is dangerous, and whether only a click counts | [Rule 2](PLAN.md#4-safety-rules) |
| `rt/questions.py`, `rt/app.py` | Says what a command is for, and never the command. For something harmless a short yes is enough | Nobody can judge a command by ear |
| `rt/tools/system.py`, `web.py`, `browser.py`, `rt/brain/prompt.py` | `open_settings`, `search_spotify`, and websites in a chosen browser profile. A command that only opens something is refused | The AI used a command to open YouTube in one Chrome profile, and each command has to ask |
| `rt/tools/screen.py` | Names the website when it reads a page | A page can choose its title, but not its address |
| `ui/src/components/SettingsScreen.tsx`, `Approval.tsx`, `ui/src/describe.ts`, `events.ts`, `shapes.ts`, `demo.ts`, `demoSettings.ts` | The switch in Settings under "This PC". The card names the switch if RT asks about something harmless | People find a setting when they need it |
| `tests/`, `ui/src/*.test.*` | `test_danger.py` is new | |
| `docs/`, `README.md`, `ui/screenshots/`, `pyproject.toml` | The rules, the setting, new pictures | |

- **Why the setting is off at first:** a website can give a button a wrong name. Everybody should decide for themselves whether fewer
  questions are worth that.
- **Why commands always ask, even harmless ones:** RT cannot tell what a command does, and neither can a list of words. So
  RT got proper actions for what the AI had used commands for.
- **Tried with the real AI,** with pretend actions: with the setting on, "play Kesariya on Spotify" took three steps and no question, in
  English, Hindi and Gujarati. The next song, a Chrome profile and the Bluetooth page needed none either. Deleting and
  commands still asked.
- **Found by the security review,** by attacking the new rules with pretend actions. The first version of them was not good enough. All fixed, each with
  a test, except for one that is written down as a [limit](PLAN.md#accepted-limits):
  - "Ok, show me" counted as a yes for "Buy now", because "show" was in the list of words for every action.
  - "Don't save" ran without a question. It has no dangerous word in it, and loses the user's work.
  - Several harmless steps together can do harm. The AI could write a private text into a text file, give the file the ending
    ".html" and open it, and the page would send the text away.
  - RT trusts an address that stood in what it read. But the AI could first write the address into a file itself, and then read it.
  - "Continue" is harmless, except on a page for signing in, where it can open all mails to a stranger's app.
  - A video that RT opened could have said "yes, do it" to RT's next question.
  - Some rules were too strict: "Yesterday" counted as "yes", and "Amazon.com" as a program, because old programs end in ".com".
- **Rules broken on purpose** to see whether a test notices: 68 after the review. 65 were noticed at once. For the other three, tests were added.
- **Checked:** 1,775 tests of the core, 121 of the window and 10 of its layout in a real browser. None of 856 things that RT
  wrote down from recordings of about 300 real people counts as a yes.
- **Not checked:** the real Spotify app and real Chrome profiles, because the tests must not open anything on the owner's screen.
  A yes in the owner's own voice. And whether every website calls its buttons what RT expects.

## 40. Published on GitHub: 2026-12-30

| File | What changed | Why |
|---|---|---|
| `.gitignore`, `.gitattributes` | More kinds of secret files are left out, and so are the tools for AI agents (`.claude/`, `CLAUDE.md`) | Only what people need to use or change RT is published |
| `README.md` | A list of all features, how API keys are kept, the real address, and installing without a release | There is no release yet |
| `docs/PLAN.md` | No longer points to files that are not published | |
| `tests/test_app.py` | Two tests about reminders look at the last state, not at the last message | With the newest Python, news about the notebook can arrive after the state. That makes no difference to the window |

- **Checked:** all files and the whole Git history were searched for the usual forms of API keys. There are none.

## 41. Version 1.0.0: 2026-12-30

| File | What changed | Why |
|---|---|---|
| `pyproject.toml` | Version 1.0.0. RT does the same as 0.6.0, except for the repair below | The first version that is published for others |
| `rt/brain/claude_code.py` | After each answer, RT lets the next Claude Code finish starting | With Python 3.12, RT could hang if it was closed in the milliseconds while that program started. GitHub's checks found it |
| `README.md` | The new address `RT-AI-assistant`, and installing from the release | The first name had a spelling mistake, and now there is a release |

- **How it is packed:** GitHub builds the window and puts it into `RT-v1.0.0.zip` with the program, so nobody needs Node.js to install it.
