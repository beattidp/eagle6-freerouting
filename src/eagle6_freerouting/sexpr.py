"""Iterative Specctra S-expression tokenizer, parser, and formatter.

Specctra DSN (``.dsn``) and Session (``.ses``) files are Lisp-like S-expression
trees. Large PCB designs can contain tens of thousands of tokens, so both
parsing and formatting are implemented cleanly without deep recursion risks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias

SExprAtom: TypeAlias = str
SExprNode: TypeAlias = "SExprAtom | SExprList"
SExprList: TypeAlias = list[SExprNode]

# Characters that require double-quoting inside Specctra tokens.
_SPECIAL_CHARS = frozenset(' \t\r\n()"\'')


@dataclass(frozen=True)
class QuotedString:
    """Wrapper indicating a token should always be emitted in double quotes.

    Used during DSN serialization for identifiers that may contain spaces,
    punctuation, or EAGLE special characters (e.g., ``N$1``, ``+5V``, ``/RST``).
    """

    value: str


@dataclass(frozen=True)
class RawToken:
    """Wrapper for pre-formatted Specctra tokens emitted verbatim (e.g. ``"R1"-"1"``)."""

    value: str


class SExprParseError(ValueError):
    """Raised when a Specctra S-expression stream has invalid syntax."""


def needs_quoting(token: str) -> bool:
    """Return True if *token* must be double-quoted in Specctra DSN/SES syntax."""
    if not token:
        return True
    return any(ch in _SPECIAL_CHARS for ch in token)


def quote_token(token: str | QuotedString | RawToken) -> str:
    """Format an atom for Specctra output, quoting when required.

    Specctra parsers declare ``(string_quote ")`` and do not universally support
    backslash escapes inside strings; embedded double quotes are replaced with
    single quotes to preserve token boundaries safely.
    """
    if isinstance(token, RawToken):
        return token.value
    if isinstance(token, QuotedString):
        safe = token.value.replace('"', "'")
        return f'"{safe}"'
    if needs_quoting(token):
        safe = token.replace('"', "'")
        return f'"{safe}"'
    return token


def tokenize(text: str, string_quote: str = '"') -> list[str]:
    """Tokenize a Specctra S-expression string into parens and string atoms.

    Quoted strings are returned with their surrounding quotes stripped.
    Specctra ``#`` line comments outside quoted strings are skipped.
    """
    tokens: list[str] = []
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]

        # Skip whitespace.
        if ch in " \t\r\n":
            i += 1
            continue

        # Skip Specctra line comments starting with '#'.
        if ch == "#":
            newline = text.find("\n", i)
            i = n if newline == -1 else newline + 1
            continue

        if ch == "(" or ch == ")":
            tokens.append(ch)
            i += 1
            continue

        # Quoted string token.
        if ch == string_quote:
            end = text.find(string_quote, i + 1)
            if end == -1:
                raise SExprParseError(f"Unterminated quoted string starting at offset {i}")
            tokens.append(text[i + 1 : end])
            i = end + 1
            continue

        # Bare atom: read until whitespace or delimiter.
        start = i
        while i < n and text[i] not in " \t\r\n()":
            i += 1
        tokens.append(text[start:i])

    return tokens


def parse_sexpr(text: str, string_quote: str = '"') -> SExprList:
    """Parse a complete Specctra S-expression document into nested Python lists.

    Uses an explicit stack (iterative) so arbitrarily large ``.ses`` or ``.dsn``
    files cannot hit Python's recursion limit.

    Args:
        text: Full S-expression source text.
        string_quote: Character used to delimit quoted strings (default ``"``).

    Returns:
        The root S-expression list (e.g., ``["pcb", "board.dsn", ...]`` or
        ``["session", "board.ses", ...]``).

    Raises:
        SExprParseError: If the input is empty, has unbalanced parentheses, or
            contains trailing top-level tokens.
    """
    tokens = tokenize(text, string_quote=string_quote)
    if not tokens:
        raise SExprParseError("Empty S-expression input")

    stack: list[SExprList] = []
    roots: list[SExprNode] = []

    for idx, tok in enumerate(tokens):
        if tok == "(":
            new_list: SExprList = []
            if stack:
                stack[-1].append(new_list)
            else:
                roots.append(new_list)
            stack.append(new_list)
        elif tok == ")":
            if not stack:
                raise SExprParseError(f"Unexpected closing ')' at token index {idx}")
            stack.pop()
        else:
            if not stack:
                raise SExprParseError(f"Unexpected bare atom '{tok}' outside root list")
            stack[-1].append(tok)

    if stack:
        raise SExprParseError(f"Unclosed '(' ({len(stack)} list(s) still open at EOF)")

    if len(roots) != 1 or not isinstance(roots[0], list):
        raise SExprParseError(f"Expected a single root S-expression list, found {len(roots)}")

    return roots[0]


def find_children(node: SExprList, tag: str) -> list[SExprList]:
    """Return all direct child S-expression lists whose first element equals *tag*."""
    return [
        child
        for child in node[1:]
        if isinstance(child, list) and child and child[0] == tag
    ]


def find_child(node: SExprList, tag: str) -> SExprList | None:
    """Return the first direct child S-expression list with head *tag*, or None."""
    for child in node[1:]:
        if isinstance(child, list) and child and child[0] == tag:
            return child
    return None


def _is_flat_list(node: list[object]) -> bool:
    """Return True if *node* contains no nested lists."""
    return all(not isinstance(item, list) for item in node)


def format_sexpr(
    node: list[object],
    indent: int = 0,
    indent_step: int = 2,
    max_inline_atoms: int = 12,
) -> str:
    """Serialize a nested list structure into readable Specctra S-expression text.

    Flat lists with up to *max_inline_atoms* elements (or flat coordinate paths)
    are formatted on a single line; deeper structures are indented cleanly.
    """
    prefix = " " * indent
    if not node:
        return f"{prefix}()"

    if _is_flat_list(node) and len(node) <= max_inline_atoms:
        parts = [
            quote_token(item) if isinstance(item, (str, QuotedString, RawToken)) else str(item)
            for item in node
        ]
        return f"{prefix}({' '.join(parts)})"

    # Format head + leading scalar arguments on the opening line, then nested
    # children indented on subsequent lines.
    head_parts: list[str] = []
    idx = 0
    while idx < len(node) and not isinstance(node[idx], list):
        item = node[idx]
        head_parts.append(
            quote_token(item) if isinstance(item, (str, QuotedString, RawToken)) else str(item)
        )
        idx += 1

    # If all elements are scalars (e.g. a long polyline path), keep on one line
    # to avoid splitting coordinate pairs across lines.
    if idx == len(node):
        return f"{prefix}({' '.join(head_parts)})"

    lines = [f"{prefix}({' '.join(head_parts)}"]
    child_indent = indent + indent_step
    for child in node[idx:]:
        if isinstance(child, list):
            lines.append(
                format_sexpr(
                    child,
                    indent=child_indent,
                    indent_step=indent_step,
                    max_inline_atoms=max_inline_atoms,
                )
            )
        else:
            tok = (
                quote_token(child)
                if isinstance(child, (str, QuotedString, RawToken))
                else str(child)
            )
            lines.append(f"{' ' * child_indent}{tok}")
    lines.append(f"{prefix})")
    return "\n".join(lines)
