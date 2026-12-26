# 002: Swappable AI providers, and how Claude is used

**Status:** Accepted, 2026-12-25

**Context.** The owner wants to use a Claude Pro subscription, then fall back to Gemini,
Groq or Grok, and Ollama. The project will also be public.

**What the rules say.** Anthropic does not permit third-party apps to offer Claude.ai login
or to route requests through users' subscriptions. It does not prevent a person from signing
in to the unmodified Claude Code program. Developers building products are told to use API
keys. Purely personal use through a script is not explicitly settled.
Source: <https://code.claude.com/docs/en/legal-and-compliance>, read 2026-12-25.

**What we tested.** A signed-in Claude Code (Pro) returned correct actions for one Gujarati
and one Hindi command, and none for a general question, in about 2 seconds each. An earlier
prompt that called actions "tools" failed, because the model looked for real tools.

**Decision.** RT may start a Claude Code the user installed and signed in to. It is off by
default in the public version, and RT never handles Claude credentials. All other providers
share one adapter, because they offer the same style of API.

**Changed later**
- Ollama has its own adapter since entry 21 of the development log.
- Since version 0.5 RT asks Claude Code for the model Sonnet instead of Haiku, because Haiku made mistakes in Gujarati.
  It answered a request for a proverb with a poem. The answer comes as plain text with JSON in it, because
  Claude Code's own check of the form was slower. RT starts the program when the user begins to speak, so it is
  ready before the question is. Measured on 2026-12-27 with the real program:

  | | Time for one answer |
  |---|---|
  | Haiku, started with the question, as before | 4.2 to 6.9 s |
  | Sonnet, started with the question | 3.6 to 5.5 s |
  | Sonnet, started before, with Claude Code's own check of the form | 2.0 to 2.6 s |
  | Sonnet, started before, plain text | 1.3 to 2.4 s |

  A waiting program needs about 140 MB of memory, and RT ends it after 90 seconds without a question. Sonnet uses more
  of a Claude plan than Haiku does.

**Rejected**
- *Reading the Claude login token:* not allowed by the rules above.
- *One library per provider:* four times the code for the same result.
