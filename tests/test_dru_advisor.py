"""Unit tests for the automated DRU advisor (suggest-dru)."""

from __future__ import annotations

from pathlib import Path

import pytest

from eagle6_freerouting.brd_parser import parse_board, parse_dru_file
from eagle6_freerouting.cli import main
from eagle6_freerouting.dru_advisor import analyze_board_for_dru

BGA_075_BRD_XML = """<?xml version="1.0" encoding="utf-8"?>
<eagle version="6.6.0">
<drawing>
<layers>
  <layer number="1" name="Top" active="yes" visible="yes"/>
  <layer number="2" name="Gnd" active="yes" visible="yes"/>
  <layer number="3" name="Supply" active="yes" visible="yes"/>
  <layer number="16" name="Bottom" active="yes" visible="yes"/>
  <layer number="20" name="Dimension" active="yes" visible="yes"/>
</layers>
<board>
  <plain>
    <wire x1="0" y1="0" x2="40" y2="0" width="0" layer="20"/>
    <wire x1="40" y1="0" x2="40" y2="30" width="0" layer="20"/>
    <wire x1="40" y1="30" x2="0" y2="30" width="0" layer="20"/>
    <wire x1="0" y1="30" x2="0" y2="0" width="0" layer="20"/>
  </plain>
  <libraries>
    <library name="mem">
      <packages>
        <package name="BGA16_075">
          <smd name="A1" x="0.00" y="0.00" dx="0.45" dy="0.45" layer="1"/>
          <smd name="A2" x="0.75" y="0.00" dx="0.45" dy="0.45" layer="1"/>
          <smd name="A3" x="1.50" y="0.00" dx="0.45" dy="0.45" layer="1"/>
          <smd name="A4" x="2.25" y="0.00" dx="0.45" dy="0.45" layer="1"/>
          <smd name="B1" x="0.00" y="0.75" dx="0.45" dy="0.45" layer="1"/>
          <smd name="B2" x="0.75" y="0.75" dx="0.45" dy="0.45" layer="1"/>
          <smd name="B3" x="1.50" y="0.75" dx="0.45" dy="0.45" layer="1"/>
          <smd name="B4" x="2.25" y="0.75" dx="0.45" dy="0.45" layer="1"/>
          <smd name="C1" x="0.00" y="1.50" dx="0.45" dy="0.45" layer="1"/>
          <smd name="C2" x="0.75" y="1.50" dx="0.45" dy="0.45" layer="1"/>
          <smd name="C3" x="1.50" y="1.50" dx="0.45" dy="0.45" layer="1"/>
          <smd name="C4" x="2.25" y="1.50" dx="0.45" dy="0.45" layer="1"/>
          <smd name="D1" x="0.00" y="2.25" dx="0.45" dy="0.45" layer="1"/>
          <smd name="D2" x="0.75" y="2.25" dx="0.45" dy="0.45" layer="1"/>
          <smd name="D3" x="1.50" y="2.25" dx="0.45" dy="0.45" layer="1"/>
          <smd name="D4" x="2.25" y="2.25" dx="0.45" dy="0.45" layer="1"/>
        </package>
      </packages>
    </library>
  </libraries>
  <designrules name="default">
    <param name="layerSetup" value="(1+2*3+16)"/>
  </designrules>
  <elements>
    <element name="U1" library="mem" package="BGA16_075" value="RAM" x="20" y="15" rot="R0"/>
  </elements>
  <signals/>
</board>
</drawing>
</eagle>
"""


def test_suggest_dru_for_075mm_bga_selects_4mil_and_no_hash_comments(tmp_path: Path) -> None:
    brd_file = tmp_path / "bga.brd"
    brd_file.write_text(BGA_075_BRD_XML, encoding="utf-8")
    board = parse_board(brd_file)

    rec = analyze_board_for_dru(board)
    assert rec.tier.name == "advanced-4mil"
    assert rec.bga_packages == ["BGA16_075"]
    assert rec.dogbone_fits is True
    assert rec.min_pad_gap_mm == pytest.approx(0.30, abs=1e-4)
    assert rec.min_bga_diag_gap_mm == pytest.approx(0.75 * (2**0.5) - 0.45, abs=1e-3)

    # Strict CadSoft EAGLE v6.6.0 .dru invariant: zero '#' comment lines.
    lines = rec.recommended_dru_text.splitlines()
    assert lines[0].startswith("description[en] = <b>")
    assert not any(line.lstrip().startswith("#") for line in lines)

    # Round-trip parse through parse_dru_file.
    dru_path = tmp_path / "out.dru"
    dru_path.write_text(rec.recommended_dru_text, encoding="utf-8")
    parsed = parse_dru_file(dru_path)
    assert parsed.layer_setup == "(1+2*3+16)"
    assert parsed.min_width_mm == pytest.approx(0.10)
    assert parsed.min_drill_mm == pytest.approx(0.20)
    assert parsed.md_wire_wire_mm == pytest.approx(0.09)


def test_cli_suggest_dru_writes_default_location(tmp_path: Path) -> None:
    brd_file = tmp_path / "bga_cli.brd"
    brd_file.write_text(BGA_075_BRD_XML, encoding="utf-8")
    rc = main(["suggest-dru", str(brd_file), "--json"])
    assert rc == 0
    out_dru = tmp_path / "freerouting" / "bga_cli_suggested.dru"
    assert out_dru.is_file()
    assert out_dru.read_text(encoding="utf-8").startswith("description[en] = ")


def test_suggest_dru_on_real_6mb_board_if_present() -> None:
    real_brd = Path.home() / "hdw" / "Anz-memonly-adp-6MB" / "Anz-memonly-adp.brd"
    if not real_brd.is_file():
        pytest.skip("Anz-memonly-adp-6MB benchmark board not present")
    rec = analyze_board_for_dru(parse_board(real_brd))
    assert rec.tier.name == "advanced-4mil"
    assert rec.dogbone_fits is True
    assert "TFBGA48-0.75-9X11MM" in rec.bga_packages


def test_suggest_dru_rotated_ssop16_selects_standard_6mil(tmp_path: Path) -> None:
    """Regression test: R90-rotated SSOP-16 pads must swap dx/dy so pad gap is 0.33mm, not 0.0mm."""
    ssop_xml = BGA_075_BRD_XML.replace(
        """        <package name="BGA16_075">
          <smd name="A1" x="0.00" y="0.00" dx="0.45" dy="0.45" layer="1"/>
          <smd name="A2" x="0.75" y="0.00" dx="0.45" dy="0.45" layer="1"/>
          <smd name="A3" x="1.50" y="0.00" dx="0.45" dy="0.45" layer="1"/>
          <smd name="A4" x="2.25" y="0.00" dx="0.45" dy="0.45" layer="1"/>
          <smd name="B1" x="0.00" y="0.75" dx="0.45" dy="0.45" layer="1"/>
          <smd name="B2" x="0.75" y="0.75" dx="0.45" dy="0.45" layer="1"/>
          <smd name="B3" x="1.50" y="0.75" dx="0.45" dy="0.45" layer="1"/>
          <smd name="B4" x="2.25" y="0.75" dx="0.45" dy="0.45" layer="1"/>
          <smd name="C1" x="0.00" y="1.50" dx="0.45" dy="0.45" layer="1"/>
          <smd name="C2" x="0.75" y="1.50" dx="0.45" dy="0.45" layer="1"/>
          <smd name="C3" x="1.50" y="1.50" dx="0.45" dy="0.45" layer="1"/>
          <smd name="C4" x="2.25" y="1.50" dx="0.45" dy="0.45" layer="1"/>
          <smd name="D1" x="0.00" y="2.25" dx="0.45" dy="0.45" layer="1"/>
          <smd name="D2" x="0.75" y="2.25" dx="0.45" dy="0.45" layer="1"/>
          <smd name="D3" x="1.50" y="2.25" dx="0.45" dy="0.45" layer="1"/>
          <smd name="D4" x="2.25" y="2.25" dx="0.45" dy="0.45" layer="1"/>
        </package>""",
        """        <package name="SSOP-16">
          <smd name="1" x="-2.2225" y="-2.8702" dx="1.016" dy="0.3048" layer="1" rot="R90"/>
          <smd name="2" x="-1.5875" y="-2.8702" dx="1.016" dy="0.3048" layer="1" rot="R90"/>
          <smd name="3" x="-0.9525" y="-2.8702" dx="1.016" dy="0.3048" layer="1" rot="R90"/>
          <smd name="4" x="-0.3175" y="-2.8702" dx="1.016" dy="0.3048" layer="1" rot="R90"/>
        </package>""",
    ).replace('package="BGA16_075"', 'package="SSOP-16"').replace("(1+2*3+16)", "(1*16)")
    brd_file = tmp_path / "ssop16.brd"
    brd_file.write_text(ssop_xml, encoding="utf-8")

    rec = analyze_board_for_dru(parse_board(brd_file))
    assert rec.tier.name == "standard-6mil"
    assert rec.tier.trace_mm == pytest.approx(0.1524)
    assert rec.tier.via_drill_mm == pytest.approx(0.254)
    assert rec.min_pad_gap_mm == pytest.approx(0.635 - 0.3048, abs=1e-4)
    assert rec.limiting_package == "SSOP-16"
