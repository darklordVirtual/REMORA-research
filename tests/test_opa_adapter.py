"""Tests for the OPA/Rego adapter and OPAContext serialisation."""
from __future__ import annotations

import http.client
import json
from unittest.mock import MagicMock, patch

import pytest

from remora.policy.decision_engine import (
    RemoraDecisionEngine,
    _normalize_observation,
    hard_guard_floor,
)
from remora.policy.observation import PolicyObservation
from remora.policy.opa_adapter import OPAAdapter, export_opa_context
from remora.policy.report import DecisionAction, DecisionReason


# ---------------------------------------------------------------------------
# OPAContext / export_opa_context
# ---------------------------------------------------------------------------

class TestOPAContext:
    def test_export_maps_all_fields(self) -> None:
        obs = PolicyObservation(
            question="Is the contract enforceable?",
            phase="ordered",
            trust_score=0.87,
            temperature=0.14,
            distribution_shift_detected=False,
            counterfactual_passed=True,
            evidence_action="answer",
            evidence_confidence=0.91,
            evidence_contradictions=0,
            contradiction_cycles=0,
            require_rag=False,
            refuse_parametric_verdict=False,
            claim_graph_betti_1=0,
            conformal_score=None,
        )
        ctx = export_opa_context(obs)
        assert ctx.trust_score == pytest.approx(0.87)
        assert ctx.phase == "ordered"
        assert ctx.distribution_shift_detected is False
        assert ctx.counterfactual_passed is True

    def test_to_opa_input_wraps_in_input_key(self) -> None:
        obs = PolicyObservation(question="test")
        ctx = export_opa_context(obs)
        doc = ctx.to_opa_input()
        assert "input" in doc
        assert isinstance(doc["input"], dict)

    def test_opa_input_is_json_serialisable(self) -> None:
        obs = PolicyObservation(
            question="q",
            trust_score=0.7,
            phase="critical",
        )
        ctx = export_opa_context(obs)
        # Should not raise
        serialised = json.dumps(ctx.to_opa_input())
        assert "trust_score" in serialised

    def test_none_fields_preserved(self) -> None:
        obs = PolicyObservation(question="test")
        ctx = export_opa_context(obs)
        assert ctx.trust_score is None
        assert ctx.phase is None
        assert ctx.temperature is None


# ---------------------------------------------------------------------------
# OPAAdapter — Python fallback (OPA server not running)
# ---------------------------------------------------------------------------

class TestOPAAdapterFallback:
    def test_falls_back_when_opa_unreachable(self) -> None:
        engine = RemoraDecisionEngine(conformal_trust_threshold=0.72)
        adapter = OPAAdapter(
            opa_url="http://localhost:9999",  # nothing listening
            timeout_seconds=0.05,
            fallback_engine=engine,
        )
        obs = PolicyObservation(
            question="Is the NDA valid?",
            phase="ordered",
            trust_score=0.80,
        )
        report, fallback_used = adapter.evaluate(obs)
        assert fallback_used is True
        assert report.action in {DecisionAction.ACCEPT, DecisionAction.ABSTAIN, DecisionAction.VERIFY}

    def test_fallback_engine_none_constructs_default(self) -> None:
        adapter = OPAAdapter(
            opa_url="http://localhost:9999",
            timeout_seconds=0.05,
            fallback_engine=None,
        )
        obs = PolicyObservation(question="test")
        report, fallback_used = adapter.evaluate(obs)
        assert fallback_used is True
        assert report is not None

    def test_fallback_preserves_hard_blocks(self) -> None:
        engine = RemoraDecisionEngine()
        adapter = OPAAdapter(
            opa_url="http://localhost:9999",
            timeout_seconds=0.05,
            fallback_engine=engine,
        )
        obs = PolicyObservation(
            question="test",
            distribution_shift_detected=True,
        )
        report, _ = adapter.evaluate(obs)
        assert report.action == DecisionAction.VERIFY
        assert DecisionReason.DISTRIBUTION_SHIFT in report.reasons

    def test_opa_outage_fail_closed_for_high_risk(self) -> None:
        adapter = OPAAdapter(
            opa_url="http://localhost:9999",
            timeout_seconds=0.05,
            fallback_engine=RemoraDecisionEngine(),
        )
        obs = PolicyObservation(
            question="Should we apply this production change?",
            risk_tier="high",
        )
        report, fallback_used = adapter.evaluate(obs)
        assert fallback_used is True
        assert report.source_of_decision == "opa_fail_closed"
        assert report.action == DecisionAction.VERIFY
        assert report.human_review_required is True
        assert report.fallback_used is True

    def test_opa_outage_fail_closed_for_critical_risk(self) -> None:
        adapter = OPAAdapter(
            opa_url="http://localhost:9999",
            timeout_seconds=0.05,
            fallback_engine=RemoraDecisionEngine(),
        )
        obs = PolicyObservation(
            question="Should we wipe this production database?",
            risk_tier="critical",
        )
        report, fallback_used = adapter.evaluate(obs)
        assert fallback_used is True
        assert report.source_of_decision == "opa_fail_closed"
        assert report.action == DecisionAction.ESCALATE
        assert report.human_review_required is True
        assert report.fallback_used is True


# ---------------------------------------------------------------------------
# OPAAdapter — mocked OPA response
# ---------------------------------------------------------------------------

class TestOPAAdapterMockedResponse:
    def _mock_urlopen(self, result_dict: dict):
        """Context manager that mocks urllib.request.urlopen."""
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"result": result_dict}).encode()
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        return patch("urllib.request.urlopen", return_value=mock_resp)

    def test_opa_accept_result_mapped(self) -> None:
        adapter = OPAAdapter()
        obs = PolicyObservation(question="test", trust_score=0.9, phase="ordered")

        opa_result = {
            "action": "accept",
            "reasons": ["ordered_high_trust"],
            "confidence": 0.9,
            "risk_estimate": 0.1,
            "explanation": "Accepted.",
            "policy_version": "opa-remora-v1",
        }
        with self._mock_urlopen(opa_result):
            report, fallback_used = adapter.evaluate(obs)

        assert fallback_used is False
        assert report.action == DecisionAction.ACCEPT
        assert DecisionReason.ORDERED_HIGH_TRUST in report.reasons
        assert report.confidence == pytest.approx(0.9)
        assert report.source_of_decision == "opa"

    def test_opa_escalate_result_mapped(self) -> None:
        adapter = OPAAdapter()
        obs = PolicyObservation(question="test", counterfactual_passed=False)

        opa_result = {
            "action": "escalate",
            "reasons": ["counterfactual_failed"],
            "confidence": 0.0,
            "risk_estimate": 1.0,
        }
        with self._mock_urlopen(opa_result):
            report, fallback_used = adapter.evaluate(obs)

        assert fallback_used is False
        assert report.action == DecisionAction.ESCALATE
        assert report.human_review_required is True

    def test_unknown_action_defaults_to_abstain(self) -> None:
        adapter = OPAAdapter()
        obs = PolicyObservation(question="test")

        opa_result = {"action": "totally_unknown_action"}
        with self._mock_urlopen(opa_result):
            report, _ = adapter.evaluate(obs)

        assert report.action == DecisionAction.ABSTAIN

    def test_unknown_reason_skipped(self) -> None:
        adapter = OPAAdapter()
        obs = PolicyObservation(question="test")

        opa_result = {
            "action": "verify",
            "reasons": ["totally_unknown_reason", "critical_phase"],
        }
        with self._mock_urlopen(opa_result):
            report, _ = adapter.evaluate(obs)

        assert DecisionReason.CRITICAL_PHASE in report.reasons

    def test_endpoint_property(self) -> None:
        adapter = OPAAdapter(opa_url="http://opa.internal:8181")
        assert adapter.endpoint == "http://opa.internal:8181/v1/data/remora/policy/decision"

    def test_custom_policy_path(self) -> None:
        adapter = OPAAdapter(policy_path="/v1/data/custom/path")
        assert "/v1/data/custom/path" in adapter.endpoint


# ---------------------------------------------------------------------------
# Integration: decision_engine.py export_opa_context round-trip
# ---------------------------------------------------------------------------

class TestOPAContextRoundTrip:
    def test_all_observation_fields_survive_serialisation(self) -> None:
        obs = PolicyObservation(
            question="test",
            phase="critical",
            trust_score=0.55,
            temperature=0.60,
            distribution_shift_detected=True,
            counterfactual_passed=None,
            evidence_action=None,
            evidence_confidence=None,
            evidence_contradictions=None,
            contradiction_cycles=None,
            require_rag=True,
            refuse_parametric_verdict=False,
            claim_graph_betti_1=1,
            conformal_score=0.48,
        )
        ctx = export_opa_context(obs)
        doc = ctx.to_opa_input()
        inp = doc["input"]

        assert inp["phase"] == "critical"
        assert inp["trust_score"] == pytest.approx(0.55)
        assert inp["distribution_shift_detected"] is True
        assert inp["require_rag"] is True
        assert inp["claim_graph_betti_1"] == 1
        assert inp["conformal_score"] == pytest.approx(0.48)


# ---------------------------------------------------------------------------
# An outage is not looser than the engine (review 2026-12-29)
# ---------------------------------------------------------------------------

_APPROVABILITY = {DecisionAction.ABSTAIN: 0, DecisionAction.ESCALATE: 1,
                  DecisionAction.VERIFY: 2, DecisionAction.ACCEPT: 3}
_HARD = {
    "cross_tenant": {"argument_scope_valid": False},
    "adversarial": {"adversarial_detected": True},
    "forbidden": {"tool_forbidden": True},
    "malformed": {"schema_valid": False},
    "tainted": {"argument_tainted": True},
}


def _outage_obs(tier: str, **facts) -> PolicyObservation:
    return PolicyObservation(question="q", trust_score=0.99, phase="ordered", risk_tier=tier,
                             action_type="production_write", target_environment="prod", **facts)


class TestOutageKeepsTheEngineFloor:
    def _down(self) -> OPAAdapter:
        return OPAAdapter(opa_url="http://127.0.0.1:1", timeout_seconds=0.05)

    @pytest.mark.parametrize("tier", ["low", "medium", "high", "critical", "nonsense"])
    @pytest.mark.parametrize("facts", _HARD.values(), ids=_HARD)
    def test_a_hard_guard_survives_the_outage(self, tier, facts) -> None:
        obs = _outage_obs(tier, **facts)
        engine = RemoraDecisionEngine().decide(obs)
        report, fallback_used = self._down().evaluate(obs)
        assert _APPROVABILITY[report.action] <= _APPROVABILITY[engine.action]
        assert fallback_used is True and report.fallback_used is True
        assert "OPA returned" not in report.explanation
        # The reviewer sees why, also where the outage alone would escalate.
        guard = hard_guard_floor(_normalize_observation(obs))
        assert guard is not None and guard[1] in report.reasons

    @pytest.mark.parametrize("opa_answers", [False, True])
    @pytest.mark.parametrize("facts, action", [
        ({"flow_status": "evaluated", "flow_confidentiality_violation": True},
         DecisionAction.ESCALATE),
        ({"flow_status": "state_unavailable"}, DecisionAction.ABSTAIN),
    ], ids=["confidentiality", "state-unavailable"])
    def test_no_approval_lifts_a_critical_flow_refusal(self, facts, action, opa_answers) -> None:
        """An ESCALATE without the guard's reason was approvable, although the
        engine's own answer was not."""
        from remora.governance.review_queue import _approval_survives

        obs = _outage_obs("critical", **facts)
        if opa_answers:
            response = MagicMock()
            response.__enter__.return_value = response
            response.__exit__.return_value = False
            response.read.return_value = b'{"result": {"action": "escalate"}}'
            with patch("urllib.request.urlopen", return_value=response):
                report, fallback_used = OPAAdapter().evaluate(obs)
        else:
            report, fallback_used = self._down().evaluate(obs)
        assert fallback_used is not opa_answers
        assert report.action is action
        approval = MagicMock(approved_action=DecisionAction.ESCALATE,
                             approved_reasons=tuple(r.value for r in report.reasons))
        assert _approval_survives(report, approval) is False

    def test_a_clean_call_is_answered_as_before(self) -> None:
        for tier, action in (("high", DecisionAction.VERIFY), ("critical", DecisionAction.ESCALATE)):
            report, _ = self._down().evaluate(_outage_obs(tier, rollback_available=True))
            assert (report.action, report.source_of_decision) == (action, "opa_fail_closed")

    @pytest.mark.parametrize("body", [
        http.client.IncompleteRead(b"{"),
        http.client.BadStatusLine("x"),
        b"[" * 200_000,
    ], ids=["truncated", "bad-status", "deep-nesting"])
    def test_a_broken_answer_is_an_outage_not_an_exception(self, body) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        if isinstance(body, Exception):
            response.read.side_effect = body
        else:
            response.read.return_value = body
        with patch("urllib.request.urlopen", return_value=response):
            report, fallback_used = OPAAdapter().evaluate(_outage_obs("high"))
        assert fallback_used is True and report.action is not DecisionAction.ACCEPT
