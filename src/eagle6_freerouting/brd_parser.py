"""Read-only CadSoft EAGLE v6.6.0 ``.brd`` and ``.dru`` parser.

Safety invariants:
- Source ``.brd`` files are opened strictly read-only.
- XML parsing uses ``lxml.etree.XMLParser(resolve_entities=False, no_network=True)``
  to prevent XXE/network access.
- Pre-v6 binary EAGLE files (magic bytes ``0x10 0x00``, ``0x10 0x80``, or NUL
  bytes in the header) are rejected with :class:`LegacyBinaryFormatError`.
"""

from __future__ import annotations

import re
from pathlib import Path

from lxml import etree

from eagle6_freerouting.models import (
    Board,
    BoardElement,
    Circle,
    ContactRef,
    DesignRules,
    Hole,
    Layer,
    Library,
    NetClass,
    Package,
    Pad,
    Polygon,
    PolygonVertex,
    Rectangle,
    Signal,
    Smd,
    Via,
    Wire,
)

# Unit conversion factors to millimeters for EAGLE DRU/class values.
_UNIT_TO_MM = {
    "mm": 1.0,
    "mil": 0.0254,
    "inch": 25.4,
    "in": 25.4,
    "mic": 0.001,
    "um": 0.001,
}
_VALUE_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([a-zA-Z]*)\s*$")


class LegacyBinaryFormatError(ValueError):
    """Raised when a pre-v6 binary EAGLE ``.brd`` file is supplied."""


class BoardParseError(ValueError):
    """Raised when an EAGLE ``.brd`` or ``.dru`` file cannot be parsed."""


def parse_eagle_length_mm(raw: str | None, default_mm: float = 0.0) -> float:
    """Convert an EAGLE dimension string (e.g., ``'8mil'``, ``'0.254mm'``, ``'10'``) to mm.

    Bare numeric values (without unit suffix) are interpreted as millimeters,
    matching EAGLE v6 XML attribute storage.
    """
    if raw is None:
        return default_mm
    text = raw.strip()
    if not text:
        return default_mm
    match = _VALUE_RE.match(text)
    if not match:
        return default_mm
    value = float(match.group(1))
    unit = match.group(2).lower()
    if not unit:
        return value
    factor = _UNIT_TO_MM.get(unit)
    if factor is None:
        return default_mm
    return value * factor


def _parse_float(raw: str | None, default: float = 0.0) -> float:
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _parse_int(raw: str | None, default: int = 0) -> int:
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def detect_legacy_binary(path: Path) -> bool:
    """Return True if *path* appears to be a pre-v6 binary EAGLE file."""
    with path.open("rb") as fh:
        header = fh.read(512)
    if not header:
        return False
    if header.startswith((b"\x10\x00", b"\x10\x80")):
        return True
    if b"\x00" in header:
        return True
    stripped = header.lstrip()
    return not stripped.startswith(b"<")


def _apply_dru_params(rules: DesignRules, params: dict[str, str]) -> DesignRules:
    """Populate typed :class:`DesignRules` fields from raw EAGLE DRU key-value pairs."""
    rules.raw_params.update(params)

    if "layerSetup" in params:
        rules.layer_setup = params["layerSetup"]

    length_map = {
        "msWidth": "min_width_mm",
        "msDrill": "min_drill_mm",
        "mdWireWire": "md_wire_wire_mm",
        "mdWirePad": "md_wire_pad_mm",
        "mdWireVia": "md_wire_via_mm",
        "mdPadPad": "md_pad_pad_mm",
        "mdPadVia": "md_pad_via_mm",
        "mdViaVia": "md_via_via_mm",
        "mdSmdPad": "md_smd_pad_mm",
        "mdSmdVia": "md_smd_via_mm",
        "mdSmdSmd": "md_smd_smd_mm",
        "mdCopperDimension": "md_copper_dimension_mm",
        "mdDrill": "md_drill_mm",
        "rlMinPadTop": "rl_min_pad_top_mm",
        "rlMaxPadTop": "rl_max_pad_top_mm",
        "rlMinPadInner": "rl_min_pad_inner_mm",
        "rlMaxPadInner": "rl_max_pad_inner_mm",
        "rlMinPadBottom": "rl_min_pad_bottom_mm",
        "rlMaxPadBottom": "rl_max_pad_bottom_mm",
        "rlMinViaOuter": "rl_min_via_outer_mm",
        "rlMaxViaOuter": "rl_max_via_outer_mm",
        "rlMinViaInner": "rl_min_via_inner_mm",
        "rlMaxViaInner": "rl_max_via_inner_mm",
    }
    for dru_key, attr in length_map.items():
        if dru_key in params:
            setattr(rules, attr, parse_eagle_length_mm(params[dru_key], getattr(rules, attr)))

    ratio_map = {
        "rvPadTop": "rv_pad_top",
        "rvPadInner": "rv_pad_inner",
        "rvPadBottom": "rv_pad_bottom",
        "rvViaOuter": "rv_via_outer",
        "rvViaInner": "rv_via_inner",
    }
    for dru_key, attr in ratio_map.items():
        if dru_key in params:
            setattr(rules, attr, _parse_float(params[dru_key], getattr(rules, attr)))

    return rules


def parse_dru_file(dru_path: str | Path, base_rules: DesignRules | None = None) -> DesignRules:
    """Parse a standalone EAGLE ``.dru`` text file into :class:`DesignRules`."""
    path = Path(dru_path)
    if not path.is_file():
        raise FileNotFoundError(f"DRU file not found: {path}")

    rules = base_rules if base_rules is not None else DesignRules(name=path.stem)
    params: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, val = stripped.split("=", 1)
        params[key.strip()] = val.strip()

    return _apply_dru_params(rules, params)


def _parse_wire(el: etree._Element) -> Wire:
    return Wire(
        x1_mm=_parse_float(el.get("x1")),
        y1_mm=_parse_float(el.get("y1")),
        x2_mm=_parse_float(el.get("x2")),
        y2_mm=_parse_float(el.get("y2")),
        width_mm=_parse_float(el.get("width")),
        layer=_parse_int(el.get("layer")),
        curve_deg=_parse_float(el.get("curve")),
        extent=el.get("extent"),
    )


def _parse_polygon(el: etree._Element) -> Polygon:
    vertices = tuple(
        PolygonVertex(
            x_mm=_parse_float(v.get("x")),
            y_mm=_parse_float(v.get("y")),
            curve_deg=_parse_float(v.get("curve")),
        )
        for v in el.findall("vertex")
    )
    isolate_raw = el.get("isolate")
    return Polygon(
        layer=_parse_int(el.get("layer")),
        width_mm=_parse_float(el.get("width")),
        vertices=vertices,
        isolate_mm=_parse_float(isolate_raw) if isolate_raw is not None else None,
        rank=_parse_int(el.get("rank"), 0),
    )


def _parse_package(el: etree._Element) -> Package:
    pkg = Package(name=el.get("name", ""))
    for pad_el in el.findall("pad"):
        pkg.pads.append(
            Pad(
                name=pad_el.get("name", ""),
                x_mm=_parse_float(pad_el.get("x")),
                y_mm=_parse_float(pad_el.get("y")),
                drill_mm=_parse_float(pad_el.get("drill")),
                diameter_mm=_parse_float(pad_el.get("diameter"), 0.0),
                shape=pad_el.get("shape", "round"),
                rot=pad_el.get("rot", "R0"),
            )
        )
    for smd_el in el.findall("smd"):
        pkg.smds.append(
            Smd(
                name=smd_el.get("name", ""),
                x_mm=_parse_float(smd_el.get("x")),
                y_mm=_parse_float(smd_el.get("y")),
                dx_mm=_parse_float(smd_el.get("dx")),
                dy_mm=_parse_float(smd_el.get("dy")),
                layer=_parse_int(smd_el.get("layer"), 1),
                roundness=_parse_int(smd_el.get("roundness"), 0),
                rot=smd_el.get("rot", "R0"),
            )
        )
    for hole_el in el.findall("hole"):
        pkg.holes.append(
            Hole(
                x_mm=_parse_float(hole_el.get("x")),
                y_mm=_parse_float(hole_el.get("y")),
                drill_mm=_parse_float(hole_el.get("drill")),
            )
        )
    for wire_el in el.findall("wire"):
        pkg.wires.append(_parse_wire(wire_el))
    for rect_el in el.findall("rectangle"):
        pkg.rectangles.append(
            Rectangle(
                x1_mm=_parse_float(rect_el.get("x1")),
                y1_mm=_parse_float(rect_el.get("y1")),
                x2_mm=_parse_float(rect_el.get("x2")),
                y2_mm=_parse_float(rect_el.get("y2")),
                layer=_parse_int(rect_el.get("layer")),
                rot=rect_el.get("rot", "R0"),
            )
        )
    for poly_el in el.findall("polygon"):
        pkg.polygons.append(_parse_polygon(poly_el))
    for circ_el in el.findall("circle"):
        pkg.circles.append(
            Circle(
                x_mm=_parse_float(circ_el.get("x")),
                y_mm=_parse_float(circ_el.get("y")),
                radius_mm=_parse_float(circ_el.get("radius")),
                width_mm=_parse_float(circ_el.get("width")),
                layer=_parse_int(circ_el.get("layer")),
            )
        )
    return pkg


def parse_board(brd_path: str | Path, dru_path: str | Path | None = None) -> Board:
    """Parse a CadSoft EAGLE v6 ``.brd`` XML file into a :class:`Board` model.

    Args:
        brd_path: Path to the ``.brd`` file (opened strictly read-only).
        dru_path: Optional external ``.dru`` file whose parameters override the
            board's embedded ``<designrules>``.

    Raises:
        FileNotFoundError: If *brd_path* (or *dru_path*) does not exist.
        LegacyBinaryFormatError: If *brd_path* is a pre-v6 binary EAGLE file.
        BoardParseError: If the XML structure is malformed or missing ``<board>``.
    """
    path = Path(brd_path)
    if not path.is_file():
        raise FileNotFoundError(f"Board file not found: {path}")

    if detect_legacy_binary(path):
        raise LegacyBinaryFormatError(
            f"'{path}' appears to be a pre-v6 binary EAGLE file. "
            "Convert a staged copy to EAGLE v6 XML first (e.g., via eagle6-mcp "
            "convert_legacy_project)."
        )

    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False)
    try:
        tree = etree.parse(str(path), parser)
    except etree.XMLSyntaxError as exc:
        raise BoardParseError(f"Invalid XML in '{path}': {exc}") from exc

    root = tree.getroot()
    eagle_version = root.get("version", "unknown")
    drawing = root.find("drawing")
    if drawing is None:
        raise BoardParseError(f"Missing <drawing> element in '{path}'")

    board_el = drawing.find("board")
    if board_el is None:
        raise BoardParseError(f"Missing <board> element in '{path}'")

    board = Board(file_path=str(path), eagle_version=eagle_version)

    # Layers
    layers_el = drawing.find("layers")
    if layers_el is not None:
        for lyr in layers_el.findall("layer"):
            num = _parse_int(lyr.get("number"))
            board.layers[num] = Layer(
                number=num,
                name=lyr.get("name", f"Layer{num}"),
                active=lyr.get("active", "yes").lower() == "yes",
                visible=lyr.get("visible", "yes").lower() == "yes",
            )

    # Embedded design rules
    dru_el = board_el.find("designrules")
    if dru_el is not None:
        board.design_rules.name = dru_el.get("name", "default")
        embedded_params = {
            p.get("name", ""): p.get("value", "")
            for p in dru_el.findall("param")
            if p.get("name")
        }
        _apply_dru_params(board.design_rules, embedded_params)

    if dru_path is not None:
        parse_dru_file(dru_path, base_rules=board.design_rules)

    # Net classes
    classes_el = board_el.find("classes")
    if classes_el is not None:
        for cls_el in classes_el.findall("class"):
            num = _parse_int(cls_el.get("number"))
            clearances: dict[int, float] = {}
            for clr_el in cls_el.findall("clearance"):
                target_cls = _parse_int(clr_el.get("class"), num)
                clearances[target_cls] = parse_eagle_length_mm(clr_el.get("value"))
            board.classes[num] = NetClass(
                number=num,
                name=cls_el.get("name", f"class_{num}"),
                width_mm=parse_eagle_length_mm(cls_el.get("width")),
                drill_mm=parse_eagle_length_mm(cls_el.get("drill")),
                clearances_mm=clearances,
            )

    # Embedded libraries & packages
    libs_el = board_el.find("libraries")
    if libs_el is not None:
        for lib_el in libs_el.findall("library"):
            lib_name = lib_el.get("name", "")
            lib = Library(name=lib_name)
            pkgs_el = lib_el.find("packages")
            if pkgs_el is not None:
                for pkg_el in pkgs_el.findall("package"):
                    pkg = _parse_package(pkg_el)
                    lib.packages[pkg.name] = pkg
            board.libraries[lib_name] = lib

    # Plain board geometry (outline, holes, restrict shapes)
    plain_el = board_el.find("plain")
    if plain_el is not None:
        for wire_el in plain_el.findall("wire"):
            board.plain_wires.append(_parse_wire(wire_el))
        for hole_el in plain_el.findall("hole"):
            board.plain_holes.append(
                Hole(
                    x_mm=_parse_float(hole_el.get("x")),
                    y_mm=_parse_float(hole_el.get("y")),
                    drill_mm=_parse_float(hole_el.get("drill")),
                )
            )
        for circ_el in plain_el.findall("circle"):
            board.plain_circles.append(
                Circle(
                    x_mm=_parse_float(circ_el.get("x")),
                    y_mm=_parse_float(circ_el.get("y")),
                    radius_mm=_parse_float(circ_el.get("radius")),
                    width_mm=_parse_float(circ_el.get("width")),
                    layer=_parse_int(circ_el.get("layer")),
                )
            )
        for rect_el in plain_el.findall("rectangle"):
            board.plain_rectangles.append(
                Rectangle(
                    x1_mm=_parse_float(rect_el.get("x1")),
                    y1_mm=_parse_float(rect_el.get("y1")),
                    x2_mm=_parse_float(rect_el.get("x2")),
                    y2_mm=_parse_float(rect_el.get("y2")),
                    layer=_parse_int(rect_el.get("layer")),
                    rot=rect_el.get("rot", "R0"),
                )
            )
        for poly_el in plain_el.findall("polygon"):
            board.plain_polygons.append(_parse_polygon(poly_el))

    # Placed elements
    elements_el = board_el.find("elements")
    if elements_el is not None:
        for elem_el in elements_el.findall("element"):
            elem = BoardElement(
                name=elem_el.get("name", ""),
                library=elem_el.get("library", ""),
                package=elem_el.get("package", ""),
                value=elem_el.get("value", ""),
                x_mm=_parse_float(elem_el.get("x")),
                y_mm=_parse_float(elem_el.get("y")),
                rot=elem_el.get("rot", "R0"),
                locked=elem_el.get("locked", "no").lower() == "yes",
            )
            board.elements[elem.name] = elem

    # Signals
    signals_el = board_el.find("signals")
    if signals_el is not None:
        for sig_el in signals_el.findall("signal"):
            sig = Signal(
                name=sig_el.get("name", ""),
                net_class=_parse_int(sig_el.get("class"), 0),
            )
            for cref_el in sig_el.findall("contactref"):
                sig.contactrefs.append(
                    ContactRef(
                        element=cref_el.get("element", ""),
                        pad=cref_el.get("pad", ""),
                    )
                )
            for wire_el in sig_el.findall("wire"):
                sig.wires.append(_parse_wire(wire_el))
            for via_el in sig_el.findall("via"):
                sig.vias.append(
                    Via(
                        x_mm=_parse_float(via_el.get("x")),
                        y_mm=_parse_float(via_el.get("y")),
                        extent=via_el.get("extent", "1-16"),
                        drill_mm=_parse_float(via_el.get("drill")),
                        diameter_mm=_parse_float(via_el.get("diameter"), 0.0),
                        shape=via_el.get("shape", "round"),
                    )
                )
            for poly_el in sig_el.findall("polygon"):
                sig.polygons.append(_parse_polygon(poly_el))
            board.signals[sig.name] = sig

    return board
