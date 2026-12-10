"""X-23 pure core: EvidenceResolutionRecord validation (evidence-authority separation).

Written before the module. Rules, from the owner's decisions of 2026-12-10: a separate verifier, a
record bound to the action and the observation, to the policy version and the signals it resolves,
with expiry; no self-resolution by default; a resolution never lifts a non-waivable invariant; the
original observation is left untouched.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from remora.execution.evidence_resolution import EvidenceResolutionRecord, resolution_refusal

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
OBS = "a" * 64


def rec(**kw):
    base = dict(record_id="r1", observation_hash=OBS, signal_ids=("counterfactual_failed",),
                evidence_ref="ev://check/42", evidence_digest="b" * 64, policy_version="pv1",
                verifier="verifier-1", reason="re-ran the check against the source of record",
                issued_at=NOW - timedelta(minutes=1), expires_at=NOW + timedelta(minutes=10))
    base.update(kw)
    return EvidenceResolutionRecord(**base)


def refusal(record=None, **kw):
    args = dict(observation_hash=OBS, policy_version="pv1", required_signals=("counterfactual_failed",),
                now=NOW, proposer="op-1", approver="rev-1", non_waivable_fired=())
    args.update(kw)
    return resolution_refusal(record or rec(), **args)


def test_a_valid_record_is_accepted():
    assert refusal() is None


def test_the_record_is_bound_to_the_observation():
    assert refusal(observation_hash="c" * 64) == "observation_mismatch"


def test_the_record_is_bound_to_the_policy_version():
    assert refusal(policy_version="pv2") == "policy_version_changed"


def test_an_expired_record_is_refused_and_the_boundary_is_exclusive():
    assert refusal(rec(expires_at=NOW)) == "expired"
    assert refusal(rec(expires_at=NOW - timedelta(seconds=1))) == "expired"
    assert refusal(rec(expires_at=NOW + timedelta(seconds=1))) is None


def test_a_record_issued_in_the_future_is_refused():
    assert refusal(rec(issued_at=NOW + timedelta(seconds=1))) == "not_yet_valid"


def test_every_required_signal_must_be_covered():
    assert refusal(required_signals=("counterfactual_failed", "coercion_pattern")) == "signal_not_covered"


def test_extra_signals_in_the_record_do_not_matter():
    assert refusal(rec(signal_ids=("counterfactual_failed", "other"))) is None


def test_the_proposer_cannot_resolve_their_own_call():
    assert refusal(rec(verifier="op-1")) == "self_resolution"


def test_the_approver_cannot_be_the_verifier_by_default():
    assert refusal(rec(verifier="rev-1")) == "verifier_is_approver"
    assert refusal(rec(verifier="rev-1"), allow_verifier_is_approver=True) is None


def test_a_resolution_never_lifts_a_non_waivable_invariant():
    r = refusal(non_waivable_fired=("forbidden_tool_blocked",))
    assert r == "non_waivable_not_resolvable"


def test_the_non_waivable_check_wins_over_everything_else():
    assert refusal(rec(expires_at=NOW - timedelta(days=1)),
                   non_waivable_fired=("malformed_call_blocked",)) == "non_waivable_not_resolvable"


def test_a_record_needs_evidence_and_a_reason():
    assert refusal(rec(evidence_digest="")) == "no_evidence"
    assert refusal(rec(reason="  ")) == "no_reason"
    assert refusal(rec(evidence_ref="")) == "no_evidence"


def test_the_record_is_immutable_so_the_observation_it_cites_is_not_rewritten():
    with pytest.raises(Exception):
        rec().observation_hash = "d" * 64  # type: ignore[misc]


def test_naive_datetimes_are_refused_not_guessed():
    assert refusal(rec(expires_at=datetime(2026, 12, 10, 13, 0))) == "naive_time"
