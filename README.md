# RT: AI assistant for Windows

[![Checks](https://github.com/Pratham9157/RT-AI-assistant/actions/workflows/checks.yml/badge.svg)](https://github.com/Pratham9157/RT-AI-assistant/actions/workflows/checks.yml)

A voice and text assistant that controls a Windows PC. You can talk or type to it in **Hindi, Gujarati and English**, and it answers in the same language. The window itself and its error messages are in English.

![RT opening Chrome after a Gujarati request](ui/screenshots/full-4-acting.jpg)

| You say | RT does |
|---|---|
| "ક્રોમ ખોલો" | Opens Chrome |
| "मेरी बैटरी कितनी है?" | Checks and tells you |
| "Find my resume in Documents" | Searches your files |
| "Play some lo-fi on YouTube" | Plays a matching video, in the YouTube tab that is already open |
| "સ્પોટિફાઇ પર કેસરિયા ગીત વગાડ" | Finds the song in your Spotify app and plays it |
| "Open YouTube in my work profile" | Opens it in that profile of Chrome, Edge or Brave |
| "Go back", "scroll down", "close this tab" | Does it in the browser window you used last |
| "Make the screen a bit darker" | Lowers the brightness a little |
| "Why is my laptop so slow?" | Looks at the processor, the memory and the biggest apps |
| "What does this page say?" | Reads the window you are using |
| "યાદ રાખજે કે મારી ગાડી ત્રીજા માળે છે" | Remembers where you parked, until you tell it to forget |
| "मुझे बीस मिनट में चाय याद दिलाना" | Reminds you about the tea in 20 minutes |
| "Set a timer for 10 seconds" | Says "Your 10 seconds are up", and shows the time running down |
| "Pause it", "the next one", "make it 20 instead" | Knows what you were just talking about |
| "Good night" | Does everything you wrote down for "good night" |
| "Delete old-notes.txt" | **Asks first**, then moves it to the Recycle Bin |

> **RT is young.** It has been tested with recordings of real people, computer-made voices, test windows and pretend actions, and barely in daily use. Groq, Gemini and Grok have not been tried with real keys. Start with harmless requests.

**Contents:** [Features](#features) · [Install](#install) · [Choose an AI](#choose-an-ai) · [Talk to it](#talk-to-it) · [Your conversation](#your-conversation) · [Guide it](#guide-it) · [Notes, reminders, routines](#let-it-remember-and-remind-you) · [Let it see](#let-it-see) · [The window](#use-your-hands-too) · [Safety](#safety) · [Your keys](#your-api-keys) · [For developers](#for-developers) · [Licence](#licence)

## Features

**Voice and language**
- Hindi, Gujarati and English, also mixed in one sentence, with answers in the language you used
- Speech is turned into text on your own PC, without a key
- A wake word: "RT", another word you type, or any word recorded in your own voice
- Open conversation with "RT on" and "RT off", and you can interrupt RT while it speaks
- Ten voices: six from Microsoft without a key, and four Indian ones from Sarvam with your own key
- Works from any app with **Ctrl + Win + R**, or by typing only

**Control of your PC**
- **Apps and windows:** open, close, focus and arrange them, and open pages of Windows Settings
- **Sound and screen:** volume, mute, brightness, music keys and screenshots
- **System:** battery, processor and memory, lock, sleep, restart, shut down, and cancel a shutdown
- **Files:** find, read, open, create, copy, move, rename, delete to the Recycle Bin, and sort a messy folder after a preview
- **Browser:** search, open and read websites, play YouTube videos, go back, scroll, close tabs, and use a chosen browser profile
- **Spotify:** find and play a song in the app
- **Other apps:** read the text of a window, click, type and scroll, or look at a picture of it if you allow that
- **Commands:** run a PowerShell command, always after asking you

**Memory and planning**
- Notes, timers, and reminders that repeat daily, on weekdays or weekly
- Routines: one phrase for several steps
- Follow-up requests such as "the second one" or "louder"

**AI of your choice**
- Gemini, Groq, Grok, Ollama (on your PC) and Claude Code, in your order, with the next one stepping in when one fails

**Safety**
- Asks before risky actions, by voice or on screen, and no answer means no
- Can be set to ask only before dangerous actions
- Says plainly what it cannot do, and why

**The window**
- A living cloud of grains that shows what RT is doing, three sets of colours, and a small size that stays in a corner
- Volume, brightness, music and quick buttons that work without any AI

## Install

You need Windows 10 or 11 on an ordinary (x64) PC.

1. **Get RT.** On the [Releases](https://github.com/Pratham9157/RT-AI-assistant/releases/latest) page, download `RT-v1.0.0.zip` (or a newer one) and unpack it. The files called "Source code" lack the finished window. If you use one of them, or **Code > Download ZIP**, also install [Node.js](https://nodejs.org/) 22 or newer, which builds the window.
2. **Double-click `install.cmd`.** Windows may warn you, because the file comes from the internet and is not signed. The script is short and commented, so you can read [install.ps1](install.ps1) first.
3. **Open the Start menu** and type "RT assistant".

It installs only for you and needs about 420 MB. It uses [Python](https://www.python.org/downloads/) 3.12, 3.13 or 3.14, and offers to install 3.13 if you have none. The first time it listens, RT downloads about 1 GB of speech models. Until that is done, it cannot understand speech without a Groq or Gemini key, and tells you so. Typing works from the start. While RT listens, the models need about 1.2 GB of memory, so your PC should have 8 GB or more.

**Update:** get the new version and double-click its `install.cmd`. Your settings and notes stay.

**Remove:** use Windows' list of installed apps. It asks whether to delete your data too: settings, notes, reminders, keys and speech models.

## Choose an AI

RT needs at least one AI. Open **Settings** and set up any of these. RT tries them in your order and moves on to the next when one fails.

| AI | What you need |
|---|---|
| Gemini | A key from [aistudio.google.com](https://aistudio.google.com). Has a free tier |
| Groq | A key from [console.groq.com](https://console.groq.com). Has a free tier |
| Grok | A key from [console.x.ai](https://console.x.ai) |
| Ollama | [Ollama](https://ollama.com) with a model. RT was tried with `ollama pull llama3.2:3b`. Free and private, but slow without a graphics card. This small model handles simple commands, but often gets notes, reminders and routines wrong |
| Claude Code | [Claude Code](https://code.claude.com), installed and signed in by you. Off until you turn it on. RT asks it for the model Sonnet, which speaks better Gujarati than the smaller Haiku and uses more of your plan |

Listening needs no key. RT turns your speech into text on your own PC, with models that were trained on real people from India. Only while these models are still being downloaded, or if they do not work, RT uses Groq or Gemini for that, if you saved a key.

**About Claude Code:** RT starts the program you installed and never sees your login. Anthropic does not let other apps offer Claude login, and its rules do not clearly settle personal use like this. Read [the current terms](https://code.claude.com/docs/en/legal-and-compliance) and decide for yourself. The details are in [decision 002](docs/decisions/002-ai-providers-and-claude.md).

## Talk to it

- RT listens and works as long as its window is open. You can minimise it, but closing it ends RT.
- Press the microphone button, or **Ctrl + Win + R** in any app, and speak.
- Or turn on the wake word in Settings, and say "RT, open Chrome". The microphone then stays open, but sound stays on your PC until RT hears its name.
- **Say "RT on" to just talk.** RT then hears every sentence without its name, until you say "RT off". It works with every wake word you have, such as "Jarvis on" and "Jarvis off". The button with the sound wave does the same. While RT hears everything, the window always shows it.
- **Interrupt it** while it speaks. After "RT on", or after pressing the button, just start talking: RT falls silent and listens. Otherwise press the button first. Saying its name also works, but RT often misses that while it speaks itself. RT takes its own voice out of what the microphone hears, so this should also work with loudspeakers, but it works best with headphones. In the first three seconds of its voice after a start, talking does not interrupt it yet, because it is still learning how your room sounds.
- **Say "RT stop"** to stop what it is doing. In an open conversation, "stop" is enough. It also cancels a shutdown that is counting down.
- **Mix languages** as you do every day. RT answers in the language of your question, and says "machine" and "battery" instead of the pure Hindi or Gujarati word.
- You can also type other wake words in English letters, or record any word in your own voice, in any language. Short words such as "go" work too. You say it three times, and sometimes once more.
- RT sometimes wakes by mistake, or misses a call. If that happens often, record the wake word in your own voice, in the room where you use it.

**Choose a voice** in Settings, and press play to hear each one. In Hindi and Gujarati, RT speaks of itself as a woman or a man to match.

- **For Hindi and Gujarati, try Priya, Ritu, Ratan and Shubh.** They were made for Indian languages, also mixed with English. They come from [Sarvam](https://www.sarvam.ai/), a company in India, and need your own key: make an account at [indus.sarvam.ai](https://indus.sarvam.ai/key-management), copy the key, and save it in Settings. On 2026-12-27 a new account got credits worth 100 rupees, which is enough for about 500 short replies. Sarvam may use the text of the replies to improve its AI, unless you opt out there. When the credits are used up or Sarvam does not answer, RT goes on with a Microsoft voice and tells you.
- **Without a key** there are Microsoft's voices. Ava, Emma, Andrew and Brian were made for conversations, but not for Gujarati. Swara and Madhur are from India, with a real Gujarati speaker for Gujarati.

![The voice settings: language, spoken replies and wake words](ui/screenshots/settings-2-voice.jpg)

## Your conversation

- **One stage in the middle** shows the present exchange: your words on its edge, and RT's answer in large letters. While RT listens, thinks or works, you see that in the same place.
- **"3 earlier"** opens everything before it, with times. **"Ideas"** shows examples of what you can say.
- **RT remembers what you were talking about,** so "the second one", "louder" or "do it again tomorrow" work without repeating yourself. It knows your last ten requests, until you close it. It never keeps the text of web pages, files and windows it read.

![RT answers in the middle of the window](ui/screenshots/full-5-speaking.jpg)

## Guide it

Some tasks have more than one way: two Google accounts, three files called "report", or a message that could go by mail or WhatsApp. RT then asks instead of guessing, and shows the choices with numbers. Say "the second one", type, click, or explain it in your own words. RT goes on from there with the same task, and asks again if it needs to.

![RT asks which account it should use](ui/screenshots/full-10-choosing.jpg)

## Let it remember and remind you

- **Notes:** say "Remember that my sister's birthday is on 4 May". The AI is told to keep only what you ask for, and the Notebook shows every note.
- **Reminders and timers:** in seconds, minutes, or at a time of day, once, daily, on weekdays or weekly. In the last hour, a ring and digits count down. When the time is up, RT comes forward, plays a sound and says them. They ring only while RT is open. What you missed rings when it opens again, and RT can open by itself when Windows starts.
- **Routines:** give several steps one name, such as "Good night: mute the sound, then lock the PC". Start one by saying its name, typing it, or with one click.

![Reminders that rang while RT was closed](ui/screenshots/full-9-reminder.jpg)

The Notebook button, beside Settings, shows all of it, and deletes what you no longer want. Your notes and reminders are in one file on your PC. Your notes and routines go to the AI with every request, so do not store passwords in them.

## Let it see

RT reads most windows as text. Pictures, games and drawings have none. If you turn on **Let RT see windows** in Settings, RT can send a picture of one window to an AI that can see, and answer questions about it. It asks each time and shows which window it means, unless you chose to be asked only about dangerous actions. So far this was tried only with Claude Code, on a test window.

## Use your hands too

The window is more than a chat:

- **RT itself** is a cloud of coloured grains in the middle. It takes the shape of what RT is doing, and sends grains to whatever it changes.
- **Controls:** turn the volume dial with the mouse, the wheel or the arrow keys. Set the brightness, and pause or skip music.
- **My day:** the time, your next reminders, your notes, and a button for each routine.
- **The dock** opens the browser, YouTube, your files and the calculator, takes a screenshot, or locks the PC. None of this needs an AI.
- **The name in the text box** shows which AI answers. Click it to prefer another one.
- **Three sets of colours:** Gulal, Peacock and Moonlight, in Settings, and at the top right of a wide window.

![The colours called Peacock](ui/screenshots/colours-peacock.jpg)

If your PC asks for less movement (Windows Settings > Accessibility > Visual effects), RT keeps still.

## Keep it beside your work

The button with two arrows at the top right makes the window small. It then stays in a corner above your other apps, so you always see what RT is doing.

![The small window](ui/screenshots/small-1-idle.jpg)

## Safety

An assistant that controls a PC needs strict limits. The AI can only ask for one of 48 actions, and RT's own code decides what happens:

- **It asks first** before deleting files, running commands, clicking or typing in other windows, or shutting down. No answer means no.
- **Too many questions?** Turn on **Only ask before dangerous actions** in Settings, under "This PC". RT then does harmless steps at once, such as playing a song or typing into a search. It still asks before it deletes, sends, buys, installs, signs in, runs a command or shuts down. If it cannot tell, it asks. The setting is off at first, because a website can give a button a misleading name.
- **You can answer by voice,** as long as spoken replies are on. RT says what it wants to do, and you say "yes, do it", "हाँ, कर दो" or "હા, કરી દો". For something harmless a short "yes", "हाँ" or "હા" is enough. Before something dangerous RT then asks "Really?", because one word is said too easily. A "no" is enough at once, and then RT does not ask again. If you change your mind later, say "I give you permission, do it". RT says what a command is for, and the window shows the command itself. Never tell RT a password or a PIN. It never needs one.
- **One yes can cover a whole task.** When RT fills in a search or clicks through a website, it asks once for that website and then goes on. It still asks before every button such as Send, Buy, Delete or Sign in.
- **The question shows the real target.** For a click, that is the window, app, website and button as Windows reports them, and the text beside the button. If any of it changes before you say yes, RT does nothing. Only a clock or the number of unread messages may differ.
- **It distrusts what it reads.** After RT reads a web page, file or window, it asks before every action that changes something, or, with the setting above, before each one that could give something away. Only the simplest ones, such as volume and arranging windows, never ask.
- **It says plainly what it cannot do.** You hear "I cannot do this", with the reason, in your language. The window marks that answer. If a rule stopped an action and the AI does not mention it, RT adds that itself.
- **Deleted files** go to the Recycle Bin, and system folders are off limits.
- **RT cannot approve its own requests.** It never clicks or types in its own window.
- **Nothing happens behind your back.** A reminder only speaks. It never starts an action.

![The settings for this PC, with the switch for fewer questions](ui/screenshots/settings-3-this-pc.jpg)

Your requests, and whatever RT reads for them, go to the AI that answers. If it fails, the next one you set up gets them. Spoken replies use the online service of the voice you chose. [What leaves the PC](docs/PLAN.md#what-leaves-the-pc) lists everything and how to turn it off.

## Your API keys

- Enter keys only in RT's **Settings**. RT keeps them in Windows Credential Manager, never in a file, and this repository contains none.
- Settings, notes and reminders are kept outside the project folder, so they cannot be published with the code by accident.
- If you change the code, never write a key into it. `.gitignore` leaves out common secret files such as `.env` and `*.key`, but it cannot find a key inside a source file.

## For developers

```
rt/            Python core
  app.py         decides what happens when
  safety.py      every action passes through here
  notebook.py    keeps notes and reminders
  brain/         talks to the AIs
  tools/         the actions
  voice/         wake word, speech to text, spoken replies
  page/          the finished window, built from ui/ and not in Git
ui/            the window: React, TypeScript and WebGL
tests/         tests for the core
docs/          the plan, the decisions, and a log of every change
install.ps1    installs, updates and removes RT
```

To understand the code, start with [the plan](docs/PLAN.md), then read [the development log](docs/DEVLOG.md). It lists every step in order: what changed, in which files, why, and what went wrong.

**Start RT from the code**, so your changes work without installing. You need Python 3.12 or newer and Node.js 22 or newer.

```powershell
git clone https://github.com/Pratham9157/RT-AI-assistant.git
cd RT-AI-assistant
py -m venv .venv
.venv\Scripts\python -m pip install -c constraints.txt -e ".[dev]"

cd ui
npm ci
npm run build
cd ..

.venv\Scripts\python -m rt
```

Add `--text-only` to start without the microphone and voice.

**Run the checks** before you share a change. GitHub runs the same ones, and also tries the installer.

```powershell
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pytest -q

cd ui
npx vitest run
npm run build
npm run test:layout
```

The last one opens the window in an invisible Microsoft Edge, and makes sure that "Yes" never lies where Stop, the microphone, Send or a reminder's button is.

**Work on the window without the core:** run `npm run dev` in `ui` and add `?demo` to the address it shows.

**Add an action:** write a function in `rt/tools/` and mark it with its risk.

```python
@tool(Risk.CHANGES)
def create_folder(path: PathText) -> str:
    """Create a new folder, and any missing folders above it."""  # The AI reads this line.
    ...
```

Then add it to the table in `tests/test_tools_risk.py`. That test fails until you do, so nobody can add an action without deciding how risky it is.

**Update the libraries:** `constraints.txt` lists the exact versions RT was tested with. Install newer ones, run the checks, and then replace the list with the output of `.venv\Scripts\python -m pip freeze --exclude-editable`.

**Publish a version:** raise it in `pyproject.toml`, commit, and push a tag such as `v0.1.0`. GitHub then prepares a draft release for you to try and publish.

**Write for learners.** Each file starts with why it exists, and each function says what it does. The checks enforce this for Python.

RT was built with AI coding agents. They used the [Ponytail](https://github.com/DietrichGebert/ponytail), [Graphify](https://github.com/Graphify-Labs/graphify) and [Agent Skills](https://github.com/addyosmani/agent-skills) skills. You do not need any of them to use or change RT.

## Licence

RT is free to use, change and share under the [MIT licence](LICENSE).

The parts it builds on keep their own licences. Those shown in the window, such as the Anek fonts, are listed in [ui/public/licences](ui/public/licences). The Python libraries are installed separately, and all of them allow this use. Most have licences like MIT or Apache 2.0. Three are stricter about changes to their own code: `edge-tts` (LGPL 3.0), `certifi` and `tqdm` (MPL 2.0). `av`, which the speech recognition uses, brings the video libraries x264 and x265 (GPL). Check these licences if you ever offer RT and its libraries together in one download.

RT downloads its speech models separately: [IndicConformer](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual) by AI4Bharat (MIT) for Hindi and Gujarati, [FastConformer](https://huggingface.co/nvidia/stt_en_fastconformer_hybrid_large_pc) by NVIDIA ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) for English, and [Vosk](https://alphacephei.com/vosk/models) (Apache 2.0) and [Whisper](https://huggingface.co/Systran/faster-whisper-base) (MIT) for the wake word. The first two are smaller copies made by others, see [rt/voice/models.py](rt/voice/models.py).
