"""Uses the Claude Code program that the user installed and signed in to.

Why it works this way: RT must never handle Claude login details, so it only starts the user's
own, unmodified program and reads its answer. The program finds its own sign-in. The reasons are
in docs/decisions/002-ai-providers-and-claude.md.

Claude Code gets no tools of its own here. It can only answer with words and a list of actions,
which go through RT's safety gate like those of any other AI.
"""

import asyncio
import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from rt.brain.provider import Call, ProviderFailed, Reply, explain_status, picture_type
from rt.tools.registry import Tool

TIMEOUT = 45.0  # Seconds. Answers took about 2 seconds in tests, but a busy PC starts programs slowly.

# Where the VS Code extension keeps its copy of the program.
VSCODE_PATTERN = ".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude.exe"

# Used for every question. Flags: https://code.claude.com/docs/en/cli-reference, checked 2026-12-25. They
# switch off Claude Code's own tools, add-ons, settings files and saved sessions.
FLAGS = [
    "-p", "--model", "haiku", "--tools", "", "--strict-mcp-config", "--setting-sources", "",
    "--no-session-persistence",
]  # fmt: skip

# Added to the shared instructions, because this provider has no built-in way to request actions.
ANSWER_FORMAT = """
ANSWER FORMAT
- The message lists the actions you can request, then the conversation so far, oldest line first.
- To do something, fill in "actions" with names and arguments from that list.
- Set "complete" to true only if these actions finish the whole request and the user needs nothing \
from their results, for example opening an app. RT then speaks your "reply" once they have all \
succeeded, so word it as already done. If any fails, you see the results and answer again.
- Otherwise set "complete" to false. Do this when a later step is needed, or when the answer is in \
the results, for example battery level or a file search. You then see the results before you speak.
- If the user has to decide something before you can go on, request ask_user and nothing else.
- When nothing more needs doing, leave "actions" empty, set \
"complete" to true and put your spoken answer in "reply". An answer without actions does nothing, so \
never write there that you are doing something now.
- The user hears "reply" and every "reason". Write them in the language of the latest message: English \
for an English one. Write Hindi only in Devanagari and Gujarati only in Gujarati script, never in \
English letters.
"""


class _UnusableAnswer(ProviderFailed):
    """The answer was damaged or in the wrong form, which can be a one-time problem."""


class _Action(BaseModel):
    """One requested action in Claude Code's answer."""

    name: str
    args: dict[str, Any] = {}


class _Answer(BaseModel):
    """The whole answer, matching the schema built by _schema()."""

    reply: str = ""
    actions: list[_Action] = []
    complete: bool = False


def _schema(tools: list[Tool]) -> str:
    """Describe the answer we want.

    The field is called "actions" because "tools" made the model look for real tools and refuse.
    Only the names go here, not the full descriptions, because Windows limits how long a
    program's arguments can be.
    """
    properties: dict[str, Any] = {"reply": {"type": "string"}}
    if tools:
        action = {
            "type": "object",
            "properties": {
                "name": {"type": "string", "enum": [tool.name for tool in tools]},
                "args": {"type": "object"},
            },
            "required": ["name", "args"],
        }
        properties["actions"] = {"type": "array", "items": action}
        properties["complete"] = {"type": "boolean"}
    return json.dumps({"type": "object", "properties": properties, "required": list(properties)})


def _write_out(messages: list[dict[str, Any]], tools: list[Tool]) -> str:
    """Turn the actions and the conversation into one text.

    Each entry is one line of JSON. Line breaks inside a web page are escaped, so a page cannot
    fake a new line that looks like it came from the user.
    """
    lines = ["ACTIONS YOU CAN REQUEST"]
    for tool in tools:
        entry = {"name": tool.name, "description": tool.description, "args": tool.schema()}
        lines.append(json.dumps(entry, ensure_ascii=False))
    lines.append("CONVERSATION")
    for message in messages:
        speaker = {"user": "user", "assistant": "RT", "tool": "action result"}[message["role"]]
        entry = {"from": speaker, "text": message["content"] or ""}
        if "tool_calls" in message:
            entry["requested"] = [call["function"] for call in message["tool_calls"]]
        lines.append(json.dumps(entry, ensure_ascii=False))
    return "\n".join(lines)


def find_claude() -> Path | None:
    """Find the user's installed Claude Code, or return None."""
    # Asking for the .exe skips "claude.cmd", which can only run through a shell.
    on_path = shutil.which("claude.exe")
    # Windows also looks in the current folder and then gives a relative path. A file that happens
    # to be there is not the user's installation, so only a full path counts.
    if on_path and Path(on_path).is_absolute():
        return Path(on_path)
    # Compare versions as numbers, because as text "2.1.99" would beat "2.1.358".
    copies = Path.home().glob(VSCODE_PATTERN)
    return max(copies, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parts[-4])], default=None)


class ClaudeCode:
    """Starts Claude Code once per question."""

    def __init__(self, program: list[str] | None = None, timeout: float = TIMEOUT) -> None:
        """Use the installed program, unless a test gives a stand-in."""
        self._program = program
        self._timeout = timeout

    async def ready(self) -> bool:
        """Say whether Claude Code is installed. Whether it is signed in shows when it is used."""
        return self._program is not None or find_claude() is not None

    async def ask(self, system: str, messages: list[dict[str, Any]], tools: list[Tool]) -> Reply:
        """Ask one question and return the answer, or raise ProviderFailed."""
        arguments = [
            "--output-format", "json", "--json-schema", _schema(tools),
            "--system-prompt", system + ANSWER_FORMAT,
        ]  # fmt: skip
        # The conversation goes in through stdin, which allows 10 MB. All the arguments of a
        # Windows program together must stay under 32,767 characters.
        question = _write_out(messages, tools).encode()

        async def attempt() -> Reply:
            """Ask, and refuse an empty promise such as "Opening it now" without any action.

            Measured on 2026-12-26: Claude marked all 18 honest answers without an action as complete,
            and did not mark the one empty promise. So an answer that is neither gives itself away.
            """
            reply = self._read(await self._run(arguments, question))
            if tools and not reply.calls and not reply.complete:
                raise _UnusableAnswer("said that it would do something, but did not do it")
            return reply

        try:
            return await attempt()
        except _UnusableAnswer:
            # A damaged answer was seen once in testing. The same question then worked, so ask again.
            return await attempt()

    async def look(self, system: str, question: str, picture: bytes) -> str:
        """Answer one question about a picture, or raise ProviderFailed."""
        # A picture can only go in through stdin as a "stream-json" message, and the answer then has to
        # come out in the same form. Claude Code still gets no tools. Checked 2026-12-26:
        # https://code.claude.com/docs/en/cli-reference (--input-format, --output-format, --verbose)
        # https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode#send-a-follow-up-with-an-image
        arguments = [
            "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--system-prompt", system,
        ]  # fmt: skip
        source = {
            "type": "base64",
            "media_type": picture_type(picture),
            "data": base64.b64encode(picture).decode(),
        }
        content = [{"type": "image", "source": source}, {"type": "text", "text": question}]
        message = {"type": "user", "message": {"role": "user", "content": content}}
        output = await self._run(arguments, json.dumps(message).encode() + b"\n")
        try:
            # It prints one line for each thing that happens. The answer is in the one called "result".
            results = [line for line in map(json.loads, output.splitlines()) if line["type"] == "result"]
            self._check(results[-1])
            words = results[-1]["result"].strip()
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ProviderFailed("sent an answer RT could not use") from None
        if not words:
            raise ProviderFailed("sent an empty answer")
        return words

    async def _run(self, arguments: list[str], question: bytes) -> bytes:
        """Run the program in an empty folder and return what it printed."""
        command = [*(self._program or [str(find_claude())]), *FLAGS, *arguments]
        # The folder is empty so Claude Code finds no project files or instructions in it.
        with tempfile.TemporaryDirectory(prefix="rt-", ignore_cleanup_errors=True) as folder:
            try:
                # A list of arguments and no shell, so no text can be run as a command.
                process = await asyncio.create_subprocess_exec(
                    *command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    cwd=folder,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            except (OSError, NotImplementedError):  # The second: this event loop cannot start programs.
                raise ProviderFailed("could not be started") from None
            try:
                output, _ = await asyncio.wait_for(process.communicate(question), self._timeout)
                return output
            except TimeoutError:
                raise ProviderFailed("took too long to answer") from None
            finally:
                # Also runs when the user presses Stop, so no forgotten program keeps working.
                if process.returncode is None:
                    process.kill()
                    await process.wait()

    @staticmethod
    def _check(result: dict[str, Any]) -> None:
        """Raise ProviderFailed if the program reports a problem."""
        if result["is_error"]:
            # Its own error text is only searched, never shown, because it may be private.
            if "Not logged in" in str(result.get("result")):
                raise ProviderFailed("is not signed in")
            status = result.get("api_error_status")
            raise ProviderFailed(explain_status(status) if status else "reported an error")

    @staticmethod
    def _read(output: bytes) -> Reply:
        """Check the program's answer and turn it into a Reply."""
        try:
            result = json.loads(output)
            ClaudeCode._check(result)
            answer = _Answer.model_validate(result["structured_output"])
        except (ValueError, KeyError, TypeError, ValidationError):
            raise _UnusableAnswer("sent an answer RT could not use") from None
        if not answer.reply.strip() and not answer.actions:
            raise ProviderFailed("sent an empty answer")
        calls = [Call(action.name, action.args) for action in answer.actions]
        return Reply(answer.reply.strip(), calls, answer.complete)
