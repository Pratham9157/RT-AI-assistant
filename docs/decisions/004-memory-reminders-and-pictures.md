# 004: What RT keeps, when it speaks by itself, and how it sees

**Status:** Accepted, 2026-12-26.

**Context.** Version 1 forgets everything after a few requests, never speaks first, and cannot read
windows without text. Version 2 changes that. Each of these can also do harm: a kept sentence can
carry an order from a web page into every later request, a clock can start something while nobody is
watching, and a picture can show more than the user thinks of.

## Notes

**Decision.** RT keeps short sentences, only when asked, in one readable file. Every request takes them
along, together with the time. Groq and Ollama have little room, so they get the newest that fit.

**Rejected**
- *Saving all conversations and searching them:* this keeps things the user never chose to keep. It
  also needs another AI model for the search, which would have to understand three languages.
- *Letting the AI decide what is worth keeping:* the user could not know what RT knows.

**Accepted risk.** A note that the user approves after RT read a web page can still hold bad advice.
The question shows the whole note and says that it lasts, the window lists every note, and the safety
gate ignores notes. RT could also stay cautious for as long as such a note exists, but it would then ask
about nearly everything, and people learn to say yes to questions that never stop.

## Reminders

**Decision.** RT compares its list with the clock once a second while it runs. A reminder that was
missed rings as soon as RT runs again. It only speaks, and never starts an action.

**Rejected**
- *One long wait until the next reminder:* it ends too late after the PC slept, and at the wrong time
  after the clock was changed.
- *Windows' Task Scheduler:* it could start RT for a reminder. But it needs one entry per reminder
  outside RT, which would be left behind if RT is deleted by hand.
- *Actions at a set time*, such as "open Spotify at 8": nobody may be there to answer RT's question.

**Accepted limit.** While RT is closed, nothing rings. The user can let RT open with Windows. The
window says beside the reminders that they only ring while RT is open.

## Routines

**Decision.** A routine is a name and a sentence, written by the user in the window. The AI turns the
sentence into actions, and each passes the safety gate.

**Rejected**
- *Letting the AI write routines:* a routine is a standing order, so a web page could try to plant one.
- *A list of fixed steps with their own editor:* more to learn and to build. The AI already
  understands sentences in three languages.

## Pictures

**Decision.** For a window without readable text, RT sends a picture of that one window to an AI that
can see, as a separate question. Only the answer, in words, joins the conversation, and it counts as
outside text. The user has to turn this on, and RT still asks each time.

**Rejected**
- *Asking only once, in Settings:* this was the first version. The security review showed that the AI
  could then take a screenshot, open it, and send a picture of that, all without a question.
- *The whole screen:* it would also show everything beside the window in question.
- *Putting the picture into the conversation:* it would be sent again with every later step, and the
  AI that answers may not be able to see.
- *Clicking at a place in the picture:* AIs guess such places wrongly, and RT could not show the user
  the name of what it is about to click.
