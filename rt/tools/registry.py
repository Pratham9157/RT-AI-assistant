"""The list of actions RT can perform, and how a new one is added.

Why this exists: the AI must only be able to request actions we wrote, with arguments we
checked. Each action is a normal Python function marked with @tool. The marker records its
risk level and builds a strict checker from the function's type hints.
"""

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, create_model


class Risk(StrEnum):
    """How much harm an action could do. This decides when the user is asked first."""

    SAFE = "safe"  # Only looks, or is harmless and instantly reversible, like volume. Never asks.
    CHANGES = "changes"  # Changes something small, or contacts the internet. Asks after reading outside text.
    RISKY = "risky"  # Could lose data, send something, or run code. Always asks.


class Target(Protocol):
    """The one thing an action will affect, such as a button. It is found before the user is asked."""

    @property
    def shown(self) -> dict[str, str]:
        """What the question shows. It comes from Windows, and replaces what the AI wrote."""


@dataclass(frozen=True)
class Tool:
    """One action: what it is called, what it needs, how risky it is, and the code to run."""

    name: str
    description: str  # Shown to the AI so it knows when to use the action.
    risk: Risk
    untrusted_output: bool  # True when the result contains text from a web page, file or screen.
    arguments: type[BaseModel]  # Checks the arguments the AI sends.
    run: Callable[..., Any]
    aim: Callable[..., Target] | None = None  # Finds the target, for actions that need one.

    def schema(self) -> dict[str, Any]:
        """Describe the arguments in the JSON format that AI services expect."""
        return _shorten(self.arguments.model_json_schema())


def _shorten(schema: Any) -> Any:
    """Leave out what an AI does not need, because it reads all of this for every question.

    Titles only repeat the names, and the safety gate checks the length of text anyway.
    """
    if isinstance(schema, list):
        return [_shorten(part) for part in schema]
    if not isinstance(schema, dict):
        return schema
    # An argument could itself be called "title". Its value is a dict, so it is kept.
    extra = ("title", "minLength", "maxLength")
    return {k: _shorten(v) for k, v in schema.items() if k not in extra or isinstance(v, dict)}


def one_line(text: str) -> str:
    """Accept only text that the user can see completely, for arguments where nothing may be hidden.

    Line breaks and tabs act like a key press in many apps. Other invisible characters could make a
    question look different from what really happens.
    """
    # Hindi and Gujarati spelling needs two invisible letters that Python calls unprintable.
    if not text.replace("\u200c", "").replace("\u200d", "").isprintable():
        raise ValueError("Use one line of ordinary text, without hidden characters.")
    return text


# Every registered action, by name. This is the complete list of what RT can do.
TOOLS: dict[str, Tool] = {}


def tool(
    risk: Risk, *, untrusted_output: bool = False, aim: Callable[..., Target] | None = None
) -> Callable[[Callable], Callable]:
    """Register a function as an action RT can perform.

    The function's name becomes the action's name, its docstring tells the AI what it does,
    and its type hints become the argument checker. With `aim`, the function also has a parameter
    called `target`. RT fills it in, and the AI never sees it.
    """

    def register(func: Callable) -> Callable:
        """Build the checker for one function and add it to TOOLS."""
        name = func.__name__
        # Two actions with one name would silently replace each other, so stop at start-up instead.
        if name in TOOLS:
            raise ValueError(f"Two actions are both named {name!r}")
        # Without a description the AI would have to guess what the action does.
        if not func.__doc__:
            raise ValueError(f"Action {name!r} needs a docstring")

        # Turn each parameter into a checked field. "..." is pydantic's way to say "required".
        fields = {
            p.name: (p.annotation, ... if p.default is p.empty else p.default)
            for p in inspect.signature(func, eval_str=True).parameters.values()
        }
        if (fields.pop("target", None) is None) != (aim is None):
            raise ValueError(f"Action {name!r} needs both aim and a target, or neither")
        # extra="forbid" rejects argument names the AI made up. strict stops "yes" becoming True.
        checker = create_model(name, __config__=ConfigDict(extra="forbid", strict=True), **fields)
        TOOLS[name] = Tool(name, inspect.cleandoc(func.__doc__), risk, untrusted_output, checker, func, aim)
        return func

    return register
