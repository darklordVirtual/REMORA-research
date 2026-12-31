# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""``remora.governance.quorum.evaluate_quorum``: the four rules of its docstring."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from remora.governance.quorum import (
    QuorumError,
    QuorumOutcome,
    QuorumVote,
    Vote,
    evaluate_quorum,
)

T0 = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
TTL = timedelta(seconds=10)
A, R = Vote.APPROVE, Vote.REJECT


def at(sec: int) -> datetime:
    return T0 + timedelta(seconds=sec)


def v(who: str, vote: Vote, sec: int, role: str = "operator") -> QuorumVote:
    return QuorumVote(who, vote, at(sec), role)


def decide(votes, *, now=20, threshold=2, role="security", requester="req"):
    return evaluate_quorum(votes, requester=requester, threshold=threshold, ttl=TTL,
                           now=at(now), required_role=role)


def test_threshold_and_role_allow() -> None:
    d = decide([v("a", A, 15, "security"), v("b", A, 16)])
    assert d.outcome is QuorumOutcome.ALLOW and d.counted_approvals == 2
    assert d.approved_by == ("a", "b") and d.role_satisfied


def test_threshold_without_role_escalates() -> None:
    d = decide([v("a", A, 15), v("b", A, 16)])
    assert d.outcome is QuorumOutcome.ESCALATE and not d.role_satisfied


def test_below_threshold_escalates() -> None:
    assert decide([v("a", A, 15, "security")]).outcome is QuorumOutcome.ESCALATE


def test_requester_does_not_count() -> None:
    d = decide([v("req", A, 15, "security"), v("a", A, 15, "security")])
    assert d.outcome is QuorumOutcome.ESCALATE and d.counted_approvals == 1 and d.ignored == 1


def test_window_is_half_open() -> None:
    # at + ttl == now: expired. at == now: valid. at > now: not yet happened.
    assert decide([v("a", A, 10, "security"), v("b", A, 11)]).counted_approvals == 1
    assert decide([v("a", A, 20, "security"), v("b", A, 20)]).outcome is QuorumOutcome.ALLOW
    assert decide([v("a", A, 21, "security"), v("b", A, 15)]).counted_approvals == 1


def test_each_approver_counts_once() -> None:
    d = decide([v("a", A, 12, "security"), v("a", A, 15, "security")])
    assert d.counted_approvals == 1 and d.outcome is QuorumOutcome.ESCALATE


def test_latest_vote_replaces_earlier() -> None:
    assert decide([v("a", R, 12), v("a", A, 15, "security"), v("b", A, 16)]).outcome \
        is QuorumOutcome.ALLOW
    assert decide([v("a", A, 12, "security"), v("a", R, 15), v("b", A, 16)]).outcome \
        is QuorumOutcome.DENY


def test_both_votes_at_one_instant_count_as_reject() -> None:
    d = decide([v("a", A, 15, "security"), v("a", R, 15), v("b", A, 16), v("c", A, 16)])
    assert d.outcome is QuorumOutcome.DENY and d.rejected_by == ("a",)


def test_any_counted_reject_denies_even_above_threshold() -> None:
    votes = [v("a", A, 15, "security"), v("b", A, 15), v("c", A, 15), v("d", R, 18)]
    assert decide(votes).outcome is QuorumOutcome.DENY


def test_an_expired_reject_does_not_deny() -> None:
    assert decide([v("d", R, 5), v("a", A, 15, "security"), v("b", A, 15)]).outcome \
        is QuorumOutcome.ALLOW


def test_requester_reject_is_ignored() -> None:
    assert decide([v("req", R, 15), v("a", A, 15, "security"), v("b", A, 15)]).outcome \
        is QuorumOutcome.ALLOW


def test_role_membership_is_exact_and_may_list_several() -> None:
    assert decide([v("a", A, 15, "admin"), v("b", A, 15)]).outcome is QuorumOutcome.ESCALATE
    assert decide([v("a", A, 15, "Owner"), v("b", A, 15)], role="security, owner").outcome \
        is QuorumOutcome.ALLOW
    assert decide([v("a", A, 15), v("b", A, 15)], role=None).outcome is QuorumOutcome.ALLOW


@pytest.mark.parametrize("kwargs", [
    {"threshold": 0}, {"threshold": True}, {"requester": ""},
])
def test_invalid_parameters(kwargs) -> None:
    with pytest.raises(QuorumError):
        decide([], **kwargs)


def test_naive_times_are_refused() -> None:
    with pytest.raises(QuorumError):
        evaluate_quorum([], requester="r", threshold=1, ttl=TTL, now=datetime(2026, 1, 1))
    with pytest.raises(QuorumError):
        evaluate_quorum([QuorumVote("a", A, datetime(2026, 1, 1))], requester="r",
                        threshold=1, ttl=TTL, now=T0)


# -- the rule written a second way: order-independent and agreeing with a direct reading ---------

def _reference(entries, requester, threshold, role, ttl, now):
    best: dict[str, tuple[int, set, str]] = {}
    for who, vote, sec, r in entries:
        if who == requester or not sec <= now < sec + ttl:
            continue
        cur = best.get(who)
        if cur is None or sec > cur[0]:
            best[who] = (sec, {vote}, r)
        elif sec == cur[0]:
            cur[1].add(vote)
    yes = [r for _, votes, r in best.values() if votes == {A}]
    if len(yes) != len(best):
        return QuorumOutcome.DENY, len(yes)
    return (QuorumOutcome.ALLOW if len(yes) >= threshold and role in yes
            else QuorumOutcome.ESCALATE), len(yes)


ROLE_OF = {"a0": "operator", "a1": "operator", "a2": "security", "a3": "owner",
           "a4": "security", "a5": "operator"}
_ENTRY = st.tuples(st.sampled_from(sorted(ROLE_OF)), st.sampled_from([A, A, A, R]),
                   st.integers(0, 30))


@settings(max_examples=500, deadline=None)
@given(entries=st.lists(_ENTRY, max_size=8), requester=st.sampled_from(sorted(ROLE_OF)),
       threshold=st.integers(1, 3), ttl=st.integers(1, 15), now=st.integers(10, 30),
       data=st.data())
def test_agrees_with_a_direct_reading_in_any_order(entries, requester, threshold, ttl, now,
                                                   data) -> None:
    rows = [(w, vote, s, ROLE_OF[w]) for w, vote, s in entries]
    order = data.draw(st.permutations(rows))
    got = evaluate_quorum([QuorumVote(w, vote, at(s), r) for w, vote, s, r in order],
                          requester=requester, threshold=threshold,
                          ttl=timedelta(seconds=ttl), now=at(now), required_role="security")
    assert (got.outcome, got.counted_approvals) == _reference(
        rows, requester, threshold, "security", ttl, now)
