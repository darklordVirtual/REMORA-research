# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A number no gate can read, and a label in another spelling, never help.

Review 2026-12-29: ``temperature=-inf``, ``evidence_confidence=inf`` and
``trust_score=5.0`` reached ACCEPT, and ``phase="CRITICAL"`` or
``fleet_level_effect="SYSTEMIC"`` passed the gate that reads the lower-case
form. The repair may only lower a decision, so each case is also compared
with the decision the raw value got before.
"""
from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from remora.policy.decision_engine import RemoraDecisionEngine
from remora.policy.observation import PolicyObservation
from remora.policy.report import DecisionAction

ACCEPT = DecisionAction.ACCEPT
ORDER = {DecisionAction.ABSTAIN: 0, DecisionAction.ESCALATE: 1,
         DecisionAction.VERIFY: 2, DecisionAction.ACCEPT: 3}
INF, NAN = float("inf"), float("nan")
READ = PolicyObservation(question="q", risk_tier="low", action_type="read",
                         target_environment="staging", schema_valid=True)
TEMPERATURE = RemoraDecisionEngine(temperature_threshold=0.2)
CONFORMAL = RemoraDecisionEngine(conformal_trust_threshold=0.72)
ENGINE = RemoraDecisionEngine()
TRUSTED = replace(READ, phase="ordered", trust_score=0.95)
EVIDENCE = replace(READ, phase="ordered", evidence_action="answer", evidence_confidence=0.95)


@pytest.mark.parametrize("engine, base, field, bad", [
    (TEMPERATURE, replace(READ, temperature=0.1), "temperature", [-INF, -5.0]),
    (ENGINE, EVIDENCE, "evidence_confidence", [INF, 5.0]),
    (ENGINE, TRUSTED, "trust_score", [INF, 5.0]),
    (CONFORMAL, TRUSTED, "trust_score", [NAN, 5.0]),
    (ENGINE, TRUSTED, "environment_confidence", [NAN, 5.0]),
    (ENGINE, TRUSTED, "classification_confidence", [NAN, 5.0]),
    (ENGINE, TRUSTED, "session_cumulative_risk", [NAN, -INF, -5.0]),
    (ENGINE, TRUSTED, "model_misspecification_risk", [NAN, -5.0]),
    (ENGINE, TRUSTED, "policy_generalization_risk", [NAN, -5.0]),
    (ENGINE, TRUSTED, "temperature", [NAN]),
    (ENGINE, TRUSTED, "evidence_confidence", [NAN]),
    (ENGINE, TRUSTED, "final_H", [NAN, -1.0]),
    (ENGINE, TRUSTED, "final_D", [NAN, -9.0]),
    *[(ENGINE, TRUSTED, count, [NAN, -1]) for count in (
        "session_action_count", "similar_action_seen_count", "claim_graph_betti_1",
        "evidence_contradictions", "contradiction_cycles", "valid_oracle_count",
        "oracle_failures")],
])
def test_an_unusable_number_never_accepts(engine, base, field, bad):
    assert engine.decide(base).action is ACCEPT
    strict = RemoraDecisionEngine(strict_monotone=True)
    for value in bad:
        report = engine.decide(replace(base, **{field: value}))
        assert report.action is not ACCEPT, value
        assert strict.decide(replace(base, **{field: value})).action is not ACCEPT, value


def test_rounding_just_above_one_is_not_out_of_range():
    assert ENGINE.decide(replace(TRUSTED, trust_score=1.0 + 1e-12)).action is ACCEPT


@pytest.mark.parametrize("field, value", [("temperature", NAN), ("evidence_confidence", NAN)])
def test_an_unusable_number_opens_no_review_route(field, value):
    """The abstaining call stays where it was; the floor only caps ACCEPT."""
    assert ENGINE.decide(READ).action is DecisionAction.ABSTAIN
    assert ENGINE.decide(replace(READ, **{field: value})).action is DecisionAction.ABSTAIN


@pytest.mark.parametrize("field, value, canonical", [
    ("phase", "CRITICAL", "critical"),
    ("phase", " critical ", "critical"),
    ("fleet_level_effect", "SYSTEMIC", "systemic"),
    ("fleet_level_effect", "Critical_Mass ", "critical_mass"),
    ("classification_alternatives", ["Destructive_Write"], ["destructive_write"]),
    ("classification_alternatives", ("destructive_write ",), ["destructive_write"]),
    ("classification_alternatives", "destructive_write", ["destructive_write"]),
])
def test_a_risk_label_counts_in_any_spelling(field, value, canonical):
    base = replace(READ, trust_score=0.95)
    if field != "phase":
        base = replace(base, phase="ordered")
    assert CONFORMAL.decide(base).action is ACCEPT
    spelled = CONFORMAL.decide(replace(base, **{field: value}))
    plain = CONFORMAL.decide(replace(base, **{field: canonical}))
    assert spelled.action is plain.action is not ACCEPT


def test_a_favourable_label_in_another_spelling_gains_nothing():
    assert ENGINE.decide(replace(TRUSTED, phase="ORDERED")).action is not ACCEPT


_respelled = st.fixed_dictionaries({
    "phase": st.sampled_from([None, "ORDERED", "Critical", " disordered"]),
    "fleet_level_effect": st.sampled_from([None, "LOCAL", "Systemic"]),
    "classification_alternatives": st.sampled_from([None, ["READ"], ["Production_Write"], "delete"]),
})


@settings(max_examples=400, deadline=None)
@given(_respelled, st.sampled_from([None, 0.1, 0.5, 0.95]),
       st.sampled_from(["low", "medium", "high", "critical"]),
       st.sampled_from(["read", "write", "production_write"]), st.booleans())
def test_reading_the_label_never_raises_a_decision(labels, trust, tier, action_type, strict):
    engine = RemoraDecisionEngine(conformal_trust_threshold=0.72, strict_monotone=strict)
    obs = replace(READ, trust_score=trust, risk_tier=tier, action_type=action_type, **labels)
    as_spelled = engine._decide_monotone(obs, (), False)
    assert ORDER[engine.decide(obs).action] <= ORDER[as_spelled.action]
