"""Unit tests for the read-only EAGLE v6 .brd and .dru parser."""

from __future__ import annotations

from pathlib import Path

import pytest

from eagle6_freerouting.brd_parser import (
    LegacyBinaryFormatError,
    parse_board,
    parse_dru_file,
    parse_eagle_length_mm,
)

MINIMAL_BRD_XML = """<?xml version="1.0" encoding="utf-8"?>
<eagle version="6.6.0">
<drawing>
<layers>
  <layer number="1" name="Top" active="yes" visible="yes"/>
  <layer number="16" name="Bottom" active="yes" visible="yes"/>
  <layer number="20" name="Dimension" active="yes" visible="yes"/>
</layers>
<board>
  <plain>
    <wire x1="0" y1="0" x2="50" y2="0" width="0" layer="20"/>
    <wire x1="50" y1="0" x2="50" y2="30" width="0" layer="20"/>
    <wire x1="50" y1="30" x2="0" y2="30" width="0" layer="20"/>
    <wire x1="0" y1="30" x2="0" y2="0" width="0" layer="20"/>
    <hole x="5" y="5" drill="3.2"/>
    <rectangle x1="10" y1="10" x2="15" y2="15" layer="41"/>
  </plain>
  <libraries>
    <library name="rcl">
      <packages>
        <package name="R0805">
          <smd name="1" x="-0.95" y="0" dx="1.3" dy="1.5" layer="1"/>
          <smd name="2" x="0.95" y="0" dx="1.3" dy="1.5" layer="1"/>
        </package>
      </packages>
    </library>
  </libraries>
  <classes>
    <class number="0" name="default" width="0.254" drill="0.6">
      <clearance class="0" value="0.2032"/>
    </class>
    <class number="1" name="power" width="0.508" drill="0.8">
      <clearance class="1" value="0.3048"/>
    </class>
  </classes>
  <designrules name="custom">
    <param name="layerSetup" value="(1*16)"/>
    <param name="msWidth" value="8mil"/>
    <param name="msDrill" value="16mil"/>
    <param name="mdWireWire" value="6mil"/>
  </designrules>
  <elements>
    <element name="R1" library="rcl" package="R0805" value="10k" x="20" y="15" rot="R0"/>
    <element name="R2" library="rcl" package="R0805" value="10k" x="30" y="15" rot="MR90"/>
  </elements>
  <signals>
    <signal name="N$1" class="0">
      <contactref element="R1" pad="2"/>
      <contactref element="R2" pad="1"/>
      <wire x1="20.95" y1="15" x2="30" y2="14.05" width="0" layer="19" extent="1-16"/>
    </signal>
    <signal name="VCC" class="1">
      <contactref element="R1" pad="1"/>
      <wire x1="19.05" y1="15" x2="15" y2="15" width="0.508" layer="1"/>
      <via x="15" y="15" extent="1-16" drill="0.8"/>
    </signal>
  </signals>
</board>
</drawing>
</eagle>
"""


def test_parse_eagle_length_mm() -> None:
    assert parse_eagle_length_mm("10mil") == pytest.approx(0.254)
    assert parse_eagle_length_mm("0.5mm") == pytest.approx(0.5)
    assert parse_eagle_length_mm("1inch") == pytest.approx(25.4)
    assert parse_eagle_length_mm("200mic") == pytest.approx(0.2)
    assert parse_eagle_length_mm("1.25") == pytest.approx(1.25)


def test_parse_minimal_board(tmp_path: Path) -> None:
    brd_file = tmp_path / "sample.brd"
    brd_file.write_text(MINIMAL_BRD_XML, encoding="utf-8")

    board = parse_board(brd_file)
    assert board.eagle_version == "6.6.0"
    assert len(board.plain_wires) == 4
    assert len(board.plain_holes) == 1
    assert board.plain_holes[0].drill_mm == pytest.approx(3.2)
    assert len(board.plain_rectangles) == 1

    assert board.design_rules.name == "custom"
    assert board.design_rules.min_width_mm == pytest.approx(8 * 0.0254)
    assert board.design_rules.min_drill_mm == pytest.approx(16 * 0.0254)
    assert board.design_rules.md_wire_wire_mm == pytest.approx(6 * 0.0254)

    assert board.classes[1].name == "power"
    assert board.classes[1].default_clearance_mm == pytest.approx(0.3048)

    assert board.elements["R2"].is_mirrored is True
    assert board.elements["R2"].side == "back"
    assert board.elements["R2"].angle_deg == pytest.approx(90.0)

    assert board.signals["N$1"].wires[0].is_airwire is True
    assert board.signals["VCC"].wires[0].is_airwire is False
    assert len(board.signals["VCC"].vias) == 1


def test_external_dru_override(tmp_path: Path) -> None:
    brd_file = tmp_path / "sample.brd"
    brd_file.write_text(MINIMAL_BRD_XML, encoding="utf-8")
    dru_file = tmp_path / "tight.dru"
    dru_file.write_text("msWidth = 5mil\nmdWireWire = 5mil\n", encoding="utf-8")

    board = parse_board(brd_file, dru_path=dru_file)
    assert board.design_rules.min_width_mm == pytest.approx(5 * 0.0254)
    assert board.design_rules.md_wire_wire_mm == pytest.approx(5 * 0.0254)

    standalone = parse_dru_file(dru_file)
    assert standalone.min_width_mm == pytest.approx(5 * 0.0254)


def test_reject_legacy_binary_board(tmp_path: Path) -> None:
    bin_file = tmp_path / "legacy.brd"
    bin_file.write_bytes(b"\x10\x00\x00\x00legacy binary eagle v5")
    with pytest.raises(LegacyBinaryFormatError):
        parse_board(bin_file)


def test_parse_real_benchmark_board_if_present() -> None:
    real_brd = Path.home() / "hdw" / "Anz-front-panel" / "Anz-front-panel.brd"
    if not real_brd.is_file():
        pytest.skip("Benchmark board not present on this workstation")
    board = parse_board(real_brd)
    assert board.eagle_version.startswith("6.")
    assert len(board.elements) > 0
    assert len(board.signals) > 0
    airwires = sum(1 for s in board.signals.values() for w in s.wires if w.is_airwire)
    assert airwires == 2
