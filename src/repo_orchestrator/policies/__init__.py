"""C3 policies P1-P6, and the opt-in P8-P10. Each module exposes ``POLICY``; the registry fixes their order."""

from . import (
    p1_counts,
    p2_json,
    p3_models,
    p4_allocation,
    p5_references,
    p6_tooling,
    p8_adl_exports,
    p9_json_shape,
    p10_adl_interface,
)
from .base import Policy

REGISTRY: tuple[Policy, ...] = (
    p1_counts.POLICY,
    p2_json.POLICY,
    p3_models.POLICY,
    p4_allocation.POLICY,
    p5_references.POLICY,
    p6_tooling.POLICY,
)

# Optional policies are activated only by an explicit declaration profile.
OPTIONAL_REGISTRY: tuple[Policy, ...] = (p8_adl_exports.POLICY, p9_json_shape.POLICY, p10_adl_interface.POLICY)
