"""Specctra DSN (``.dsn``) exporter for CadSoft EAGLE v6.6.0 boards.

Translates a parsed :class:`~eagle6_freerouting.models.Board` into a Specctra
DSN document consumable by FreeRouting CLI v2.5.0+. Uses ``(resolution mm 100000)``
and ``(unit mm)`` to match EAGLE v6's 10 nm internal grid without rounding drift.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from eagle6_freerouting.geometry import (
    chain_outline_wires,
    compute_restring_diameter,
    discretize_arc,
    parse_layer_setup,
    parse_rotation,
    polygon_area,
    transform_point,
)
from eagle6_freerouting.models import (
    Board,
    Circle,
    Hole,
    Package,
    Pad,
    Polygon,
    Rectangle,
    Smd,
)
from eagle6_freerouting.sexpr import QuotedString, RawToken, format_sexpr

# Restrict layers in CadSoft EAGLE v6:
LAYER_DIMENSION = 20
LAYER_TRESTRICT = 41
LAYER_BRESTRICT = 42
LAYER_VRESTRICT = 43


@dataclass(frozen=True)
class DsnExportOptions:
    """Configuration options controlling Specctra DSN generation."""

    preserve_existing: bool = True
    include_keepouts: bool = True
    include_polygons: bool = True
    auto_detect_planes: bool = True
    plane_area_threshold: float = 0.50
    power_layers: dict[int, str] = field(default_factory=dict)
    signal_layers: frozenset[int] = frozenset()
    max_chord_error_mm: float = 0.05


@dataclass
class DsnExportResult:
    """Output of :func:`export_dsn` including metadata needed for ``.ses`` import."""

    dsn_text: str
    layer_num_to_name: dict[int, str]
    layer_name_to_num: dict[str, int]
    via_padstacks: dict[str, tuple[float, float, str]]  # name -> (drill_mm, diam_mm, extent)
    power_planes: dict[int, str] = field(default_factory=dict)  # eagle layer -> net name
    warnings: list[str] = field(default_factory=list)


def _fmt(val: float) -> str:
    """Format a millimeter coordinate compactly with 4 decimal places (0.1 um)."""
    if abs(val) < 1e-7:
        return "0"
    text = f"{val:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _sanitize_ident(raw: str) -> str:
    """Sanitize a layer or padstack identifier to safe Specctra token characters."""
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    return cleaned or "unnamed"


def build_layer_maps(board: Board) -> tuple[list[int], dict[int, str], dict[str, int]]:
    """Build active copper layer list and bidirectional EAGLE <-> Specctra maps."""
    active_nums = parse_layer_setup(board.design_rules.layer_setup)
    num_to_name: dict[int, str] = {}
    name_to_num: dict[str, int] = {}

    for num in active_nums:
        if num == 1:
            name = "Top"
        elif num == 16:
            name = "Bottom"
        else:
            raw_name = board.layers[num].name if num in board.layers else f"Route{num}"
            name = _sanitize_ident(raw_name)
            if name in name_to_num:
                name = f"Route{num}"
        num_to_name[num] = name
        name_to_num[name] = num

    return active_nums, num_to_name, name_to_num


def _rect_to_polygon_points(rect: Rectangle) -> list[tuple[float, float]]:
    """Convert an EAGLE ``<rectangle>`` (possibly rotated about its center) to 4 corners."""
    cx = (rect.x1_mm + rect.x2_mm) * 0.5
    cy = (rect.y1_mm + rect.y2_mm) * 0.5
    hx = abs(rect.x2_mm - rect.x1_mm) * 0.5
    hy = abs(rect.y2_mm - rect.y1_mm) * 0.5
    local_corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    spec = parse_rotation(rect.rot)
    if abs(spec.angle_deg) < 1e-6 and not spec.mirrored:
        return [(cx + lx, cy + ly) for lx, ly in local_corners]
    return [transform_point(lx, ly, cx, cy, rect.rot) for lx, ly in local_corners]


def _polygon_to_points(poly: Polygon, max_chord_error_mm: float) -> list[tuple[float, float]]:
    """Expand an EAGLE ``<polygon>`` (with optional curved edges) into flat 2D vertices."""
    verts = poly.vertices
    if len(verts) < 3:
        return []
    pts: list[tuple[float, float]] = []
    n = len(verts)
    for i in range(n):
        v1 = verts[i]
        v2 = verts[(i + 1) % n]
        seg = discretize_arc(
            v1.x_mm,
            v1.y_mm,
            v2.x_mm,
            v2.y_mm,
            v1.curve_deg,
            max_chord_error_mm=max_chord_error_mm,
        )
        pts.extend(seg[:-1])
    return pts


def _restrict_target(
    layer: int,
    num_to_name: dict[int, str],
) -> tuple[str, str] | None:
    """Map EAGLE restrict layer numbers (41/42/43) to Specctra ``(keepout_tag, layer_name)``."""
    if layer == LAYER_TRESTRICT and 1 in num_to_name:
        return ("wire_keepout", num_to_name[1])
    if layer == LAYER_BRESTRICT and 16 in num_to_name:
        return ("wire_keepout", num_to_name[16])
    if layer == LAYER_VRESTRICT:
        return ("via_keepout", "signal")
    return None


def _build_keepout_nodes(
    rectangles: list[Rectangle],
    polygons: list[Polygon],
    circles: list[Circle],
    holes: list[Hole],
    num_to_name: dict[int, str],
    dim_clearance_mm: float,
    max_chord_error_mm: float,
) -> list[list[object]]:
    """Emit Specctra keepout S-expression nodes for restrict layers and mechanical holes."""
    nodes: list[list[object]] = []

    for rect in rectangles:
        target = _restrict_target(rect.layer, num_to_name)
        if target is None:
            continue
        ko_tag, layer_name = target
        corners = _rect_to_polygon_points(rect)
        coords = [c for pt in corners for c in (_fmt(pt[0]), _fmt(pt[1]))]
        nodes.append([ko_tag, ["polygon", layer_name, "0", *coords]])

    for poly in polygons:
        target = _restrict_target(poly.layer, num_to_name)
        if target is None:
            continue
        ko_tag, layer_name = target
        pts = _polygon_to_points(poly, max_chord_error_mm)
        if len(pts) < 3:
            continue
        coords = [c for pt in pts for c in (_fmt(pt[0]), _fmt(pt[1]))]
        nodes.append([ko_tag, ["polygon", layer_name, "0", *coords]])

    for circ in circles:
        target = _restrict_target(circ.layer, num_to_name)
        if target is None:
            continue
        ko_tag, layer_name = target
        diam = 2.0 * circ.radius_mm + circ.width_mm
        if diam > 0:
            nodes.append(
                [ko_tag, ["circ", layer_name, _fmt(diam), _fmt(circ.x_mm), _fmt(circ.y_mm)]]
            )

    for hole in holes:
        keepout_diam = hole.drill_mm + 2.0 * dim_clearance_mm
        if keepout_diam > 0:
            nodes.append(
                [
                    "keepout",
                    ["circ", "signal", _fmt(keepout_diam), _fmt(hole.x_mm), _fmt(hole.y_mm)],
                ]
            )

    return nodes


def _pad_shape_node(layer_name: str, shape: str, diam_mm: float) -> list[object]:
    """Build a Specctra ``(shape ...)`` entry for one copper layer of a THT pad."""
    shape_l = (shape or "round").lower()
    r = diam_mm * 0.5

    if shape_l == "square":
        return ["shape", ["rect", layer_name, _fmt(-r), _fmt(-r), _fmt(r), _fmt(r)]]

    if shape_l == "octagon":
        # Regular octagon inscribed in square [-r, r] x [-r, r].
        k = r * (math.sqrt(2.0) - 1.0)
        verts = [
            (-k, -r),
            (k, -r),
            (r, -k),
            (r, k),
            (k, r),
            (-k, r),
            (-r, k),
            (-r, -k),
        ]
        coords = [c for pt in verts for c in (_fmt(pt[0]), _fmt(pt[1]))]
        return ["shape", ["polygon", layer_name, "0", *coords]]

    if shape_l == "long":
        # EAGLE default elongation (100%): stadium of total length 2 * diam.
        dx = r
        return ["shape", ["path", layer_name, _fmt(diam_mm), _fmt(-dx), "0", _fmt(dx), "0"]]

    if shape_l == "offset":
        # EAGLE offset pad: stadium extending from (0, 0) to (+diam, 0).
        return ["shape", ["path", layer_name, _fmt(diam_mm), "0", "0", _fmt(diam_mm), "0"]]

    # Default: circular pad.
    return ["shape", ["circle", layer_name, _fmt(diam_mm)]]


class DsnExporter:
    """Translates a CadSoft EAGLE v6 :class:`Board` into Specctra DSN format."""

    def __init__(self, board: Board, options: DsnExportOptions | None = None) -> None:
        self.board = board
        self.options = options or DsnExportOptions()
        self.warnings: list[str] = []
        self.active_layers, self.layer_num_to_name, self.layer_name_to_num = build_layer_maps(
            board
        )
        # Deduplicated padstack registry: key -> (name, s-expr node)
        self._padstacks: dict[tuple[object, ...], tuple[str, list[object]]] = {}
        self._via_padstacks: dict[str, tuple[float, float, str]] = {}
        self._outer_boundary_pts: list[tuple[float, float]] = []
        self.power_planes: dict[int, str] = {}

    def _detect_power_planes(self, board_area_mm2: float) -> dict[int, str]:
        """Identify dedicated inner power/ground plane layers (layers 2..15).

        An inner copper layer is classified as a Specctra ``(type power)`` plane
        when either:
        - Explicitly declared in ``options.power_layers``, or
        - ``options.auto_detect_planes`` is enabled, the layer is not excluded by
          ``options.signal_layers``, all copper pours on that layer belong to a
          single signal, and their combined area covers at least
          ``options.plane_area_threshold`` of the board outline area.
        """
        planes: dict[int, str] = {}

        # Explicit overrides first.
        for lyr_num, net_name in self.options.power_layers.items():
            if lyr_num in self.layer_num_to_name:
                planes[lyr_num] = net_name
            else:
                self.warnings.append(
                    f"Ignoring --power-layer {lyr_num}={net_name}: layer {lyr_num} is not active."
                )

        if not self.options.auto_detect_planes:
            return planes

        # Group signal polygons by inner copper layer (2..15).
        polys_by_layer: dict[int, list[tuple[str, Polygon]]] = {}
        for sig in self.board.signals.values():
            for poly in sig.polygons:
                if 2 <= poly.layer <= 15 and poly.layer in self.layer_num_to_name:
                    polys_by_layer.setdefault(poly.layer, []).append((sig.name, poly))

        for lyr_num, entries in sorted(polys_by_layer.items()):
            if lyr_num in planes or lyr_num in self.options.signal_layers:
                continue
            net_names = {sig_name for sig_name, _ in entries}
            if len(net_names) != 1:
                continue
            total_area = sum(
                polygon_area(_polygon_to_points(poly, self.options.max_chord_error_mm))
                for _, poly in entries
            )
            min_plane_area = board_area_mm2 * self.options.plane_area_threshold
            if board_area_mm2 <= 0.0 or total_area >= min_plane_area:
                planes[lyr_num] = next(iter(net_names))

        return planes

    def _register_tht_padstack(self, pad: Pad) -> str:
        """Register (or reuse) a through-hole padstack across all active copper layers."""
        dru = self.board.design_rules
        diam_top = compute_restring_diameter(
            pad.drill_mm,
            pad.diameter_mm,
            dru.rv_pad_top,
            dru.rl_min_pad_top_mm,
            dru.rl_max_pad_top_mm,
        )
        diam_inner = compute_restring_diameter(
            pad.drill_mm,
            pad.diameter_mm,
            dru.rv_pad_inner,
            dru.rl_min_pad_inner_mm,
            dru.rl_max_pad_inner_mm,
        )
        diam_bottom = compute_restring_diameter(
            pad.drill_mm,
            pad.diameter_mm,
            dru.rv_pad_bottom,
            dru.rl_min_pad_bottom_mm,
            dru.rl_max_pad_bottom_mm,
        )
        shape = (pad.shape or "round").lower()
        key = (
            "tht",
            shape,
            round(diam_top, 4),
            round(diam_inner, 4),
            round(diam_bottom, 4),
        )
        if key in self._padstacks:
            return self._padstacks[key][0]

        name = f"Pad_{shape}_{int(round(diam_top * 1000))}u_{len(self._padstacks)}"
        shapes: list[list[object]] = []
        for lyr_num in self.active_layers:
            lyr_name = self.layer_num_to_name[lyr_num]
            if lyr_num == 1:
                d = diam_top
                lyr_shape = shape
            elif lyr_num == 16:
                d = diam_bottom
                lyr_shape = shape
            else:
                d = diam_inner
                lyr_shape = "round"
            shapes.append(_pad_shape_node(lyr_name, lyr_shape, d))

        node: list[object] = ["padstack", name, *shapes, ["attach", "off"]]
        self._padstacks[key] = (name, node)
        return name

    def _register_smd_padstack(self, smd: Smd) -> str:
        """Register (or reuse) an SMD padstack on its native copper layer.

        Preserves circular BGA ball pads (``roundness == 100`` and ``dx == dy``)
        as Specctra ``(circle ...)`` shapes and obround ``roundness == 100`` pads
        as ``(path ...)`` stadium shapes so diagonal clearance between adjacent
        BGA balls is not artificially reduced by square corners.
        """
        lyr_num = smd.layer if smd.layer in self.layer_num_to_name else self.active_layers[0]
        lyr_name = self.layer_num_to_name[lyr_num]
        is_round = smd.roundness >= 100
        key = ("smd", lyr_name, round(smd.dx_mm, 4), round(smd.dy_mm, 4), is_round)
        if key in self._padstacks:
            return self._padstacks[key][0]

        if is_round and abs(smd.dx_mm - smd.dy_mm) < 1e-4:
            name = f"SmdCirc_{lyr_name}_{int(round(smd.dx_mm * 1000))}u"
            shape_node: list[object] = ["shape", ["circle", lyr_name, _fmt(smd.dx_mm)]]
        elif is_round:
            name = (
                f"SmdOval_{lyr_name}_"
                f"{int(round(smd.dx_mm * 1000))}x{int(round(smd.dy_mm * 1000))}u"
            )
            w = min(smd.dx_mm, smd.dy_mm)
            span = (max(smd.dx_mm, smd.dy_mm) - w) * 0.5
            if smd.dx_mm >= smd.dy_mm:
                path_shape = ["path", lyr_name, _fmt(w), _fmt(-span), "0", _fmt(span), "0"]
            else:
                path_shape = ["path", lyr_name, _fmt(w), "0", _fmt(-span), "0", _fmt(span)]
            shape_node = ["shape", path_shape]
        else:
            name = f"Smd_{lyr_name}_{int(round(smd.dx_mm * 1000))}x{int(round(smd.dy_mm * 1000))}u"
            hx = smd.dx_mm * 0.5
            hy = smd.dy_mm * 0.5
            shape_node = ["shape", ["rect", lyr_name, _fmt(-hx), _fmt(-hy), _fmt(hx), _fmt(hy)]]

        node: list[object] = ["padstack", name, shape_node, ["attach", "off"]]
        self._padstacks[key] = (name, node)
        return name

    def _register_via_padstack(
        self,
        drill_mm: float,
        specified_diam_mm: float = 0.0,
        extent: str | None = None,
    ) -> str:
        """Register (or reuse) a circular via padstack and record its EAGLE parameters."""
        dru = self.board.design_rules
        eff_drill = drill_mm if drill_mm > 0 else dru.min_drill_mm
        diam_outer = compute_restring_diameter(
            eff_drill,
            specified_diam_mm,
            dru.rv_via_outer,
            dru.rl_min_via_outer_mm,
            dru.rl_max_via_outer_mm,
        )
        diam_inner = compute_restring_diameter(
            eff_drill,
            specified_diam_mm,
            dru.rv_via_inner,
            dru.rl_min_via_inner_mm,
            dru.rl_max_via_inner_mm,
        )
        eff_extent = extent or f"{self.active_layers[0]}-{self.active_layers[-1]}"

        # Parse extent range (e.g. "1-16") to determine covered copper layers.
        start_lyr, end_lyr = self.active_layers[0], self.active_layers[-1]
        if "-" in eff_extent:
            parts = eff_extent.split("-", 1)
            try:
                start_lyr, end_lyr = int(parts[0]), int(parts[1])
            except ValueError:
                pass
        covered_layers = [n for n in self.active_layers if start_lyr <= n <= end_lyr]
        if not covered_layers:
            covered_layers = list(self.active_layers)

        key = (
            "via",
            round(eff_drill, 4),
            round(diam_outer, 4),
            tuple(covered_layers),
        )
        if key in self._padstacks:
            return self._padstacks[key][0]

        name = (
            f"Via_{int(round(diam_outer * 1000))}u_"
            f"D{int(round(eff_drill * 1000))}u_{start_lyr}_{end_lyr}"
        )
        shapes: list[list[object]] = []
        for lyr_num in covered_layers:
            lyr_name = self.layer_num_to_name[lyr_num]
            d = diam_outer if lyr_num in (1, 16) else diam_inner
            shapes.append(["shape", ["circle", lyr_name, _fmt(d)]])

        node: list[object] = ["padstack", name, *shapes, ["attach", "off"]]
        self._padstacks[key] = (name, node)
        self._via_padstacks[name] = (eff_drill, diam_outer, f"{start_lyr}-{end_lyr}")
        return name

    def _build_boundary_nodes(self) -> tuple[list[object], list[list[object]]]:
        """Build ``(boundary ...)`` and any secondary cutout ``(keepout ...)`` nodes."""
        dim_wires = [w for w in self.board.plain_wires if w.layer == LAYER_DIMENSION]
        loops = chain_outline_wires(
            dim_wires,
            max_chord_error_mm=self.options.max_chord_error_mm,
        )

        cutout_keepouts: list[list[object]] = []
        if loops and len(loops[0]) >= 3:
            outer = loops[0]
            self._outer_boundary_pts = list(outer)
            coords = [c for pt in outer for c in (_fmt(pt[0]), _fmt(pt[1]))]
            boundary_node: list[object] = ["boundary", ["path", "pcb", "0", *coords]]
            for inner_loop in loops[1:]:
                if len(inner_loop) >= 3:
                    inner_coords = [c for pt in inner_loop for c in (_fmt(pt[0]), _fmt(pt[1]))]
                    cutout_keepouts.append(["keepout", ["polygon", "signal", "0", *inner_coords]])
            return boundary_node, cutout_keepouts

        # Fallback: derive bounding box from placed elements & plain wires.
        self.warnings.append(
            "No closed Layer 20 (Dimension) outline found; falling back to padded bounding box."
        )
        xs = [e.x_mm for e in self.board.elements.values()]
        ys = [e.y_mm for e in self.board.elements.values()]
        for w in self.board.plain_wires:
            xs.extend([w.x1_mm, w.x2_mm])
            ys.extend([w.y1_mm, w.y2_mm])
        if not xs or not ys:
            x0, y0, x1, y1 = 0.0, 0.0, 100.0, 100.0
        else:
            pad = 5.0
            x0, y0, x1, y1 = min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad
        self._outer_boundary_pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        boundary_node = [
            "boundary",
            ["rect", "pcb", _fmt(x0), _fmt(y0), _fmt(x1), _fmt(y1)],
        ]
        return boundary_node, cutout_keepouts

    def _build_plane_nodes(self) -> list[list[object]]:
        """Build Specctra ``(plane "<net>" (polygon <layer> 0 ...))`` nodes."""
        nodes: list[list[object]] = []
        for lyr_num, net_name in sorted(self.power_planes.items()):
            lyr_name = self.layer_num_to_name[lyr_num]
            sig = self.board.signals.get(net_name)
            emitted_any = False
            if sig is not None:
                for poly in sig.polygons:
                    if poly.layer != lyr_num:
                        continue
                    pts = _polygon_to_points(poly, self.options.max_chord_error_mm)
                    if len(pts) < 3:
                        continue
                    coords = [c for pt in pts for c in (_fmt(pt[0]), _fmt(pt[1]))]
                    plane_node: list[object] = [
                        "plane",
                        QuotedString(net_name),
                        ["polygon", lyr_name, "0", *coords],
                    ]
                    nodes.append(plane_node)
                    emitted_any = True
            # If a power layer was forced via --power-layer without an existing polygon,
            # synthesize a full-board plane from the outer boundary.
            if not emitted_any and len(self._outer_boundary_pts) >= 3:
                coords = [c for pt in self._outer_boundary_pts for c in (_fmt(pt[0]), _fmt(pt[1]))]
                nodes.append(["plane", QuotedString(net_name), ["polygon", lyr_name, "0", *coords]])
        return nodes

    def _build_structure(
        self,
        boundary_node: list[object],
        cutout_keepouts: list[list[object]],
        default_via_name: str,
        all_via_names: list[str],
    ) -> list[object]:
        """Build the Specctra ``(structure ...)`` section."""
        dru = self.board.design_rules
        children: list[object] = []

        for idx, lyr_num in enumerate(self.active_layers):
            lyr_name = self.layer_num_to_name[lyr_num]
            if lyr_num in self.power_planes:
                net_name = self.power_planes[lyr_num]
                children.append(
                    [
                        "layer",
                        lyr_name,
                        ["type", "power"],
                        ["use_net", QuotedString(net_name)],
                        ["property", ["index", idx]],
                    ]
                )
            else:
                children.append(
                    ["layer", lyr_name, ["type", "signal"], ["property", ["index", idx]]]
                )

        children.append(boundary_node)
        children.append(["snap_angle", "fortyfive_degree"])
        children.extend(self._build_plane_nodes())
        if self.options.include_keepouts:
            children.extend(cutout_keepouts)
            # Board-level keepouts (tRestrict, bRestrict, vRestrict, mechanical holes).
            children.extend(
                _build_keepout_nodes(
                    self.board.plain_rectangles,
                    self.board.plain_polygons,
                    self.board.plain_circles,
                    self.board.plain_holes,
                    self.layer_num_to_name,
                    dru.md_copper_dimension_mm,
                    self.options.max_chord_error_mm,
                )
            )

        # Declared vias (default via first).
        via_list = [default_via_name] + [v for v in all_via_names if v != default_via_name]
        children.append(["via", *via_list])

        # Global DRU rules.
        rule_node: list[object] = [
            "rule",
            ["width", _fmt(dru.min_width_mm)],
            ["clearance", _fmt(dru.md_wire_wire_mm)],
            ["clearance", _fmt(dru.md_wire_wire_mm), ["type", "wire_wire"]],
            ["clearance", _fmt(dru.md_wire_pad_mm), ["type", "wire_pad"]],
            ["clearance", _fmt(dru.md_wire_via_mm), ["type", "wire_via"]],
            ["clearance", _fmt(dru.md_pad_pad_mm), ["type", "pad_pad"]],
            ["clearance", _fmt(dru.md_pad_via_mm), ["type", "pad_via"]],
            ["clearance", _fmt(dru.md_via_via_mm), ["type", "via_via"]],
            ["clearance", _fmt(dru.md_smd_pad_mm), ["type", "smd_pad"]],
            ["clearance", _fmt(dru.md_smd_via_mm), ["type", "smd_via"]],
            ["clearance", _fmt(dru.md_smd_smd_mm), ["type", "smd_smd"]],
            ["clearance", _fmt(dru.md_copper_dimension_mm), ["type", "area_wire"]],
            ["clearance", _fmt(dru.md_copper_dimension_mm), ["type", "area_via"]],
        ]
        children.append(rule_node)
        return ["structure", *children]

    def _build_placement_and_images(self) -> tuple[list[object], list[list[object]]]:
        """Build ``(placement ...)`` and ``(image ...)`` nodes for all placed elements."""
        # Group elements by (library, package).
        by_image: dict[tuple[str, str], list[str]] = {}
        for elem_name, elem in self.board.elements.items():
            by_image.setdefault((elem.library, elem.package), []).append(elem_name)

        placement_children: list[object] = [["place_control", ["flip_style", "rotate_first"]]]
        image_nodes: list[list[object]] = []

        for (lib_name, pkg_name), elem_names in by_image.items():
            image_id = f"{lib_name}${pkg_name}"
            comp_places: list[object] = []
            for ename in elem_names:
                elem = self.board.elements[ename]
                side = "Back" if elem.is_mirrored else "Front"
                comp_places.append(
                    [
                        "place",
                        QuotedString(elem.name),
                        _fmt(elem.x_mm),
                        _fmt(elem.y_mm),
                        side,
                        _fmt(elem.angle_deg),
                    ]
                )
            placement_children.append(["component", QuotedString(image_id), *comp_places])

            # Build corresponding library (image ...).
            lib = self.board.libraries.get(lib_name)
            pkg: Package | None = lib.packages.get(pkg_name) if lib else None
            if pkg is None:
                self.warnings.append(
                    f"Package '{pkg_name}' in library '{lib_name}' not found; emitting empty image."
                )
                image_nodes.append(["image", QuotedString(image_id)])
                continue

            img_children: list[object] = []
            if self.options.include_keepouts:
                img_children.extend(
                    _build_keepout_nodes(
                        pkg.rectangles,
                        pkg.polygons,
                        pkg.circles,
                        pkg.holes,
                        self.layer_num_to_name,
                        self.board.design_rules.md_copper_dimension_mm,
                        self.options.max_chord_error_mm,
                    )
                )
            for pad in pkg.pads:
                ps_name = self._register_tht_padstack(pad)
                pad_rot = parse_rotation(pad.rot).angle_deg
                if abs(pad_rot) > 1e-6:
                    img_children.append(
                        [
                            "pin",
                            ps_name,
                            ["rotate", _fmt(pad_rot)],
                            QuotedString(pad.name),
                            _fmt(pad.x_mm),
                            _fmt(pad.y_mm),
                        ]
                    )
                else:
                    img_children.append(
                        ["pin", ps_name, QuotedString(pad.name), _fmt(pad.x_mm), _fmt(pad.y_mm)]
                    )
            for smd in pkg.smds:
                ps_name = self._register_smd_padstack(smd)
                smd_rot = parse_rotation(smd.rot).angle_deg
                if abs(smd_rot) > 1e-6:
                    img_children.append(
                        [
                            "pin",
                            ps_name,
                            ["rotate", _fmt(smd_rot)],
                            QuotedString(smd.name),
                            _fmt(smd.x_mm),
                            _fmt(smd.y_mm),
                        ]
                    )
                else:
                    img_children.append(
                        ["pin", ps_name, QuotedString(smd.name), _fmt(smd.x_mm), _fmt(smd.y_mm)]
                    )

            image_nodes.append(["image", QuotedString(image_id), *img_children])

        return ["placement", *placement_children], image_nodes

    def _build_network(self, default_via_name: str, class_vias: dict[int, str]) -> list[object]:
        """Build the Specctra ``(network ...)`` section (nets and net classes)."""
        children: list[object] = []
        nets_by_class: dict[int, list[str]] = {}

        for sig in self.board.signals.values():
            if not sig.contactrefs:
                continue
            pin_tokens: list[object] = [
                RawToken(f'"{cref.element}"-"{cref.pad}"') for cref in sig.contactrefs
            ]
            children.append(["net", QuotedString(sig.name), ["pins", *pin_tokens]])
            nets_by_class.setdefault(sig.net_class, []).append(sig.name)

        dru = self.board.design_rules
        for cls_num, net_names in sorted(nets_by_class.items()):
            cls = self.board.classes.get(cls_num)
            cls_name = cls.name if cls else f"class_{cls_num}"
            width_mm = cls.width_mm if (cls and cls.width_mm > 0) else dru.min_width_mm
            clr_mm = (
                cls.default_clearance_mm
                if (cls and cls.default_clearance_mm > 0)
                else dru.md_wire_wire_mm
            )
            via_name = class_vias.get(cls_num, default_via_name)

            cls_node: list[object] = [
                "class",
                QuotedString(cls_name),
                *[QuotedString(n) for n in net_names],
                ["circuit", ["use_via", via_name]],
                ["rule", ["width", _fmt(width_mm)], ["clearance", _fmt(clr_mm)]],
            ]
            children.append(cls_node)

        return ["network", *children]

    def _build_wiring(self) -> list[object]:
        """Build the Specctra ``(wiring ...)`` section for pre-routed traces & vias."""
        if not self.options.preserve_existing:
            return ["wiring"]

        children: list[object] = []
        for sig in self.board.signals.values():
            for wire in sig.wires:
                if wire.is_airwire or wire.layer not in self.layer_num_to_name:
                    continue
                lyr_name = self.layer_num_to_name[wire.layer]
                pts = discretize_arc(
                    wire.x1_mm,
                    wire.y1_mm,
                    wire.x2_mm,
                    wire.y2_mm,
                    wire.curve_deg,
                    max_chord_error_mm=self.options.max_chord_error_mm,
                )
                coords = [c for pt in pts for c in (_fmt(pt[0]), _fmt(pt[1]))]
                children.append(
                    [
                        "wire",
                        ["path", lyr_name, _fmt(wire.width_mm), *coords],
                        ["net", QuotedString(sig.name)],
                        ["type", "protect"],
                    ]
                )

            if self.options.include_polygons:
                for poly in sig.polygons:
                    if poly.layer not in self.layer_num_to_name:
                        continue
                    # Dedicated inner power planes are exported via (plane ...) in (structure).
                    if poly.layer in self.power_planes:
                        continue
                    pts = _polygon_to_points(poly, self.options.max_chord_error_mm)
                    if len(pts) < 3:
                        continue
                    lyr_name = self.layer_num_to_name[poly.layer]
                    coords = [c for pt in pts for c in (_fmt(pt[0]), _fmt(pt[1]))]
                    children.append(
                        [
                            "wire",
                            ["poly", lyr_name, _fmt(poly.width_mm), *coords],
                            ["net", QuotedString(sig.name)],
                            ["type", "protect"],
                        ]
                    )

            for via in sig.vias:
                via_ps = self._register_via_padstack(
                    via.drill_mm,
                    specified_diam_mm=via.diameter_mm,
                    extent=via.extent,
                )
                children.append(
                    [
                        "via",
                        via_ps,
                        _fmt(via.x_mm),
                        _fmt(via.y_mm),
                        ["net", QuotedString(sig.name)],
                        ["type", "protect"],
                    ]
                )

        return ["wiring", *children]

    def export(self) -> DsnExportResult:
        """Generate the complete Specctra DSN document and export metadata."""
        # 1. Resolve board outline first so inner-plane area ratios can be computed.
        boundary_node, cutout_keepouts = self._build_boundary_nodes()
        board_area_mm2 = polygon_area(self._outer_boundary_pts)
        self.power_planes = self._detect_power_planes(board_area_mm2)

        # 2. Pre-register default via and net-class vias so structure knows all via names.
        default_via = self._register_via_padstack(self.board.design_rules.min_drill_mm)
        class_vias: dict[int, str] = {}
        for cls_num, cls in self.board.classes.items():
            if cls.drill_mm > 0:
                class_vias[cls_num] = self._register_via_padstack(cls.drill_mm)

        # 3. Build placement, images, wiring, network (this populates all padstacks).
        placement_node, image_nodes = self._build_placement_and_images()
        wiring_node = self._build_wiring()
        network_node = self._build_network(default_via, class_vias)

        # 4. Build structure with layers, power planes, keepouts, vias, and rules.
        all_via_names = list(self._via_padstacks.keys())
        structure_node = self._build_structure(
            boundary_node, cutout_keepouts, default_via, all_via_names
        )

        # 5. Assemble library section (all images followed by all deduplicated padstacks).
        padstack_nodes = [entry[1] for entry in self._padstacks.values()]
        library_node: list[object] = ["library", *image_nodes, *padstack_nodes]

        board_name = Path(self.board.file_path).name or "board.brd"
        pcb_tree: list[object] = [
            "PCB",
            QuotedString(board_name),
            [
                "parser",
                ["string_quote", RawToken('"')],
                ["space_in_quoted_tokens", "on"],
                ["host_cad", "CadSoft"],
                ["host_version", QuotedString(f"EAGLE {self.board.eagle_version}")],
                ["case_sensitive", "off"],
                ["via_rotate_first", "on"],
            ],
            ["resolution", "mm", 100000],
            ["unit", "mm"],
            structure_node,
            placement_node,
            library_node,
            network_node,
            wiring_node,
        ]

        dsn_text = format_sexpr(pcb_tree) + "\n"
        return DsnExportResult(
            dsn_text=dsn_text,
            layer_num_to_name=dict(self.layer_num_to_name),
            layer_name_to_num=dict(self.layer_name_to_num),
            via_padstacks=dict(self._via_padstacks),
            power_planes=dict(self.power_planes),
            warnings=list(self.warnings),
        )


def export_dsn(
    board: Board,
    options: DsnExportOptions | None = None,
) -> DsnExportResult:
    """Convenience wrapper to export a :class:`Board` to Specctra DSN."""
    return DsnExporter(board, options=options).export()
