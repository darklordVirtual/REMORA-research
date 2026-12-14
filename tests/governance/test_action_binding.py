# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""``remora.governance.action_binding.verify_action_coverage``."""
from __future__ import annotations

import itertools
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from remora.governance.action_binding import (
    ActionCoverageError,
    CappedApproval,
    CoverageOutcome,
    ExecutedAction,
    verify_action_coverage,
)


def ap(cap, tool="pay", target="t1"):
    return CappedApproval(tool, target, cap)


def ex(amount, tool="pay", target="t1"):
    return ExecutedAction(tool, target, amount)


def test_first_fit_would_strand_the_larger_action() -> None:
    """Approvals 50 and 20; actions 15 then 40. First fit gives 15 the cap of 50."""
    result = verify_action_coverage([ap(50), ap(20)], [ex(15), ex(40)])
    assert result.outcome is CoverageOutcome.VERIFIED and result.covered == 2
    assert dict(result.assignment) == {0: 1, 1: 0}


def test_amount_equal_to_cap_is_covered_and_one_above_is_not() -> None:
    assert verify_action_coverage([ap(30)], [ex(30)]).outcome is CoverageOutcome.VERIFIED
    result = verify_action_coverage([ap(30)], [ex(31)])
    assert result.outcome is CoverageOutcome.VIOLATION and result.uncovered_actions == (0,)


def test_tool_and_target_must_match() -> None:
    assert verify_action_coverage([ap(90, target="t2")], [ex(1)]).uncovered == 1
    assert verify_action_coverage([ap(90, tool="deploy")], [ex(1)]).uncovered == 1


def test_one_approval_covers_one_action() -> None:
    result = verify_action_coverage([ap(90)], [ex(10), ex(10)])
    assert (result.outcome, result.covered, result.uncovered) == (CoverageOutcome.VIOLATION, 1, 1)


def test_no_actions_is_verified() -> None:
    assert verify_action_coverage([ap(10)], []).outcome is CoverageOutcome.VERIFIED


def test_decimal_amounts_and_refused_types() -> None:
    assert verify_action_coverage([ap(Decimal("10.00"))], [ex(Decimal("10"))]).covered == 1
    for bad in (1.5, True, -1, Decimal("NaN")):
        with pytest.raises(ActionCoverageError):
            ap(bad)
    with pytest.raises(ActionCoverageError):
        verify_action_coverage([{"tool": "pay"}], [])  # type: ignore[list-item]


def _max_by_brute_force(approvals, executed) -> int:
    best = 0
    n = len(executed)
    for k in range(n, 0, -1):
        for subset in itertools.combinations(range(n), k):
            for perm in itertools.permutations(range(len(approvals)), k):
                ok = all(approvals[i].tool == executed[j].tool
                         and approvals[i].target == executed[j].target
                         and executed[j].amount <= approvals[i].cap
                         for j, i in zip(subset, perm, strict=True))
                if ok:
                    return k
    return best


_TOOL = st.sampled_from(["pay", "deploy"])
_TARGET = st.sampled_from(["t1", "t2"])


@settings(max_examples=300, deadline=None)
@given(approvals=st.lists(st.builds(CappedApproval, _TOOL, _TARGET, st.integers(0, 9)),
                          max_size=5),
       executed=st.lists(st.builds(ExecutedAction, _TOOL, _TARGET, st.integers(0, 9)),
                         max_size=4))
def test_covered_count_is_the_maximum(approvals, executed) -> None:
    result = verify_action_coverage(approvals, executed)
    assert result.covered == _max_by_brute_force(approvals, executed)
    assert result.covered + result.uncovered == len(executed)
    used = [i for _, i in result.assignment]
    assert len(used) == len(set(used))
    for j, i in result.assignment:
        a, x = approvals[i], executed[j]
        assert a.tool == x.tool and a.target == x.target and x.amount <= a.cap
