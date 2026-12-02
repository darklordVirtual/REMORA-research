# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""REMORA SDK — the small, stable entry point for third-party integrators.

External applications depend on this namespace and the versioned REST
contract (``schemas/openapi.json``), never on REMORA's internal modules
(``remora.policy``, ``remora.enforcement``, ...), which may change
without notice. This surface is snapshot-gated in CI
(``artifacts/sdk/public_api_v1.json``): a public symbol cannot be
removed without a deliberate, reviewed snapshot update.

Stability: this is the intended stable surface; pre-1.0 it may still
change in minor versions, with changes recorded in the CHANGELOG.

Typical use::

    from remora.sdk import RemoraClient, ToolCall, DecisionAction

    client = RemoraClient("https://remora.internal", token="...")
    result = client.assess(ToolCall(
        tool_name="set_valve_position",
        arguments={"valve": "V-18", "position_pct": 35},
        target_environment="production",
        intent_ref="WO-1204",
    ))
    if result.action is DecisionAction.ACCEPT:
        ...
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from remora.sdk.errors import (
    ApprovalExpiredError,
    AuthenticationError,
    AuthorizationError,
    BindingRefusedError,
    ConflictError,
    InvalidRequestError,
    NotFoundError,
    RateLimitedError,
    RemoraError,
    RemoraUnavailableError,
    ReplayRefusedError,
    ServerError,
    UnknownExecutionStateError,
)
from remora.sdk.effects import (
    EffectStatus,
    EffectVerificationView,
    PostconditionSpec,
    build_postcondition,
    content_digest,
    verify_effect,
)
from remora.sdk.gate import (
    GateDecision,
    GateVerdict,
    evaluate_policy,
    verdict_for_action,
)
from remora.policy.observation import PolicyObservation

if (
    TYPE_CHECKING
):  # loaded on first use by __getattr__, so ``import remora.sdk`` stays small
    from remora.governance.action_authorizations import (
        ActionAuthorizationFinding,
        evaluate_action_authorization,
    )
    from remora.governance.mandate_statements import MandateFinding, evaluate_mandate
    from remora.sdk import evidence
from remora.sdk.whatif import EngineOptions, WhatIfReport, what_if
from remora.sdk.models import (
    ApprovalResult,
    AssessmentResult,
    AuditRef,
    AuditVerification,
    DecisionAction,
    DerivationProposal,
    ExecutionResult,
    PendingExecution,
    LifecycleTrail,
    LimitCharge,
    LimitResolution,
    ProposalView,
    RejectionResult,
    ResolutionPlan,
    ReviewPacketView,
    ProposalLineageView,
    SemanticAssessment,
    ToolCall,
    ToolSpecIdentity,
    UnresolvedOperation,
)

__all__ = [
    "ActionAuthorizationFinding",
    "ApprovalExpiredError",
    "ApprovalResult",
    "AssessmentResult",
    "AsyncRemoraClient",
    "AuditRef",
    "AuditVerification",
    "AuthenticationError",
    "AuthorizationError",
    "BindingRefusedError",
    "ConflictError",
    "DecisionAction",
    "DerivationProposal",
    "EffectStatus",
    "EffectVerificationView",
    "EngineOptions",
    "ExecutionResult",
    "GateDecision",
    "GateVerdict",
    "InvalidRequestError",
    "LifecycleTrail",
    "LimitCharge",
    "LimitResolution",
    "MandateFinding",
    "NotFoundError",
    "PendingExecution",
    "PolicyObservation",
    "PostconditionSpec",
    "ProposalLineageView",
    "ProposalView",
    "RateLimitedError",
    "RejectionResult",
    "RemoraClient",
    "RemoraError",
    "RemoraUnavailableError",
    "ReplayRefusedError",
    "ResolutionPlan",
    "ReviewPacketView",
    "SemanticAssessment",
    "ServerError",
    "ToolCall",
    "ToolSpecIdentity",
    "UnknownExecutionStateError",
    "UnresolvedOperation",
    "WhatIfReport",
    "build_postcondition",
    "content_digest",
    "evaluate_action_authorization",
    "evaluate_mandate",
    "evaluate_policy",
    "evidence",
    "verdict_for_action",
    "verify_effect",
    "what_if",
]


def __getattr__(name: str) -> object:
    # The clients need httpx (the ``sdk`` extra); import lazily so the
    # models and errors stay importable in dependency-free environments.
    if name == "RemoraClient":
        from remora.sdk.client import RemoraClient

        return RemoraClient
    if name == "AsyncRemoraClient":
        from remora.sdk.async_client import AsyncRemoraClient

        return AsyncRemoraClient
    # The mandate check lives in remora.governance, which is not loaded until it is asked
    # for, so ``import remora.sdk`` stays small (tests/test_import_cost.py).
    if name in ("evaluate_mandate", "MandateFinding"):
        from remora.governance import mandate_statements

        return getattr(mandate_statements, name)
    if name in ("evaluate_action_authorization", "ActionAuthorizationFinding"):
        from remora.governance import action_authorizations

        return getattr(action_authorizations, name)
    # Evidence admission pulls in the remora.evidence package; load it on first use.
    if name == "evidence":
        import importlib

        # import_module, not ``from remora.sdk import evidence``: the from-form
        # probes this __getattr__ first and recurses.
        return importlib.import_module("remora.sdk.evidence")
    raise AttributeError(f"module 'remora.sdk' has no attribute {name!r}")
