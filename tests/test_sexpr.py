"""Unit tests for Specctra S-expression tokenizer, parser, and formatter."""

from __future__ import annotations

import pytest

from eagle6_freerouting.sexpr import (
    QuotedString,
    SExprParseError,
    find_child,
    find_children,
    format_sexpr,
    parse_sexpr,
    quote_token,
    tokenize,
)


def test_tokenize_basic_and_quoted_strings() -> None:
    text = '(pcb "board name.dsn" (net "N$1" (pins R1-1 U1-2)))'
    tokens = tokenize(text)
    assert tokens == [
        "(",
        "pcb",
        "board name.dsn",
        "(",
        "net",
        "N$1",
        "(",
        "pins",
        "R1-1",
        "U1-2",
        ")",
        ")",
        ")",
    ]


def test_tokenize_skips_comments() -> None:
    text = """
    # Header comment
    (session "test.ses"
      # Inline comment
      (routes (resolution um 10))
    )
    """
    ast = parse_sexpr(text)
    assert ast[0] == "session"
    assert ast[1] == "test.ses"
    routes = find_child(ast, "routes")
    assert routes is not None
    assert find_child(routes, "resolution") == ["resolution", "um", "10"]


def test_parse_sexpr_errors() -> None:
    with pytest.raises(SExprParseError):
        parse_sexpr("")
    with pytest.raises(SExprParseError):
        parse_sexpr("(pcb (unclosed)")
    with pytest.raises(SExprParseError):
        parse_sexpr("(pcb))")
    with pytest.raises(SExprParseError):
        parse_sexpr('(pcb "unterminated)')
    with pytest.raises(SExprParseError):
        parse_sexpr("bare_atom")


def test_parse_sexpr_deeply_nested_iterative() -> None:
    # Deeply nested tree beyond Python's typical recursion limit.
    depth = 1500
    text = "(" * depth + "leaf" + ")" * depth
    ast = parse_sexpr(text)
    curr = ast
    for _ in range(depth - 1):
        assert isinstance(curr, list) and len(curr) == 1
        curr = curr[0]
    assert curr == ["leaf"]


def test_format_and_roundtrip() -> None:
    tree = [
        "pcb",
        QuotedString("my board.dsn"),
        ["resolution", "um", 10],
        [
            "network",
            ["net", QuotedString("+5V"), ["pins", "U1-1", "C1-1"]],
            ["net", QuotedString("N$1"), ["pins", "R1-2", "U1-3"]],
        ],
    ]
    rendered = format_sexpr(tree)
    parsed = parse_sexpr(rendered)
    assert parsed[0] == "pcb"
    assert parsed[1] == "my board.dsn"
    net_section = find_child(parsed, "network")
    assert net_section is not None
    nets = find_children(net_section, "net")
    assert [n[1] for n in nets] == ["+5V", "N$1"]


def test_quote_token_replaces_embedded_double_quotes() -> None:
    assert quote_token(QuotedString('A"B')) == "\"A'B\""
    assert quote_token("simple") == "simple"
    assert quote_token("has space") == '"has space"'
