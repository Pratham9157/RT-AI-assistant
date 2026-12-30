"""Uses the Claude Code program that the user installed and signed in to.

Why it works this way: RT must never handle Claude login details, so it only starts the user's
own, unmodified program and reads its answer. The program finds its own sign-in. The reasons are
in docs/decisions/002-ai-providers-and-claude.md.

Claude Code gets no tools of its own here. It can only answer with words and a list of actions,
which go through RT's safety gate like those of any other AI.

Why it is quick: starting the program takes about a second. So RT starts it while the user is still
speaking, and gives it the question as soon as there is one, see get_ready().
"""

import asyncio
import base64
import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from rt.brain.provider import Call, ProviderFailed, Reply, explain_status, picture_type
from rt.tools.registry import Tool

TIMEOUT = 45.0  # Seconds. Answers took about 2 seconds in tests, but a busy PC starts programs slowly.
AHEAD = 90.0  # Seconds that a program started ahead waits for a question. It takes 140 MB meanwhile.
LONGEST_LINE = 2**24  # Bytes. The program prints its whole answer as one line.

# Where the VS Code extension keeps its copy of the program.
VSCODE_PATTERN = ".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude.exe"

# Used for every question. Flags: https://code.claude.com/docs/en/cli-reference, checked 2026-12-27. They
# switch off Claude Code's own tools, add-ons, settings files and saved sessions.
# Sonnet, because Haiku made mistakes in Gujarati and gave a poem instead of a proverb. Measured on
# 2026-12-27: Sonnet needed 1.3 to 2.4 seconds for an answer with little thinking ("--effort low"), and
# Haiku 1 to 4. It uses more of the user's plan, so Haiku answers when Sonnet is not available.
FLAGS = [
    "-p", "--model", "sonnet", "--fallback-model", "haiku", "--effort", "low",
    "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
    "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
]  # fmt: skip
# Claude Code puts the content of a file in the place of "@path", even without tools. So a web page with
# "@~/.ssh/id_rsa" in its text could have sent that file to the AI. The first setting ends that. Without the
# others, it also asks a second model things that RT does not need, for half a second.
ONLY_TEXT = {
    "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "DISABLE_NON_ESSENTIAL_MODEL_CALLS": "1",
}

# Added to the shared instructions, because this provider has no built-in way to request actions.
ANSWER_FORMAT = """
ANSWER FORMAT
- The message lists the actions you can request, then the conversation so far, oldest line first.
- Write one JSON object and nothing before or after it: \
{"reply": "...", "actions": [{"name": "...", "args": {}}], "complete": true}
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
    """The whole answer. RT reads it from plain text, because asking the program for checked JSON
    ("--json-schema") made every answer half a second slower.
    """

    reply: str = ""
    actions: list[_Action] = []
    complete: bool = False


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
    """Starts Claude Code once per question, and if possible before the question is known."""

    def __init__(
        self, program: list[str] | None = None, timeout: float = TIMEOUT, ahead: float = AHEAD
    ) -> None:
        """Use the installed program, unless a test gives a stand-in."""
        self._program = program
        self._timeout, self._ahead = timeout, ahead
        # The program runs in an empty folder, so it finds no project files or instructions there.
        self._folder = tempfile.TemporaryDirectory(prefix="rt-", ignore_cleanup_errors=True)
        # The program that waits for a question, with the instructions it was started with.
        self._waiting: tuple[str, asyncio.Task[asyncio.subprocess.Process]] | None = None
        self._forgetting: asyncio.TimerHandle | None = None

    async def ready(self) -> bool:
        """Say whether Claude Code is installed. Whether it is signed in shows when it is used."""
        return self._program is not None or find_claude() is not None

    def get_ready(self, system: str) -> None:
        """Start the program for the next question, unless one is waiting already. Returns at once."""
        self._start_ahead(system + ANSWER_FORMAT)

    async def ask(self, system: str, messages: list[dict[str, Any]], tools: list[Tool]) -> Reply:
        """Ask one question and return the answer, or raise ProviderFailed."""
        # The conversation goes in through stdin, which allows 10 MB. All the arguments of a
        # Windows program together must stay under 32,767 characters.
        question = _write_out(messages, tools)

        async def attempt() -> Reply:
            """Ask, and refuse an empty promise such as "Opening it now" without any action.

            Measured on 2026-12-26: Claude marked all 18 honest answers without an action as complete,
            and did not mark the one empty promise. So an answer that is neither gives itself away.
            """
            reply = self._read(await self._run(system + ANSWER_FORMAT, question, again=True))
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
        source = {
            "type": "base64",
            "media_type": picture_type(picture),
            "data": base64.b64encode(picture).decode(),
        }
        # Claude Code takes a text that begins with "/" for one of its own commands, so it begins with a word.
        text = f"Question: {question}"
        content = [{"type": "image", "source": source}, {"type": "text", "text": text}]
        words = await self._run(system, content)
        if not words.strip():
            raise ProviderFailed("sent an empty answer")
        return words.strip()

    # ---------- The program ----------

    async def _start(self, system: str) -> asyncio.subprocess.Process:
        """Start the program. It then waits for its question."""
        # A list of arguments and no shell, so no text can be run as a command.
        return await asyncio.create_subprocess_exec(
            *(self._program or [str(find_claude())]),
            *FLAGS,
            "--system-prompt",
            system,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=self._folder.name,
            env={**os.environ, **ONLY_TEXT},
            creationflags=subprocess.CREATE_NO_WINDOW,
            limit=LONGEST_LINE,
        )

    def _start_ahead(self, system: str) -> None:
        """Have one program waiting, for a while."""
        if self._waiting is None or self._waiting[0] != system:
            self._forget()
            self._waiting = system, asyncio.create_task(self._start(system))
        if self._forgetting:
            self._forgetting.cancel()
        self._forgetting = asyncio.get_running_loop().call_later(self._ahead, self._forget)

    def _forget(self) -> None:
        """End the program that waits, because nobody asked anything for a while."""
        if self._waiting:
            starting = self._waiting[1]
            self._waiting = None

            def end(done: asyncio.Task[asyncio.subprocess.Process]) -> None:
                """Runs at once, or as soon as the program has started."""
                if not done.cancelled() and not done.exception() and done.result().returncode is None:
                    done.result().kill()

            starting.add_done_callback(end)

    async def _take(self, system: str) -> asyncio.subprocess.Process:
        """Return the waiting program, or a new one if there is none that fits or it has ended."""
        waiting, self._waiting = self._waiting, None
        if waiting and waiting[0] != system:
            self._waiting = waiting  # It waits for another kind of question, so leave it there.
        elif waiting:
            with contextlib.suppress(OSError):  # A new one gets its chance below.
                process = await waiting[1]
                if process.returncode is None:
                    return process
        return await self._start(system)

    async def _run(self, system: str, content: str | list[dict[str, Any]], again: bool = False) -> str:
        """Give the program a question and return the text of its answer.

        again: another question like this one probably follows soon, so the next program is started now.
        """
        try:
            process = await self._take(system)
        except (OSError, NotImplementedError):  # The second: this event loop cannot start programs.
            raise ProviderFailed("could not be started") from None
        try:
            if again:
                self._start_ahead(system)
            message = {"type": "user", "message": {"role": "user", "content": content}}
            # If the program ended just now, this fails or nothing comes back. Then RT asks again.
            with contextlib.suppress(OSError):
                process.stdin.write(json.dumps(message).encode() + b"\n")
                process.stdin.close()
            return self._check(await asyncio.wait_for(self._result(process), self._timeout))
        except TimeoutError:
            raise ProviderFailed("took too long to answer") from None
        finally:
            # Also runs when the user presses Stop, so no forgotten program keeps working. After an answer
            # the program would need up to a second to end by itself.
            if process.returncode is None:
                process.kill()
                await process.wait()
            if self._waiting:
                # Let the next program finish starting, which takes milliseconds. If RT was closed in that
                # moment, Python 3.12 waited for ever for a program that it had only half started.
                await asyncio.wait({self._waiting[1]})

    @staticmethod
    async def _result(process: asyncio.subprocess.Process) -> dict[str, Any]:
        """Read what the program prints, one line for each thing that happens, until its answer comes."""
        try:
            async for line in process.stdout:
                event = json.loads(line)
                if event["type"] == "result":
                    return event
        except (ValueError, KeyError, TypeError):
            pass  # Damaged, or a line longer than the limit.
        raise _UnusableAnswer("sent an answer RT could not use")

    @staticmethod
    def _check(result: dict[str, Any]) -> str:
        """Return the text of the answer, or raise ProviderFailed if the program reports a problem."""
        if result.get("is_error", True):
            # Its own error text is only searched, never shown, because it may be private.
            if "Not logged in" in str(result.get("result")):
                raise ProviderFailed("is not signed in")
            status = result.get("api_error_status")
            raise ProviderFailed(explain_status(status) if status else "reported an error")
        if not isinstance(result.get("result"), str):
            raise _UnusableAnswer("sent an answer RT could not use")
        return result["result"]

    @staticmethod
    def _read(text: str) -> Reply:
        """Check the program's answer and turn it into a Reply."""
        try:
            # From the first to the last bracket, because some answers are wrapped in ```json. With
            # strict=False a line break inside a reply is accepted.
            answer = _Answer.model_validate(
                json.loads(text[text.index("{") : text.rindex("}") + 1], strict=False)
            )
        except ValueError:  # Also pydantic's ValidationError.
            raise _UnusableAnswer("sent an answer RT could not use") from None
        if not answer.reply.strip() and not answer.actions:
            raise ProviderFailed("sent an empty answer")
        calls = [Call(action.name, action.args) for action in answer.actions]
        return Reply(answer.reply.strip(), calls, answer.complete)
