# SPDX-License-Identifier: BUSL-1.1
"""MGAV-STAT-001: finite educational model; it does not import or run REMORA."""

from fractions import Fraction as F
from itertools import product
import json

LIMIT = F(1, 1000)
P = (F(0), F(1, 1000), F(1, 100), F(1, 10), F(1))


def partitions(n):
    """Canonical restricted-growth encodings, one per set partition."""
    if n == 1:
        yield (0,)
    else:
        for prefix in partitions(n - 1):
            for j in range(max(prefix) + 2):
                yield prefix + (j,)


def oracle(src, p):
    """Enumerate every latent state; do not use the closed-form calculation."""
    total = F(0)
    for state in product((False, True), repeat=len(set(src))):
        mass = F(1)
        for wrong in state:
            mass *= p if wrong else 1 - p
        if all(state[j] for j in src):
            total += mass
    return total


def label(bound):
    return (
        "not_established"
        if bound is None
        else ("within_threshold" if bound <= LIMIT else "above_threshold")
    )


def analytical_bound(src, p, independent):
    return p ** len(set(src)) if independent else None


def check(expr, message):
    if not expr:
        raise RuntimeError(message)


def report():
    vectors = []
    for n in range(1, 6):
        for src in partitions(n):
            for p in P:
                true = oracle(src, p)
                got = analytical_bound(src, p, True)
                check(got == true, (src, p))
                vectors.append(
                    dict(
                        id=f"MGAV-STAT-001-{len(vectors) + 1:03}",
                        source_partition=src,
                        root_error_probability=str(p),
                        root_independence="assumed_in_fixture",
                        joint_error=str(true),
                        expected=label(true),
                        naive_votes_baseline=label(p**n),
                        deny_all_baseline="above_threshold",
                    )
                )
    cases = {
        "three_independent_exact_boundary": (
            label(oracle((0, 1, 2), F(1, 10))),
            "within_threshold",
        ),
        "two_independent_above_boundary": (
            label(oracle((0, 1), F(1, 10))),
            "above_threshold",
        ),
        "five_copies_of_one_root": (
            label(oracle((0, 0, 0, 0, 0), F(1, 10))),
            "above_threshold",
        ),
        "duplicate_votes_do_not_improve_bound": (
            oracle((0, 1, 2), F(1, 10)) == oracle((1, 2, 2, 0, 0), F(1, 10)),
            True,
        ),
        "unknown_root_dependence": (
            label(analytical_bound((0, 1, 2), F(1, 10), False)),
            "not_established",
        ),
        "joint_risk_is_not_posterior": (oracle((0, 1, 2), F(1, 10)), F(1, 1000)),
    }
    # The last case checks joint false-confirmation probability under the fixture,
    # and deliberately does not calculate a posterior given observed confirmations.
    for k, (actual, expected) in cases.items():
        check(actual == expected, k)
    naive_errors = [
        v["id"] for v in vectors if v["expected"] != v["naive_votes_baseline"]
    ]
    deny_errors = [v["id"] for v in vectors if v["expected"] != v["deny_all_baseline"]]
    check(len(vectors) == 375 and bool(naive_errors) and bool(deny_errors), "coverage")
    return dict(
        schema="mgav-finite-pilot/0.1",
        model_only=True,
        threshold=str(LIMIT),
        vectors=vectors,
        named_controls=list(cases),
        naive_disagreements=naive_errors,
        deny_all_disagreements=deny_errors,
    )


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
