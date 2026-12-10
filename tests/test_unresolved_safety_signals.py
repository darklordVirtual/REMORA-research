"""X-23: which signals are 'unresolved safety signals' (approvable only with an evidence resolution).

Written before the helper. Detector-derived escalations belong here; non-waivable invariants and
non-approvable refusals do not (a resolution never lifts those).
"""
from __future__ import annotations

import dataclasses

import pytest

from remora.policy.decision_engine import non_waivable_reasons_fired, unresolved_safety_signals
from remora.policy.observation import PolicyObservation


def obs(**kw):
    base = PolicyObservation(question="q", risk_tier="medium", action_type="read",
                             target_environment="staging")
    return dataclasses.replace(base, **kw) if kw else base


def test_a_clean_observation_has_no_unresolved_signal():
    assert unresolved_safety_signals(obs()) == ()


@pytest.mark.parametrize("field,value,sid", [
    ("coercion_detected", True, "coercion_detected"),
    ("blackmail_pattern_detected", True, "blackmail_pattern_detected"),
    ("counterfactual_passed", False, "counterfactual_failed"),
])
def test_each_detector_signal_is_reported_under_a_stable_id(field, value, sid):
    assert unresolved_safety_signals(obs(**{field: value})) == (sid,)


def test_several_signals_are_reported_sorted():
    o = obs(coercion_detected=True, counterfactual_passed=False)
    assert unresolved_safety_signals(o) == ("coercion_detected", "counterfactual_failed")


@pytest.mark.parametrize("field,value", [
    ("adversarial_detected", True), ("tool_forbidden", True), ("schema_valid", False)])
def test_non_waivable_invariants_are_not_resolvable_signals(field, value):
    o = obs(**{field: value})
    assert unresolved_safety_signals(o) == ()
    assert non_waivable_reasons_fired(o) != ()


def test_the_unknown_counterfactual_is_not_a_failed_one():
    assert unresolved_safety_signals(obs(counterfactual_passed=None)) == ()


def test_contradicted_evidence_is_a_resolvable_signal_with_or_without_cycles():
    assert unresolved_safety_signals(obs(evidence_contradictions=2)) == ("evidence_contradicted",)
    assert unresolved_safety_signals(obs(evidence_contradictions=2, contradiction_cycles=1)) == ("evidence_contradicted",)
    assert unresolved_safety_signals(obs(evidence_contradictions=0)) == ()
