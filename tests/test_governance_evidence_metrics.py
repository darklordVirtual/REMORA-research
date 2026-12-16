# SPDX-License-Identifier: BUSL-1.1
from fractions import Fraction

import pytest

from remora.governance.evidence_metrics import (
    Event, Task, Version, completion, reading_bounds, retention_summary, status_at, version_at,
)


def test_latest_decision_dominates_earlier_gaps_and_duplicates():
    event = Event(4, "A", True)
    events = [Event(5, "B", False), event, event]
    assert status_at(events, "A", 5) == ("ALLOW", 4)
    assert status_at(events, "A", 6) == ("UNKNOWN", 4)
    assert status_at(events, "A", 3) == ("UNKNOWN", None)
    assert status_at([], "A", 0) == ("DENY", None)
    assert status_at([Event(4, "A", False)], "A", 4) == ("DENY", 4)
    with pytest.raises(ValueError):
        status_at([event, Event(4, "A", False)], "A", 4)


def test_half_open_versions_and_large_horizon():
    v = [Version("v1", 1, 5), Version("v2", 4, None)]
    assert version_at(v, 4, 10**12) == ("REFUSE", "overlap", 2)
    assert version_at(v, 5, 5) == ("APPLY", "v2", 2)
    assert version_at(v, 0, 0) == ("REFUSE", "gap", 0)
    with pytest.raises(ValueError):
        version_at(v + v, 5, 6)


def test_freshness_and_trimming():
    def assess(*values):
        return reading_bounds(values, max_age=3, faulty=1, threshold=7)
    assert assess((4, 2), (7, 3), (9, 4)) == ("UNKNOWN", None, None)
    assert assess((4, 2), (7, 3), (9, 2)) == ("ALLOW", 7, 7)
    assert assess((4, 2), (7, 3), (8, 1), (9, 2)) == ("UNKNOWN", 7, 8)
    assert assess((4, 2), (8, 3), (9, 2)) == ("DENY", 8, 8)


def test_exact_completion_and_empty_denominator():
    tasks = [Task(1, "completed", 2), Task(1, "failed", 0), Task(1, "pending", 0),
             Task(2, "completed", 4)]
    for weighted, decision in [(True, "DENY"), (False, "ALLOW")]:
        assert completion(tasks, start=1, end=2, minimum=Fraction(1, 2), weighted=weighted) == (
            decision, Fraction(1, 2), Fraction(1, 4))
    assert completion(tasks, start=0, end=1, minimum=Fraction(0), weighted=True) == (
        "UNKNOWN", None, None)


def test_simulated_retention_is_explicit_and_duplicates_do_not_extend_it():
    requests = [(1, "a", "x"), (3, "a", "x"), (4, "a", "y")]
    assert retention_summary(requests) == (1, 1, 1, "CONFLICT")
    assert retention_summary(requests, retention=3) == (2, 1, 0, "EXECUTE")
    with pytest.raises(ValueError):
        retention_summary(requests[::-1])
