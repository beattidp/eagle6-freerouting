"""Unit tests for FreeRouting .rules cost profiles and optimizer/fanout CLI flags."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from eagle6_freerouting.cli import main
from eagle6_freerouting.config import ResolvedBackend, RoutingConfig
from eagle6_freerouting.profiles import PROFILES, generate_rules_text
from eagle6_freerouting.runner import build_command
from eagle6_freerouting.sexpr import find_child, find_children, parse_sexpr


@pytest.mark.parametrize("profile_name", sorted(PROFILES))
def test_generate_rules_text_valid_sexpr(profile_name: str) -> None:
    text = generate_rules_text(
        board_name="demo.brd",
        active_layers=[1, 2, 3, 16],
        layer_num_to_name={1: "Top", 2: "Gnd", 3: "Supply", 16: "Bottom"},
        power_planes={2: "GND", 3: "VDD-3,3"},
        profile_name=profile_name,
        fanout=True,
        postroute=False,
    )
    ast = parse_sexpr(text)
    assert ast[0] == "rules"
    assert ast[1] == "PCB"
    assert ast[2] == "demo.brd"

    settings = find_child(ast, "autoroute_settings")
    assert settings is not None
    assert find_child(settings, "postroute") == ["postroute", "off"]

    layer_rules = {lr[1]: lr for lr in find_children(settings, "layer_rule")}
    assert find_child(layer_rules["Top"], "active") == ["active", "on"]
    assert find_child(layer_rules["Top"], "preferred_direction") == [
        "preferred_direction",
        "horizontal",
    ]
    assert find_child(layer_rules["Gnd"], "active") == ["active", "off"]
    assert find_child(layer_rules["Supply"], "active") == ["active", "off"]
    assert find_child(layer_rules["Bottom"], "active") == ["active", "on"]
    assert find_child(layer_rules["Bottom"], "preferred_direction") == [
        "preferred_direction",
        "vertical",
    ]


def test_generate_rules_unknown_profile_raises() -> None:
    with pytest.raises(ValueError, match="Unknown routing profile"):
        generate_rules_text("b.brd", [1, 16], {1: "Top", 16: "Bottom"}, {}, "nonexistent")


def test_runner_build_command_fanout_and_optimizer_flags(tmp_path: Path) -> None:
    backend = ResolvedBackend(kind="binary", executable=Path("/usr/bin/freerouting-cli"))
    cfg1 = RoutingConfig(max_passes=5, fanout_passes=1, no_optimize=True)
    cmd1 = build_command(backend, tmp_path / "a.dsn", tmp_path / "a.ses", cfg1)
    assert "--router.fanout.max_passes=1" in cmd1
    assert "--router.optimizer.enabled=false" in cmd1

    cfg2 = RoutingConfig(max_passes=5, no_fanout=True)
    cmd2 = build_command(backend, tmp_path / "a.dsn", tmp_path / "a.ses", cfg2)
    assert "--router.fanout.enabled=false" in cmd2


MINIMAL_ROUTE_XML = """<?xml version="1.0" encoding="utf-8"?>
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


def test_cli_route_with_profile_and_no_optimize(tmp_path: Path) -> None:
    if not shutil.which("freerouting-cli"):
        pytest.skip("freerouting-cli not available")

    brd_file = tmp_path / "prof.brd"
    brd_file.write_text(MINIMAL_ROUTE_XML, encoding="utf-8")
    rc = main(
        [
            "route",
            str(brd_file),
            "--profile",
            "dense-smd",
            "--fanout-passes",
            "1",
            "--no-optimize",
            "--max-passes",
            "5",
            "--no-keepouts",
            "--json",
        ]
    )
    assert rc == 0
    out_dir = tmp_path / "freerouting"
    assert (out_dir / "prof_dense-smd.rules").is_file()
    assert (out_dir / "prof_routed.scr").is_file()
