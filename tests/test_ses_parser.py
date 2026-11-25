"""Unit tests for Specctra .ses parsing and unit scaling."""

from __future__ import annotations

import pytest

from eagle6_freerouting.ses_parser import SesParseError, parse_ses_text

SAMPLE_SES_MM = """
(session "demo"
  (base_design "demo")
  (routes
    (resolution mm 100000)
    (library_out
      (padstack "Via_1108u_D600u_1_16"
        (shape (circle Top 110800 0 0))
        (shape (circle Bottom 110800 0 0))
        (attach off)
      )
    )
    (network_out
      (net "N$1"
        (wire
          (path Top 25400 1000000 2000000 1500000 2000000 1500000 2500000)
        )
        (via "Via_1108u_D600u_1_16" 1500000 2500000)
      )
      (net "+5V"
        (wire
          (path Bottom 50800 500000 500000 800000 500000)
        )
      )
    )
  )
)
"""

SAMPLE_SES_UM = """
(session "um_demo"
  (routes
    (resolution um 10)
    (network_out
      (net "CLK"
        (wire
          (path Top 2500 100000 200000 300000 200000)
        )
      )
    )
  )
)
"""


def test_parse_ses_mm_resolution_and_vias() -> None:
    session = parse_ses_text(SAMPLE_SES_MM)
    assert session.source_name == "demo"
    assert len(session.wires) == 2
    assert len(session.vias) == 1

    w0 = session.wires[0]
    assert w0.net == "N$1"
    assert w0.layer_num == 1
    assert w0.width_mm == pytest.approx(0.254)
    assert w0.points_mm == (
        pytest.approx((10.0, 20.0)),
        pytest.approx((15.0, 20.0)),
        pytest.approx((15.0, 25.0)),
    )

    w1 = session.wires[1]
    assert w1.net == "+5V"
    assert w1.layer_num == 16
    assert w1.width_mm == pytest.approx(0.508)

    v0 = session.vias[0]
    assert v0.net == "N$1"
    assert v0.x_mm == pytest.approx(15.0)
    assert v0.y_mm == pytest.approx(25.0)
    assert v0.drill_mm == pytest.approx(0.6)
    assert v0.diameter_mm == pytest.approx(1.108)
    assert v0.extent == "1-16"


def test_parse_ses_um_resolution() -> None:
    session = parse_ses_text(SAMPLE_SES_UM)
    assert len(session.wires) == 1
    w = session.wires[0]
    assert w.width_mm == pytest.approx(0.25)
    assert w.points_mm[0] == pytest.approx((10.0, 20.0))
    assert w.points_mm[1] == pytest.approx((30.0, 20.0))


def test_parse_ses_errors() -> None:
    with pytest.raises(SesParseError):
        parse_ses_text("(not_a_session)")
    with pytest.raises(SesParseError):
        parse_ses_text('(session "x")')
    with pytest.raises(SesParseError):
        parse_ses_text('(session "x" (routes (resolution furlong 10)))')
