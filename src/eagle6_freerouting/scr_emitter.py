"""CadSoft EAGLE v6.6.0 ``.scr`` script emitter from Specctra ``.ses`` routes.

Produces human-reviewable EAGLE scripts with full Undo support:
- Sets ``GRID MM;`` and ``SET WIRE_BEND 2;`` (point-to-point polyline segments).
- Optionally performs delta deduplication against the original :class:`Board`
  so only newly routed traces and vias are emitted when preserving existing
  manual routes.
- Always single-quotes signal names (``'<sig>'``) to protect special characters
  such as ``$``, ``+``, ``-``, ``/``, and ``!``.
- Ends with ``RATSNEST;`` to recompute airwires and copper pours.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from eagle6_freerouting import __version__
from eagle6_freerouting.models import Board
from eagle6_freerouting.ses_parser import SessionRoutes, SesVia, SesWire


@dataclass(frozen=True)
class ScrEmitOptions:
    """Options controlling EAGLE v6.6.0 ``.scr`` emission."""

    preserve_existing: bool = True
    ripup_all: bool = False
    delta_tol_mm: float = 0.005
    clamp_min_width: bool = True
    source_label: str = ""


@dataclass
class ScrEmitResult:
    """Generated EAGLE ``.scr`` text and summary metrics."""

    script_text: str
    emitted_wires: int
    emitted_vias: int
    skipped_existing_wires: int
    skipped_existing_vias: int


def _fmt_mm(val: float) -> str:
    """Format a millimeter coordinate to 4 decimal places (0.1 um)."""
    if abs(val) < 1e-7:
        return "0.0000"
    return f"{val:.4f}"


def _quote_signal(name: str) -> str:
    """Quote an EAGLE signal name safely in single quotes."""
    safe = name.replace("'", "")
    return f"'{safe}'"


def _pts_close(p1: tuple[float, float], p2: tuple[float, float], tol: float) -> bool:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1]) <= tol


class _ExistingRouteIndex:
    """Fast lookup of pre-existing copper wires and vias on an EAGLE board."""

    def __init__(self, board: Board, tol_mm: float) -> None:
        self.tol = tol_mm
        # (net, layer) -> list of (p1, p2, width_mm)
        SegmentRec = tuple[tuple[float, float], tuple[float, float], float]
        self._segments: dict[tuple[str, int], list[SegmentRec]] = {}
        # net -> list of (x, y)
        self._vias: dict[str, list[tuple[float, float]]] = {}

        for sig in board.signals.values():
            for wire in sig.wires:
                if wire.is_airwire or not (1 <= wire.layer <= 16):
                    continue
                self._segments.setdefault((sig.name, wire.layer), []).append(
                    ((wire.x1_mm, wire.y1_mm), (wire.x2_mm, wire.y2_mm), wire.width_mm)
                )
            for via in sig.vias:
                self._vias.setdefault(sig.name, []).append((via.x_mm, via.y_mm))

    def has_segment(
        self,
        net: str,
        layer: int,
        p1: tuple[float, float],
        p2: tuple[float, float],
        width_mm: float,
    ) -> bool:
        """Return True if an identical (or reversed) segment already exists on *board*."""
        candidates = self._segments.get((net, layer))
        if not candidates:
            return False
        for e1, e2, ew in candidates:
            if abs(ew - width_mm) > max(self.tol, 0.01):
                continue
            if (_pts_close(p1, e1, self.tol) and _pts_close(p2, e2, self.tol)) or (
                _pts_close(p1, e2, self.tol) and _pts_close(p2, e1, self.tol)
            ):
                return True
        return False

    def has_via(self, net: str, x_mm: float, y_mm: float) -> bool:
        """Return True if a via for *net* already exists near ``(x_mm, y_mm)``."""
        candidates = self._vias.get(net)
        if not candidates:
            return False
        pt = (x_mm, y_mm)
        return any(_pts_close(pt, existing, self.tol) for existing in candidates)


def _split_new_polylines(
    wire: SesWire,
    existing_index: _ExistingRouteIndex,
) -> tuple[list[SesWire], int]:
    """Filter out segments already present on the board, returning contiguous new runs.

    Returns:
        ``(new_polylines, skipped_segment_count)``
    """
    pts = wire.points_mm
    if len(pts) < 2:
        return [], 0

    new_runs: list[list[tuple[float, float]]] = []
    current_run: list[tuple[float, float]] = []
    skipped = 0

    for i in range(len(pts) - 1):
        p1, p2 = pts[i], pts[i + 1]
        if _pts_close(p1, p2, 1e-6):
            continue
        if existing_index.has_segment(wire.net, wire.layer_num, p1, p2, wire.width_mm):
            skipped += 1
            if len(current_run) >= 2:
                new_runs.append(current_run)
            current_run = []
        else:
            if not current_run:
                current_run = [p1, p2]
            else:
                current_run.append(p2)

    if len(current_run) >= 2:
        new_runs.append(current_run)

    result_wires = [
        SesWire(
            net=wire.net,
            layer_name=wire.layer_name,
            layer_num=wire.layer_num,
            width_mm=wire.width_mm,
            points_mm=tuple(run),
        )
        for run in new_runs
    ]
    return result_wires, skipped


def emit_scr(
    session: SessionRoutes,
    board: Board | None = None,
    options: ScrEmitOptions | None = None,
) -> ScrEmitResult:
    """Convert parsed :class:`SessionRoutes` into an EAGLE v6.6.0 ``.scr`` script.

    Args:
        session: Parsed Specctra ``.ses`` routes.
        board: Original parsed :class:`Board` used for delta deduplication when
            ``options.preserve_existing`` is True.
        options: Emission configuration.
    """
    opts = options or ScrEmitOptions()
    use_delta = opts.preserve_existing and not opts.ripup_all and board is not None
    existing_index = _ExistingRouteIndex(board, opts.delta_tol_mm) if use_delta else None

    wires_to_emit: list[SesWire] = []
    skipped_wires = 0
    for wire in session.wires:
        if existing_index is not None:
            new_wires, skipped = _split_new_polylines(wire, existing_index)
            wires_to_emit.extend(new_wires)
            skipped_wires += skipped
        else:
            if len(wire.points_mm) >= 2:
                wires_to_emit.append(wire)

    vias_to_emit: list[SesVia] = []
    skipped_vias = 0
    for via in session.vias:
        if existing_index is not None and existing_index.has_via(via.net, via.x_mm, via.y_mm):
            skipped_vias += 1
            continue
        vias_to_emit.append(via)

    mode_str = "ripup-all" if opts.ripup_all else ("delta-preserve" if use_delta else "full-emit")
    source_str = opts.source_label or session.source_name or "unknown"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines: list[str] = [
        f"# Generated by eagle6-freerouting v{__version__} on {timestamp}",
        f"# Source: {source_str} | Mode: {mode_str}",
        (
            f"# Emitted: {len(wires_to_emit)} wire polyline(s), {len(vias_to_emit)} via(s) "
            f"(skipped existing: {skipped_wires} segment(s), {skipped_vias} via(s))"
        ),
        "GRID MM;",
        "SET WIRE_BEND 2;",
    ]

    if opts.ripup_all:
        lines.append("# Ripup existing copper routes before applying full FreeRouting session")
        lines.append("RIPUP;")

    # Emit vias grouped by drill size to minimize redundant CHANGE DRILL statements.
    if vias_to_emit:
        lines.append("# --- Vias ---")
        sorted_vias = sorted(
            vias_to_emit,
            key=lambda v: (round(v.drill_mm, 4), v.extent, v.net, v.x_mm, v.y_mm),
        )
        current_drill: float | None = None
        for via in sorted_vias:
            if current_drill is None or abs(via.drill_mm - current_drill) > 1e-4:
                lines.append(f"CHANGE DRILL {_fmt_mm(via.drill_mm)};")
                current_drill = via.drill_mm
            lines.append(
                f"VIA {_quote_signal(via.net)} {_fmt_mm(via.diameter_mm)} round "
                f"{via.extent} ({_fmt_mm(via.x_mm)} {_fmt_mm(via.y_mm)});"
            )

    # Emit traces grouped by (copper layer, effective width) to minimize LAYER
    # and CHANGE WIDTH switches and avoid repeating the width on every WIRE line.
    min_width_mm = (
        board.design_rules.min_width_mm
        if (opts.clamp_min_width and board is not None)
        else 0.0
    )
    if wires_to_emit:
        lines.append("# --- Traces ---")
        wires_with_width = [
            (w, max(w.width_mm, min_width_mm)) for w in wires_to_emit
        ]
        wires_with_width.sort(key=lambda item: (item[0].layer_num, round(item[1], 4), item[0].net))
        current_layer: int | None = None
        current_width: float | None = None
        for wire, eff_width in wires_with_width:
            if wire.layer_num != current_layer:
                lines.append(f"LAYER {wire.layer_num};")
                current_layer = wire.layer_num
            if current_width is None or abs(eff_width - current_width) > 1e-4:
                lines.append(f"CHANGE WIDTH {_fmt_mm(eff_width)};")
                current_width = eff_width
            pts_str = " ".join(
                f"({_fmt_mm(px)} {_fmt_mm(py)})" for px, py in wire.points_mm
            )
            lines.append(f"WIRE {_quote_signal(wire.net)} {pts_str};")

    lines.append("RATSNEST;")
    script_text = "\n".join(lines) + "\n"

    return ScrEmitResult(
        script_text=script_text,
        emitted_wires=len(wires_to_emit),
        emitted_vias=len(vias_to_emit),
        skipped_existing_wires=skipped_wires,
        skipped_existing_vias=skipped_vias,
    )
