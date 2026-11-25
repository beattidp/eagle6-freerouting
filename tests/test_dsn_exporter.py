"""Unit and smoke tests for the EAGLE v6 -> Specctra DSN exporter."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from eagle6_freerouting.brd_parser import parse_board
from eagle6_freerouting.dsn_exporter import DsnExportOptions, export_dsn
from eagle6_freerouting.sexpr import find_child, find_children, parse_sexpr

SAMPLE_BRD_XML = """<?xml version="1.0" encoding="utf-8"?>
<eagle version="6.6.0">
<drawing>
<layers>
  <layer number="1" name="Top" active="yes" visible="yes"/>
  <layer number="16" name="Bottom" active="yes" visible="yes"/>
  <layer number="20" name="Dimension" active="yes" visible="yes"/>
  <layer number="41" name="tRestrict" active="yes" visible="yes"/>
  <layer number="43" name="vRestrict" active="yes" visible="yes"/>
</layers>
<board>
  <plain>
    <wire x1="0" y1="0" x2="40" y2="0" width="0" layer="20"/>
    <wire x1="40" y1="0" x2="40" y2="30" width="0" layer="20"/>
    <wire x1="40" y1="30" x2="0" y2="30" width="0" layer="20"/>
    <wire x1="0" y1="30" x2="0" y2="0" width="0" layer="20"/>
    <hole x="4" y="4" drill="3.2"/>
    <rectangle x1="15" y1="20" x2="20" y2="25" layer="41"/>
    <rectangle x1="22" y1="20" x2="25" y2="25" layer="43"/>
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
    <param name="mdCopperDimension" value="40mil"/>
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


def test_export_dsn_structure_and_sections(tmp_path: Path) -> None:
    brd_file = tmp_path / "test.brd"
    brd_file.write_text(SAMPLE_BRD_XML, encoding="utf-8")
    board = parse_board(brd_file)

    result = export_dsn(board)
    assert result.warnings == []
    assert result.layer_num_to_name == {1: "Top", 16: "Bottom"}
    assert len(result.via_padstacks) >= 1

    ast = parse_sexpr(result.dsn_text)
    assert ast[0] == "PCB"
    assert find_child(ast, "resolution") == ["resolution", "mm", "100000"]
    assert find_child(ast, "unit") == ["unit", "mm"]

    structure = find_child(ast, "structure")
    assert structure is not None
    layers = find_children(structure, "layer")
    assert [lyr[1] for lyr in layers] == ["Top", "Bottom"]
    assert find_child(structure, "boundary") is not None
    assert len(find_children(structure, "wire_keepout")) == 1
    assert len(find_children(structure, "via_keepout")) == 1
    assert len(find_children(structure, "keepout")) == 1  # mechanical hole

    placement = find_child(ast, "placement")
    assert placement is not None
    assert find_child(placement, "place_control") == [
        "place_control",
        ["flip_style", "rotate_first"],
    ]

    network = find_child(ast, "network")
    assert network is not None
    nets = find_children(network, "net")
    assert {n[1] for n in nets} == {"SIG_A", "GND"}

    wiring = find_child(ast, "wiring")
    assert wiring is not None
    # Existing copper wire + via protected; airwire excluded.
    assert len(find_children(wiring, "wire")) == 1
    assert len(find_children(wiring, "via")) == 1


def test_export_dsn_ripup_all_omits_existing_wiring(tmp_path: Path) -> None:
    brd_file = tmp_path / "test.brd"
    brd_file.write_text(SAMPLE_BRD_XML, encoding="utf-8")
    board = parse_board(brd_file)

    result = export_dsn(board, DsnExportOptions(preserve_existing=False))
    ast = parse_sexpr(result.dsn_text)
    wiring = find_child(ast, "wiring")
    assert wiring == ["wiring"]


def test_export_dsn_round_bga_smd_and_snap_angle(tmp_path: Path) -> None:
    """Regression test: roundness=100 BGA SMDs export as (circle) and DSN sets 45-deg snap."""
    bga_xml = SAMPLE_BRD_XML.replace(
        '<smd name="1" x="-0.95" y="0" dx="1.3" dy="1.5" layer="1"/>',
        '<smd name="1" x="-0.95" y="0" dx="0.45" dy="0.45" layer="1" roundness="100"/>',
    ).replace(
        '<smd name="2" x="0.95" y="0" dx="1.3" dy="1.5" layer="1"/>',
        '<smd name="2" x="0.95" y="0" dx="1.2" dy="0.6" layer="1" roundness="100"/>',
    )
    brd_file = tmp_path / "bga_round.brd"
    brd_file.write_text(bga_xml, encoding="utf-8")
    res = export_dsn(parse_board(brd_file))

    ast = parse_sexpr(res.dsn_text)
    structure = find_child(ast, "structure")
    assert structure is not None
    assert find_child(structure, "snap_angle") == ["snap_angle", "fortyfive_degree"]

    lib = find_child(ast, "library")
    assert lib is not None
    padstacks = {ps[1]: ps for ps in find_children(lib, "padstack")}
    assert "SmdCirc_Top_450u" in padstacks
    circ_shape = find_child(padstacks["SmdCirc_Top_450u"], "shape")
    assert circ_shape == ["shape", ["circle", "Top", "0.45"]]

    assert "SmdOval_Top_1200x600u" in padstacks
    oval_shape = find_child(padstacks["SmdOval_Top_1200x600u"], "shape")
    assert oval_shape == ["shape", ["path", "Top", "0.6", "-0.3", "0", "0.3", "0"]]


def test_export_dsn_auto_detects_inner_power_planes(tmp_path: Path) -> None:
    """Dedicated single-net inner copper pours must export as (type power) + (plane)."""
    brd_4l = (
        SAMPLE_BRD_XML.replace(
            '<layer number="16" name="Bottom" active="yes" visible="yes"/>',
            '<layer number="2" name="Gnd" active="yes" visible="yes"/>\n'
            '  <layer number="3" name="Supply" active="yes" visible="yes"/>\n'
            '  <layer number="16" name="Bottom" active="yes" visible="yes"/>',
        )
        .replace('value="(1*16)"', 'value="(1+2*3+16)"')
        .replace(
            '<via x="9.05" y="10" extent="1-16" drill="0.6"/>',
            '<via x="9.05" y="10" extent="1-16" drill="0.6"/>\n'
            '      <polygon width="0.254" layer="2">\n'
            '        <vertex x="0" y="0"/>\n'
            '        <vertex x="40" y="0"/>\n'
            '        <vertex x="40" y="30"/>\n'
            '        <vertex x="0" y="30"/>\n'
            "      </polygon>",
        )
    )
    brd_file = tmp_path / "four_layer.brd"
    brd_file.write_text(brd_4l, encoding="utf-8")
    board = parse_board(brd_file)

    res = export_dsn(board)
    assert res.power_planes == {2: "GND"}

    ast = parse_sexpr(res.dsn_text)
    structure = find_child(ast, "structure")
    assert structure is not None
    layers = {lyr[1]: lyr for lyr in find_children(structure, "layer")}
    assert find_child(layers["Gnd"], "type") == ["type", "power"]
    assert find_child(layers["Gnd"], "use_net") == ["use_net", "GND"]
    assert find_child(layers["Supply"], "type") == ["type", "signal"]

    planes = find_children(structure, "plane")
    assert len(planes) == 1
    assert planes[0][1] == "GND"

    # Signal-layer override keeps Layer 2 as a signal layer.
    res_sig = export_dsn(board, DsnExportOptions(signal_layers=frozenset({2})))
    assert res_sig.power_planes == {}


def test_export_dsn_benchmark_4layer_detects_planes() -> None:
    """Verify Anz-memonly-adp.brd auto-detects Layer 2 (GND) and Layer 3 (VDD-3,3)."""
    real_brd = Path.home() / "hdw" / "Anz-memonly-adp" / "Anz-memonly-adp.brd"
    if not real_brd.is_file():
        pytest.skip("Anz-memonly-adp.brd not available")
    board = parse_board(real_brd)
    res = export_dsn(board)
    assert res.power_planes == {2: "GND", 3: "VDD-3,3"}


def test_export_dsn_benchmark_board_ast() -> None:
    """Verify Anz-front-panel.brd exports cleanly to a parseable Specctra DSN."""
    real_brd = Path.home() / "hdw" / "Anz-front-panel" / "Anz-front-panel.brd"
    if not real_brd.is_file():
        pytest.skip("Anz-front-panel.brd not available")

    board = parse_board(real_brd)
    result = export_dsn(board)
    assert result.warnings == []
    ast = parse_sexpr(result.dsn_text)
    assert ast[0] == "PCB"
    wiring = find_child(ast, "wiring")
    assert wiring is not None
    assert len(find_children(wiring, "wire")) > 0


def test_freerouting_cli_smoke_route_synthetic_board(tmp_path: Path) -> None:
    """Smoke-test exporting a synthetic board and routing it in freerouting-cli.

    Note: ``include_keepouts=False`` is used here because FreeRouting v2.5.0's
    GraalVM native binary has an upstream serialization bug on ``ObstacleArea``
    keepouts; full keepout routing is tested via the JVM ``.jar`` backend.
    """
    cli_bin = shutil.which("freerouting-cli")
    if not cli_bin:
        pytest.skip("freerouting-cli not available")

    brd_file = tmp_path / "smoke.brd"
    brd_file.write_text(SAMPLE_BRD_XML, encoding="utf-8")
    board = parse_board(brd_file)
    result = export_dsn(board, DsnExportOptions(include_keepouts=False))

    dsn_path = tmp_path / "smoke.dsn"
    ses_path = tmp_path / "smoke.ses"
    dsn_path.write_text(result.dsn_text, encoding="utf-8")

    proc = subprocess.run(
        [cli_bin, "-de", str(dsn_path), "-do", str(ses_path), "-mp", "5"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"freerouting-cli failed:\n{proc.stdout}\n{proc.stderr}"
    assert ses_path.is_file() and ses_path.stat().st_size > 0
    ses_ast = parse_sexpr(ses_path.read_text(encoding="utf-8"))
    assert ses_ast[0] == "session"
