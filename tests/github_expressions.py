# ABOUTME: Evaluates the small part of GitHub's expression syntax that the kit's gitleaks job uses in `if` and `env`.
# ABOUTME: Lets a test ask which steps run on an event, and with what values, without GitHub (#92).

from __future__ import annotations

import re
from typing import Any

TOKEN = re.compile(r"\s*(?:(?P<text>'[^']*')|(?P<negated>!?)github\.(?P<path>[\w.]+)|(?P<operator>==|&&|\|\||!(?=\()|[()]))")
PYTHON = {"==": "==", "&&": " and ", "||": " or ", "!": " not ", "(": "(", ")": ")"}


def evaluate(expression: str, github: dict[str, Any]) -> Any:
    """The value of one expression, with or without `${{ }}`. A field the event does not have is None.

    Anything outside string literals, `github.` fields, `==`, `&&`, `||`, `!` and parentheses is refused.
    """
    body = expression.strip()
    if body.startswith("${{") and body.endswith("}}"):
        body = body[3:-2].strip()
    python, position = "", 0
    while position < len(body):
        token = TOKEN.match(body, position)
        if token is None:
            raise ValueError(f"cannot read {body[position:]!r} in {expression!r}")
        position = token.end()
        if token["text"]:
            python += repr(token["text"][1:-1])
        elif token["path"]:
            value: Any = github
            for key in token["path"].split("."):
                value = value.get(key) if isinstance(value, dict) else None
            python += repr(not value if token["negated"] else value)
        else:
            python += PYTHON[token["operator"]]
    return eval(python, {"__builtins__": {}})  # noqa: S307 - built above from literals and operators alone
