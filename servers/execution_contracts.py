# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Wire contracts for the /v1/execution API (issue #241, extraction slice 1).

Request/response Pydantic models ONLY — no routing, no orchestration, no
persistence. Moved verbatim from servers/execution_api.py; the OpenAPI schema
is characterization-tested to be byte-identical across the move
(tests/test_execution_contracts_extraction.py).
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from remora.governance.effect_verification import EffectStatus

GovernanceAction = Literal["accept", "verify", "abstain", "escalate"]
ExecutionOutcome = Literal["execute", "approval_expired", "binding_refused",
                           "approval_invalidated"]


class ErrorDetail(BaseModel):
    detail: str


class AuditRef(BaseModel):
    """Where this response's audit event is, or where it will be.

    A state-transition event is enqueued on the SAME transaction as the
    transition (REM-047), so at response time it is durable but not yet
    projected into the chain and has no index. That case is stated rather than
    papered over: ``deferred`` is true, ``sequence_no`` and ``entry_hash`` are
    null, and ``idempotency_key`` is the key the event will be appended under.
    Inventing an index the chain does not contain would be worse than saying
    the index does not exist yet.
    """

    sequence_no: int | None = Field(
        None, description="Chain index; null when deferred is true.")
    entry_hash: str | None = Field(
        None, description="Chain entry hash; null when deferred is true.")
    deferred: bool = Field(
        False, description="True when the event is enqueued on the state "
                           "transaction and awaits projection by the drain.")
    idempotency_key: str | None = Field(
        None, description="Present only when deferred: the key the event will "
                          "be appended under, and the join to the chain entry "
                          "once projected.")


class SemanticAssessment(BaseModel):
    tool_contract_bundle_hash: str = Field(
        "", description="Empty string means no semantic bundle is configured "
                        "(registry-only path) — recorded, never assumed away.")
    state_hash: str = ""
    intent_authority_hash: str = Field(
        "", description="Empty string when no intent_ref was resolved.")
    tool_matches_goal: bool | None = Field(
        None, description="None means not evaluated; the key is always present.")
    expected_effect_matches: bool | None = Field(
        None, description="None means not evaluated; the key is always present.")
    argument_values_grounded: bool | None = Field(
        None, description="Aggregate provenance verdict; None means not evaluated.")
    ungrounded_arguments: list[str] = Field(default_factory=list)
    argument_scope_valid: bool | None = Field(
        None, description="Deployment-owned argument boundary verdict.")
    scope_violating_arguments: list[str] = Field(default_factory=list)


class ExecutionGrant(BaseModel):
    """Signed single-use policy decision token (PolicyDecisionToken)."""

    action: str
    observation_hash: str
    request_id: str
    issued_at: str
    expires_at: str | None
    jti: str
    audience: str
    signature: str
    is_signed: bool


class PepResult(BaseModel):
    allowed: bool
    reason: str = Field(description="e.g. accept, token_already_consumed")


class ToolResultEnvelopeModel(BaseModel):
    sha256: str
    size_bytes: int
    truncated: bool
    preview: Any = None
    media_type: str


class ToolExecutionResult(BaseModel):
    executed: bool
    refusal_reason: str | None = Field(
        None, description="Present only when executed is false: pep_denied, "
                          "policy_bundle_unavailable, lease_unavailable:*, "
                          "tool_failed_nonce_burned, or a dispatcher/lease "
                          "refusal such as unknown_tool, "
                          "nonce_already_consumed, "
                          "nonce_consumed_by_failed_execution (retry after a "
                          "tool that raised — state unknown), "
                          "policy_bundle_mismatch. Canonical reason sets: "
                          "remora/enforcement/lease.py (lease/dispatcher) and "
                          "remora/enforcement/token.py (PEP token reasons, "
                          "surfaced under pep.reason, e.g. token_expired, "
                          "token_not_yet_valid, observation_hash_mismatch, "
                          "token_already_consumed).")
    error: str | None = None
    result: Any = Field(
        None, description="Tool return value (deployment-defined shape); "
                          "present only when executed is true.")
    result_envelope: ToolResultEnvelopeModel | None = None


class DualControl(BaseModel):
    reason: Literal["limit_dual_control_required"]
    limits: list[str] = Field(
        description="The limit ids whose dual_control_above this call would pass.")


class ExecutionAssessResponse(BaseModel):
    proposal_id: str = Field(
        description="FT-01: the canonical proposal identity minted here — "
                    "the join key across every chain record, grant and "
                    "response for this action.")
    decision: GovernanceAction
    reasons: list[str]
    tool_call_hash: str
    semantic: SemanticAssessment
    execution_token: ExecutionGrant | None = Field(
        None, description="Present only on accept; key absent otherwise.")
    review_item_id: str | None = Field(
        None, description="Present only on verify/escalate; key absent "
                          "otherwise (abstain has neither).")
    approvals_required: int | None = Field(
        None, description="Present when the review item needs more than one "
                          "distinct approver: 2 for a call past a cumulative "
                          "limit's dual_control_above.")
    dual_control: DualControl | None = Field(
        None, description="Present when the call needs two approvers: the "
                          "limits it would take past their second tier.")
    audit: AuditRef


class ExecutionApproveResponse(BaseModel):
    status: Literal["approved", "approval_recorded"] = Field(
        description="approved: the item may be executed. approval_recorded: "
                    "one approval towards a dual-control quorum; the item "
                    "stays pending until a different approver approves it.")
    approvals_received: int | None = Field(
        None, description="Dual control only: distinct approvals so far.")
    approvals_required: int | None = Field(
        None, description="Dual control only: distinct approvals the item needs.")
    proposal_id: str | None = Field(
        None, description="Canonical proposal identity; null only for items "
                          "enqueued before the lifecycle existed.")
    item_id: str
    expires_at: str
    audit: AuditRef
    delegated_executor: str | None = Field(
        None, description="The delegate the proposal named at assess time, "
                          "approved with the call; absent when it named none.")
    evidence_resolution: dict[str, str] | None = Field(
        None, description="Opt-in (REMORA_EVIDENCE_RESOLUTION=required): the evidence "
                          "resolution this approval rests on, by record id and digest.")
    authority_requirement: dict[str, Any] | None = Field(
        None, description="Opt-in (REMORA_AUTHORITY_DEPENDENCIES=required): the authority "
                          "dependencies derived server-side for this approval, with their digest. "
                          "Re-derived and compared before the effect.")


class ExecutionExecuteResponse(BaseModel):
    proposal_id: str | None = Field(
        None, description="Canonical proposal identity from the queued item; "
                          "null only for pre-lifecycle items.")
    outcome: ExecutionOutcome
    detail: str
    execution_grant: ExecutionGrant | None = Field(
        None, description="Present only when outcome is execute.")
    pep: PepResult | None = Field(
        None, description="Present only when outcome is execute.")
    tool_execution: ToolExecutionResult | None = Field(
        None, description="Present only when outcome is execute.")
    audit: AuditRef


class ExecutionPendingResponse(BaseModel):
    """202 body in REMORA_ASYNC_DISPATCH mode (issues #82/#419).

    Durable authorization is complete — the queue's EXECUTE outcome and
    the dispatch-intent row committed together — and the dispatch half
    belongs to the standalone worker. Poll the proposal lifecycle
    (``GET /v1/execution/proposals/{proposal_id}``) for the outcome; the
    ``outbox_id`` is the intent's identity in operator tooling.
    """

    proposal_id: str | None = Field(
        None, description="Canonical proposal identity; poll key.")
    outcome: str = Field(description="Always 'execute': the re-gate authorized.")
    detail: str = ""
    dispatch: str = Field(description="Always 'pending' on this response.")
    outbox_id: str | None = Field(
        None, description="Durable dispatch-intent id.")
    toolspec: dict[str, Any] | None = None


class ExecutionAuditVerifyResponse(BaseModel):
    tenant: str
    valid: bool
    problems: list[str]
    records_checked: int
    unprojected_events: int | None = Field(
        default=0,
        description="Audit events that are committed but could not be written "
                    "to the chain, null when that could not be read. Anything "
                    "but 0 makes `valid` false: `hash_chain_status` covers "
                    "only the records that are on the chain.")
    empty: bool = Field(
        description="True when no records exist: an empty chain is trivially "
                    "valid and must not pose as verified history.")
    hash_chain_status: str = Field(
        description="INTACT or BROKEN: whether every record links to its "
                    "predecessor and its hash recomputes. Says nothing about "
                    "who wrote the records.")
    signature_status: str = Field(
        description="CHECKED (signatures compared with this process's key), "
                    "NOT_CHECKED_NO_KEY (records are signed, this process "
                    "holds no key) or UNSIGNED (no record carries a "
                    "signature). `valid` covers only the checks that ran.")
    signature_format: str = Field(
        description="none, v1, v2 or v1+v2: the signature formats the records "
                    "carry. A chain that crossed its AUDIT_VERSION_TRANSITION "
                    "record shows v1+v2; v1 history is never re-signed (CR-011).")
    integrity_scope: str = Field(
        default="LOCAL_DATABASE_CONSISTENCY",
        description="EXTERNALLY_ANCHORED when the chain was also checked "
                    "against a signed head anchor kept outside its store "
                    "(REMORA_AUDIT_ANCHOR_PATH), else "
                    "LOCAL_DATABASE_CONSISTENCY: a store rewritten as a whole, "
                    "head included, still verifies locally.")


_AUTH_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorDetail,
          "description": "Missing or invalid bearer token."},
    403: {"model": ErrorDetail,
          "description": "Role lacks the required capability for this tenant."},
}


class DerivationProposal(BaseModel):
    """One proposed derivation receipt (theme 3): value = transform(span).

    A PROPOSAL only — acceptance happens exclusively in
    ``remora.toolcall.routing.derivation.verify_receipt``'s deterministic
    re-execution. ``extra="forbid"``: semantic verdicts or any other
    unknown key cannot ride along inside a receipt.
    """

    argument: str = Field(..., min_length=1, max_length=200)
    value: Any = None
    transform: str = Field(..., min_length=1, max_length=64)
    source_span: str = Field(..., min_length=1, max_length=2000)
    params: dict[str, Any] = Field(default_factory=dict)
    # Optional exact offset binding into the resolved task text (review
    # 2026-08-05 hardening): when both are set, verification requires
    # task_text[source_start:source_end] == source_span.
    source_start: int | None = Field(None, ge=0)
    source_end: int | None = Field(None, ge=0)

    model_config = {"extra": "forbid"}


class PlanProposal(BaseModel):
    """The premises a write's plan rests on (Q7.5).

    ``reads`` maps each resource the plan read to the revision it saw;
    ``depends_on`` names the reads this write depends on. The server signs
    the plan into the lease and re-reads the dependencies immediately before
    the write, so a plan whose premises moved is refused as ``stale_plan``.
    """

    plan_id: str = Field(..., min_length=1, max_length=200)
    reads: dict[str, str] = Field(..., max_length=256)
    depends_on: list[str] = Field(default_factory=list, max_length=256)

    @model_validator(mode="after")
    def _dependencies_were_read(self) -> PlanProposal:
        from remora.governance.plan_binding import PlanBinding

        PlanBinding.from_dict(self.model_dump())  # raises for an unread dependency
        return self


class RequestRefModel(BaseModel):
    """The request a call arrived in (remora/execution/request_ref.py).

    Set by the front end that received the request, never derived here: the
    transport, the JSON-RPC id's canonical JSON text, and the SHA-256 of the body bytes
    as received. Bound into the ACCEPT grant's authorization context.
    """

    transport: str = Field(..., max_length=40)
    jsonrpc_id: str = Field(..., min_length=1, max_length=200)
    body_sha256: str = Field(..., min_length=64, max_length=64)

    @model_validator(mode="after")
    def _well_formed(self) -> RequestRefModel:
        from remora.execution.request_ref import RequestRef

        RequestRef(self.transport, self.jsonrpc_id, self.body_sha256)
        return self


class ToolCallRequest(BaseModel):
    """The PROPOSAL only (issue #34 trust boundary; full-args binding kept).

    The request carries what the agent proposes: tool, exact arguments,
    requested target. Every authoritative safety signal — risk tier,
    domain, action type, trust, phase, evidence status, schema validity,
    rollback capability — is derived SERVER-SIDE from the tool registry;
    the caller can never assert its way to an ACCEPT. The only inbound
    safety influence permitted is a DOWNGRADE: schema_valid=false or
    rollback_available=false lowers trust; true/None never raises it.
    Legacy pre-#34 fields (trust_score, phase, evidence_action,
    evidence_confidence, risk_tier, domain, action_type) are ignored as
    unknown extras for wire compatibility.
    """

    tool_name: str = Field(..., min_length=1, max_length=200)
    arguments: dict[str, Any] = Field(default_factory=dict)
    target_environment: str = "prod"
    schema_valid: bool | None = None       # only false is honored (downgrade)
    rollback_available: bool | None = None  # only false is honored (downgrade)
    idempotency_key: str | None = None
    # SHELF-020: an OPAQUE reference into the deployment's intent source
    # (signed work order, approved workflow template). The intent itself can
    # never ride in this request (task_intent_authority_v1.md §2.3) — the
    # server resolves the reference against a source the caller does not
    # control, so a fabricated intent cannot be delivered alongside the call
    # it would justify.
    intent_ref: str | None = Field(None, max_length=200)
    # Downgrade-only, like schema_valid: declaring untrusted context marks
    # every argument as potentially tainted. Omitting it never raises trust —
    # absence is the same default the legacy path had.
    untrusted_context: str | None = Field(None, max_length=20_000)
    # Theme 3: proposed derivation receipts for derived argument values.
    # Proposals only — verified by deterministic re-execution server-side;
    # an invalid receipt just leaves its value ungrounded.
    derivations: list[DerivationProposal] | None = Field(None, max_length=32)
    # Q7.2: the task this call is made under, in A2A's vocabulary. Opaque;
    # compared, never parsed. Both or neither: a task id is only unique
    # within its context. When present it is bound into the ACCEPT token's
    # authorization context and the execution lease, so an approval granted
    # under one task refuses under another, and the call is recorded in the
    # context's loop safety state (remora/governance/loop_safety.py).
    context_id: str | None = Field(None, min_length=1, max_length=200)
    task_id: str | None = Field(None, min_length=1, max_length=200)
    plan: PlanProposal | None = None
    # Q8.2: the task type the capability policy scopes tools by. Declared by
    # the caller, and only ever intersected with the authenticated
    # principal's own tools, so choosing a task type cannot widen them.
    task_type: str | None = Field(None, min_length=1, max_length=200)
    # The request this call arrived in. When present it is bound into the
    # ACCEPT grant, so the grant redeems only with the same reference.
    request_ref: RequestRefModel | None = None
    # Opt-in delegated execution: a service identity that may execute this
    # proposal on the proposer's behalf. Admitted at assess only when the
    # deployment declares it for this agent in this tenant
    # (tenant_access.<tenant>.delegated_executors), then bound into the
    # authorization context, so it is part of what the reviewer approves and
    # cannot be added or changed afterwards. Absent, only the proposer
    # executes. See remora/governance/delegation.py.
    delegated_executor: str | None = Field(None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def _task_identity_is_whole(self) -> ToolCallRequest:
        from remora.governance.task_identity import TaskIdentity

        # Raises ValueError (a 422) for one half, blank or padded values.
        TaskIdentity.from_fields({"context_id": self.context_id, "task_id": self.task_id})
        return self

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "tool_name": "set_valve_position",
                    "arguments": {"valve": "V-12", "position_pct": 35},
                    "target_environment": "prod",
                    "intent_ref": "WO-1204",
                },
                {
                    "tool_name": "read_sensor",
                    "arguments": {"sensor_id": "PT-101"},
                    "target_environment": "prod",
                    "intent_ref": "MON-ROUND",
                },
            ]
        }
    }


class RevokePrincipalRequest(BaseModel):
    """Withdraw a principal's authority for every pending execution (property B).

    Approvals already granted are not rewritten. The execution re-gate
    refuses them, so the record shows an approval valid when issued and a
    revocation that arrived before dispatch.
    """

    principal: str = Field(..., min_length=1, max_length=256)
    reason: str | None = Field(None, max_length=512)


class RevokeAuthorityRequest(BaseModel):
    """Revoke or reinstate an evidence source for WS1-M4 admission.

    ``subject_key`` is ``source:<source_id>`` as the WS1 registry names it.
    Both directions advance the source's authority epoch.
    """

    subject_key: str = Field(..., min_length=8, max_length=256)
    revoked: bool = True
    reason: str | None = Field(None, max_length=512)


class ExecutionStopRequest(BaseModel):
    """Stop or resume every new execution for the tenant (SDD unified
    capability execution v1.1, P0 item 7; gate G10).

    The flag is one durable authority-epoch subject per tenant. Stopping
    refuses the authority's minting and every governed dispatch, with the
    nonce unspent; nothing already executed is touched and no evidence is
    deleted. The reason goes on the chain with the operator.
    """

    reason: str | None = Field(None, max_length=512)


class ContextMintRequest(BaseModel):
    """Mint a flow context (flow-control SDD v1.3 §3.2, §5.2).

    The scaffold mints a context before the agent's first turn and passes its
    ``context_id`` on every later call. ``user_principal`` must belong to the
    authenticated tenant (``user://<tenant>/<id>``). ``model_principal`` is
    where the model's context is sent for inference; it and ``q_principal``
    (the quarantined extractor, if any) must be authorized processors under
    the deployment's processing policy. A child context names its parent and
    inherits its label.
    """

    model_config = {"extra": "forbid"}

    parent_context_id: str | None = Field(default=None, min_length=1, max_length=64)
    user_principal: str = Field(..., min_length=1, max_length=512)
    model_principal: str = Field(..., min_length=1, max_length=512)
    q_principal: str | None = Field(default=None, min_length=1, max_length=512)


class ContextMintResponse(BaseModel):
    """A freshly minted context: its id and its label epoch (0 at mint)."""

    context_id: str
    label_epoch: int


class LimitResolveRequest(BaseModel):
    """Settle a cumulative-limit operation whose outcome is unknown.

    ``executed`` is what the rail or the plant says happened, checked by the
    reviewer outside REMORA; ``evidence_ref`` names where (a rail statement,
    a controller log, a ticket). ``False`` returns the reservation, ``True``
    keeps it and settles the operation.
    """

    operation_id: str = Field(..., min_length=1, max_length=200)
    executed: bool
    evidence_ref: str = Field(..., min_length=1, max_length=200)
    reason: str = Field(..., min_length=1, max_length=512)


class LoopSafetyResetRequest(BaseModel):
    """Start a context's loop safety count again, under a named policy decision.

    ``policy_ref`` names the decision that authorised the reset (a review item,
    decision envelope or ticket id). The earlier events stay in the store and
    the reset itself is appended to the tenant chain, so a reset can always be
    traced to the person and the decision behind it.
    """

    context_id: str = Field(..., min_length=1, max_length=200)
    policy_ref: str = Field(..., min_length=1, max_length=200)
    reason: str = Field(..., min_length=1, max_length=512)


class ApproveRequest(BaseModel):
    item_id: str
    approval_ttl_seconds: int = Field(900, gt=0, le=86400)
    on_behalf_of: str | None = Field(
        None,
        description="Client-declared annotation only, recorded in the audit "
                    "chain as unverified metadata. The audited approver "
                    "identity is always the authenticated principal from the "
                    "bearer token — this field can never delegate authority.")


class ResolveEvidenceRequest(BaseModel):
    """Resolve the unresolved safety signals of a pending item (X-23, opt-in).

    The verifier is the authenticated principal, never a body field. The record is bound
    server-side to the item's observation, the signals that fired and the policy bundle in
    force; the client supplies only the evidence it relies on and its reason.
    """

    model_config = ConfigDict(extra="forbid")

    item_id: str
    evidence_ref: str = Field(..., min_length=1, max_length=2048)
    evidence_digest: str = Field(..., min_length=1, max_length=128)
    reason: str = Field(..., min_length=1, max_length=4096)
    ttl_seconds: int = Field(900, ge=60, le=3600)


class ExecuteRequest(BaseModel):
    """Execute an approved item — the FULL payload is re-presented and the
    fresh world state re-gated; the grant is single-use."""

    item_id: str
    tool_call: ToolCallRequest


class DispatchLeasedRequest(BaseModel):
    """Dispatch a call under a lease minted by the AUTHORITY domain (ADR-A).

    The execution domain's only inbound execution surface. It receives a lease
    it did not request and did not sign, together with the call that lease is
    supposed to authorise, and re-verifies the whole binding before anything
    runs.

    Nothing here is trusted because it arrived. The lease signature is checked
    against the PUBLIC verification key -- this domain holds no private key and
    so cannot have produced the lease -- and every bound field is compared to
    the concrete call. A lease for a different tool, tenant, target or argument
    set is refused here exactly as a forged one is.

    Freshness is checked against the EXECUTOR's clock, deliberately. An earlier
    version of this contract carried a ``now`` field and claimed the authority's
    clock should decide; the endpoint never read it, so the field was dead and
    the docstring described a behaviour the code did not have.

    Removed rather than wired up, because the claim was also wrong. The
    authority mints the lease, so letting it also assert the time against which
    its own expiry is judged makes the TTL vacuous from the executor's side. An
    independent freshness check is one of the few things the second domain can
    contribute on its own, and it is worth more than agreement between clocks.

    There is deliberately no ``actor_identity`` field. An earlier version had
    one and the endpoint preferred it over the authenticated principal, so a
    caller holding a stolen lease and the hop credential could assert the
    victim's identity and satisfy the lease's own actor check -- the exact
    binding that check exists to enforce (NEGATIVE_RESULTS section 48).

    The actor now comes from the lease, where it is inside the Ed25519-signed
    payload. That is authenticated material: only the authority can produce it,
    and it cannot be altered without invalidating the signature.

    Residual, and stated rather than implied: the hop's transport authenticates
    the AUTHORITY, not the end actor. The executor therefore trusts the
    authority's signed assertion about who acted. Anchoring the end actor to
    its own transport credential remains open (CAP-013).
    """

    lease: dict[str, Any]
    tool_call: ToolCallRequest
    tenant_id: str = ""
    # Q8.2: the capability set the lease was minted under. Checked against the
    # lease's signed digest before use, so a widened set is refused.
    capability_set: dict[str, Any] | None = None
    execution_context: dict[str, Any] | None = Field(
        None, description="Historical deployment context; trusted only after "
                          "its digest and lineage match the signed lease.")


class ExecuteAcceptedRequest(BaseModel):
    """Redeem an ACCEPT execution token (issue #36).

    The token IS the authorization: it was bound to the exact tool call at
    assess time, so no review item exists or is needed. The full payload is
    re-presented so the server can verify that binding rather than trust
    the caller's word about what was approved.
    """

    execution_token: dict[str, Any]
    tool_call: ToolCallRequest
    # Optional. Scoped to the authenticated principal and bound to the rest
    # of this request: the same key with the same token and call returns the
    # recorded answer and runs nothing; the same key with a different request
    # is a 409 (idempotency_key request_mismatch) and runs nothing. A key on
    # this route never answers an /assess request.
    idempotency_key: str | None = Field(None, min_length=1, max_length=200)


class RejectRequest(BaseModel):
    """Record a reviewer's refusal of a pending item."""

    item_id: str
    # Mandatory: an unexplained refusal cannot be reviewed after the fact.
    reason: str = Field(..., min_length=1, max_length=2000)


class EffectVerificationRequest(BaseModel):
    """A verification observed by the deployment, submitted for recording.

    Verification runs where the credentials are, which is the product's
    process — REMORA never reaches into a customer's system of record to
    check on it. What crosses back is this record, and the chain stores it
    as an **attestation by a named verifier**, not as an independent proof
    by REMORA. ``verifier_identity`` is therefore mandatory: an
    attestation nobody signed is not evidence, because an auditor could
    not tell who claimed to have looked.

    What changed, and why the extra fields exist: the recorder used to accept
    any status for any existing proposal, so a proposal that was assessed and
    never executed could be recorded EFFECT_VERIFIED. The receipt is now bound
    to a dispatch in the audit chain. REMORA adjudicates whether a settled
    attestation is bound, fresh, attributable, unreplayed and re-checkable; it
    does not derive VERIFIED because it does not hold the comparison rules.
    See
    ``remora.governance.effect_receipt``.
    """

    execution_id: str = Field(..., min_length=1, max_length=200)
    execution_context_hash: str = Field(
        "", pattern=r"^([0-9a-f]{64})?$",
        description="Required for a context-bound dispatch; must match its "
                    "historical context, never current configuration.")
    tool_id: str = Field(..., min_length=1, max_length=200)
    toolspec_hash: str = Field("", max_length=128)
    tool_call_hash: str = Field(
        "", max_length=64, pattern=r"^([0-9a-f]{64})?$",
        description="The exact call this observation is about. Compared "
                    "against the dispatch recorded in the audit chain; a "
                    "receipt for a different call is refused.")
    grant_jti: str = Field(
        "", max_length=200,
        description="The grant consumed by the dispatch being attested to. "
                    "One receipt per dispatch; a second is refused as a "
                    "replay.")
    observed_state_hash: str = Field(
        "", max_length=128,
        description="The system-of-record state the verifier observed, for "
                    "the operator to correlate. Recorded, not adjudicated.")
    verifier_version: str = Field(
        "", max_length=100,
        description="Which build of the verifier looked. A verdict whose "
                    "producer cannot be identified is not reproducible.")
    status: EffectStatus
    reason_code: str = Field(..., min_length=1, max_length=100)
    verifier_identity: str = Field(..., min_length=1, max_length=200)
    expected_sha256: str = Field(
        "", max_length=64, pattern=r"^([0-9a-f]{64})?$",
        description="Lowercase hex SHA-256, or empty. Validated on the wire: "
                    "a digest field that accepts arbitrary text is not a "
                    "digest field.")
    observed_sha256: str = Field(
        "", max_length=64, pattern=r"^([0-9a-f]{64})?$",
        description="Lowercase hex SHA-256, or empty.")
    verified_at: str = Field("", max_length=64)
    detail: str = Field("", max_length=2000)
    observed: dict[str, Any] | None = Field(
        None,
        description="The object the verifier read. Required for "
                    "EFFECT_VERIFIED when the tool's signed ToolSpec declares "
                    "a postcondition: REMORA then computes the status from it "
                    "and records the submitted one beside it (SDD L7).")
    arguments: dict[str, Any] | None = Field(
        None,
        description="The approved call's arguments, accepted only when they "
                    "hash to the dispatched call. Required with observed.")
    source_revision: str = Field("", max_length=128)
    pre_state_revision: str = Field("", max_length=128)


class ReceiptSignatureModel(BaseModel):
    """A detached Ed25519 signature under ``REMORA/EFFECT-RECEIPT/v1``."""

    model_config = ConfigDict(extra="forbid")

    algorithm: str = Field(..., max_length=32)
    domain: str = Field(..., max_length=64)
    kid: str = Field(..., max_length=100)
    signature: str = Field(..., max_length=200)


class SignedEffectReceiptRequest(BaseModel):
    """A signed observation from a verifier domain (CAPR-06 to CAPR-08).

    Unlike :class:`EffectVerificationRequest` this carries no verdict to
    record. ``receipt`` holds what the verifier read, signed by a key the
    deployment registered; ``arguments`` are the approved call's arguments,
    accepted only when they hash to the dispatched call. REMORA instantiates
    the contract from the signed ToolSpec and computes the verdict itself.
    See ``docs/design/compositional-authority-preservation-v1.md`` §4.
    """

    model_config = ConfigDict(extra="forbid")

    receipt: dict[str, Any]
    signature: ReceiptSignatureModel
    arguments: dict[str, Any]
