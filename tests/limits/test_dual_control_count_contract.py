"""The approver count on a lease: what is issued, what verifies, and what the dispatcher takes from it.

Dual control reads how many people approved a call from the signed lease. The
first completed mutation sweep since 2026-10-16 left seventeen mutants of this
path alive, among them an unsigned lease counted as one approver and a malformed
count that verified. Fourteen of the seventeen fail on a case below; the cases
that accept a well-formed count are there so that the refusals are not vacuous.
The other three change nothing a caller can see and no case here fails on them.

The first cases give `_signed_approvers` an object without `is_signed` or
without `approver_count`. An `ExecutionLease` always has both; the function
reads them with `getattr` so that anything shaped like a lease, and missing
one, counts no approvers. That reading is what those cases hold.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from remora.enforcement.lease import ExecutionLease, _signed_approvers
from tests.limits.test_limits_dual_control import _issue, _verify, signing  # noqa: F401  (fixture)
from tests.test_lease_verification_completeness import _resigned

# ── what the dispatcher takes from a lease ──────────────────────────────────


def test_a_lease_that_does_not_say_it_is_signed_counts_no_approvers():
    assert _signed_approvers(SimpleNamespace(approver_count=2)) == 0


@pytest.mark.parametrize("count", [2, 3])
def test_an_unsigned_lease_counts_no_approvers_whatever_it_claims(count):
    assert _signed_approvers(SimpleNamespace(is_signed=False, approver_count=count)) == 0


def test_a_signed_lease_without_a_count_counts_none():
    assert _signed_approvers(SimpleNamespace(is_signed=True)) == 0


@pytest.mark.parametrize("count", [True, False, "2", 2.0, None, [2]])
def test_a_count_that_is_not_a_whole_number_counts_as_none(count):
    got = _signed_approvers(SimpleNamespace(is_signed=True, approver_count=count))
    assert got == 0 and type(got) is int


def test_a_signed_whole_number_is_taken_as_it_is():
    assert _signed_approvers(SimpleNamespace(is_signed=True, approver_count=2)) == 2


# ── what is issued ──────────────────────────────────────────────────────────


def test_a_lease_issued_without_a_count_carries_none(signing):  # noqa: F811
    lease = ExecutionLease.issue(
        decision="accept", tenant_id="t", actor_identity="p", tool_name="move",
        arguments={"unit": "AHU-1", "value": 20.5}, target_environment="prod",
        policy_bundle_hash="b1", issued_at="2027-01-15T10:00:00+00:00",
        expires_at="2027-01-15T10:05:00+00:00", proposal_id="prop", grant_jti="jti")
    assert lease.approver_count == 0 and "approver_count" not in lease.to_dict()


@pytest.mark.parametrize("bad", [-1, True, 2.0])
def test_a_count_that_cannot_be_issued_is_refused_in_these_words(signing, bad):  # noqa: F811
    with pytest.raises(ValueError) as refused:
        _issue(approver_count=bad)
    assert str(refused.value) == "approver_count must be a non-negative integer"


# ── what verifies ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("count", [1, -1, True, 1.5, "2"])
def test_a_genuinely_signed_lease_with_a_malformed_count_does_not_verify(signing, count):  # noqa: F811
    """The signature is valid over the count, so only the check of the count itself stands in the way."""
    result = _verify(_resigned(_issue(), approver_count=count))
    assert result.verified is False
    assert result.reason == "approver_count_malformed"


def test_a_false_count_does_not_verify_although_the_signature_still_holds(signing):  # noqa: F811
    """A count that is not set is not signed, so the boolean False rides on a valid signature; it is still refused."""
    from dataclasses import replace

    result = _verify(replace(_issue(), approver_count=False))
    assert result.verified is False and result.reason == "approver_count_malformed"


@pytest.mark.parametrize("count", [0, 2, 3])
def test_a_genuinely_signed_lease_with_a_count_issue_would_sign_verifies(signing, count):  # noqa: F811
    assert _verify(_resigned(_issue(), approver_count=count)).verified is True
