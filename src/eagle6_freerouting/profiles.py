"""Built-in FreeRouting ``.rules`` cost profiles and S-expression generator.

Generates Specctra ``.rules`` files compatible with FreeRouting v2.5.0's
``RulesFile`` / ``AutorouteSettings`` parser, allowing per-profile control over
via costs, ripup aggressiveness, and alternating preferred layer directions.
"""

from __future__ import annotations

from dataclasses import dataclass

from eagle6_freerouting.sexpr import QuotedString, format_sexpr


@dataclass(frozen=True)
class CostProfile:
    """Named FreeRouting autorouter cost configuration."""

    name: str
    description: str
    via_costs: int = 50
    plane_via_costs: int = 5
    start_ripup_costs: int = 100
    preferred_trace_cost: float = 1.0
    against_preferred_trace_cost: float = 1.8
    alternate_directions: bool = True


PROFILES: dict[str, CostProfile] = {
    "default": CostProfile(
        name="default",
        description="Balanced via cost and alternating H/V preferred directions",
        via_costs=50,
        plane_via_costs=5,
        start_ripup_costs=100,
        preferred_trace_cost=1.0,
        against_preferred_trace_cost=1.8,
    ),
    "low-via": CostProfile(
        name="low-via",
        description="High via penalty to minimize layer transitions and favor planar routes",
        via_costs=150,
        plane_via_costs=10,
        start_ripup_costs=100,
        preferred_trace_cost=1.0,
        against_preferred_trace_cost=1.3,
    ),
    "dense-smd": CostProfile(
        name="dense-smd",
        description="Lower via cost and aggressive ripup tuned for dense BGA/SMD fanout",
        via_costs=20,
        plane_via_costs=3,
        start_ripup_costs=50,
        preferred_trace_cost=1.0,
        against_preferred_trace_cost=1.5,
    ),
    "2layer-hv": CostProfile(
        name="2layer-hv",
        description="Strong horizontal (Top) / vertical (Bottom) Manhattan layer bias",
        via_costs=45,
        plane_via_costs=5,
        start_ripup_costs=100,
        preferred_trace_cost=1.0,
        against_preferred_trace_cost=2.8,
    ),
}


def generate_rules_text(
    board_name: str,
    active_layers: list[int],
    layer_num_to_name: dict[int, str],
    power_planes: dict[int, str],
    profile_name: str = "default",
    *,
    fanout: bool = True,
    postroute: bool = True,
) -> str:
    """Generate a FreeRouting-compatible Specctra ``.rules`` document.

    Args:
        board_name: PCB filename or stem matching the ``.dsn`` header.
        active_layers: Sorted list of active EAGLE copper layer numbers.
        layer_num_to_name: Mapping from EAGLE layer number to Specctra layer name.
        power_planes: Mapping of inner power-plane layer numbers to net names.
        profile_name: Key in :data:`PROFILES`.
        fanout: Whether to enable the fanout stage in ``autoroute_settings``.
        postroute: Whether to enable the post-route optimizer in ``autoroute_settings``.

    Raises:
        ValueError: If *profile_name* is unknown.
    """
    if profile_name not in PROFILES:
        valid = ", ".join(sorted(PROFILES))
        raise ValueError(f"Unknown routing profile '{profile_name}'. Valid profiles: {valid}")

    profile = PROFILES[profile_name]

    layer_rules: list[list[object]] = []
    signal_idx = 0
    for lyr_num in active_layers:
        lyr_name = layer_num_to_name[lyr_num]
        is_power = lyr_num in power_planes
        direction = "horizontal" if (signal_idx % 2 == 0) else "vertical"
        if not is_power:
            signal_idx += 1
        layer_rules.append(
            [
                "layer_rule",
                lyr_name,
                ["active", "off" if is_power else "on"],
                ["preferred_direction", direction],
                ["preferred_direction_trace_costs", f"{profile.preferred_trace_cost:.1f}"],
                [
                    "against_preferred_direction_trace_costs",
                    f"{profile.against_preferred_trace_cost:.1f}",
                ],
            ]
        )

    tree: list[object] = [
        "rules",
        "PCB",
        QuotedString(board_name),
        ["snap_angle", "fortyfive_degree"],
        [
            "autoroute_settings",
            ["fanout", "on" if fanout else "off"],
            ["autoroute", "on"],
            ["postroute", "on" if postroute else "off"],
            ["vias", "on"],
            ["via_costs", profile.via_costs],
            ["plane_via_costs", profile.plane_via_costs],
            ["start_ripup_costs", profile.start_ripup_costs],
            *layer_rules,
        ],
    ]
    return format_sexpr(tree) + "\n"
