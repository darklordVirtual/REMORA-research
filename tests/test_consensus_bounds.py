"""Sharp majority-error bounds from pair moments (R-004)."""

import pytest

from remora.consensus_bounds import majority_error_bounds


def test_two_fifths_pairwise_independent_example():
    b = majority_error_bounds(.4, .4, .4, .16, .16, .16)
    assert b.majority_error_low == pytest.approx(0.16)
    assert b.majority_error_high == pytest.approx(0.48)
    assert b.unanimity_coverage == pytest.approx(0.28)
    assert b.unanimous_error_low == pytest.approx(0.0)
    assert b.unanimous_error_high == pytest.approx(4 / 7)


def test_infeasible_moments_are_refused():
    with pytest.raises(ValueError):
        majority_error_bounds(.1, .1, .1, .9, .9, .9)


def test_undefined_unanimous_error_is_none_not_zero():
    b = majority_error_bounds(.5, .5, .5, .25, .25, .25)
    assert b.unanimity_coverage == pytest.approx(0.25)
    b = majority_error_bounds(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert b.unanimous_error_low == 0.0
    b = majority_error_bounds(.5, .5, .5, 1 / 6, 1 / 6, 1 / 6)  # never unanimous
    assert b.unanimity_coverage == pytest.approx(0.0, abs=1e-12)
    assert b.unanimous_error_low is None and b.unanimous_error_high is None


def test_bounds_are_attained_by_a_nonnegative_table():
    # Every endpoint must be reachable: rebuild the 8 cells and check them.
    for a, b_, c, ab, ac, bc in [(.4, .4, .4, .16, .16, .16), (.3, .5, .2, .2, .1, .1)]:
        bd = majority_error_bounds(a, b_, c, ab, ac, bc)
        for t in (bd.t_low, bd.t_high):
            cells = {
                (1, 1, 1): t, (1, 1, 0): ab - t, (1, 0, 1): ac - t, (0, 1, 1): bc - t,
                (1, 0, 0): a - ab - ac + t, (0, 1, 0): b_ - ab - bc + t, (0, 0, 1): c - ac - bc + t,
            }
            cells[(0, 0, 0)] = 1 - sum(cells.values())
            assert all(v >= -1e-12 for v in cells.values())
            err = sum(v for k, v in cells.items() if sum(k) >= 2)
            assert err == pytest.approx(ab + ac + bc - 2 * t)


def test_bounds_contain_every_feasible_table_on_a_grid():
    a, b_, c, ab, ac, bc = .4, .4, .4, .16, .16, .16
    bd = majority_error_bounds(a, b_, c, ab, ac, bc)
    for k in range(0, 101):
        t = k / 100 * 0.16
        err = ab + ac + bc - 2 * t
        assert bd.majority_error_low - 1e-12 <= err <= bd.majority_error_high + 1e-12


# ── the interval that allows for the sampling error of the moments ──────────

import math
import random

from remora.consensus_bounds import majority_error_interval

#: Joint distributions of (a wrong, b wrong, c wrong) as weights of the eight cells, cell
#: index 4a + 2b + c. The first two have the truth at an end of the identified interval,
#: where the plug-in bounds miss about every second time.
TABLES = {
    "truth at the upper end": [7, 2, 2, 4, 2, 4, 4, 0],
    "truth at the lower end": [3, 6, 6, 0, 6, 0, 0, 4],
    "truth inside": [10, 3, 3, 2, 3, 2, 2, 2],
    "independent, one in ten wrong": [729, 81, 81, 9, 81, 9, 9, 1],
    "one voter copies another": [60, 5, 0, 0, 0, 0, 10, 25],
    "never all three right": [0, 3, 3, 2, 3, 2, 2, 5],
}


def _true_majority_error(weights):
    return sum(w for i, w in enumerate(weights) if bin(i).count("1") >= 2) / sum(weights)


def _moments(counts, n):
    def share(test):
        return sum(k for i, k in enumerate(counts) if test(i)) / n
    return (share(lambda i: i & 4), share(lambda i: i & 2), share(lambda i: i & 1),
            share(lambda i: i & 4 and i & 2), share(lambda i: i & 4 and i & 1),
            share(lambda i: i & 2 and i & 1))


def _samples(weights, n, reps, seed):
    rng = random.Random(seed)
    for _ in range(reps):
        counts = [0] * 8
        for cell in rng.choices(range(8), weights=weights, k=n):
            counts[cell] += 1
        yield _moments(counts, n)


@pytest.mark.parametrize("name", TABLES)
@pytest.mark.parametrize("n", [200, 2000])
def test_the_interval_holds_the_true_majority_error_at_least_95_times_in_100(name, n):
    """The criterion fixed before the interval existed: coverage of at least 95 %. 300
    samples per table and size, seeded by their names. The interval is conservative, so this
    passes with room to spare and would not notice an interval that is somewhat too narrow:
    the test of the corners below is the one that holds each coefficient."""
    truth, reps, held = _true_majority_error(TABLES[name]), 300, 0
    for moments in _samples(TABLES[name], n, reps, seed=f"interval:{name}:{n}"):
        interval = majority_error_interval(*moments, n=n)
        held += interval.low - 1e-12 <= truth <= interval.high + 1e-12
    assert held >= 0.95 * reps, (name, n, held)


def test_the_plug_in_bounds_are_not_such_an_interval():
    """Why the interval exists. With the truth at an end, the bounds at the estimated moments
    hold it about every second time."""
    for name in ("truth at the upper end", "truth at the lower end"):
        truth, held = _true_majority_error(TABLES[name]), 0
        for moments in _samples(TABLES[name], 2000, 300, seed=f"plug-in:{name}"):
            bounds = majority_error_bounds(*moments)
            held += bounds.majority_error_low - 1e-12 <= truth <= bounds.majority_error_high + 1e-12
        assert 0.3 * 300 <= held <= 0.75 * 300, (name, held)


def test_the_interval_contains_the_plug_in_bounds_and_narrows_with_more_items():
    moments = (.4, .4, .4, .16, .16, .16)
    widths = []
    for n in (100, 1000, 10_000, 1_000_000):
        interval = majority_error_interval(*moments, n=n)
        assert interval.low <= interval.plug_in_low and interval.plug_in_high <= interval.high
        assert (interval.plug_in_low, interval.plug_in_high) == pytest.approx((0.16, 0.48))
        assert interval.epsilon == pytest.approx(math.sqrt(math.log(12 / 0.05) / (2 * n)))
        widths.append(interval.high - interval.low)
    assert widths == sorted(widths, reverse=True)
    assert widths[-1] == pytest.approx(0.32, abs=0.02)   # towards the identified interval
    assert widths[0] > 0.9                                # and says little at a hundred items


def test_more_confidence_is_a_wider_interval_and_the_ends_stay_in_range():
    moments = (.4, .4, .4, .16, .16, .16)
    usual = majority_error_interval(*moments, n=2000)
    surer = majority_error_interval(*moments, n=2000, confidence=0.999)
    assert surer.low <= usual.low and usual.high <= surer.high
    tiny = majority_error_interval(*moments, n=1)
    assert tiny.low == 0.0 and tiny.high == 1.0


@pytest.mark.parametrize("n", [0, -1, 2.0, True, None, "2000"])
def test_the_interval_needs_the_number_of_items(n):
    with pytest.raises(ValueError, match="number of items"):
        majority_error_interval(.4, .4, .4, .16, .16, .16, n=n)


@pytest.mark.parametrize("confidence", [0.0, 1.0, -0.1, 1.5])
def test_the_interval_refuses_a_confidence_that_is_not_one(confidence):
    with pytest.raises(ValueError, match="confidence"):
        majority_error_interval(.4, .4, .4, .16, .16, .16, n=2000, confidence=confidence)


def test_the_interval_refuses_moments_no_sample_can_give():
    with pytest.raises(ValueError):
        majority_error_interval(.1, .1, .1, .9, .9, .9, n=2000)


def _exact_moments(weights):
    total = sum(weights)
    return _moments(weights, total)


@pytest.mark.parametrize("name", TABLES)
def test_the_interval_holds_at_every_corner_of_what_the_moments_may_be(name):
    """The claim itself, without sampling. If every estimated moment is within epsilon of its
    true value, the interval made from the estimates holds the identified interval of the
    true moments. The corners of that box are the worst cases, and at the worst corner for
    the expression that decides an end the bound is met exactly: a smaller coefficient in
    the function fails here.
    """
    import itertools

    true = _exact_moments(TABLES[name])
    exact = majority_error_bounds(*true)
    n = 20_000
    eps = math.sqrt(math.log(12 / 0.05) / (2 * n))
    tried = 0
    for signs in itertools.product((-1.0, 1.0), repeat=6):
        estimate = tuple(m + sign * eps for m, sign in zip(true, signs, strict=True))
        try:
            interval = majority_error_interval(*estimate, n=n)
        except ValueError:
            continue   # not moments of any sample
        tried += 1
        assert interval.low <= exact.majority_error_low + 1e-12, (name, signs)
        assert exact.majority_error_high <= interval.high + 1e-12, (name, signs)
    assert tried >= 8, (name, tried)
