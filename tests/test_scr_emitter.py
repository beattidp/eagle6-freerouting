"""Unit tests for EAGLE v6.6.0 .scr emission, delta deduplication, and CLI route."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from eagle6_freerouting.brd_parser import parse_board
from eagle6_freerouting.cli import main
from eagle6_freerouting.scr_emitter import ScrEmitOptions, emit_scr
from eagle6_freerouting.ses_parser import SessionRoutes, SesVia, SesWire

SAMPLE_BRD_XML = """<?xml version="1.0" encoding="utf-8"?>
<eagle version="6.6.0">
<drawing>
<layers>
  <layer number="1" name="Top" active="yes" visible="yes"/>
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
    <library name="rcl">
      <packages>
        <package name="R0805">
          <smd name="1" x="-0.95" y="0" dx="1.3" dy="1.5" layer="1"/>
          <smd name="2" x="0.95" y="0" dx="1.3" dy="1.5" layer="1"/>
        </package>
        <package name="HDR2">
          <pad name="1" x="-1.27" y="0" drill="1.0" shape="square"/>
          <pad name="2" x="1.27" y="0" drill="1.0" shape="octagon"/>
        </package>
      </packages>
    </library>
  </libraries>
  <classes>
    <class number="0" name="default" width="0.254" drill="0.6">
      <clearance class="0" value="0.2032"/>
    </class>
  </classes>
  <designrules name="default">
    <param name="layerSetup" value="(1*16)"/>
    <param name="msWidth" value="10mil"/>
    <param name="msDrill" value="24mil"/>
    <param name="mdWireWire" value="8mil"/>
  </designrules>
  <elements>
    <element name="R1" library="rcl" package="R0805" value="10k" x="10" y="15" rot="R0"/>
    <element name="J1" library="rcl" package="HDR2" value="CONN" x="25" y="15" rot="MR90"/>
  </elements>
  <signals>
    <signal name="SIG_A" class="0">
      <contactref element="R1" pad="2"/>
      <contactref element="J1" pad="1"/>
      <wire x1="10.95" y1="15" x2="25" y2="13.73" width="0" layer="19" extent="1-16"/>
    </signal>
    <signal name="GND" class="0">
      <contactref element="R1" pad="1"/>
      <contactref element="J1" pad="2"/>
      <wire x1="9.05" y1="15" x2="9.05" y2="10" width="0.3" layer="1"/>
      <via x="9.05" y="10" extent="1-16" drill="0.6"/>
    </signal>
  </signals>
</board>
</drawing>
</eagle>
"""


def test_emit_scr_formatting_and_quoting() -> None:
    session = SessionRoutes(
        source_name="board.brd",
        wires=[
            SesWire("N$1", "Top", 1, 0.254, ((10.0, 20.0), (15.0, 20.0))),
            SesWire("+5V", "Bottom", 16, 0.508, ((5.0, 5.0), (8.0, 5.0), (8.0, 9.0))),
        ],
        vias=[
            SesVia("N$1", "Via_1108u_D600u_1_16", 15.0, 20.0, 0.6, 1.108, "1-16"),
        ],
    )
    res = emit_scr(session)
    assert res.emitted_wires == 2
    assert res.emitted_vias == 1
    assert "GRID MM;" in res.script_text
    assert "SET WIRE_BEND 2;" in res.script_text
    assert "CHANGE DRILL 0.6000;" in res.script_text
    assert "VIA 'N$1' 1.1080 round 1-16 (15.0000 20.0000);" in res.script_text
    assert "LAYER 1;\nCHANGE WIDTH 0.2540;\nWIRE 'N$1' (10.0000 20.0000) (15.0000 20.0000);" in res.script_text
    expected_l16 = (
        "LAYER 16;\nCHANGE WIDTH 0.5080;\nWIRE '+5V' (5.0000 5.0000) (8.0000 5.0000) (8.0000 9.0000);"
    )
    assert expected_l16 in res.script_text
    assert res.script_text.rstrip().endswith("RATSNEST;")
    assert "RIPUP;" not in res.script_text


def test_emit_scr_delta_deduplicates_existing_routes(tmp_path: Path) -> None:
    brd_file = tmp_path / "sample.brd"
    brd_file.write_text(SAMPLE_BRD_XML, encoding="utf-8")
    board = parse_board(brd_file)

    # GND already has wire (9.05, 15) -> (9.05, 10) width 0.3 on layer 1 and via at (9.05, 10).
    # Simulate a session containing that existing segment + a new extension + a new SIG_A wire.
    session = SessionRoutes(
        source_name="sample.brd",
        wires=[
            SesWire(
                "GND",
                "Top",
                1,
                0.3,
                ((9.05, 15.0), (9.05, 10.0), (12.0, 10.0)),
            ),
            SesWire("SIG_A", "Top", 1, 0.254, ((10.95, 15.0), (25.0, 13.73))),
        ],
        vias=[
            SesVia("GND", "Via_1108u_D600u_1_16", 9.05, 10.0, 0.6, 1.108, "1-16"),
            SesVia("SIG_A", "Via_1108u_D600u_1_16", 20.0, 14.0, 0.6, 1.108, "1-16"),
        ],
    )
    res = emit_scr(session, board=board, options=ScrEmitOptions(preserve_existing=True))
    assert res.skipped_existing_wires == 1
    assert res.skipped_existing_vias == 1
    assert res.emitted_wires == 2  # new GND extension + new SIG_A wire
    assert res.emitted_vias == 1  # only SIG_A via
    assert "CHANGE WIDTH 0.3000;\nWIRE 'GND' (9.0500 10.0000) (12.0000 10.0000);" in res.script_text
    assert "(9.0500 15.0000)" not in res.script_text


def test_emit_scr_ripup_all_includes_ripup_command() -> None:
    session = SessionRoutes(
        source_name="sample.brd",
        wires=[SesWire("SIG_A", "Top", 1, 0.254, ((0.0, 0.0), (5.0, 0.0)))],
    )
    res = emit_scr(session, options=ScrEmitOptions(preserve_existing=False, ripup_all=True))
    assert "\nRIPUP;\n" in res.script_text


def test_emit_scr_clamps_necked_down_widths_to_dru_min(tmp_path: Path) -> None:
    """Regression test: FreeRouting neck-down traces below msWidth must be clamped."""
    brd_file = tmp_path / "sample.brd"
    brd_file.write_text(SAMPLE_BRD_XML, encoding="utf-8")
    board = parse_board(brd_file)  # msWidth = 10mil = 0.254mm

    session = SessionRoutes(
        source_name="sample.brd",
        wires=[SesWire("SIG_A", "Top", 1, 0.115, ((0.0, 0.0), (5.0, 0.0)))],
    )
    res = emit_scr(session, board=board, options=ScrEmitOptions(clamp_min_width=True))
    assert "CHANGE WIDTH 0.2540;\nWIRE 'SIG_A' (0.0000 0.0000) (5.0000 0.0000);" in res.script_text


def test_cli_ses_to_scr_maps_custom_4layer_names_from_brd(tmp_path: Path) -> None:
    """Regression test: ses-to-scr --brd must resolve custom inner layer names (Gnd/Supply)."""
    brd_4l = SAMPLE_BRD_XML.replace(
        '<layer number="16" name="Bottom" active="yes" visible="yes"/>',
        '<layer number="2" name="Gnd" active="yes" visible="yes"/>\n'
        '  <layer number="3" name="Supply" active="yes" visible="yes"/>\n'
        '  <layer number="16" name="Bottom" active="yes" visible="yes"/>',
    ).replace('value="(1*16)"', 'value="(1+2*3+16)"')
    brd_file = tmp_path / "four_layer.brd"
    brd_file.write_text(brd_4l, encoding="utf-8")

    ses_file = tmp_path / "four_layer.ses"
    ses_file.write_text(
        '(session "four_layer"\n'
        "  (routes\n"
        "    (resolution mm 100000)\n"
        "    (network_out\n"
        '      (net "SIG_A"\n'
        "        (wire (path Gnd 25400 100000 100000 500000 100000))\n"
        "        (wire (path Supply 25400 500000 100000 500000 500000))\n"
        "      )\n"
        "    )\n"
        "  )\n"
        ")\n",
        encoding="utf-8",
    )
    out_scr = tmp_path / "four_layer.scr"
    rc = main(["ses-to-scr", str(ses_file), "-o", str(out_scr), "--brd", str(brd_file)])
    assert rc == 0
    text = out_scr.read_text(encoding="utf-8")
    assert "LAYER 2;\nCHANGE WIDTH 0.2540;\nWIRE 'SIG_A' (" in text
    assert "LAYER 3;\nWIRE 'SIG_A' (" in text
    assert text.count("CHANGE WIDTH 0.2540;") == 1


def test_cli_default_per_board_output_folder(tmp_path: Path) -> None:
    """Omitting -o writes .scr, .dsn, .ses, and _report.json into <board_dir>/freerouting/."""
    if not shutil.which("freerouting-cli"):
        pytest.skip("freerouting-cli not available")

    brd_file = tmp_path / "default_out.brd"
    brd_file.write_text(SAMPLE_BRD_XML, encoding="utf-8")

    rc = main(["route", str(brd_file), "--max-passes", "5", "--no-keepouts", "--json"])
    assert rc == 0
    out_dir = tmp_path / "freerouting"
    assert (out_dir / "default_out_routed.scr").is_file()
    assert (out_dir / "default_out.dsn").is_file()
    assert (out_dir / "default_out.ses").is_file()
    assert (out_dir / "default_out_report.json").is_file()


def test_cli_end_to_end_route_synthetic_board(tmp_path: Path) -> None:
    """Exercise the full CLI `route` subcommand end-to-end with freerouting-cli."""
    if not shutil.which("freerouting-cli"):
        pytest.skip("freerouting-cli not available")

    brd_file = tmp_path / "cli_smoke.brd"
    brd_file.write_text(SAMPLE_BRD_XML, encoding="utf-8")
    out_scr = tmp_path / "routed.scr"
    artifacts_dir = tmp_path / "artifacts"

    rc = main(
        [
            "route",
            str(brd_file),
            "-o",
            str(out_scr),
            "--max-passes",
            "5",
            "--no-keepouts",
            "--keep-artifacts",
            str(artifacts_dir),
            "--json",
        ]
    )
    assert rc == 0
    assert out_scr.is_file()
    assert (artifacts_dir / "cli_smoke.dsn").is_file()
    assert (artifacts_dir / "cli_smoke.ses").is_file()
    text = out_scr.read_text(encoding="utf-8")
    assert "GRID MM;" in text
    assert "WIRE 'SIG_A'" in text
    assert "RATSNEST;" in text
