"""Static sanity tests for the optional CadSoft EAGLE v6.6.0 GUI ULP."""

from __future__ import annotations

from pathlib import Path

ULP_PATH = Path(__file__).resolve().parent.parent / "ulp" / "freerouting_bridge.ulp"


def test_ulp_exists_and_has_required_eagle6_directives() -> None:
    assert ULP_PATH.is_file()
    text = ULP_PATH.read_text(encoding="utf-8")
    assert "#usage " in text
    assert "#require 6.0000" in text
    assert "board(B)" in text
    assert "dlgDialog(" in text
    assert 'exit("SCRIPT \'" + scrPath + "\';");' in text
    # Must never hardcode a developer's personal home directory.
    assert "/home/beattidp" not in text
    assert 'getenv("HOME")' in text


def test_ulp_has_balanced_braces() -> None:
    text = ULP_PATH.read_text(encoding="utf-8")
    # Strip line comments before counting braces.
    lines = [ln.split("//", 1)[0] for ln in text.splitlines()]
    body = "\n".join(lines)
    assert body.count("{") == body.count("}")
    assert body.count("(") == body.count(")")
