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

This is an identification result for known moments in one cohort.
:func:`majority_error_bounds` is not a confidence interval: moments estimated
from a sample carry sampling error that it does not add. Given the moments of
one sample it misses the true majority error about every second time when the
truth sits at an end of the identified interval.

:func:`majority_error_interval` adds the sampling error. It is for moments
that are the frequencies observed in one sample of ``n`` independent items of
one cohort. Each of the six moments is then within

    eps = sqrt(ln(12 / alpha) / (2 n))

of its true value, all six at once, with probability at least ``1 - alpha``
(Hoeffding's inequality and a union bound over six two-sided statements). Both
ends of the identified interval are the best of four linear expressions in the
moments, so each end is moved outwards by ``eps`` times the sum of the
absolute coefficients of each expression: 3 or 5 at the upper end, 3 or 9 at
the lower. The result covers the whole identified interval, and with it the
true majority error, with probability at least ``1 - alpha``.

It is conservative: no distributional assumption is used, and in simulation it
held the truth every time, not 95 times in 100. At 2 000 items ``eps`` is
0.037, so an end moves by 0.11, 0.19 or 0.33 depending on which expression
decides it. It says nothing when the items are
not independent, are not from one cohort, or the moments were not counted in
the same sample. The derivation is held outside this repository.
"""
from __future__ import annotations

import math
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


@dataclass(frozen=True)
class MajorityInterval:
    """An interval for the majority error that allows for the sampling error of the moments."""

    low: float
    high: float
    confidence: float
    n: int
    #: How far each estimated moment may be from its true value, all six at once.
    epsilon: float
    #: The identified interval at the estimated moments themselves, for comparison.
    plug_in_low: float
    plug_in_high: float


def majority_error_interval(a: float, b: float, c: float,
                            ab: float, ac: float, bc: float, *,
                            n: int, confidence: float = 0.95) -> MajorityInterval:
    """An interval that holds the true majority error with at least ``confidence``.

    The moments are the frequencies counted in one sample of ``n`` independent
    items of one cohort; see the module text for what is assumed and how wide
    the result is. Raises ``ValueError`` for moments that no sample can give.
    """
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("n is the number of items the moments were counted in")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must lie strictly between 0 and 1")
    plug_in = majority_error_bounds(a, b, c, ab, ac, bc)
    eps = math.sqrt(math.log(12.0 / (1.0 - confidence)) / (2.0 * n))
    pairs = ab + ac + bc
    # The upper end is pairs - 2 max(0, ab+ac-a, ab+bc-b, ac+bc-c): the least of four
    # linear expressions. The largest any of them can be inside the box bounds it.
    high = min(
        pairs + 3.0 * eps,
        bc - ab - ac + 2.0 * a + 5.0 * eps,
        ac - ab - bc + 2.0 * b + 5.0 * eps,
        ab - ac - bc + 2.0 * c + 5.0 * eps,
    )
    # The lower end is pairs - 2 min(ab, ac, bc, coverage): the greatest of four.
    low = max(
        ac + bc - ab - 3.0 * eps,
        ab + bc - ac - 3.0 * eps,
        ab + ac - bc - 3.0 * eps,
        2.0 * (a + b + c) - 2.0 - pairs - 9.0 * eps,
    )
    return MajorityInterval(
        low=max(0.0, low), high=min(1.0, high), confidence=confidence, n=n, epsilon=eps,
        plug_in_low=plug_in.majority_error_low, plug_in_high=plug_in.majority_error_high)
