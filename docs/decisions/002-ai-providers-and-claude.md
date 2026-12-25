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

**Changed later.** Ollama has its own adapter since entry 21 of the development log.

**Rejected**
- *Reading the Claude login token:* not allowed by the rules above.
- *One library per provider:* four times the code for the same result.
