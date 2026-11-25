"""Specctra Session (``.ses``) parser normalized to millimeters.

Reads FreeRouting's output ``.ses`` S-expression tree, scales coordinates back
to millimeters using the ``(routes (resolution <unit> <multiplier>))`` header,
and extracts routed trace polylines and vias per signal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from eagle6_freerouting.sexpr import SExprList, find_child, find_children, parse_sexpr

# Specctra resolution unit factors to millimeters (before dividing by multiplier).
_SES_UNIT_MM = {
    "mm": 1.0,
    "um": 0.001,
    "mic": 0.001,
    "mil": 0.0254,
    "inch": 25.4,
    "in": 25.4,
}

# Pattern matching our DSN via padstack naming: Via_<diam>u_D<drill>u_<start>_<end>
_VIA_NAME_RE = re.compile(r"^Via_(\d+)u_D(\d+)u_(\d+)_(\d+)$", re.IGNORECASE)
_ROUTE_LAYER_RE = re.compile(r"^(?:Route|Inner|Signal|L)?(\d+)$", re.IGNORECASE)


class SesParseError(ValueError):
    """Raised when a Specctra ``.ses`` file is malformed or missing ``(routes)``."""


@dataclass(frozen=True)
class SesViaPadstack:
    """Via padstack geometry resolved from ``(library_out)`` or DSN metadata."""

    name: str
    drill_mm: float
    diameter_mm: float
    extent: str = "1-16"


@dataclass(frozen=True)
class SesWire:
    """Single routed polyline trace from ``(network_out)`` in millimeters."""

    net: str
    layer_name: str
    layer_num: int
    width_mm: float
    points_mm: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class SesVia:
    """Single routed via from ``(network_out)`` in millimeters."""

    net: str
    padstack_name: str
    x_mm: float
    y_mm: float
    drill_mm: float
    diameter_mm: float
    extent: str = "1-16"


@dataclass
class SessionRoutes:
    """Parsed contents of a Specctra ``.ses`` routing session."""

    source_name: str
    wires: list[SesWire] = field(default_factory=list)
    vias: list[SesVia] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _resolution_scale_mm(routes_node: SExprList) -> float:
    """Compute multiplier converting ``.ses`` integer coordinates to millimeters."""
    res_node = find_child(routes_node, "resolution")
    if res_node is None or len(res_node) < 3:
        raise SesParseError("Missing or malformed (resolution <unit> <multiplier>) in .ses")
    unit = str(res_node[1]).lower()
    if unit not in _SES_UNIT_MM:
        raise SesParseError(f"Unsupported .ses resolution unit: '{unit}'")
    try:
        multiplier = float(str(res_node[2]))
    except ValueError as exc:
        raise SesParseError(f"Invalid .ses resolution multiplier: '{res_node[2]}'") from exc
    if multiplier <= 0:
        raise SesParseError(f"Non-positive .ses resolution multiplier: {multiplier}")
    return _SES_UNIT_MM[unit] / multiplier


def _resolve_layer_num(
    layer_name: str,
    layer_name_to_num: dict[str, int] | None,
) -> int:
    """Map a Specctra layer name back to an EAGLE copper layer number (1..16)."""
    if layer_name_to_num and layer_name in layer_name_to_num:
        return layer_name_to_num[layer_name]
    lower = layer_name.strip().lower()
    if lower in ("top", "f.cu", "front", "1"):
        return 1
    if lower in ("bottom", "b.cu", "back", "16"):
        return 16
    match = _ROUTE_LAYER_RE.match(layer_name.strip())
    if match:
        num = int(match.group(1))
        if 1 <= num <= 16:
            return num
    raise SesParseError(
        f"Cannot map Specctra layer '{layer_name}' to an EAGLE copper layer (1..16)"
    )


def _parse_library_out_vias(
    routes_node: SExprList,
    scale_mm: float,
    dsn_via_padstacks: dict[str, tuple[float, float, str]] | None,
    default_drill_mm: float,
    default_extent: str,
) -> dict[str, SesViaPadstack]:
    """Build a lookup table of via padstack names -> ``(drill_mm, diameter_mm, extent)``."""
    vias: dict[str, SesViaPadstack] = {}

    # Seed from DSN metadata if provided.
    if dsn_via_padstacks:
        for name, (drill_mm, diam_mm, extent) in dsn_via_padstacks.items():
            vias[name] = SesViaPadstack(
                name=name,
                drill_mm=drill_mm,
                diameter_mm=diam_mm,
                extent=extent,
            )

    lib_out = find_child(routes_node, "library_out")
    if lib_out is None:
        return vias

    for ps_node in find_children(lib_out, "padstack"):
        if len(ps_node) < 2:
            continue
        ps_name = str(ps_node[1])
        if ps_name in vias:
            continue

        # Parse diameter from (shape (circle <layer> <diam> ...))
        diam_mm = 0.0
        for shape_node in find_children(ps_node, "shape"):
            circ = find_child(shape_node, "circle")
            if circ is not None and len(circ) >= 3:
                try:
                    diam_mm = max(diam_mm, float(str(circ[2])) * scale_mm)
                except ValueError:
                    pass

        # Recover drill & extent from our structured padstack name if present.
        drill_mm = default_drill_mm
        extent = default_extent
        match = _VIA_NAME_RE.match(ps_name)
        if match:
            if diam_mm <= 0.0:
                diam_mm = int(match.group(1)) / 1000.0
            drill_mm = int(match.group(2)) / 1000.0
            extent = f"{match.group(3)}-{match.group(4)}"
        elif diam_mm <= 0.0:
            diam_mm = drill_mm * 1.8

        vias[ps_name] = SesViaPadstack(
            name=ps_name,
            drill_mm=drill_mm,
            diameter_mm=diam_mm,
            extent=extent,
        )

    return vias


def parse_ses_text(
    ses_text: str,
    layer_name_to_num: dict[str, int] | None = None,
    dsn_via_padstacks: dict[str, tuple[float, float, str]] | None = None,
    default_via_drill_mm: float = 0.6096,
    default_via_extent: str = "1-16",
) -> SessionRoutes:
    """Parse Specctra ``.ses`` text into mm-normalized routed wires and vias."""
    root = parse_sexpr(ses_text)
    if not root or str(root[0]).lower() != "session":
        raise SesParseError("Root S-expression is not (session ...)")

    source_name = str(root[1]) if len(root) > 1 else ""
    routes_node = find_child(root, "routes")
    if routes_node is None:
        raise SesParseError("Missing (routes ...) section in .ses")

    scale_mm = _resolution_scale_mm(routes_node)
    via_table = _parse_library_out_vias(
        routes_node,
        scale_mm,
        dsn_via_padstacks,
        default_via_drill_mm,
        default_via_extent,
    )

    session = SessionRoutes(source_name=source_name)
    net_out = find_child(routes_node, "network_out")
    if net_out is None:
        session.warnings.append("No (network_out ...) section found in .ses; 0 routes extracted.")
        return session

    for net_node in find_children(net_out, "net"):
        if len(net_node) < 2:
            continue
        net_name = str(net_node[1])

        for wire_node in find_children(net_node, "wire"):
            path_node = find_child(wire_node, "path")
            if path_node is None or len(path_node) < 7:
                continue
            layer_name = str(path_node[1])
            try:
                layer_num = _resolve_layer_num(layer_name, layer_name_to_num)
            except SesParseError as exc:
                session.warnings.append(str(exc))
                continue

            try:
                width_mm = float(str(path_node[2])) * scale_mm
                raw_coords = [float(str(tok)) * scale_mm for tok in path_node[3:]]
            except ValueError:
                session.warnings.append(f"Skipping malformed path coordinates on net '{net_name}'.")
                continue

            if len(raw_coords) < 4 or len(raw_coords) % 2 != 0:
                continue

            pts = tuple(
                (raw_coords[i], raw_coords[i + 1]) for i in range(0, len(raw_coords), 2)
            )
            session.wires.append(
                SesWire(
                    net=net_name,
                    layer_name=layer_name,
                    layer_num=layer_num,
                    width_mm=width_mm,
                    points_mm=pts,
                )
            )

        for via_node in find_children(net_node, "via"):
            if len(via_node) < 4:
                continue
            ps_name = str(via_node[1])
            try:
                x_mm = float(str(via_node[2])) * scale_mm
                y_mm = float(str(via_node[3])) * scale_mm
            except ValueError:
                session.warnings.append(f"Skipping malformed via coordinates on net '{net_name}'.")
                continue

            ps_info = via_table.get(ps_name)
            if ps_info is not None:
                drill_mm = ps_info.drill_mm
                diam_mm = ps_info.diameter_mm
                extent = ps_info.extent
            else:
                drill_mm = default_via_drill_mm
                diam_mm = default_via_drill_mm * 1.8
                extent = default_via_extent

            session.vias.append(
                SesVia(
                    net=net_name,
                    padstack_name=ps_name,
                    x_mm=x_mm,
                    y_mm=y_mm,
                    drill_mm=drill_mm,
                    diameter_mm=diam_mm,
                    extent=extent,
                )
            )

    return session


def parse_ses_file(
    ses_path: str | Path,
    layer_name_to_num: dict[str, int] | None = None,
    dsn_via_padstacks: dict[str, tuple[float, float, str]] | None = None,
    default_via_drill_mm: float = 0.6096,
    default_via_extent: str = "1-16",
) -> SessionRoutes:
    """Read and parse a Specctra ``.ses`` file from disk."""
    path = Path(ses_path)
    if not path.is_file():
        raise FileNotFoundError(f"SES file not found: {path}")
    return parse_ses_text(
        path.read_text(encoding="utf-8", errors="replace"),
        layer_name_to_num=layer_name_to_num,
        dsn_via_padstacks=dsn_via_padstacks,
        default_via_drill_mm=default_via_drill_mm,
        default_via_extent=default_via_extent,
    )
