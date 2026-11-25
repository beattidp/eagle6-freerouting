"""Command-line interface for ``eagle6-freerouting``.

Subcommands:
- ``export-dsn``: Export an EAGLE v6 ``.brd`` file to Specctra ``.dsn``.
- ``ses-to-scr``: Convert a Specctra ``.ses`` file into an EAGLE v6.6.0 ``.scr``.
- ``route``: Full pipeline (``.brd`` -> ``.dsn`` -> FreeRouting -> ``.ses`` -> ``.scr``).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from eagle6_freerouting import __version__
from eagle6_freerouting.brd_parser import (
    BoardParseError,
    LegacyBinaryFormatError,
    parse_board,
)
from eagle6_freerouting.config import BackendNotFoundError, RoutingConfig
from eagle6_freerouting.dsn_exporter import DsnExportOptions, build_layer_maps, export_dsn
from eagle6_freerouting.runner import FreeRoutingError, run_freerouting
from eagle6_freerouting.scr_emitter import ScrEmitOptions, emit_scr
from eagle6_freerouting.ses_parser import SesParseError, parse_ses_file


def _parse_power_layer_args(raw_items: list[str] | None) -> dict[int, str]:
    """Parse repeatable ``--power-layer <num>=<net>`` CLI arguments."""
    result: dict[int, str] = {}
    for item in raw_items or []:
        if "=" not in item:
            raise ValueError(f"Invalid --power-layer '{item}': expected '<layer_num>=<net_name>'")
        num_s, net = item.split("=", 1)
        try:
            num = int(num_s.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid layer number in --power-layer '{item}'") from exc
        if not (1 <= num <= 16) or not net.strip():
            raise ValueError(f"Invalid --power-layer '{item}': layer must be 1..16 with net name")
        result[num] = net.strip()
    return result


def _default_freerouting_dir(board_path: str | Path) -> Path:
    """Return the default per-board output directory ``<board_dir>/freerouting``."""
    return Path(board_path).resolve().parent / "freerouting"


def _cmd_export_dsn(args: argparse.Namespace) -> int:
    board = parse_board(args.board, dru_path=args.dru)
    opts = DsnExportOptions(
        preserve_existing=not args.ripup_all,
        include_keepouts=not args.no_keepouts,
        include_polygons=not args.no_polygons,
        auto_detect_planes=not args.no_auto_planes,
        power_layers=_parse_power_layer_args(args.power_layer),
        signal_layers=frozenset(args.signal_layer or []),
    )
    result = export_dsn(board, options=opts)
    out_path = (
        Path(args.output)
        if args.output
        else _default_freerouting_dir(args.board) / f"{Path(args.board).stem}.dsn"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(result.dsn_text, encoding="utf-8")

    summary = {
        "command": "export-dsn",
        "board": str(args.board),
        "dsn_path": str(out_path),
        "layers": result.layer_num_to_name,
        "power_planes": {str(k): v for k, v in result.power_planes.items()},
        "via_padstacks": len(result.via_padstacks),
        "warnings": result.warnings,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        planes_str = (
            f", power_planes={result.power_planes}" if result.power_planes else ""
        )
        print(f"Exported DSN: {out_path} ({len(result.dsn_text)} bytes{planes_str})")
        for warn in result.warnings:
            print(f"WARNING: {warn}", file=sys.stderr)
    return 0


def _cmd_ses_to_scr(args: argparse.Namespace) -> int:
    board = parse_board(args.brd, dru_path=args.dru) if args.brd else None
    default_drill = board.design_rules.min_drill_mm if board else 0.6096
    layer_name_to_num = build_layer_maps(board)[2] if board else None
    session = parse_ses_file(
        args.ses,
        layer_name_to_num=layer_name_to_num,
        default_via_drill_mm=default_drill,
    )
    emit_opts = ScrEmitOptions(
        preserve_existing=not args.ripup_all,
        ripup_all=args.ripup_all,
        source_label=str(args.brd or args.ses),
    )
    scr_res = emit_scr(session, board=board, options=emit_opts)
    if args.output:
        out_path = Path(args.output)
    elif args.brd:
        out_path = _default_freerouting_dir(args.brd) / f"{Path(args.brd).stem}_routed.scr"
    else:
        ses_p = Path(args.ses).resolve()
        out_path = ses_p.parent / f"{ses_p.stem}_routed.scr"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(scr_res.script_text, encoding="utf-8")

    summary = {
        "command": "ses-to-scr",
        "ses_path": str(args.ses),
        "scr_path": str(out_path),
        "emitted_wires": scr_res.emitted_wires,
        "emitted_vias": scr_res.emitted_vias,
        "skipped_existing_wires": scr_res.skipped_existing_wires,
        "skipped_existing_vias": scr_res.skipped_existing_vias,
        "warnings": session.warnings,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Wrote EAGLE script: {out_path} "
            f"({scr_res.emitted_wires} wires, {scr_res.emitted_vias} vias)"
        )
    return 0


def _cmd_route(args: argparse.Namespace) -> int:
    board = parse_board(args.board, dru_path=args.dru)
    power_layers = _parse_power_layer_args(args.power_layer)
    signal_layers = frozenset(args.signal_layer or [])
    cfg = RoutingConfig(
        freerouting_bin=Path(args.freerouting_bin) if args.freerouting_bin else None,
        freerouting_jar=Path(args.freerouting_jar) if args.freerouting_jar else None,
        java_bin=Path(args.java_bin) if args.java_bin else None,
        max_passes=args.max_passes,
        threads=args.threads,
        timeout_s=args.timeout,
        updating_strategy=args.strategy,
        selection_strategy=args.selection,
        rules_file=Path(args.rules) if args.rules else None,
        preserve_existing=not args.ripup_all,
        include_keepouts=not args.no_keepouts,
        include_polygons=not args.no_polygons,
        auto_detect_planes=not args.no_auto_planes,
        power_layers=power_layers,
        signal_layers=signal_layers,
    )

    dsn_opts = DsnExportOptions(
        preserve_existing=cfg.preserve_existing,
        include_keepouts=cfg.include_keepouts,
        include_polygons=cfg.include_polygons,
        auto_detect_planes=cfg.auto_detect_planes,
        power_layers=cfg.power_layers,
        signal_layers=cfg.signal_layers,
    )
    dsn_res = export_dsn(board, options=dsn_opts)

    stem = Path(args.board).stem
    out_path = (
        Path(args.output)
        if args.output
        else _default_freerouting_dir(args.board) / f"{stem}_routed.scr"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # By default keep .dsn and .ses alongside the .scr (or in --keep-artifacts),
    # unless --no-keep-artifacts is requested.
    artifact_dir: Path | None
    if args.no_keep_artifacts:
        artifact_dir = None
    elif args.keep_artifacts:
        artifact_dir = Path(args.keep_artifacts)
    else:
        artifact_dir = out_path.parent

    dsn_saved: str | None = None
    ses_saved: str | None = None
    if artifact_dir is not None:
        artifact_dir.mkdir(parents=True, exist_ok=True)
        dsn_path = artifact_dir / f"{stem}.dsn"
        ses_path = artifact_dir / f"{stem}.ses"
        dsn_path.write_text(dsn_res.dsn_text, encoding="utf-8")
        route_res = run_freerouting(dsn_path, ses_path, config=cfg)
        session = parse_ses_file(
            ses_path,
            layer_name_to_num=dsn_res.layer_name_to_num,
            dsn_via_padstacks=dsn_res.via_padstacks,
            default_via_drill_mm=board.design_rules.min_drill_mm,
        )
        dsn_saved = str(dsn_path)
        ses_saved = str(ses_path)
    else:
        with tempfile.TemporaryDirectory(prefix="eagle6-freerouting-") as tmpdir:
            dsn_path = Path(tmpdir) / f"{stem}.dsn"
            ses_path = Path(tmpdir) / f"{stem}.ses"
            dsn_path.write_text(dsn_res.dsn_text, encoding="utf-8")
            route_res = run_freerouting(dsn_path, ses_path, config=cfg)
            session = parse_ses_file(
                ses_path,
                layer_name_to_num=dsn_res.layer_name_to_num,
                dsn_via_padstacks=dsn_res.via_padstacks,
                default_via_drill_mm=board.design_rules.min_drill_mm,
            )

    scr_res = emit_scr(
        session,
        board=board,
        options=ScrEmitOptions(
            preserve_existing=cfg.preserve_existing,
            ripup_all=args.ripup_all,
            source_label=str(args.board),
        ),
    )

    out_path.write_text(scr_res.script_text, encoding="utf-8")
    report_path = out_path.parent / f"{stem}_report.json"

    summary = {
        "command": "route",
        "board": str(args.board),
        "scr_path": str(out_path),
        "report_path": str(report_path),
        "dsn_path": dsn_saved,
        "ses_path": ses_saved,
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

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Routed {args.board} via {route_res.backend_kind} in {route_res.elapsed_s:.2f}s -> "
            f"{out_path} ({scr_res.emitted_wires} new wires, {scr_res.emitted_vias} new vias, "
            f"unrouted={route_res.unrouted_count}, violations={route_res.violation_count})"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level ``eagle6-freerouting`` argument parser."""
    parser = argparse.ArgumentParser(
        prog="eagle6-freerouting",
        description="Specctra DSN/SES bridge between CadSoft EAGLE v6.6.0 and FreeRouting",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # export-dsn
    p_exp = sub.add_parser("export-dsn", help="Export an EAGLE v6 .brd file to Specctra .dsn")
    p_exp.add_argument("board", help="Path to source EAGLE v6 .brd file (read-only)")
    p_exp.add_argument(
        "-o",
        "--output",
        help="Output .dsn file path (default: <board_dir>/freerouting/<stem>.dsn)",
    )
    p_exp.add_argument("--dru", help="Optional external .dru file overriding board design rules")
    p_exp.add_argument(
        "--ripup-all",
        action="store_true",
        help="Omit existing copper traces/vias so FreeRouting routes the board from scratch",
    )
    p_exp.add_argument(
        "--no-keepouts",
        action="store_true",
        help="Omit restrict/hole keepouts (workaround for FreeRouting v2.5.0 native binary bug)",
    )
    p_exp.add_argument(
        "--no-polygons",
        action="store_true",
        help="Omit existing copper pour polygons from the DSN wiring section",
    )
    p_exp.add_argument(
        "--no-auto-planes",
        action="store_true",
        help="Disable automatic detection of inner copper pours as Specctra power planes",
    )
    p_exp.add_argument(
        "--power-layer",
        action="append",
        metavar="NUM=NET",
        help="Force copper layer NUM (1..16) as a power plane for NET (repeatable)",
    )
    p_exp.add_argument(
        "--signal-layer",
        action="append",
        type=int,
        metavar="NUM",
        help="Force copper layer NUM to remain a routable signal layer (repeatable)",
    )
    p_exp.add_argument("--json", action="store_true", help="Emit JSON summary to stdout")
    p_exp.set_defaults(func=_cmd_export_dsn)

    # ses-to-scr
    p_ses = sub.add_parser("ses-to-scr", help="Translate Specctra .ses routes to EAGLE v6 .scr")
    p_ses.add_argument("ses", help="Input Specctra .ses file path")
    p_ses.add_argument(
        "-o",
        "--output",
        help="Output EAGLE .scr path (default: <brd_dir>/freerouting/<stem>_routed.scr)",
    )
    p_ses.add_argument(
        "--brd",
        help="Original EAGLE .brd file (enables layer mapping, delta filter, and msWidth clamp)",
    )
    p_ses.add_argument(
        "--dru",
        help="Optional external .dru file overriding board design rules (for msWidth clamping)",
    )
    p_ses.add_argument(
        "--ripup-all",
        action="store_true",
        help="Prepend RIPUP; and emit all routes without delta filtering",
    )
    p_ses.add_argument("--json", action="store_true", help="Emit JSON summary to stdout")
    p_ses.set_defaults(func=_cmd_ses_to_scr)

    # route
    p_route = sub.add_parser("route", help="End-to-end .brd -> .dsn -> FreeRouting -> .ses -> .scr")
    p_route.add_argument("board", help="Path to source EAGLE v6 .brd file (read-only)")
    p_route.add_argument(
        "-o",
        "--output",
        help="Output EAGLE .scr path (default: <board_dir>/freerouting/<stem>_routed.scr)",
    )
    p_route.add_argument("--dru", help="Optional external .dru file overriding board design rules")
    p_route.add_argument(
        "--max-passes",
        type=int,
        default=20,
        help="Maximum FreeRouting autorouter passes (default: 20)",
    )
    p_route.add_argument("--threads", type=int, help="Optimizer thread count (-mt)")
    p_route.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="Maximum execution time in seconds (default: 300)",
    )
    p_route.add_argument(
        "--strategy",
        choices=["greedy", "global", "hybrid"],
        help="FreeRouting route optimization updating strategy (-us)",
    )
    p_route.add_argument(
        "--selection",
        choices=["sequential", "random", "prioritized"],
        help="FreeRouting item selection strategy (-is)",
    )
    p_route.add_argument("--rules", help="Optional FreeRouting .rules file (-dr)")
    p_route.add_argument("--freerouting-bin", help="Explicit path to freerouting-cli binary")
    p_route.add_argument(
        "--freerouting-jar",
        help="Explicit path to freerouting.jar (forces JVM backend)",
    )
    p_route.add_argument("--java-bin", help="Explicit path to java executable for JAR mode")
    p_route.add_argument(
        "--ripup-all",
        action="store_true",
        help="Rip up existing traces and route the entire board from scratch",
    )
    p_route.add_argument(
        "--no-keepouts",
        action="store_true",
        help="Omit restrict/hole keepouts (workaround for FreeRouting v2.5.0 native binary bug)",
    )
    p_route.add_argument(
        "--no-polygons",
        action="store_true",
        help="Omit existing copper pour polygons from the DSN wiring section",
    )
    p_route.add_argument(
        "--no-auto-planes",
        action="store_true",
        help="Disable automatic detection of inner copper pours as Specctra power planes",
    )
    p_route.add_argument(
        "--power-layer",
        action="append",
        metavar="NUM=NET",
        help="Force copper layer NUM (1..16) as a power plane for NET (repeatable)",
    )
    p_route.add_argument(
        "--signal-layer",
        action="append",
        type=int,
        metavar="NUM",
        help="Force copper layer NUM to remain a routable signal layer (repeatable)",
    )
    p_route.add_argument(
        "--keep-artifacts",
        help="Override directory for intermediate .dsn and .ses files (default: beside .scr)",
    )
    p_route.add_argument(
        "--no-keep-artifacts",
        action="store_true",
        help="Discard intermediate .dsn and .ses files after generating .scr",
    )
    p_route.add_argument("--json", action="store_true", help="Emit JSON summary to stdout")
    p_route.set_defaults(func=_cmd_route)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning POSIX exit status."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (
        FileNotFoundError,
        ValueError,
        LegacyBinaryFormatError,
        BoardParseError,
        BackendNotFoundError,
        FreeRoutingError,
        SesParseError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
