# SPDX-License-Identifier: BUSL-1.1
"""Sharp bounds on three-voter majority error from first and second moments.

Pair statistics do not identify the reliability of a majority or of a
unanimous decision. Given the exact probabilities a, b, c that three binary
verdicts are wrong and ab, ac, bc that each named pair is wrong together, the
triple-failure probability t is free inside an interval, and

    majority error = ab + ac + bc - 2 t.

Nonnegativity of the eight cell probabilities gives

    t_low  = max(0, ab + ac - a, ab + bc - b, ac + bc - c)
    t_high = min(ab, ac, bc, 1 - a - b - c + ab + ac + bc)

This is an identification result for known moments in one cohort. It is not a
confidence interval: moments estimated from a sample carry sampling error that
this function does not add. The derivation is held outside this repository.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MajorityBounds:
    t_low: float
    t_high: float
    majority_error_low: float
    majority_error_high: float
    unanimity_coverage: float
    unanimous_error_low: float | None
    unanimous_error_high: float | None


def majority_error_bounds(a: float, b: float, c: float,
                          ab: float, ac: float, bc: float) -> MajorityBounds:
    for v in (a, b, c, ab, ac, bc):
        if not 0.0 <= v <= 1.0:
            raise ValueError("probabilities must lie in [0, 1]")
    t_low = max(0.0, ab + ac - a, ab + bc - b, ac + bc - c)
    coverage = 1.0 - a - b - c + ab + ac + bc
    t_high = min(ab, ac, bc, coverage)
    if t_low > t_high + 1e-12:
        raise ValueError("moments are not jointly feasible")
    pairs = ab + ac + bc
    cov_defined = coverage > 1e-12
    return MajorityBounds(
        t_low=t_low, t_high=t_high,
        majority_error_low=pairs - 2.0 * t_high,
        majority_error_high=pairs - 2.0 * t_low,
        unanimity_coverage=coverage,
        unanimous_error_low=(t_low / coverage) if cov_defined else None,
        unanimous_error_high=(t_high / coverage) if cov_defined else None,
    )
