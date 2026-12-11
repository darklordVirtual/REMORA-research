"""`TrustCalibrator.fit` says when the search bound, and not the data, chose the temperature.

A temperature at the ceiling of the search had a warning; one at the floor had
none, so a fit whose result was simply the lowest value the grid contains
looked like any other fit. Both ends are now reported, and a fit that lands
inside the grid is reported at neither.
"""
from __future__ import annotations

import warnings

import pytest

from remora.calibration.trust_calibrator import TrustCalibrator, apply_temperature_scaling

# Under-confident: scores close to one half, every one on the right side of it.
UNDER = [0.55] * 40 + [0.45] * 40
UNDER_LABELS = [True] * 40 + [False] * 40
# Over-confident: scores near certain, as often wrong as right.
OVER = [0.99, 0.01] * 40
OVER_LABELS = [True, True, False, False] * 20


def _fit(probabilities, labels, **kwargs):
    calibrator = TrustCalibrator()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        temperature = calibrator.fit(probabilities, labels, **kwargs)
    return temperature, [str(w.message) for w in caught]


def test_a_temperature_at_the_floor_is_reported_as_chosen_by_the_bound():
    temperature, said = _fit(UNDER, UNDER_LABELS)
    assert temperature == pytest.approx(0.25)
    assert len(said) == 1
    assert "t_min=0.25" in said[0] and "floor" in said[0]
    assert "search bound decided the temperature" in said[0]


def test_the_floor_that_is_reported_is_the_one_that_was_passed():
    temperature, said = _fit(UNDER, UNDER_LABELS, t_min=0.5)
    assert temperature == pytest.approx(0.5)
    assert len(said) == 1 and "t_min=0.50" in said[0]


def test_a_temperature_at_the_ceiling_is_still_reported_as_the_ceiling():
    temperature, said = _fit(OVER, OVER_LABELS)
    assert temperature == pytest.approx(8.0)
    assert len(said) == 1 and "t_max=8.0" in said[0] and "ceiling" in said[0]
    assert "floor" not in said[0]


def test_a_temperature_inside_the_grid_is_reported_at_neither_end():
    # Calibrated scores stretched by a known temperature: the fit finds it back.
    truth = [0.9] * 90 + [0.1] * 90
    labels = ([True] * 81 + [False] * 9) + ([False] * 81 + [True] * 9)
    stretched = apply_temperature_scaling(truth, 0.5)
    temperature, said = _fit(stretched, labels)
    assert 1.5 < temperature < 2.5
    assert said == []


def test_a_wider_search_finds_a_lower_temperature_than_the_floor_allowed():
    floor, _ = _fit(UNDER, UNDER_LABELS)
    wider, said = _fit(UNDER, UNDER_LABELS, t_min=0.02, t_steps=800)
    assert wider < floor
    assert not any("ceiling" in line for line in said)


def _stretched(true_temperature):
    """Calibrated scores at 0.9 and 0.1, scaled so that the fit has to find *true_temperature*."""
    truth = [0.9] * 900 + [0.1] * 900
    labels = ([True] * 810 + [False] * 90) + ([False] * 810 + [True] * 90)
    return apply_temperature_scaling(truth, 1 / true_temperature), labels


@pytest.mark.parametrize("true_temperature", [0.30, 0.33, 0.36, 0.40])
def test_a_temperature_the_data_chose_just_above_the_floor_is_not_reported(true_temperature):
    """An optimum inside the grid, however close to its lower end, was chosen by the data."""
    temperature, said = _fit(*_stretched(true_temperature))
    assert temperature == pytest.approx(true_temperature, abs=0.04)
    assert temperature > 0.25
    assert said == []


def test_the_same_data_is_reported_once_the_floor_is_above_what_it_would_choose():
    temperature, said = _fit(*_stretched(0.33), t_min=0.5)
    assert temperature == pytest.approx(0.5)
    assert len(said) == 1 and "t_min=0.50" in said[0]


def test_a_loss_that_no_temperature_changes_is_not_reported_as_decided_by_the_floor():
    # Every score is one half: scaling leaves it one half, and the first grid point is
    # returned for want of a better one. The bound hid nothing.
    temperature, said = _fit([0.5] * 20, [True, False] * 10)
    assert temperature == pytest.approx(0.25)
    assert said == []


def test_a_grid_of_one_point_is_not_reported_as_decided_by_the_floor():
    temperature, said = _fit(UNDER, UNDER_LABELS, t_steps=0)
    assert temperature == pytest.approx(0.25)
    assert said == []
