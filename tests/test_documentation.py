"""Checks that all of RT's code is explained, because people study it to learn."""

import ast
from pathlib import Path

import pytest

RT = Path(__file__).parent.parent / "rt"


@pytest.mark.parametrize("file", sorted(RT.rglob("*.py")), ids=lambda file: file.name)
def test_every_part_has_a_description(file):
    """Ruff checks this too, but skips names that start with "_" and functions inside functions."""
    tree = ast.parse(file.read_text(encoding="utf-8"))
    parts = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    missing = [
        getattr(part, "name", file.name)
        for part in ast.walk(tree)
        if isinstance(part, parts) and not ast.get_docstring(part)
    ]
    assert missing == []
