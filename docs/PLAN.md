# RT: project plan

RT is a voice and text assistant that controls a Windows PC. It understands and
speaks Hindi, Gujarati and English. This file says what we are building, how the
parts fit together, and in what order they get built.

Related files: [DEVLOG.md](DEVLOG.md) is the dated history of every change, and
[decisions/](decisions/) records why each major choice was made.

## 1. What "done" means for version 1

| # | A user can... | Checked by |
|---|---|---|
| 1 | Type or say a command in Hindi, Gujarati or English and get a reply in the same language | Same command set run in all three languages |
| 2 | Hear the reply spoken aloud and interrupt it | Manual test |
| 3 | Wake RT by voice or keyboard shortcut, and record their own wake words in Settings | Wake test on recorded clips |
| 4 | Control apps, windows, volume, brightness, media and power | Tool tests plus manual test |
| 5 | Find, open, create, move, rename and organise files | Tests in a temporary folder |
| 6 | Search the web, open sites, play YouTube, and ask about a page | Tests against a local test page |
| 7 | Have RT read the screen and click or type in apps that Windows can read | Manual test in Notepad and Settings |
| 8 | Be asked before anything risky happens, every time | Safety tests; no tool can skip the gate |
| 9 | Keep working when one AI provider fails | Test that forces each provider to fail |

**Still to be tried by hand, by the owner:** the real voice, microphone and speakers (1 to 3), volume,
brightness, media and power on the real PC (4), and typing into real windows (7). So far RT was tested
with computer-made voices, pretend actions, and invisible windows.

Not in version 1: long-term memory and pictures of windows, which version 2 adds, see
[section 10](#10-version-2). Still on the roadmap: macOS and Linux, phone app, smart-home devices, and
acting or sending messages without the user watching.

## 2. How it fits together

```
 microphone -> wake word -> speech to text -+
                                            v
 typed text ------------------------> agent loop <----> AI brain (swappable)
                                            |
                                            v
                                      SAFETY GATE --- asks the user if risky
                                            |
                                            v
                              tools: system, files, web, screen, memory
                                            |
                                            v
                          reply -> text to speech -> speakers
                                            |
                                            v
                             live events -> RT window (React)
```

One Python process owns the microphone, speakers, AI calls and PC control. The
window only displays events and sends input, so RT still works while minimised. Closing the window ends RT.

### Technology

| Part | Choice | Reason |
|---|---|---|
| Core | Python 3.12+ with FastAPI | Best library support for Windows control and speech. The same library versions work on 3.12, 3.13 and 3.14. One no longer supports 3.11 |
| Window | React, TypeScript, Vite, Tailwind, Motion, shown with pywebview | Uses the WebView2 engine in Windows, so no Electron or Rust |
| Brain | One adapter for OpenAI-style APIs, one for Ollama, one for Claude Code | Gemini, Groq and Grok share an API style. So does Ollama, but only its own API lets RT ask for enough room for the conversation |
| Voice out | Microsoft neural voices through `edge-tts` | Tested here: male and female voices in all three languages |
| Voice in | Groq Whisper or Gemini with a free key, small Vosk models as offline backup | Online services should be more accurate (not measured yet). Vosk scored 0.92 for Hindi and 0.84 for Gujarati, see section 5 |
| Wake word | Vosk listens all the time, Whisper confirms | See section 5 |
| PC control | Windows UI Automation. A picture of a window is only for looking, see section 10 | Reading real buttons is more reliable than guessing pixels |

### Folders

```
rt/            Python core
  brain/       agent loop, prompts, AI providers
  voice/       microphone, wake word, speech to text, text to speech
  tools/       system, windows, files, web, screen, memory
  app.py       decides what happens when
  safety.py    the gate every action passes through
  notebook.py  keeps notes and reminders
  server.py    local server between the core and the window
  page/        the finished window, built from ui/ and not in Git
ui/            React window
install.ps1    installs, updates and removes RT for one user
tests/         automated tests
docs/          plan, dev log, decisions
.claude/agents the development council
```

## 3. AI brain and fallback order

Claude Code -> Gemini -> Groq -> Grok (xAI) -> Ollama. RT skips providers that are
not set up. If one fails or hits its limit, the next continues the same task, and
actions that already ran are not repeated.

**Claude subscriptions.** Anthropic does not let apps offer "log in with Claude" or
route users' requests through their subscriptions, and tells developers building
products to use API keys. RT therefore only starts a Claude Code program the user
installed and signed in to. It never reads, stores or asks for Claude credentials.
This provider is off by default in the public version. Anthropic's pages do not
explicitly settle personal use of this kind, so check the current terms at
<https://code.claude.com/docs/en/legal-and-compliance> before each release.

## 4. Safety rules

1. **Every action goes through `safety.py`.** Tools cannot be called any other way.
2. **Risky actions always ask**: deleting, overwriting, sending, running commands,
   installing, closing unsaved work, shutting down. No answer in 60 seconds means no.
   One exception: notes and reminders are deleted without a question. RT then repeats their full
   text, so a mistake can be put right.
   "Yes" is never where Stop, the microphone or Send was, and clicks count only after the
   buttons have been still for half a second.
3. **Yes and no are matched against a fixed word list** in three languages. The AI
   never decides whether the user agreed. A spoken yes must be a full phrase, such as
   "yes, do it" or "હા, કરી દો". A single "yes" or "okay" is not enough, but any "no" is.
   - A yes by voice counts only if the request was also spoken, RT has asked the question
     aloud, and one short sentence describes the action fully: deleting a file, organising
     a folder, closing an app, or shutting down. Everything else needs a click.
   - Typed text never answers a question, and RT ignores voices while the PC is locked.
4. **Outside text is not trusted.** After RT reads a web page, file or screen, actions
   that change something or use the internet ask first, for the rest of that request and
   the next two. RT then forgets that text. This stops a web page from giving RT orders.
   Harmless, reversible actions such as volume never ask.
5. **Deleted files go to the Recycle Bin.** System folders are blocked.
6. **The local server is locked.** It listens only on this PC and needs a secret made
   at each start, so a website open in a browser cannot control the PC through RT.
7. **API keys live in Windows Credential Manager**, never in the project folder.
   They can be saved from the window but are never sent back to it.
8. **The microphone stays local until RT wakes.** Only speech after waking may go to
   an online service. While RT listens, the window comes forward and says so, whatever
   else RT is doing. RT cannot be told to hide or resize its own window.
9. **The AI cannot change RT itself.** It has no action for settings, keys, wake words or routines,
   and it can never read, click or type in RT's own window. Otherwise it could press
   "yes" on its own questions.
10. **Using the screen is exact.** Clicking and typing always ask.
    - RT finds the button or text box *before* asking. The question shows what Windows says:
      the window, app, website and name, the text beside it, and whether a switch is on.
    - The website is the address of the page that holds the button. If that page is part of
      another one, such as an advert, both are shown.
    - After the yes, RT uses that same thing, which it knows by its number in Windows. If
      anything in the question has changed, RT does nothing. Only a clock beside the button
      and the number of unread messages in the title may differ.
    - If several windows match, RT refuses instead of choosing one.
    - RT presses Enter only if the box then holds exactly the approved text.
    - Passwords are never read or typed.
11. **Only one RT can run.** Two copies could press each other's buttons.
12. **Closing is exact too.** The question shows the real app, and the real title if RT found
    the window by its title. RT closes only those windows.

### What leaves the PC

| What | Where to | How to prevent it |
|---|---|---|
| Requests, results, and pages, files and windows RT read | The AI in use. If it fails, the next one with a key | Save no keys, and use only Ollama |
| Your notes and routines, and the newest reminders that rang until you put them away, with every request | The same | The same, or delete them in the window |
| A picture of a window, after you said yes to it | The first AI in your order that can see. If it fails, the next one | Leave "Let RT see windows" off, as it is at first |
| Speech after waking | Groq or Gemini, if a key is saved | Save no key. RT then recognises speech on this PC |
| The text of spoken replies and reminders | Microsoft's online voices | Turn off spoken replies |
| Searches, and requests for pages and videos, also with the Browser and YouTube buttons of the dock | Google, YouTube and the website you ask about | Do not ask RT to use the web, and do not press those two |
| Requests for the speech models, once | alphacephei.com and huggingface.co | Start RT with `--text-only` |

Google may use what is sent on Gemini's free tier to improve its products. A key saved only
for speech also makes that AI available for answers. Ollama can offer models that run on its
own servers, and RT skips those.

### Accepted limits

- Another person in the room can answer a question that RT asked aloud. RT does not
  recognise voices.
- `open_website` may open addresses in the home network, such as a router's page. RT only
  shows the page and does not type into it.
- When an app is not found, RT gives the AI the names of similar installed apps. A program
  with a misleading name could try to influence the AI, but it is already on the PC.
- A command the user approves can do anything the user can, such as reading saved keys. That is
  why the question shows the complete command.
- RT recognises a password that was made visible only by the name of its box. If the box has
  another name, such as "Code", the AI can read it.
- Some boxes react to single letters, for example a yes-or-no question in a terminal. There,
  typing without Enter can already do something.
- In an ordinary request, only the AI's instructions make sure that it keeps a note just when the user
  asks for it. Text that the user pastes could lead to a note without a question. The window shows every
  such action, and the Notebook shows every note.
- A note that the user approved after RT read a web page is trusted from then on.
- A photo viewer can show a screenshot, so a picture of one window can still show the whole screen.
- Windows does not know the password boxes of games, remote desktops, and programs that draw
  everything themselves. The question before each picture is the only protection there.
- The full window always shows your notes and next reminders, also when it comes forward by itself. The small
  window does not show them, which is better while other people see your screen.
- If the PC's clock is wrong for a while, for example years ahead, a repeating reminder moves to that
  time and stays there. It has to be made again.
- Whether a task without an action is really impossible is the AI's judgement, and RT cannot check it. The
  reason is also in the AI's words.
- Of all AIs, only Claude Code says whether its answer is complete. So RT cannot notice an empty promise of
  another one. Small models on the PC do not use `cannot_do` at all, and there only refused actions are reported.
- Something planned for a later time is kept by Windows' Task Scheduler. RT asks before planning it, but has
  no list of it.
- A website decides what its own buttons do. RT shows which website it is, not what will happen.
- The question shows and checks about 80 letters on each side of a button. If something
  important is further away, such as the name at the top of a long chat, RT does not notice
  that it changed.

## 5. Known risks, with test results

Most audio tests used computer-generated voices. Recorded wake words were tested with public
recordings of real people. The owner's own voice, microphone and room still need testing.

| Risk | What we found | What we do |
|---|---|---|
| "RT" is a very short wake word | Vosk alone heard 7 of 9 new calls but woke wrongly on 7 of 10 hard near-misses, such as "Article" and "આરતી" | Vosk triggers, then Whisper checks. Whisper "base" alone gave 1 wrong wake in 22, and heard 11 of 19 real calls before sound-alike spellings such as "Artie" are accepted. Recorded wake words and a shortcut are also offered |
| A recorded wake word can be short, and nobody says a word twice in the same way | With real people and one-syllable words, the first rules accepted only 38 of 508 sets of three recordings. The new rules accept about 72% after three, and heard 100 of 110 calls. In 1.4 hours of people reading aloud, RT woke once by mistake | Compare the shape of the sound, then Whisper's view of it. Ask for a fourth or fifth recording instead of giving up |
| The free voice service refuses bursts | 22 requests at once failed; 3 at a time worked | Limit, retry, then use an offline Windows voice |
| Offline backup voices | Only English is installed on the test PC | Show the reply as text when no matching voice exists |
| Offline, the language is a guess | With automatic language, 60 of 72 Hindi and Gujarati recordings got the right one, and 12 of 16 English ones | Choose one language in Settings, or save a free Groq or Gemini key |
| Offline speech to text is weaker | Average similarity to the spoken sentence, over 8 clips each: Hindi 0.92 at 0.6 s per clip, Gujarati 0.84 at 1.9 s. "ક્રોમ" (Chrome) was heard as "ગ્રુપ" (group) | Use it as a backup, show what was heard, and keep asking before risky actions |
| Small models on the PC are weak at the things version 2 adds | llama3.2:3b opened apps and set the volume correctly, but often chose the wrong action for routines, notes and repeating reminders. Larger ones were not tested | Say so in the README, and show every action in the window |
| An AI can claim that it cannot look at a picture | With one Gujarati question, Claude Code did not even try in 2 of 2 cases. After a clearer instruction it looked in 10 of 11 | Ask again. The window shows whether RT really looked |
| Free AI limits change often | Published Gemini limits disagree widely | Fallback order, and a clear message in the window |
| Clicking on screen can go wrong | On test windows, all clicks reached the right button, by name and without moving the mouse. Some apps, such as games, do not tell Windows what they show | Use exact names, show the target, and say so when a window cannot be read. RT can look at a picture of such an app, but never clicks there |

## 6. Window design

- **RT is alive.** In the middle, up to 7,200 grains of coloured powder take the shape of what RT is doing: a
  calm ribbon at rest, a ring that trembles with the voice, a slow whirl while it thinks, and the drawing
  of each action, such as a folder or a loudspeaker. The state also stands there in words.
- **Magic shows what really happens.** When an action changes something, grains fly from the middle to that
  place, and it lights up: the volume dial turns, a new reminder drops onto the pile. Nothing moves
  without a reason.
- **Everything can be touched.** Left is *My day*: the time, reminders, routines and notes. Right are the
  *Controls*: a volume dial, music buttons, the brightness, and what RT did. Below is a dock for things
  that need no AI. The dials, the battery and the lists show the real state of the PC, also when something else
  changes it.
- **Three layouts, chosen by the size of the window alone.** From 1080 pixels on, all three parts stand side by side. Below
  that they become tabs. Narrower than 560 or lower than 480 pixels, only RT, the newest words and the text box are left. That small window stays
  above other apps in a corner. In a low window, the examples and the dock disappear first.
  The button with two arrows at the top right switches to the small window and back. On a screen with little room,
  such as 1920 x 1080 at 200 % scaling, the full window is already so low that it shows the small layout. The
  button then cannot offer the always-on-top window.
- **Three sets of colours:** Gulal, Peacock and Moonlight. Text has a contrast of at least 4.5 to 1 in all of them.
- **A reminder takes the stage.** While RT is idle, the grains form the time of the reminder that rang.
  Its buttons are at the top right, away from Stop and from "Yes". The Notebook, beside Settings, shows
  all reminders, notes and routines.
- **A question stands still.** Everything around it steps back, but nothing inside it moves, and light only runs
  along its edge. `npm run test:layout` opens a real browser in 81 window sizes and fails if
  "Yes" covers Stop, the microphone, Send, the size button or a reminder's button, or if a click in the
  first half second counts. It does not measure other buttons, such as those in Settings and the dock. It also
  checks that Stop does not move when a reminder rings.
- **Readable first.** Keyboard control, reduced-motion support, strong contrast, and
  fonts made for Devanagari and Gujarati. Hindi and Gujarati text is animated in whole words, because their
  letters join.
- **Light on the PC.** RT draws 60 pictures a second while it works, 30 at rest, and none while the window is
  hidden. On a slow PC it uses fewer grains by itself.
- Several parts are adapted from Motion Primitives and Watermelon UI, two open-source collections.
  [THIRD_PARTY.md](../ui/THIRD_PARTY.md) names each one. Manus and Haikei were inspiration only.

## 7. The development council

Each agent owns its own folders, so two agents never edit the same file at once.
Definitions are in `.claude/agents/`.

| Agent | Owns | Main skills |
|---|---|---|
| Lead (main session) | Plan, shared contracts, merging | planning-and-task-breakdown, api-and-interface-design |
| brain-engineer | `rt/brain/` | source-driven-development, test-driven-development |
| voice-engineer | `rt/voice/` | performance-optimization, test-driven-development |
| system-engineer | `rt/tools/` | test-driven-development, security-and-hardening |
| ui-engineer | `ui/` | frontend-ui-engineering, accessibility-engineering |
| security-reviewer | Reviews all, edits nothing | security-and-hardening, doubt-driven-development |
| quality-keeper | `tests/`, `docs/` | code-review-and-quality, documentation-and-adrs |

`ponytail` applies to everyone, with one exception: this project wants code explained
in detail, which overrides its "comment only the why" rule. `graphify` maps the code
once there is code to map.

## 8. Build order

Each milestone ends with something that runs, passing tests and a dev log entry.

| Milestone | Result | Depends on |
|---|---|---|
| **M0 Foundation** | Settings, locked local server, shared contracts, safety gate, tests | - |
| **M1 First magic** | Type "ક્રોમ ખોલો": RT plans, acts, shows the steps and speaks | M0 |
| **M2 Voice** | Shortcut, speech to text, wake word, interrupting | M1 |
| **M3 Powers** | Full system, files and web tools | M1 |
| **M4 Screen** | Reads the screen, clicks and types | M3 |
| **M5 Settings** | Wake word recording, keys, voices, first-run setup | M2 |
| **M6 Release** | Security and quality audits, README, licence, automated checks, installer | All |

M2 and M3 can be built at the same time because they touch different folders.

## 9. How the code is documented

- **Every file** starts with what it is for and why it exists.
- **Every function and block** has a comment saying what it does and why.
- **[DEVLOG.md](DEVLOG.md)** lists each change in order: when, which files, what, why,
  and how it was checked.
- **[decisions/](decisions/)** holds one short record per major choice, with the options
  that were rejected.
- An automated check fails if a Python function has no description.

## 10. Version 2

Version 1 waits for a request, does it, and forgets it. Version 2 knows the user, speaks up by itself
at the right moment, and sees windows it cannot read. Everything in sections 1 to 9 still holds.

### What "done" means

| # | A user can... | Checked by |
|---|---|---|
| 10 | Say "remember that I park on level 3", ask about it next week, and delete it by voice or in the window | Tests with a pretend clock and file |
| 11 | Ask for a reminder, once or repeating, and get it on time, or as soon as RT runs again | Same |
| 12 | Write a routine such as "good night" and start it by voice, by typing or with one click | Tests with a pretend AI |
| 13 | Ask about a window that has no readable text, such as a picture or a game | Tests on test windows. Of the real AIs, only Claude Code was tried |
| 14 | Let RT open with Windows | Test with a temporary folder |
| 15 | Hear plainly that RT cannot do something, and why, in their own language | Tests with a pretend AI, and tasks that are impossible for RT with a real one |
| 16 | See and change the volume and the brightness in the window, and open common things without an AI | Tests with a pretend PC, and a real browser |

**Still to be tried by hand, by the owner:** the sound and the voice of a reminder on the real PC (11), saying
the name of a routine aloud (12), pictures of a game, and pictures with Gemini, Groq, Grok or Ollama (13),
and a real start of Windows (14).

### How it fits in

```
 "remember..."  -> agent loop -> SAFETY GATE -> notebook (one file on this PC)
 "remind me..."                                   |            |
                                                  v            v
                              every request takes the    a clock looks once a second
                              notes and routines along   and lets RT speak
```

| Part | Choice | Why not something else |
|---|---|---|
| Notes | A short list of sentences in one file, sent with every request | RT keeps at most 40 notes. Groq and Ollama have little room, so they get the newest that fit, and hear that some are missing. A search over stored conversations would need more code, and would keep things the user never asked RT to keep |
| Reminders | A list in the same file, compared with the clock once a second | Also right after the PC slept or its clock changed. Windows' own scheduler would need one entry per reminder and rights to start RT |
| Routines | A name and a sentence, as a setting | The AI already turns sentences into actions, so no second language for steps is needed |
| Pictures | A separate question to an AI that can see. The conversation gets only its words | The picture is not sent again with every later step, and the answering AI need not be able to see |

### More safety rules

These continue the list in section 4.

13. **RT keeps only what the user asks it to keep.** Notes help the AI to answer, but never give
    permission: the safety gate does not know them. After outside text, keeping a note asks first. The
    question shows the whole note, and says that the AI gets it with every request from then on. Text
    with hidden characters is refused in notes, reminders and routines. When a note is deleted, RT also
    forgets the present conversation, because the text could still be in it.
14. **A reminder only speaks.** It never starts an action, because nobody may be watching. While the
    PC is locked, RT only says that there is a reminder, not what it says. A reminder that rings during
    a question does not move the window.
15. **Only the user writes routines,** in the window. Each step passes the safety gate as usual.
16. **Pictures are off until the user turns them on, and RT then asks each time.** The question shows the
    window that Windows found, because the AI could choose a wrong one. RT takes a picture of that window
    only, never of its own, and not while Windows sees a password box in it. The answer names the AI that
    saw the picture, and counts as outside text. RT never clicks at a place it only saw in a picture.
17. **RT says plainly what it cannot do, and why.** For such a task the AI answers with `cannot_do`, and
    RT's own code turns that into "I cannot do this: ... The reason: ..." in the user's language. The
    window marks the answer.
    - If a rule of RT or Windows forbids an action and the AI answers without `cannot_do`, RT's code adds
      what could not be done and why. So a wrong "done" after a refusal is not the last word.
    - An AI can also promise something and then do nothing. Claude Code says whether its answer is complete,
      so RT notices that, asks again, and otherwise reports it.
    - `cannot_do` does nothing on the PC. It is a way to answer and not one of RT's actions.
    - RT tells a "no" of the user apart from a question that nobody answered in time.
18. **The window's own controls can do only a few things.** The dials and the dock work without an AI. The core
    accepts eight actions from them, and none is risky: volume, mute, brightness, music keys, opening an app or a
    website, a screenshot, and locking the PC. Each one still passes the safety gate, which checks its values.
    They never ask, even after RT read a web page, because the user pressed them.
    - The window comes forward by itself when a reminder rings or RT hears its name. For half a second after that,
      and after a question closes, clicks on these controls do not count. They may have been meant for something else.
    - The volume dial only turns. No single click makes the PC loud.
    - Stop also stops what was started by hand and still waits.

### Build order

| Milestone | Result | Who |
|---|---|---|
| **M7 Contracts** | The notebook, new settings and new messages | Lead |
| **M8 Memory** | Actions for notes and reminders, the AI knows the time, notes and routines, RT rings | system-engineer, brain-engineer, Lead |
| **M9 Eyes** | Pictures of one window, and AIs that can see | system-engineer, brain-engineer |
| **M10 Window** | Notebook screen, ringing reminders, new settings, browser tests for the place of "Yes" | ui-engineer |
| **M11 Release** | Security and quality reviews, documents, version 0.2.0 | All |
