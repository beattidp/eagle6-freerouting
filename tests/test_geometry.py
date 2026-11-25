"""Unit tests for EAGLE coordinate transforms, arc discretization, and outline chaining."""

from __future__ import annotations

import math

import pytest

from eagle6_freerouting.geometry import (
    chain_outline_wires,
    compute_restring_diameter,
    discretize_arc,
    parse_layer_setup,
    parse_rotation,
    polygon_area,
    transform_point,
)
from eagle6_freerouting.models import Wire


def test_parse_rotation_variants() -> None:
    assert parse_rotation("R0").angle_deg == 0.0
    assert not parse_rotation("R90").mirrored
    spec = parse_rotation("MR270")
    assert spec.mirrored is True
    assert spec.spin is False
    assert spec.angle_deg == 270.0
    spec_spin = parse_rotation("SMR45.5")
    assert spec_spin.mirrored is True
    assert spec_spin.spin is True
    assert spec_spin.angle_deg == pytest.approx(45.5)


@pytest.mark.parametrize(
    ("rot", "expected"),
    [
        ("R0", (12.0, 21.0)),
        ("R90", (9.0, 22.0)),
        ("R180", (8.0, 19.0)),
        ("R270", (11.0, 18.0)),
        ("MR0", (8.0, 21.0)),
        ("MR90", (9.0, 18.0)),
        ("MR180", (12.0, 19.0)),
        ("MR270", (11.0, 22.0)),
    ],
)
def test_transform_point_all_orientations(rot: str, expected: tuple[float, float]) -> None:
    # Local point (2, 1) around board origin (10, 20).
    x, y = transform_point(2.0, 1.0, 10.0, 20.0, rot)
    assert x == pytest.approx(expected[0], abs=1e-6)
    assert y == pytest.approx(expected[1], abs=1e-6)


def test_discretize_arc_quarter_circle_ccw_and_cw() -> None:
    # CCW 90-degree arc from (10, 0) to (0, 10): center is (0, 0), radius 10.
    pts_ccw = discretize_arc(10.0, 0.0, 0.0, 10.0, 90.0, max_chord_error_mm=0.05)
    assert pts_ccw[0] == (10.0, 0.0)
    assert pts_ccw[-1] == (0.0, 10.0)
    assert len(pts_ccw) >= 4
    for px, py in pts_ccw:
        assert math.hypot(px, py) == pytest.approx(10.0, abs=1e-5)
        assert px >= -1e-6 and py >= -1e-6

    # CW -90-degree arc from (0, 10) to (10, 0): same center (0, 0), radius 10.
    pts_cw = discretize_arc(0.0, 10.0, 10.0, 0.0, -90.0, max_chord_error_mm=0.05)
    for px, py in pts_cw:
        assert math.hypot(px, py) == pytest.approx(10.0, abs=1e-5)
        assert px >= -1e-6 and py >= -1e-6


def test_chain_outline_wires_unordered_and_reversed() -> None:
    # Rectangle 100 x 50 with scrambled order and reversed segments.
    wires = [
        Wire(0.0, 0.0, 100.0, 0.0, 0.0, 20),
        Wire(100.0, 50.0, 0.0, 50.0, 0.0, 20),
        Wire(100.0, 50.0, 100.0, 0.0, 0.0, 20),  # reversed
        Wire(0.0, 0.0, 0.0, 50.0, 0.0, 20),  # reversed
    ]
    loops = chain_outline_wires(wires)
    assert len(loops) == 1
    assert loops[0][0] == loops[0][-1]
    assert polygon_area(loops[0]) == pytest.approx(5000.0, abs=1e-4)


def test_compute_restring_diameter() -> None:
    # drill=0.8mm, ratio=0.25 -> 0.20mm, clamped to min 0.254mm -> diam = 0.8 + 0.508 = 1.308mm
    assert compute_restring_diameter(0.8, 0.0, 0.25, 0.254, 0.508) == pytest.approx(1.308)
    # Explicit larger diameter preserved
    assert compute_restring_diameter(0.8, 1.8, 0.25, 0.254, 0.508) == pytest.approx(1.8)
    # Explicit smaller diameter overridden by DRU restring
    assert compute_restring_diameter(0.8, 1.0, 0.25, 0.254, 0.508) == pytest.approx(1.308)


def test_parse_layer_setup() -> None:
    assert parse_layer_setup("(1*16)") == [1, 16]
    assert parse_layer_setup("(1+2*15+16)") == [1, 2, 15, 16]
    assert parse_layer_setup("((1*2)+(15*16))") == [1, 2, 15, 16]
    assert parse_layer_setup("") == [1, 16]
