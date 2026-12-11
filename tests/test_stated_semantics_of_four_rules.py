# SPDX-License-Identifier: BUSL-1.1
"""Four rules that are stricter or narrower than the model their name suggests.

`docs/07-api-reference.md`, "Four rules that are narrower than their names", says
what each rule is and what it is not. Each sentence there is held by a case here.
None of this is new behaviour: the cases describe the code as it is.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from remora.capabilities import DelegationDenied
from remora.capabilities.delegation import MAX_DELEGATION_DEPTH, MAX_DELEGATION_TTL_SECONDS
from remora.enforcement import cumulative_limits as cl
from remora.policy.composition import Cap, meet
from remora.policy.report import DecisionAction, DecisionReason
from tests.capabilities.test_capability_delegation import NOW, _child, _parent
from tests.governance.test_action_authorizations import STEP, _ask, _good
from tests.limits.test_limits_idempotency import T0, pay, policy, rail

TEN_YEARS = 10 * 365 * 24 * 3600.0


# ── an idempotency key is kept for good ─────────────────────────────────────


@pytest.fixture()
def guard(tmp_path):
    return cl.LimitGuard(policy(), cl.LimitLedger(tmp_path / "ledger.db"), evidence=rail)


@pytest.mark.parametrize("later", [1.0, 86400.0, 366 * 86400.0, TEN_YEARS])
def test_a_key_that_ran_refuses_the_same_operation_however_much_later(guard, later):
    """No retention interval: the key of an operation that ran is not forgotten."""
    assert pay(guard, "A") is None
    assert guard.begin("A") is None
    guard.settle("A", ok=True)
    assert pay(guard, "B", now=T0 + later) == cl.DUPLICATE


def test_the_same_operation_runs_again_only_under_another_key(guard):
    assert pay(guard, "A") is None
    assert guard.begin("A") is None
    guard.settle("A", ok=True)
    assert pay(guard, "B", reference="INV-2", now=T0 + TEN_YEARS) is None


# ── composition is a meet of the caps that fired, with no combining algorithm ─


def _cap(source, action, reason=DecisionReason.MONITOR_CAP):
    return Cap(source, action, reason)


def test_a_component_that_gives_no_cap_takes_no_part():
    """There is no "not applicable" or "indeterminate" answer to combine: a component
    either caps the decision or is not in the meet."""
    only = _cap("policy", DecisionAction.ACCEPT)
    assert meet([only]) is only


def test_no_cap_can_raise_what_another_allows_whatever_the_order():
    accept, verify = _cap("a", DecisionAction.ACCEPT), _cap("b", DecisionAction.VERIFY)
    assert meet([accept, verify]) is verify
    assert meet([verify, accept]) is verify


def test_there_is_no_permit_overrides_and_no_first_applicable():
    caps = [_cap("first", DecisionAction.ACCEPT), _cap("second", DecisionAction.ESCALATE),
            _cap("third", DecisionAction.ACCEPT)]
    assert meet(caps).source == "second"


def test_a_decision_with_no_cap_at_all_is_an_error_not_a_permit():
    with pytest.raises(ValueError, match="meet of no caps"):
        meet([])


# ── an authorization is for one exact action, once ──────────────────────────


def test_an_authorization_is_not_a_ceiling_a_smaller_argument_is_another_action():
    good = _good()
    signed = dict(STEP[2])
    assert _ask(good).authorized
    for other in (signed["setpoint_c"] - 1.0, signed["setpoint_c"] - 0.5, 0.0):
        found = _ask(good, arguments={**signed, "setpoint_c": other})
        assert not found.authorized and found.why_not == "other_action", other


def test_an_authorization_with_one_argument_more_or_fewer_is_another_action():
    good, signed = _good(), dict(STEP[2])
    assert _ask(good, arguments={**signed, "note": "x"}).why_not == "other_action"
    assert _ask(good, arguments={"pod": signed["pod"]}).why_not == "other_action"


def test_an_authorization_that_was_used_does_not_hold_again():
    good = _good()
    assert _ask(good, used=(good["id"],)).why_not == "used"


# ── a delegation that asks for more is refused, not cut down ────────────────


def test_a_delegation_that_asks_for_one_tool_too_many_gets_nothing():
    """Not clipped to the tools the parent has: the whole delegation is refused."""
    with pytest.raises(DelegationDenied, match="outside the parent"):
        _child(parent=_parent("read_only"), tools=["database.read", "email.send"])


def test_a_lifetime_over_the_cap_is_refused_not_shortened():
    assert _child(ttl_seconds=MAX_DELEGATION_TTL_SECONDS).expires_at
    with pytest.raises(DelegationDenied, match="ttl must be in"):
        _child(ttl_seconds=MAX_DELEGATION_TTL_SECONDS + 1)


def test_a_chain_ends_at_three_hops_even_when_every_link_permits_more():
    assert MAX_DELEGATION_DEPTH == 3 and MAX_DELEGATION_TTL_SECONDS == 300
    link = _parent()
    for hop in range(1, MAX_DELEGATION_DEPTH + 1):
        link = _child(parent=link, delegatee=f"tool-{hop}", transitive=True,
                      now=NOW + timedelta(seconds=hop))
        assert link.delegation_depth == hop
    with pytest.raises(DelegationDenied, match="deeper than 3 hops"):
        _child(parent=link, delegatee="tool-4", transitive=True, now=NOW + timedelta(seconds=5))
