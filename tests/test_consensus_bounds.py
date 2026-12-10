"""Sharp majority-error bounds from pair moments (R-004)."""
import itertools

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
