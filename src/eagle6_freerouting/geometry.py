"""PCB geometry utilities for CadSoft EAGLE v6 coordinate transforms and outlines.

Handles:
- EAGLE ``rot`` string parsing (``[S][M]R<angle>``) and 2D affine transforms.
- Circular arc discretization (EAGLE ``curve`` attribute in degrees).
- Layer-20 (``Dimension``) outline wire chaining into closed polygons.
- EAGLE DRU restring calculations for THT pads and vias.
- ``layerSetup`` copper stackup parsing.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from eagle6_freerouting.models import Wire

Point2D = tuple[float, float]


@dataclass(frozen=True)
class RotationSpec:
    """Parsed components of an EAGLE rotation string (e.g., ``MR90``, ``SR180``)."""

    angle_deg: float
    mirrored: bool = False
    spin: bool = False


def parse_rotation(rot: str) -> RotationSpec:
    """Parse an EAGLE rotation attribute string into angle, mirror, and spin flags.

    Examples:
        - ``"R90"`` -> ``RotationSpec(90.0, mirrored=False, spin=False)``
        - ``"MR270"`` -> ``RotationSpec(270.0, mirrored=True, spin=False)``
        - ``"SMR45.5"`` -> ``RotationSpec(45.5, mirrored=True, spin=True)``
    """
    text = (rot or "R0").strip().upper()
    spin = "S" in text
    mirrored = "M" in text
    cleaned = text.lstrip("MSR")
    try:
        angle = float(cleaned) % 360.0
    except ValueError:
        angle = 0.0
    return RotationSpec(angle_deg=angle, mirrored=mirrored, spin=spin)


def transform_point(
    local_x: float,
    local_y: float,
    origin_x: float,
    origin_y: float,
    rot: str,
) -> Point2D:
    """Transform a package-local point into board coordinates using EAGLE semantics.

    In CadSoft EAGLE v6, a mirrored component (``M`` prefix) first reflects the
    footprint horizontally across its local Y-axis (``x -> -x``), then rotates
    counter-clockwise by ``angle_deg``, and finally translates by ``(origin_x, origin_y)``.
    """
    spec = parse_rotation(rot)
    x = -local_x if spec.mirrored else local_x
    y = local_y

    rad = math.radians(spec.angle_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)

    rx = x * cos_a - y * sin_a
    ry = x * sin_a + y * cos_a
    return (origin_x + rx, origin_y + ry)


def discretize_arc(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    curve_deg: float,
    max_chord_error_mm: float = 0.05,
    max_segments: int = 128,
) -> list[Point2D]:
    """Discretize an EAGLE circular arc wire into a polyline of ``(x, y)`` points.

    In EAGLE XML, ``curve > 0`` sweeps counter-clockwise from ``(x1, y1)`` to
    ``(x2, y2)``; ``curve < 0`` sweeps clockwise.

    Args:
        x1, y1: Arc start point in mm.
        x2, y2: Arc end point in mm.
        curve_deg: Included arc angle in degrees (``(-360, 360)``).
        max_chord_error_mm: Maximum radial sagitta error allowed per segment.
        max_segments: Upper bound on generated segments for safety.

    Returns:
        Ordered list of points starting at ``(x1, y1)`` and ending at ``(x2, y2)``.
    """
    if abs(curve_deg) < 1e-6 or abs(curve_deg) >= 360.0 - 1e-6:
        return [(x1, y1), (x2, y2)]

    dx = x2 - x1
    dy = y2 - y1
    chord = math.hypot(dx, dy)
    if chord < 1e-9:
        return [(x1, y1), (x2, y2)]

    half_rad = math.radians(abs(curve_deg)) / 2.0
    sin_half = math.sin(half_rad)
    tan_half = math.tan(half_rad)
    if abs(sin_half) < 1e-9 or abs(tan_half) < 1e-9:
        return [(x1, y1), (x2, y2)]

    radius = chord / (2.0 * sin_half)
    sign = 1.0 if curve_deg > 0.0 else -1.0
    # Signed distance from chord midpoint to arc center along left-hand normal.
    h = sign * (chord / 2.0) / tan_half

    mx = (x1 + x2) / 2.0
    my = (y1 + y2) / 2.0
    cx = mx - (dy / chord) * h
    cy = my + (dx / chord) * h

    start_angle = math.atan2(y1 - cy, x1 - cx)
    sweep_rad = math.radians(curve_deg)

    # Choose segment count so sagitta R * (1 - cos(dtheta / 2)) <= max_chord_error_mm.
    if radius > max_chord_error_mm > 0.0:
        cos_val = max(-1.0, min(1.0, 1.0 - max_chord_error_mm / radius))
        step_angle = 2.0 * math.acos(cos_val)
        n_seg = max(2, math.ceil(abs(sweep_rad) / max(step_angle, 1e-6)))
    else:
        n_seg = 4
    n_seg = min(n_seg, max_segments)

    points: list[Point2D] = [(x1, y1)]
    for k in range(1, n_seg):
        angle = start_angle + sweep_rad * (k / n_seg)
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    points.append((x2, y2))
    return points


def polygon_area(points: list[Point2D]) -> float:
    """Compute unsigned 2D polygon area using the shoelace formula."""
    if len(points) < 3:
        return 0.0
    acc = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return abs(acc) * 0.5


def chain_outline_wires(
    wires: list[Wire],
    tol_mm: float = 0.05,
    max_chord_error_mm: float = 0.05,
) -> list[list[Point2D]]:
    """Chain unordered board outline ``Wire`` segments into ordered polygon loops.

    Each wire (straight or curved arc) is expanded into a polyline and stitched
    head-to-tail within *tol_mm*. Returned loops are sorted by descending
    polygon area so index ``0`` is the primary outer board boundary and any
    subsequent closed loops represent internal board cutouts.
    """
    if not wires:
        return []

    polylines: list[list[Point2D]] = [
        discretize_arc(
            w.x1_mm,
            w.y1_mm,
            w.x2_mm,
            w.y2_mm,
            w.curve_deg,
            max_chord_error_mm=max_chord_error_mm,
        )
        for w in wires
    ]

    remaining = list(polylines)
    loops: list[list[Point2D]] = []

    while remaining:
        chain = list(remaining.pop(0))
        extended = True
        while extended:
            extended = False
            tail = chain[-1]
            best_idx = -1
            best_dist = tol_mm
            best_reverse = False

            for idx, seg in enumerate(remaining):
                d_start = math.hypot(seg[0][0] - tail[0], seg[0][1] - tail[1])
                if d_start <= best_dist:
                    best_dist = d_start
                    best_idx = idx
                    best_reverse = False
                d_end = math.hypot(seg[-1][0] - tail[0], seg[-1][1] - tail[1])
                if d_end <= best_dist:
                    best_dist = d_end
                    best_idx = idx
                    best_reverse = True

            if best_idx != -1:
                seg = remaining.pop(best_idx)
                if best_reverse:
                    seg = list(reversed(seg))
                chain.extend(seg[1:])
                extended = True

        # Ensure closed loops terminate exactly at their starting vertex.
        if len(chain) >= 3:
            d_close = math.hypot(chain[0][0] - chain[-1][0], chain[0][1] - chain[-1][1])
            if d_close <= tol_mm:
                chain[-1] = chain[0]
        loops.append(chain)

    loops.sort(key=polygon_area, reverse=True)
    return loops


def compute_restring_diameter(
    drill_mm: float,
    specified_diameter_mm: float,
    ratio: float,
    min_restring_mm: float,
    max_restring_mm: float,
) -> float:
    """Compute final copper diameter for a THT pad or via using EAGLE DRU restring rules.

    EAGLE calculates the annular ring width as:
        ``restring = clamp(drill * ratio, min_restring, max_restring)``
        ``auto_diameter = drill + 2 * restring``
    If *specified_diameter_mm* is larger than ``auto_diameter``, the specified
    diameter is preserved; otherwise the DRU minimum enforces ``auto_diameter``.
    """
    restring = max(min_restring_mm, min(max_restring_mm, drill_mm * ratio))
    auto_diameter = drill_mm + 2.0 * restring
    if specified_diameter_mm > auto_diameter:
        return specified_diameter_mm
    return auto_diameter


def parse_layer_setup(layer_setup: str) -> list[int]:
    """Extract sorted active copper layer numbers (``1..16``) from EAGLE ``layerSetup``.

    Examples:
        - ``"(1*16)"`` -> ``[1, 16]``
        - ``"(1+2*15+16)"`` -> ``[1, 2, 15, 16]``
        - ``"((1*2)+(15*16))"`` -> ``[1, 2, 15, 16]``
    """
    nums = {
        int(match)
        for match in re.findall(r"\d+", layer_setup or "")
        if 1 <= int(match) <= 16
    }
    if not nums:
        return [1, 16]
    return sorted(nums)
