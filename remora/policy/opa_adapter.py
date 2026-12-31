# SPDX-License-Identifier: BUSL-1.1
"""OPA/Rego integration adapter for enterprise multi-team policy governance.

Why OPA
-------
REMORA's Python decision engine is authoritative for single-team deployments,
but enterprises running dozens of Claude agents across different business units
need policy-as-code that:

1. Lives in a version-controlled Rego repository, not inside Python.
2. Is evaluated by a hardened, audited policy daemon (OPA) — not application
   logic that can be patched or bypassed by developers.
3. Produces a structured JSON decision that can be audited, replayed, and
   diffed against policy changes without re-running the model.

This module provides a drop-in adapter that:
- Serialises a ``PolicyObservation`` into an OPA input document.
- POSTs to the OPA REST API (``/v1/data/remora/policy/decision``).
- Maps the OPA result back to a ``DecisionReport`` understood by the rest of
  REMORA's pipeline.
- Falls back to the Python engine if the OPA server is unreachable, so the
  system stays live during a policy daemon outage.

Usage
-----
::

    from remora.policy.opa_adapter import OPAAdapter
    from remora.policy.decision_engine import RemoraDecisionEngine

    adapter = OPAAdapter(
        opa_url="http://opa.internal:8181",
        fallback_engine=RemoraDecisionEngine(conformal_trust_threshold=0.72),
    )
    report, fallback_used = adapter.evaluate(obs)
    if fallback_used:
        logger.warning("OPA unavailable — used Python fallback")

OPA Rego skeleton
-----------------
See ``artifacts/credibility-pack/policy-model.md`` for the complete Rego
package that mirrors the Python decision engine logic, and
``datasets/remora_knowledge_v1/policies/rego_examples/remora_action_gate.rego``
for a runnable example.
"""
from __future__ import annotations

import http.client
import json
import logging
import urllib.request
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from dataclasses import fields as dataclasses_fields
from types import MappingProxyType
from typing import Any, ClassVar

from remora.observability.events import governance_event
from remora.policy.composition import NON_APPROVABLE_REASONS
from remora.policy.observation import PolicyObservation
from remora.policy.report import DecisionAction, DecisionReason, DecisionReport

#: Every way OPA can fail to answer. A truncated response or a bad status line
#: is an ``HTTPException``, which is not an ``OSError``.
_NO_ANSWER = (OSError, http.client.HTTPException, KeyError, ValueError, RecursionError)


# PolicyObservation fields that are deliberately NOT exported to OPA.
# These are audit/correlation metadata with no role in policy evaluation.
# tests/test_opa_parity.py enforces that every field the decision path reads
# is either exported by OPAContext or listed here with a justification.
OPA_EXPORT_EXCLUSIONS: frozenset[str] = frozenset({
    "session_id",               # audit correlation only — engine docstring: not used in gate logic
    "evidence_provenance",      # free-form provenance dict; audit only
    "evidence_timestamp",       # audit only
    "evidence_request_reason",  # human-readable annotation; audit only
    "gainability_score",        # v4 routing signal; not read by the decision engine
    "intent_resolution_status", # internal audit reason; deliberately not public policy input
    "flow_epoch",               # binding for the dispatch-time re-check (IFC-06); not a guard input
    "flow_digest",              # same
    "intent_scope_violations",  # audit only; the engine reads intent_scope_status
})


#: Why each non-approvable floor refuses, for the report's explanation.
_NON_APPROVABLE_CAUSE: Mapping[DecisionReason, str] = MappingProxyType({
    DecisionReason.CROSS_TENANT_ARGUMENT_BLOCKED:
        "The deployment proved an argument crossed its tenant boundary.",
    DecisionReason.INTENT_PROVENANCE_REQUIRED:
        "The intent did not resolve from a deployment-owned source.",
    DecisionReason.INTENT_SCOPE_MISMATCH:
        "The call is outside the scope of the work order its intent_ref names.",
    DecisionReason.INTENT_AUTHORITY_UNBOUND:
        "No scoped work order resolves for the call's intent_ref.",
})


@dataclass(frozen=True)
class OPAContext:
    """JSON-serialisable input document for OPA policy evaluation.

    This is the canonical "input" object that the Rego package receives.
    It exports every ``PolicyObservation`` field the decision path
    (``decision_engine``, ``credal``, ``trap_classifier``) reads, so a Rego
    policy can express any guard the Python engine can. Audit-only fields are
    excluded and enumerated in ``OPA_EXPORT_EXCLUSIONS``. Parity is enforced
    structurally by ``tests/test_opa_parity.py`` — a new engine guard on an
    unexported field fails CI.

    Optional fields use ``None`` so the Rego policy can distinguish
    "not provided" from "zero". Note the Rego idiom: ``not input.flag``
    succeeds when a field is absent — policies must therefore be written
    against this full contract, and the adapter additionally enforces the
    hard-guard floor (see ``OPAAdapter.evaluate``) so a policy that ignores
    a security signal can never downgrade below the Python engine's
    hard-block verdict.
    """

    # Proposed action (also used by keyword-gating policies)
    question: str
    tool_call_hash: str | None

    # Thermodynamic / consensus state
    trust_score: float | None
    phase: str | None
    temperature: float | None
    order_parameter: float | None
    susceptibility: float | None
    hallucination_bound: float | None
    weighted_support: float | None
    majority_support: float | None
    final_V: float | None
    final_H: float | None
    final_D: float | None

    # Policy flags
    require_rag: bool
    refuse_parametric_verdict: bool
    distribution_shift_detected: bool
    conformal_score: float | None

    # Evidence pipeline
    evidence_action: str | None
    evidence_confidence: float | None
    evidence_supporters: int | None
    evidence_contradictions: int | None
    evidence_signal_source: str

    # Claim-graph topology
    claim_graph_betti_0: int | None
    claim_graph_betti_1: int | None
    contradiction_cycles: int | None

    # Counterfactual gate
    counterfactual_passed: bool | None

    # Assurance trace anchor — lets a Rego policy require a committed audit
    # trace before permitting high-risk actions.
    assurance_root: str | None

    # Operational context
    risk_tier: str | None
    domain: str | None
    action_type: str | None
    target_environment: str | None

    # Oracle health
    oracle_failures: int
    valid_oracle_count: int

    # Security hard-block signals — absence of any of these previously allowed
    # an OPA policy to approve actions the Python engine hard-blocks.
    adversarial_detected: bool
    schema_valid: bool | None
    tool_forbidden: bool
    argument_tainted: bool
    coercion_detected: bool
    blackmail_pattern_detected: bool
    # Can the proposed call's required parameters be sourced at all? Supplied
    # by the caller's tool registry. False is a confirmed negative; None is
    # unknown and must not behave like one.
    arguments_satisfiable: bool | None
    argument_values_supported: bool | None
    # Are the call's judgeable argument values traceable to this context
    # (task text, schema declaration, system of record)? False withdraws
    # autonomy from well-formed foreign calls (NEGATIVE_RESULTS.md §34).
    argument_values_grounded: bool | None
    ungrounded_arguments: tuple[str, ...]
    argument_scope_valid: bool | None
    scope_violating_arguments: tuple[str, ...]
    # Property D: strict-profile requirement that the intent resolved from a
    # deployment-owned source. Read by the engine, so exported, not excluded.
    intent_provenance_required: bool
    intent_provenance_resolved: bool | None
    # Property D, deployment-declared work-order scope. Read by the engine.
    intent_scope_status: str | None
    missing_required_arguments: tuple[str, ...]
    argument_resolver_tools: tuple[str, ...]
    proposed_tool_name: str | None
    untrusted_controlled_arguments: tuple[str, ...]
    # Derived flow control, rungs F1 to F6 (IFC-05b). Server-derived; null
    # when flow control is off.
    flow_status: str | None
    flow_confidentiality_violation: bool
    flow_integrity_violation: bool
    unvalidated_required_arguments: tuple[str, ...]
    tool_not_in_available_set: bool | None
    # Declared task-tool semantics (SHELF-020). Both are tri-state: False is an
    # established contradiction (right form, wrong resource/effect) and drives
    # the engine to ABSTAIN on reads / ESCALATE on writes; None establishes
    # nothing and must never behave like a negative. They were missing from
    # this contract until 2026-08-04 — the gate lambdas read them as
    # ``o.<field>``, which the parity scanner did not match, so a Rego author
    # could not write the rule even where the engine enforces it.
    tool_matches_goal: bool | None
    expected_effect_matches: bool | None
    # Whether the deployment's own intent source recognised this call's
    # intent_ref. Read by the grounded-read ACCEPT path, so a Rego author must
    # be able to see it: a policy that could not distinguish "acting under a
    # resolved work order" from "acting under text the agent supplied" cannot
    # express the rule the engine enforces. Tri-state, and None is never
    # "authorized".
    intent_authority_present: bool | None
    # The three server-only facts the bounded-write ACCEPT path reads (issue
    # #1233): a signed ToolSpec enforced for the tool, and a cumulative-limit
    # meter governing it. Exported so a Rego author can express the same rule;
    # None outside /v1/execution with REMORA_BOUNDED_WRITE_ACCEPT on.
    toolspec_enforced: bool | None
    cumulative_limit_metered: bool | None
    # Whether the deployment, not the caller, named target_environment.
    target_environment_declared: bool | None

    # Misspecification context
    environment_confidence: float | None
    environment_mismatch_detected: bool
    rollback_available: bool | None
    state_transition_uncertain: bool
    classification_confidence: float | None
    classification_alternatives: list[str] | None
    model_misspecification_risk: float | None

    # Fleet / session risk
    similar_action_seen_count: int | None
    policy_generalization_risk: float | None
    fleet_level_effect: str | None
    session_action_count: int | None
    session_cumulative_risk: float | None

    def to_opa_input(self) -> dict[str, Any]:
        """Return the ``{"input": {...}}`` envelope expected by the OPA REST API."""
        return {"input": asdict(self)}


def export_opa_context(obs: PolicyObservation) -> OPAContext:
    """Extract a JSON-serialisable OPAContext from a PolicyObservation.

    Built field-by-field from the observation; the field set is the full
    decision-path contract (see ``OPAContext`` docstring). Structural parity
    with the engine is enforced by ``tests/test_opa_parity.py``.
    """
    field_names = {f.name for f in dataclasses_fields(OPAContext)}
    values = {name: getattr(obs, name) for name in field_names}
    return OPAContext(**values)


class OPAAdapter:
    """Evaluates REMORA policy via OPA, with Python fallback.

    Parameters
    ----------
    opa_url:
        Base URL of the OPA REST API (e.g. ``http://localhost:8181``).
    policy_path:
        OPA API path for the decision rule.  Defaults to
        ``/v1/data/remora/policy/decision``.
    timeout_seconds:
        HTTP connect+read timeout.  Keep below 0.5 s for latency-sensitive
        paths — OPA is designed to respond in < 1 ms for compiled bundles.
    fallback_engine:
        ``RemoraDecisionEngine`` instance used when OPA is unreachable.
        If ``None``, a default engine is constructed on first use.
    """

    DEFAULT_POLICY_PATH = "/v1/data/remora/policy/decision"

    # SEC-4: Restrict OPA URL to safe schemes and reject cloud-metadata endpoints.
    # This prevents SSRF attacks where an attacker could provide a crafted opa_url
    # pointing to internal cloud infrastructure (169.254.169.254, etc.).
    _ALLOWED_SCHEMES: ClassVar[frozenset[str]] = frozenset({"http", "https"})
    _BLOCKED_HOSTS: ClassVar[frozenset[str]] = frozenset({
        "169.254.169.254",   # AWS/GCP/Azure instance metadata
        "metadata.google.internal",
        "169.254.170.2",     # ECS metadata
        "fd00:ec2::254",     # IPv6 metadata
    })

    def __init__(
        self,
        opa_url: str = "http://localhost:8181",
        policy_path: str | None = None,
        timeout_seconds: float = 1.0,
        fallback_engine: Any = None,
        fail_closed_risk_tiers: tuple[str, ...] = ("high", "critical"),
    ) -> None:
        self._validate_opa_url(opa_url)
        self.opa_url = opa_url.rstrip("/")
        self.policy_path = policy_path or self.DEFAULT_POLICY_PATH
        self.timeout_seconds = timeout_seconds
        self._fallback = fallback_engine
        self._fail_closed_risk_tiers = {tier.lower() for tier in fail_closed_risk_tiers}

    @classmethod
    def _validate_opa_url(cls, url: str) -> None:
        """SEC-4: Validate OPA URL against allowed schemes and blocked hosts."""
        import urllib.parse
        parsed = urllib.parse.urlparse(url)
        scheme = parsed.scheme.lower()
        if scheme not in cls._ALLOWED_SCHEMES:
            raise ValueError(
                f"OPA URL scheme '{scheme}' not allowed. Use http or https."
            )
        host = parsed.hostname or ""
        if host.lower() in cls._BLOCKED_HOSTS:
            raise ValueError(
                f"OPA URL host '{host}' is blocked (cloud metadata endpoint)."
            )

    @property
    def endpoint(self) -> str:
        return self.opa_url + self.policy_path

    def evaluate(self, obs: PolicyObservation) -> tuple[DecisionReport, bool]:
        """Evaluate policy for a ``PolicyObservation``.

        Returns
        -------
        report : DecisionReport
        fallback_used : bool
            ``True`` when the Python engine was used because OPA was unavailable.
        """
        # Normalise the observation exactly as the engine does before any
        # rule evaluation (risk_tier -> known-or-unknown, action_type and
        # target_environment lower/stripped). OPA and the Python engine must
        # see the same values: exporting raw strings would let ' PROD ' or
        # 'Production_Write' mean different things to the two evaluators.
        from remora.policy.decision_engine import _normalize_observation
        norm_obs = _normalize_observation(obs)
        ctx = export_opa_context(norm_obs)
        payload = json.dumps(ctx.to_opa_input()).encode("utf-8")

        try:
            req = urllib.request.Request(
                self.endpoint,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            # Fail closed on structurally malformed responses: valid JSON that
            # is not an object (list, string, number) must not raise an
            # uncaught AttributeError — route into the outage/fallback path.
            if not isinstance(body, dict):
                raise ValueError(f"OPA response is not an object: {type(body).__name__}")
            result = body.get("result") or {}
            if not isinstance(result, dict):
                raise ValueError(f"OPA result is not an object: {type(result).__name__}")
            report = self._opa_result_to_report(result, obs)
            return self._apply_decision_floor(report, norm_obs, raw_obs=obs), False
        except _NO_ANSWER:
            pass

        from dataclasses import replace as _replace

        from remora.policy.decision_engine import _normalize_risk_tier
        if _normalize_risk_tier(obs.risk_tier) in self._fail_closed_risk_tiers:
            # The outage answer meets the floor an OPA answer meets. Without
            # it a hard refusal became an approvable VERIFY while OPA was down.
            outage = self._fail_closed_on_opa_outage(obs)
            floored = self._apply_decision_floor(outage, norm_obs, raw_obs=obs)
            if floored is not outage:
                floored = _replace(floored, explanation=(
                    f"OPA unavailable; the decision, with the engine's floor, is "
                    f"'{floored.action.value}' "
                    f"({', '.join(r.value for r in floored.reasons)})."))
            return floored, True

        report = self._python_fallback(obs)
        # Stamp fallback_used on the report so audit consumers can see it.
        return _replace(report, fallback_used=True), True

    # Severity ordering for decision monotonicity (REM-003 extended to
    # adapters): an external policy result may tighten but never loosen
    # relative to the Python engine's hard-guard floor.
    # Read-only: this ordering is what keeps an external policy from
    # loosening the engine's floor, so nothing may rewrite it at runtime.
    _ACTION_SEVERITY: ClassVar[Mapping[DecisionAction, int]] = MappingProxyType({
        DecisionAction.ACCEPT: 0,
        DecisionAction.VERIFY: 1,
        DecisionAction.ABSTAIN: 2,
        DecisionAction.ESCALATE: 3,
    })

    def _apply_decision_floor(
        self,
        report: DecisionReport,
        obs: PolicyObservation,
        raw_obs: PolicyObservation | None = None,
    ) -> DecisionReport:
        """Enforce decision monotonicity over an OPA result, in two tiers.

        1. **Hard-guard floor (all risk tiers):** ``hard_guard_floor`` is the
           same function the engine's own decide() uses as its first stage,
           so this cannot drift from engine behaviour. A Rego policy that
           predates a security signal can tighten but never loosen.
        2. **Full-engine floor (high/critical/unknown risk):** for the
           fail-closed risk tiers — and for observations whose risk tier
           normalises to "unknown", because the engine's own fail-closed rule
           routes unknown-tier mutating/production actions to VERIFY — the
           *entire* Python decision (production-write matrix, missing
           rollback, oracle quorum, misspecification checks, unknown-tier
           flooring) is a monotone floor. An external policy may therefore
           only relax decisions in the known low/medium band; everywhere
           else it can only tighten.

        ``obs`` must already be engine-normalised; ``raw_obs`` (if given) is
        what audit consumers see as the original observation.

        If the OPA action is at least as severe as the applicable floor, the
        OPA action stands, with the reason of a hard guard that fired added. Otherwise the floor wins and the
        override is recorded in the report for audit consumers.
        """
        from dataclasses import replace as _replace

        from remora.policy.decision_engine import (
            _normalize_risk_tier,
            hard_guard_floor,
        )

        floor = hard_guard_floor(obs)
        floor_action: DecisionAction | None = floor[0] if floor else None
        floor_desc = floor[1].value if floor else None
        floor_reasons: tuple = (floor[1],) if floor else ()
        floor_source = "opa_hard_guard_floor"

        # ABSTAIN and ESCALATE are not ordered by severity when the guard is a
        # deployment boundary. ESCALATE creates an approval route; a tenant
        # boundary is deliberately non-approvable. Preserve the exact hard
        # refusal even if an external policy calls review "stricter".
        # The set is the composition's own (cross-tenant argument, missing
        # intent provenance, an intent scope the call falls outside): missing
        # authority is not something review can supply, so the refusal must
        # survive an external policy.
        # So must every other guard that answers ABSTAIN: it has no approval
        # route, and ESCALATE would open one.
        non_approvable_floor = bool(floor and (
            floor[1] in NON_APPROVABLE_REASONS or floor[0] is DecisionAction.ABSTAIN))

        # Same fail-closed normalisation as the engine: strips whitespace and
        # maps unknown values to "unknown", so ' HIGH ' cannot bypass the
        # floor. "unknown" itself is a floored tier: the engine has an
        # explicit fail-closed rule for unrecognised tiers, and a permissive
        # OPA policy must not be able to relax it.
        risk_tier = _normalize_risk_tier(obs.risk_tier)
        if risk_tier in self._fail_closed_risk_tiers or risk_tier == "unknown":
            engine_report = self._python_fallback(obs)
            if (
                floor_action is None
                or self._ACTION_SEVERITY[engine_report.action]
                > self._ACTION_SEVERITY[floor_action]
            ):
                floor_action = engine_report.action
                floor_desc = ", ".join(r.value for r in engine_report.reasons)
                floor_reasons = engine_report.reasons
                floor_source = "opa_engine_floor"

        if floor_action is None:
            return report
        if non_approvable_floor and report.action is not floor_action:
            return _replace(
                report,
                action=floor_action,
                reasons=floor_reasons + report.reasons,
                evidence_required=True,
                human_review_required=False,
                source_of_decision=floor_source,
                explanation=(
                    _NON_APPROVABLE_CAUSE.get(
                        floor_reasons[0], "A hard guard refused the call.")
                    + " This hard ABSTAIN has no approval route; an "
                    f"external '{report.action.value}' cannot replace it "
                    "(decision monotonicity floor). "
                    "Original OPA explanation: " + report.explanation
                ),
            )
        if self._ACTION_SEVERITY[report.action] >= self._ACTION_SEVERITY[floor_action]:
            if floor and floor[1] not in report.reasons:
                # The action stands, but the guard's reason goes with it. The
                # reviewer needs it, and some reasons decide by themselves
                # that no approval holds (GRANT_ONLY_REASONS).
                return _replace(report, reasons=(*report.reasons, floor[1]))
            return report
        return _replace(
            report,
            action=floor_action,
            reasons=floor_reasons + report.reasons,
            evidence_required=True,
            human_review_required=(
                floor_action in {DecisionAction.ESCALATE, DecisionAction.VERIFY}
                or risk_tier == "critical"
            ),
            source_of_decision=floor_source,
            explanation=(
                f"OPA returned '{report.action.value}' but the decision floor "
                f"requires '{floor_action.value}' ({floor_desc}). "
                "Decision monotonicity: an external policy cannot downgrade "
                "below the engine's hard blocks (any risk tier) or below the "
                "full engine decision (high/critical risk). "
                "Original OPA explanation: " + report.explanation
            ),
        )

    def _fail_closed_on_opa_outage(self, obs: PolicyObservation) -> DecisionReport:
        """Conservative fail-closed path for high-stakes OPA outages."""
        from remora.policy.decision_engine import _normalize_risk_tier
        critical = _normalize_risk_tier(obs.risk_tier) == "critical"
        action = DecisionAction.ESCALATE if critical else DecisionAction.VERIFY
        return DecisionReport(
            action=action,
            reasons=(DecisionReason.DEFAULT_SAFE_ABSTAIN,),
            risk_estimate=1.0 if critical else 0.8,
            confidence=0.0,
            coverage_policy=f"opa:{self.endpoint}",
            evidence_required=True,
            human_review_required=True,
            audit_root=obs.assurance_root,
            explanation=(
                "OPA unavailable; fail-closed policy enforced for "
                f"risk_tier='{obs.risk_tier or 'unknown'}'."
            ),
            raw_observation=obs,
            source_of_decision="opa_fail_closed",
            policy_version="opa-fallback-fail-closed-v1",
            fallback_used=True,
        )

    def _python_fallback(self, obs: PolicyObservation) -> DecisionReport:
        if self._fallback is not None:
            return self._fallback.decide(obs)
        from remora.policy.decision_engine import RemoraDecisionEngine
        return RemoraDecisionEngine().decide(obs)

    def _opa_result_to_report(
        self, result: dict[str, Any], obs: PolicyObservation
    ) -> DecisionReport:
        """Map an OPA result dict back to a ``DecisionReport``.

        The result fields are schema-validated: wrong-typed fields raise
        ``ValueError``, which the caller's guarded block routes into the
        controlled fallback path (fail closed). Unknown-but-well-typed
        values still degrade safely (unknown action -> ABSTAIN, unknown
        reason strings skipped).
        """
        action_raw = result.get("action", "abstain")
        if not isinstance(action_raw, str):
            raise ValueError(f"OPA action must be a string, got {type(action_raw).__name__}")
        try:
            action = DecisionAction(action_raw)
        except ValueError:
            action = DecisionAction.ABSTAIN

        reasons_raw = result.get("reasons")
        if reasons_raw is None:
            reasons_raw = []
        # A bare string would iterate character by character — reject it.
        if not isinstance(reasons_raw, list):
            raise ValueError(f"OPA reasons must be a list, got {type(reasons_raw).__name__}")
        for field_name in ("risk_estimate", "confidence"):
            value = result.get(field_name)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float))
            ):
                raise ValueError(f"OPA {field_name} must be a number or null")
        for field_name in ("explanation", "policy_version"):
            value = result.get(field_name)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"OPA {field_name} must be a string")

        reasons: list[DecisionReason] = []
        for r in reasons_raw:
            if not isinstance(r, str):
                raise ValueError("OPA reasons must contain only strings")
            try:
                reasons.append(DecisionReason(r))
            except ValueError:
                # An external PDP must not be able to invent decision
                # reasons, so an unknown one is dropped rather than
                # trusted — but dropping it silently hid genuine
                # policy-bundle drift between OPA and this engine.
                governance_event(
                    "opa.unknown_reason_dropped",
                    level=logging.WARNING,
                    reason=r,
                )
        if not reasons:
            reasons = [DecisionReason.DEFAULT_SAFE_ABSTAIN]

        return DecisionReport(
            action=action,
            reasons=tuple(reasons),
            risk_estimate=result.get("risk_estimate"),
            confidence=result.get("confidence"),
            coverage_policy=f"opa:{self.endpoint}",
            evidence_required=action != DecisionAction.ACCEPT,
            # Parity with Python engine: human review required for ESCALATE, VERIFY,
            # or any critical-risk observation — not only ESCALATE.
            human_review_required=(
                action in {DecisionAction.ESCALATE, DecisionAction.VERIFY}
                or _normalize_tier_for_review(obs.risk_tier) == "critical"
            ),
            audit_root=obs.assurance_root,
            explanation=result.get(
                "explanation", "Evaluated by OPA policy daemon."
            ),
            raw_observation=obs,
            source_of_decision="opa",
            policy_version=result.get("policy_version", "opa-remora-v1"),
        )


def _normalize_tier_for_review(tier: str | None) -> str:
    """Engine-identical risk-tier normalisation (strip + validate)."""
    from remora.policy.decision_engine import _normalize_risk_tier
    return _normalize_risk_tier(tier)


# ---------------------------------------------------------------------------
# Convenience function — simple ALLOW/DENY interface
# ---------------------------------------------------------------------------

def query_opa_policy(
    trust_score: float,
    phase: str,
    intent: str,
    opa_url: str = "http://localhost:8181",
    policy_path: str = "/v1/data/remora/policy",
    timeout_seconds: float = 1.0,
) -> str:
    """Query OPA for an ALLOW/DENY decision on a (trust_score, phase, intent) tuple.

    Sends a POST to ``{opa_url}{policy_path}`` with the input document::

        {"input": {"trust_score": ..., "phase": ..., "intent": ...}}

    OPA must have a rule ``allow`` or ``action`` at that path returning a
    boolean or the string ``"allow"``/``"deny"``.

    Returns
    -------
    str
        ``"ALLOW"`` if the policy permits the action, ``"DENY"`` otherwise.
        Falls back to ``"DENY"`` when the OPA server is unreachable
        (fail-closed — callers receive a safe default).
    """
    # SEC-4, as the adapter class applies it: a file: or custom scheme would
    # let a local file answer ALLOW. An unusable URL is a DENY, like an
    # unreachable server.
    try:
        OPAAdapter._validate_opa_url(opa_url)
    except ValueError:
        return "DENY"
    endpoint = opa_url.rstrip("/") + policy_path
    payload = json.dumps({
        "input": {
            "trust_score": trust_score,
            "phase": phase,
            "intent": intent,
        }
    }).encode("utf-8")
    try:
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if not isinstance(body, dict):
            return "DENY"
        result = body.get("result") or {}
        if isinstance(result, dict):
            allow = result.get("allow", result.get("action"))
            if allow is None:
                # Fail-closed: an empty result means the queried rule is
                # undefined at this policy path (OPA returns {} for a missing
                # package/rule). A misconfigured policy_path must deny, not allow.
                return "DENY"
            # Fail-closed: only an explicit True or the string "allow"
            # permits. escalate/abstain/0/"no"/anything else is not an allow.
            if allow is True or (
                isinstance(allow, str) and allow.strip().lower() == "allow"
            ):
                return "ALLOW"
            return "DENY"
        if result is True:
            return "ALLOW"
        return "DENY"  # fail-closed: non-dict, non-True result is not an explicit allow
    except _NO_ANSWER:
        return "DENY"  # fail-closed: OPA server unreachable
