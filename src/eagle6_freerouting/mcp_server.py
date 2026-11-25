"""Optional decoupled MCP server wrapper for ``eagle6-freerouting``.

This module is strictly optional and never imported by the core CLI or library
modules. Install the ``[mcp]`` extra (``pip install -e ".[mcp]"``) to run the
``eagle6-freerouting-mcp`` stdio server alongside ``eagle6-mcp``.

Exposed tools:
- ``suggest_board_dru``: Analyze finest-pitch SMD/BGA packages and emit an EAGLE v6 ``.dru``.
- ``export_board_dsn``: Export an EAGLE v6 ``.brd`` to Specctra ``.dsn``.
- ``route_board``: Run full ``.brd`` -> ``.dsn`` -> FreeRouting -> ``.ses`` -> ``.scr`` pipeline.
- ``convert_ses_to_scr``: Translate a Specctra ``.ses`` into an EAGLE v6.6.0 ``.scr``.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from eagle6_freerouting.brd_parser import parse_board
from eagle6_freerouting.config import RoutingConfig
from eagle6_freerouting.dru_advisor import analyze_board_for_dru
from eagle6_freerouting.dsn_exporter import DsnExportOptions, build_layer_maps, export_dsn
from eagle6_freerouting.profiles import generate_rules_text
from eagle6_freerouting.runner import run_freerouting
from eagle6_freerouting.scr_emitter import ScrEmitOptions, emit_scr
from eagle6_freerouting.ses_parser import parse_ses_file


def _default_dir(board_path: str | Path) -> Path:
    return Path(board_path).expanduser().resolve().parent / "freerouting"


def suggest_board_dru(
    brd_path: str,
    output_path: str | None = None,
    save_to_library: str | None = None,
) -> dict[str, Any]:
    """Analyze finest-pitch SMD/BGA geometry and emit an EAGLE v6.6.0-compliant ``.dru``."""
    src = Path(brd_path).expanduser()
    board = parse_board(src)
    rec = analyze_board_for_dru(board)

    out = (
        Path(output_path).expanduser()
        if output_path
        else _default_dir(src) / f"{src.stem}_suggested.dru"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rec.recommended_dru_text, encoding="utf-8")

    library_path: str | None = None
    if save_to_library:
        lib_dir = Path.home() / "eagle6" / "dru"
        lib_dir.mkdir(parents=True, exist_ok=True)
        fname = save_to_library if save_to_library.endswith(".dru") else f"{save_to_library}.dru"
        dest = lib_dir / fname
        dest.write_text(rec.recommended_dru_text, encoding="utf-8")
        library_path = str(dest)

    return {
        "board": str(src),
        "dru_path": str(out),
        "library_path": library_path,
        "tier": rec.tier.name,
        "layer_setup": rec.layer_setup,
        "trace_mm": rec.tier.trace_mm,
        "clearance_mm": rec.tier.clearance_mm,
        "via_drill_mm": rec.tier.via_drill_mm,
        "via_diameter_mm": round(rec.tier.via_diameter_mm, 4),
        "limiting_package": rec.limiting_package,
        "min_pad_gap_mm": round(rec.min_pad_gap_mm, 4) if rec.min_pad_gap_mm is not None else None,
        "min_bga_diag_gap_mm": (
            round(rec.min_bga_diag_gap_mm, 4) if rec.min_bga_diag_gap_mm is not None else None
        ),
        "bga_packages": rec.bga_packages,
        "dogbone_fits": rec.dogbone_fits,
        "notes": rec.notes,
    }


def export_board_dsn(
    brd_path: str,
    output_path: str | None = None,
    dru_path: str | None = None,
    ripup_all: bool = False,
    no_keepouts: bool = False,
    no_polygons: bool = False,
    auto_detect_planes: bool = True,
    power_layers: dict[str, str] | None = None,
    signal_layers: list[int] | None = None,
) -> dict[str, Any]:
    """Export an EAGLE v6 ``.brd`` file (read-only) to Specctra ``.dsn``."""
    src = Path(brd_path).expanduser()
    board = parse_board(src, dru_path=Path(dru_path).expanduser() if dru_path else None)
    parsed_power = {int(k): v for k, v in (power_layers or {}).items()}
    opts = DsnExportOptions(
        preserve_existing=not ripup_all,
        include_keepouts=not no_keepouts,
        include_polygons=not no_polygons,
        auto_detect_planes=auto_detect_planes,
        power_layers=parsed_power,
        signal_layers=frozenset(signal_layers or []),
    )
    res = export_dsn(board, options=opts)
    out = (
        Path(output_path).expanduser()
        if output_path
        else _default_dir(src) / f"{src.stem}.dsn"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(res.dsn_text, encoding="utf-8")

    return {
        "board": str(src),
        "dsn_path": str(out),
        "bytes": len(res.dsn_text),
        "layers": {str(k): v for k, v in res.layer_num_to_name.items()},
        "power_planes": {str(k): v for k, v in res.power_planes.items()},
        "via_padstacks": len(res.via_padstacks),
        "warnings": res.warnings,
    }


def convert_ses_to_scr(
    ses_path: str,
    output_path: str | None = None,
    brd_path: str | None = None,
    dru_path: str | None = None,
    ripup_all: bool = False,
) -> dict[str, Any]:
    """Translate a Specctra ``.ses`` file into an EAGLE v6.6.0 ``.scr`` script."""
    ses_src = Path(ses_path).expanduser()
    board = (
        parse_board(
            Path(brd_path).expanduser(),
            dru_path=Path(dru_path).expanduser() if dru_path else None,
        )
        if brd_path
        else None
    )
    default_drill = board.design_rules.min_drill_mm if board else 0.6096
    layer_name_to_num = build_layer_maps(board)[2] if board else None
    session = parse_ses_file(
        ses_src,
        layer_name_to_num=layer_name_to_num,
        default_via_drill_mm=default_drill,
    )
    scr_res = emit_scr(
        session,
        board=board,
        options=ScrEmitOptions(
            preserve_existing=not ripup_all,
            ripup_all=ripup_all,
            source_label=str(brd_path or ses_src),
        ),
    )

    if output_path:
        out = Path(output_path).expanduser()
    elif brd_path:
        brd_p = Path(brd_path).expanduser()
        out = _default_dir(brd_p) / f"{brd_p.stem}_routed.scr"
    else:
        out = ses_src.resolve().parent / f"{ses_src.stem}_routed.scr"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(scr_res.script_text, encoding="utf-8")

    return {
        "ses_path": str(ses_src),
        "scr_path": str(out),
        "emitted_wires": scr_res.emitted_wires,
        "emitted_vias": scr_res.emitted_vias,
        "skipped_existing_wires": scr_res.skipped_existing_wires,
        "skipped_existing_vias": scr_res.skipped_existing_vias,
        "warnings": session.warnings,
    }


def route_board(
    brd_path: str,
    output_path: str | None = None,
    dru_path: str | None = None,
    profile: str | None = None,
    rules_path: str | None = None,
    max_passes: int = 20,
    fanout_passes: int | None = None,
    no_fanout: bool = False,
    no_optimize: bool = False,
    timeout_s: float = 300.0,
    ripup_all: bool = False,
    no_keepouts: bool = False,
    no_polygons: bool = False,
    auto_detect_planes: bool = True,
    power_layers: dict[str, str] | None = None,
    signal_layers: list[int] | None = None,
    freerouting_bin: str | None = None,
    freerouting_jar: str | None = None,
    java_bin: str | None = None,
    keep_artifacts: bool = True,
) -> dict[str, Any]:
    """Run end-to-end ``.brd`` -> ``.dsn`` -> FreeRouting -> ``.ses`` -> ``.scr`` routing.

    Writes outputs into ``<board_dir>/freerouting/`` by default and returns a
    structured report including ``scr_path`` ready for ``eagle6-mcp``
    ``validate_edit_script`` and ``run_drc``.
    """
    src = Path(brd_path).expanduser()
    board = parse_board(src, dru_path=Path(dru_path).expanduser() if dru_path else None)
    parsed_power = {int(k): v for k, v in (power_layers or {}).items()}
    sig_layers = frozenset(signal_layers or [])

    out = (
        Path(output_path).expanduser()
        if output_path
        else _default_dir(src) / f"{src.stem}_routed.scr"
    )
    out.parent.mkdir(parents=True, exist_ok=True)

    dsn_res = export_dsn(
        board,
        options=DsnExportOptions(
            preserve_existing=not ripup_all,
            include_keepouts=not no_keepouts,
            include_polygons=not no_polygons,
            auto_detect_planes=auto_detect_planes,
            power_layers=parsed_power,
            signal_layers=sig_layers,
        ),
    )

    eff_rules = Path(rules_path).expanduser() if rules_path else None
    auto_rules = _default_dir(src) / f"{src.stem}.rules"
    if eff_rules is None and not profile and auto_rules.is_file():
        eff_rules = auto_rules

    generated_rules_text: str | None = None
    if eff_rules is None and profile:
        generated_rules_text = generate_rules_text(
            board_name=src.name,
            active_layers=sorted(dsn_res.layer_num_to_name.keys()),
            layer_num_to_name=dsn_res.layer_num_to_name,
            power_planes=dsn_res.power_planes,
            profile_name=profile,
            fanout=not no_fanout,
            postroute=not no_optimize,
        )

    def _build_cfg(rpath: Path | None) -> RoutingConfig:
        return RoutingConfig(
            freerouting_bin=Path(freerouting_bin).expanduser() if freerouting_bin else None,
            freerouting_jar=Path(freerouting_jar).expanduser() if freerouting_jar else None,
            java_bin=Path(java_bin).expanduser() if java_bin else None,
            max_passes=max_passes,
            fanout_passes=fanout_passes,
            no_fanout=no_fanout,
            no_optimize=no_optimize,
            timeout_s=timeout_s,
            rules_file=rpath,
            profile=profile,
            preserve_existing=not ripup_all,
            include_keepouts=not no_keepouts,
            include_polygons=not no_polygons,
            auto_detect_planes=auto_detect_planes,
            power_layers=parsed_power,
            signal_layers=sig_layers,
        )

    dsn_saved: str | None = None
    ses_saved: str | None = None
    rules_used: str | None = str(eff_rules) if eff_rules else None

    if keep_artifacts:
        dsn_p = out.parent / f"{src.stem}.dsn"
        ses_p = out.parent / f"{src.stem}.ses"
        dsn_p.write_text(dsn_res.dsn_text, encoding="utf-8")
        if generated_rules_text is not None:
            eff_rules = out.parent / f"{src.stem}_{profile}.rules"
            eff_rules.write_text(generated_rules_text, encoding="utf-8")
            rules_used = str(eff_rules)
        route_res = run_freerouting(dsn_p, ses_p, config=_build_cfg(eff_rules))
        session = parse_ses_file(
            ses_p,
            layer_name_to_num=dsn_res.layer_name_to_num,
            dsn_via_padstacks=dsn_res.via_padstacks,
            default_via_drill_mm=board.design_rules.min_drill_mm,
        )
        dsn_saved = str(dsn_p)
        ses_saved = str(ses_p)
    else:
        with tempfile.TemporaryDirectory(prefix="eagle6-freerouting-") as tmpdir:
            dsn_p = Path(tmpdir) / f"{src.stem}.dsn"
            ses_p = Path(tmpdir) / f"{src.stem}.ses"
            dsn_p.write_text(dsn_res.dsn_text, encoding="utf-8")
            if generated_rules_text is not None:
                eff_rules = Path(tmpdir) / f"{src.stem}_{profile}.rules"
                eff_rules.write_text(generated_rules_text, encoding="utf-8")
                rules_used = f"<profile:{profile}>"
            route_res = run_freerouting(dsn_p, ses_p, config=_build_cfg(eff_rules))
            session = parse_ses_file(
                ses_p,
                layer_name_to_num=dsn_res.layer_name_to_num,
                dsn_via_padstacks=dsn_res.via_padstacks,
                default_via_drill_mm=board.design_rules.min_drill_mm,
            )

    scr_res = emit_scr(
        session,
        board=board,
        options=ScrEmitOptions(
            preserve_existing=not ripup_all,
            ripup_all=ripup_all,
            source_label=str(src),
        ),
    )
    out.write_text(scr_res.script_text, encoding="utf-8")
    report_path = out.parent / f"{src.stem}_report.json"

    summary: dict[str, Any] = {
        "board": str(src),
        "scr_path": str(out),
        "report_path": str(report_path),
        "dsn_path": dsn_saved,
        "ses_path": ses_saved,
        "rules_path": rules_used,
        "profile": profile,
        "backend": route_res.backend_kind,
        "elapsed_s": round(route_res.elapsed_s, 3),
        "power_planes": {str(k): v for k, v in dsn_res.power_planes.items()},
        "unrouted_count": route_res.unrouted_count,
        "violation_count": route_res.violation_count,
        "emitted_wires": scr_res.emitted_wires,
        "emitted_vias": scr_res.emitted_vias,
        "skipped_existing_wires": scr_res.skipped_existing_wires,
        "skipped_existing_vias": scr_res.skipped_existing_vias,
        "warnings": dsn_res.warnings + session.warnings,
    }
    report_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def create_server() -> Any:
    """Create and configure the ``eagle6-freerouting`` MCP server instance."""
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError as exc:
        raise ImportError(
            "The optional 'mcp' package is required to run eagle6-freerouting-mcp. "
            'Install it with: pip install -e ".[mcp]"'
        ) from exc

    server = MCPServer("eagle6-freerouting")
    server.tool()(suggest_board_dru)
    server.tool()(export_board_dsn)
    server.tool()(route_board)
    server.tool()(convert_ses_to_scr)
    return server


def main() -> None:
    """Run the ``eagle6-freerouting`` MCP server over stdio."""
    server = create_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
