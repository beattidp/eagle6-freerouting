"""Domain models for CadSoft EAGLE v6.6.0 PCB boards (``.brd``).

All linear dimensions and coordinates are normalized to millimeters (``mm``),
matching EAGLE v6 XML's native storage unit.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Layer:
    """PCB layer definition from ``<layers>``."""

    number: int
    name: str
    active: bool = True
    visible: bool = True


@dataclass(frozen=True)
class NetClass:
    """Electrical net class rules from ``<classes>``."""

    number: int
    name: str
    width_mm: float = 0.0
    drill_mm: float = 0.0
    clearances_mm: dict[int, float] = field(default_factory=dict)

    @property
    def default_clearance_mm(self) -> float:
        """Return the intra-class clearance (or max declared clearance) in mm."""
        if self.number in self.clearances_mm:
            return self.clearances_mm[self.number]
        if self.clearances_mm:
            return max(self.clearances_mm.values())
        return 0.0


@dataclass
class DesignRules:
    """Parsed EAGLE ``<designrules>`` or ``.dru`` parameters normalized to mm.

    Values follow CadSoft EAGLE v6.6.0 defaults when a parameter is omitted
    from the board XML.
    """

    name: str = "default"
    layer_setup: str = "(1*16)"
    # Minimum sizes (mm)
    min_width_mm: float = 0.254  # 10 mil
    min_drill_mm: float = 0.6096  # 24 mil
    # Copper-to-copper clearances (mm)
    md_wire_wire_mm: float = 0.2032  # 8 mil
    md_wire_pad_mm: float = 0.2032
    md_wire_via_mm: float = 0.2032
    md_pad_pad_mm: float = 0.2032
    md_pad_via_mm: float = 0.2032
    md_via_via_mm: float = 0.2032
    md_smd_pad_mm: float = 0.2032
    md_smd_via_mm: float = 0.2032
    md_smd_smd_mm: float = 0.2032
    md_copper_dimension_mm: float = 1.016  # 40 mil
    md_drill_mm: float = 0.2032
    # Pad & via restring rules (ratio + min/max in mm)
    rv_pad_top: float = 0.25
    rv_pad_inner: float = 0.25
    rv_pad_bottom: float = 0.25
    rl_min_pad_top_mm: float = 0.254  # 10 mil
    rl_max_pad_top_mm: float = 0.508  # 20 mil
    rl_min_pad_inner_mm: float = 0.254
    rl_max_pad_inner_mm: float = 0.508
    rl_min_pad_bottom_mm: float = 0.254
    rl_max_pad_bottom_mm: float = 0.508
    rv_via_outer: float = 0.25
    rv_via_inner: float = 0.25
    rl_min_via_outer_mm: float = 0.254
    rl_max_via_outer_mm: float = 0.508
    rl_min_via_inner_mm: float = 0.254
    rl_max_via_inner_mm: float = 0.508
    raw_params: dict[str, str] = field(default_factory=dict)

    @property
    def max_copper_clearance_mm(self) -> float:
        """Conservative default clearance across wire/pad/via/SMD rules."""
        return max(
            self.md_wire_wire_mm,
            self.md_wire_pad_mm,
            self.md_wire_via_mm,
            self.md_pad_pad_mm,
            self.md_pad_via_mm,
            self.md_via_via_mm,
            self.md_smd_pad_mm,
            self.md_smd_via_mm,
            self.md_smd_smd_mm,
        )


@dataclass(frozen=True)
class Wire:
    """Straight or circular-arc segment in millimeters."""

    x1_mm: float
    y1_mm: float
    x2_mm: float
    y2_mm: float
    width_mm: float
    layer: int
    curve_deg: float = 0.0
    extent: str | None = None

    @property
    def is_airwire(self) -> bool:
        """Return True if this segment is an unrouted airwire (layer 19)."""
        return self.layer == 19 or self.extent is not None


@dataclass(frozen=True)
class Hole:
    """Unplated mechanical drill hole in millimeters."""

    x_mm: float
    y_mm: float
    drill_mm: float


@dataclass(frozen=True)
class Circle:
    """Board or package circle primitive (used for outlines/keepouts)."""

    x_mm: float
    y_mm: float
    radius_mm: float
    width_mm: float
    layer: int


@dataclass(frozen=True)
class Rectangle:
    """Axis-aligned or rotated rectangle (used for restrict keepouts)."""

    x1_mm: float
    y1_mm: float
    x2_mm: float
    y2_mm: float
    layer: int
    rot: str = "R0"


@dataclass(frozen=True)
class PolygonVertex:
    """Single vertex of a copper pour or restrict polygon."""

    x_mm: float
    y_mm: float
    curve_deg: float = 0.0


@dataclass(frozen=True)
class Polygon:
    """Closed polygon on a copper or restrict layer."""

    layer: int
    width_mm: float
    vertices: tuple[PolygonVertex, ...]
    isolate_mm: float | None = None
    rank: int = 0


@dataclass(frozen=True)
class Pad:
    """Through-hole component pad inside a library ``<package>``."""

    name: str
    x_mm: float
    y_mm: float
    drill_mm: float
    diameter_mm: float = 0.0  # 0.0 means "auto" (computed from DRU restring)
    shape: str = "round"  # round, square, octagon, long, offset
    rot: str = "R0"


@dataclass(frozen=True)
class Smd:
    """Surface-mount pad inside a library ``<package>``."""

    name: str
    x_mm: float
    y_mm: float
    dx_mm: float
    dy_mm: float
    layer: int = 1
    roundness: int = 0
    rot: str = "R0"


@dataclass
class Package:
    """Footprint definition embedded in ``<libraries>``."""

    name: str
    pads: list[Pad] = field(default_factory=list)
    smds: list[Smd] = field(default_factory=list)
    holes: list[Hole] = field(default_factory=list)
    wires: list[Wire] = field(default_factory=list)
    rectangles: list[Rectangle] = field(default_factory=list)
    polygons: list[Polygon] = field(default_factory=list)
    circles: list[Circle] = field(default_factory=list)


@dataclass
class Library:
    """Embedded ``<library>`` container holding package footprints."""

    name: str
    packages: dict[str, Package] = field(default_factory=dict)


@dataclass(frozen=True)
class BoardElement:
    """Placed physical component from ``<elements>``."""

    name: str
    library: str
    package: str
    value: str
    x_mm: float
    y_mm: float
    rot: str = "R0"
    locked: bool = False

    @property
    def is_mirrored(self) -> bool:
        """Return True if placed on the bottom side (``M`` prefix in ``rot``)."""
        return "M" in self.rot.upper()

    @property
    def side(self) -> str:
        """Specctra placement side: ``front`` (top) or ``back`` (bottom)."""
        return "back" if self.is_mirrored else "front"

    @property
    def angle_deg(self) -> float:
        """Numeric rotation angle in degrees from EAGLE ``rot`` string."""
        cleaned = self.rot.upper().lstrip("MSR")
        try:
            return float(cleaned) % 360.0
        except ValueError:
            return 0.0


@dataclass(frozen=True)
class ContactRef:
    """Electrical pin reference on a board signal."""

    element: str
    pad: str


@dataclass(frozen=True)
class Via:
    """Existing inter-layer copper via on a board signal."""

    x_mm: float
    y_mm: float
    extent: str
    drill_mm: float
    diameter_mm: float = 0.0
    shape: str = "round"


@dataclass
class Signal:
    """Named electrical net from ``<signals>``."""

    name: str
    net_class: int = 0
    contactrefs: list[ContactRef] = field(default_factory=list)
    wires: list[Wire] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)
    polygons: list[Polygon] = field(default_factory=list)


@dataclass
class Board:
    """Top-level parsed CadSoft EAGLE v6 PCB board model."""

    file_path: str
    eagle_version: str
    layers: dict[int, Layer] = field(default_factory=dict)
    classes: dict[int, NetClass] = field(default_factory=dict)
    design_rules: DesignRules = field(default_factory=DesignRules)
    libraries: dict[str, Library] = field(default_factory=dict)
    plain_wires: list[Wire] = field(default_factory=list)
    plain_holes: list[Hole] = field(default_factory=list)
    plain_circles: list[Circle] = field(default_factory=list)
    plain_rectangles: list[Rectangle] = field(default_factory=list)
    plain_polygons: list[Polygon] = field(default_factory=list)
    elements: dict[str, BoardElement] = field(default_factory=dict)
    signals: dict[str, Signal] = field(default_factory=dict)
