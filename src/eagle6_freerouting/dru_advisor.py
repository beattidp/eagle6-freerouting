"""Automated DRU advisor (``suggest-dru``) for CadSoft EAGLE v6.6.0 boards.

Inspects all placed packages on a board to determine the finest SMD/BGA pad
pitch, inter-pad gap, and BGA diagonal dogbone clearance, then selects the
widest manufacturable standard PCB fab tier that fits those constraints and
emits a strictly CadSoft EAGLE v6.6.0-compliant ``.dru`` file.

EAGLE v6.6.0 ``.dru`` format invariant:
- ``#`` comment lines are NOT permitted (EAGLE raises a parse error at line 1).
- Human-readable metadata is stored in ``description[en] = ...`` using EAGLE's
  inline HTML subset (``<b>``, ``<p>``) and literal ``\\n`` line breaks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from eagle6_freerouting.geometry import parse_rotation
from eagle6_freerouting.models import Board, Package, Smd


@dataclass(frozen=True)
class FabTier:
    """Standard PCB fabrication capability tier (widest-acceptable rules)."""

    name: str
    label: str
    trace_mm: float
    clearance_mm: float
    via_drill_mm: float
    via_restring_mm: float
    via_max_restring_mm: float
    smd_smd_clearance_mm: float = 0.05
    copper_dimension_mm: float = 0.50
    drill_clearance_mm: float = 0.15
    requires_microvia: bool = False

    @property
    def via_diameter_mm(self) -> float:
        """Outer via copper diameter ``drill + 2 * restring`` in mm."""
        return self.via_drill_mm + 2.0 * self.via_restring_mm


# Ordered from widest/cheapest to finest/most specialized.
# Standard 2-layer and 4-layer tiers follow OSHPark-class fab minimums (10 mil drill).
FAB_TIERS: tuple[FabTier, ...] = (
    FabTier(
        name="standard-6mil",
        label="OSHPark 2-layer class: 6 mil (0.152mm) trace/space, 10 mil (0.254mm) drill / 20 mil (0.508mm) via",
        trace_mm=0.1524,
        clearance_mm=0.1524,
        via_drill_mm=0.254,
        via_restring_mm=0.127,
        via_max_restring_mm=0.508,
        smd_smd_clearance_mm=0.1524,
        copper_dimension_mm=0.381,
        drill_clearance_mm=0.1524,
    ),
    FabTier(
        name="mid-5mil",
        label="OSHPark 4-layer class: 5 mil (0.127mm) trace/space, 10 mil (0.254mm) drill / 18 mil (0.457mm) via",
        trace_mm=0.1270,
        clearance_mm=0.1270,
        via_drill_mm=0.254,
        via_restring_mm=0.1016,
        via_max_restring_mm=0.508,
        smd_smd_clearance_mm=0.1270,
        copper_dimension_mm=0.381,
        drill_clearance_mm=0.1524,
    ),
    FabTier(
        name="advanced-4mil",
        label="4 mil (0.10mm) trace, 3.5 mil (0.09mm) clearance, 0.20mm drill / 0.40mm via",
        trace_mm=0.10,
        clearance_mm=0.09,
        via_drill_mm=0.20,
        via_restring_mm=0.10,
        via_max_restring_mm=0.20,
    ),
    FabTier(
        name="hdi-3.5mil",
        label="3.5 mil (0.089mm) trace/space, 0.15mm drill / 0.30mm via",
        trace_mm=0.0889,
        clearance_mm=0.0889,
        via_drill_mm=0.15,
        via_restring_mm=0.075,
        via_max_restring_mm=0.15,
    ),
    FabTier(
        name="microvia-3mil",
        label="HDI 3 mil (0.076mm) trace/space, 0.10mm laser microvia / 0.25mm via",
        trace_mm=0.0762,
        clearance_mm=0.0762,
        via_drill_mm=0.10,
        via_restring_mm=0.075,
        via_max_restring_mm=0.15,
        requires_microvia=True,
    ),
)


@dataclass(frozen=True)
class PackageGeometry:
    """Fine-pitch geometric metrics for a placed library package."""

    library: str
    package: str
    smd_count: int
    min_pitch_mm: float
    pad_width_mm: float
    pad_gap_mm: float
    is_bga: bool = False
    diagonal_gap_mm: float | None = None


@dataclass
class DruRecommendation:
    """Result of :func:`analyze_board_for_dru`."""

    tier: FabTier
    layer_setup: str
    min_pad_gap_mm: float | None
    min_bga_diag_gap_mm: float | None
    limiting_package: str | None
    bga_packages: list[str]
    dogbone_fits: bool
    recommended_dru_text: str
    fine_packages: list[PackageGeometry] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _smd_extents_xy(smd: Smd) -> tuple[float, float]:
    """Return effective ``(extent_x, extent_y)`` of an SMD pad in package coordinates.

    EAGLE stores ``dx`` and ``dy`` in the pad's local unrotated frame, so pads
    rotated by ``R90`` or ``R270`` (common on SSOP/TSSOP/QFP footprints) swap
    their X and Y extents.
    """
    angle_rad = math.radians(parse_rotation(smd.rot).angle_deg)
    c = abs(math.cos(angle_rad))
    s = abs(math.sin(angle_rad))
    return (smd.dx_mm * c + smd.dy_mm * s, smd.dx_mm * s + smd.dy_mm * c)


def _analyze_package(lib_name: str, pkg: Package) -> PackageGeometry | None:
    """Compute minimum SMD center-to-center pitch, inter-pad gap, and BGA metrics."""
    smds = pkg.smds
    if len(smds) < 2:
        return None

    extents = [_smd_extents_xy(s) for s in smds]
    min_pitch = float("inf")
    limiting_pad_width = 0.0

    for i, a in enumerate(smds):
        ax, ay = extents[i]
        for j in range(i + 1, len(smds)):
            b = smds[j]
            bx, by = extents[j]
            dx = abs(a.x_mm - b.x_mm)
            dy = abs(a.y_mm - b.y_mm)
            dist = math.hypot(dx, dy)
            if 1e-4 < dist < min_pitch:
                min_pitch = dist
                # Estimate pad extent along the axis connecting the two pads
                # using rotation-adjusted extents.
                if dx >= dy:
                    limiting_pad_width = max(ax, bx)
                else:
                    limiting_pad_width = max(ay, by)

    if not math.isfinite(min_pitch):
        return None

    pad_gap = max(0.0, min_pitch - limiting_pad_width)

    # Heuristic for 2D BGA ball grid: >=16 pads, >=3 unique X and >=3 unique Y,
    # and roughly square pads (0.7 <= dx/dy <= 1.4).
    xs = {round(s.x_mm, 2) for s in smds}
    ys = {round(s.y_mm, 2) for s in smds}
    square_pads = all(
        s.dy_mm > 0 and 0.7 <= (s.dx_mm / s.dy_mm) <= 1.4 for s in smds
    )
    is_bga = len(smds) >= 16 and len(xs) >= 3 and len(ys) >= 3 and square_pads

    diag_gap: float | None = None
    if is_bga:
        diag_gap = max(0.0, min_pitch * math.sqrt(2.0) - limiting_pad_width)

    return PackageGeometry(
        library=lib_name,
        package=pkg.name,
        smd_count=len(smds),
        min_pitch_mm=min_pitch,
        pad_width_mm=limiting_pad_width,
        pad_gap_mm=pad_gap,
        is_bga=is_bga,
        diagonal_gap_mm=diag_gap,
    )


def format_eagle_dru(
    tier: FabTier,
    layer_setup: str,
    title: str,
    subtitle: str,
) -> str:
    """Format a strictly CadSoft EAGLE v6.6.0-compliant ``.dru`` file.

    Emits zero ``#`` comment lines; places human-readable description in
    ``description[en]`` with EAGLE's inline HTML subset and literal ``\\n``.
    """
    desc = (
        f"<b>{title}</b>\\n"
        f"{subtitle}<p>\\n"
        f"<p>Target fab capability: {tier.label}"
    )
    lines = [
        f"description[en] = {desc}",
        f"layerSetup = {layer_setup}",
        f"msWidth = {tier.trace_mm:.4f}mm",
        f"msDrill = {tier.via_drill_mm:.4f}mm",
        f"mdWireWire = {tier.clearance_mm:.4f}mm",
        f"mdWirePad = {tier.clearance_mm:.4f}mm",
        f"mdWireVia = {tier.clearance_mm:.4f}mm",
        f"mdPadPad = {tier.clearance_mm:.4f}mm",
        f"mdPadVia = {tier.clearance_mm:.4f}mm",
        f"mdViaVia = {tier.clearance_mm:.4f}mm",
        f"mdSmdPad = {tier.clearance_mm:.4f}mm",
        f"mdSmdVia = {tier.clearance_mm:.4f}mm",
        f"mdSmdSmd = {tier.smd_smd_clearance_mm:.4f}mm",
        f"mdCopperDimension = {tier.copper_dimension_mm:.4f}mm",
        f"mdDrill = {tier.drill_clearance_mm:.4f}mm",
        "rvViaOuter = 0.25",
        "rvViaInner = 0.25",
        f"rlMinViaOuter = {tier.via_restring_mm:.4f}mm",
        f"rlMaxViaOuter = {tier.via_max_restring_mm:.4f}mm",
        f"rlMinViaInner = {tier.via_restring_mm:.4f}mm",
        f"rlMaxViaInner = {tier.via_max_restring_mm:.4f}mm",
    ]
    return "\n".join(lines) + "\n"


def analyze_board_for_dru(board: Board) -> DruRecommendation:
    """Analyze a parsed :class:`Board` and recommend the widest workable DRU tier."""
    seen: set[tuple[str, str]] = set()
    geoms: list[PackageGeometry] = []

    for elem in board.elements.values():
        key = (elem.library, elem.package)
        if key in seen:
            continue
        seen.add(key)
        lib = board.libraries.get(elem.library)
        pkg = lib.packages.get(elem.package) if lib else None
        if pkg is None:
            continue
        geom = _analyze_package(elem.library, pkg)
        if geom is not None:
            geoms.append(geom)

    geoms.sort(key=lambda g: g.pad_gap_mm)
    fine_pkgs = [g for g in geoms if g.min_pitch_mm < 1.3]
    bga_geoms = [g for g in geoms if g.is_bga]
    non_bga_geoms = [g for g in geoms if not g.is_bga]

    # Ignore zero-gap pad overlap artifacts (e.g. split thermal pads) when
    # selecting fab tier, while still reporting them in notes.
    positive_geoms = [g for g in geoms if g.pad_gap_mm > 1e-4]
    zero_gap_pkgs = [g.package for g in geoms if g.pad_gap_mm <= 1e-4]

    min_pad_gap = positive_geoms[0].pad_gap_mm if positive_geoms else None
    limiting_pkg = positive_geoms[0].package if positive_geoms else None

    bga_min_pad_gap = (
        min(g.pad_gap_mm for g in bga_geoms if g.pad_gap_mm > 1e-4)
        if any(g.pad_gap_mm > 1e-4 for g in bga_geoms)
        else None
    )
    non_bga_min_pad_gap = (
        min(g.pad_gap_mm for g in non_bga_geoms if g.pad_gap_mm > 1e-4)
        if any(g.pad_gap_mm > 1e-4 for g in non_bga_geoms)
        else None
    )
    non_bga_min_pitch = (
        min(g.min_pitch_mm for g in non_bga_geoms if g.pad_gap_mm > 1e-4)
        if any(g.pad_gap_mm > 1e-4 for g in non_bga_geoms)
        else None
    )
    min_bga_diag = (
        min(g.diagonal_gap_mm for g in bga_geoms if g.diagonal_gap_mm is not None)
        if bga_geoms
        else None
    )

    # Select the widest tier that satisfies:
    # - For 2D BGA grids: escape trace + 2*clearance <= pad_gap AND dogbone via + 2*clearance <= diag_gap.
    # - For perimeter SMD packages (SSOP/TSSOP/QFP): inter-pad clearance <= pad_gap AND
    #   parallel fanout trace pitch (trace + clearance) <= min_pitch.
    chosen = FAB_TIERS[-1]
    for tier in FAB_TIERS:
        bga_trace_ok = (
            bga_min_pad_gap is None
            or (tier.trace_mm + 2.0 * tier.clearance_mm) <= bga_min_pad_gap + 1e-4
        )
        bga_via_ok = (
            min_bga_diag is None
            or (tier.via_diameter_mm + 2.0 * tier.clearance_mm) <= min_bga_diag + 1e-4
        )
        smd_gap_ok = (
            non_bga_min_pad_gap is None
            or tier.clearance_mm <= non_bga_min_pad_gap + 1e-4
        )
        smd_pitch_ok = (
            non_bga_min_pitch is None
            or (tier.trace_mm + tier.clearance_mm) <= non_bga_min_pitch + 1e-4
        )
        if bga_trace_ok and bga_via_ok and smd_gap_ok and smd_pitch_ok:
            chosen = tier
            break

    dogbone_fits = (
        min_bga_diag is None
        or (chosen.via_diameter_mm + 2.0 * chosen.clearance_mm) <= min_bga_diag + 1e-4
    )

    notes: list[str] = []
    if zero_gap_pkgs:
        notes.append(
            f"Ignored zero-gap overlapping SMD pad artifact(s) in package(s): "
            f"{', '.join(zero_gap_pkgs)}."
        )
    if bga_geoms:
        bga_names = ", ".join(g.package for g in bga_geoms)
        if not chosen.requires_microvia and dogbone_fits:
            notes.append(
                f"Standard mechanical through-hole dogbone vias ({chosen.via_drill_mm:.2f}mm "
                f"drill / {chosen.via_diameter_mm:.2f}mm pad) fit inside BGA diagonal gap "
                f"({min_bga_diag:.3f}mm) for {bga_names}; blind/buried vias are not required."
            )
        else:
            notes.append(
                f"BGA diagonal gap ({min_bga_diag:.3f}mm) for {bga_names} is too tight for "
                "standard mechanical dogbone vias; microvias or via-in-pad recommended."
            )

    layer_setup = board.design_rules.layer_setup or "(1*16)"
    title = f"Auto-tailored DRU ({chosen.name})"
    subtitle = (
        f"Limiting package: {limiting_pkg} (gap {min_pad_gap:.3f}mm)"
        if limiting_pkg and min_pad_gap is not None
        else "Standard board geometry"
    )
    if bga_geoms and not chosen.requires_microvia:
        subtitle += " - standard mechanical dogbone vias, no blind/buried vias"

    dru_text = format_eagle_dru(chosen, layer_setup, title, subtitle)

    return DruRecommendation(
        tier=chosen,
        layer_setup=layer_setup,
        min_pad_gap_mm=min_pad_gap,
        min_bga_diag_gap_mm=min_bga_diag,
        limiting_package=limiting_pkg,
        bga_packages=[g.package for g in bga_geoms],
        dogbone_fits=dogbone_fits,
        recommended_dru_text=dru_text,
        fine_packages=fine_pkgs,
        notes=notes,
    )
