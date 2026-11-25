"""Unit tests for the optional decoupled MCP server tool handlers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from eagle6_freerouting.mcp_server import (
    convert_ses_to_scr,
    export_board_dsn,
    route_board,
    suggest_board_dru,
)
from eagle6_freerouting.runner import RoutingResult

SAMPLE_BRD = """<?xml version="1.0" encoding="utf-8"?>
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
      </packages>
    </library>
  </libraries>
  <classes><class number="0" name="default" width="0.254" drill="0.6"/></classes>
  <designrules name="default">
    <param name="layerSetup" value="(1*16)"/>
    <param name="msWidth" value="10mil"/>
    <param name="msDrill" value="24mil"/>
    <param name="mdWireWire" value="8mil"/>
  </designrules>
  <elements>
    <element name="R1" library="rcl" package="R0805" value="10k" x="10" y="15" rot="R0"/>
    <element name="R2" library="rcl" package="R0805" value="10k" x="25" y="15" rot="R0"/>
  </elements>
  <signals>
    <signal name="SIG_A" class="0">
      <contactref element="R1" pad="2"/>
      <contactref element="R2" pad="1"/>
      <wire x1="10.95" y1="15" x2="24.05" y2="15" width="0" layer="19" extent="1-16"/>
    </signal>
  </signals>
</board>
</drawing>
</eagle>
"""

FAKE_SES = """(session "demo"
  (routes
    (resolution mm 100000)
    (network_out
      (net "SIG_A"
        (wire (path Top 25400 1095000 1500000 2405000 1500000))
      )
    )
  )
)
"""


def test_mcp_handlers_standalone_without_mcp_package(tmp_path: Path) -> None:
    brd_file = tmp_path / "demo.brd"
    brd_file.write_text(SAMPLE_BRD, encoding="utf-8")

    dru_res = suggest_board_dru(str(brd_file))
    assert Path(dru_res["dru_path"]).is_file()
    assert dru_res["tier"] == "standard-6mil"

    dsn_res = export_board_dsn(str(brd_file))
    assert Path(dsn_res["dsn_path"]).is_file()
    assert dsn_res["bytes"] > 0

    ses_file = tmp_path / "freerouting" / "demo.ses"
    ses_file.write_text(FAKE_SES, encoding="utf-8")
    scr_res = convert_ses_to_scr(str(ses_file), brd_path=str(brd_file))
    assert Path(scr_res["scr_path"]).is_file()
    assert scr_res["emitted_wires"] == 1


def test_mcp_route_board_with_mocked_runner(tmp_path: Path) -> None:
    brd_file = tmp_path / "demo_route.brd"
    brd_file.write_text(SAMPLE_BRD, encoding="utf-8")

    def _fake_run(dsn_p: Path, ses_p: Path, config: object = None) -> RoutingResult:
        ses_p.write_text(FAKE_SES, encoding="utf-8")
        return RoutingResult(
            success=True,
            returncode=0,
            backend_kind="jar",
            command=["java", "-jar", "freerouting.jar"],
            ses_path=ses_p,
            elapsed_s=1.25,
            unrouted_count=0,
            violation_count=0,
        )

    with patch("eagle6_freerouting.mcp_server.run_freerouting", side_effect=_fake_run):
        res = route_board(str(brd_file), profile="dense-smd", max_passes=5, no_optimize=True)

    assert res["unrouted_count"] == 0
    assert res["emitted_wires"] == 1
    assert Path(res["scr_path"]).is_file()
    assert Path(res["report_path"]).is_file()
    assert Path(res["rules_path"]).is_file()
