# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Review use-case orchestration: approve / reject (issue #241, slice 6).

Moved from servers/execution_api.py with the module ambients turned into
explicit parameters and HTTP concerns turned into domain errors: the route
layer maps ReviewNotFound to 404 and ReviewConflict to 409. Policy hooks
that are deployment/route concerns (capability checks, profile-specific
approval roles, lifecycle conformance) are injected callables so their
behavior — including what they raise — stays exactly where it was.

The identity rule is unchanged and structural: the recorded reviewer is the
authenticated principal parameter; ``on_behalf_of`` is client-declared,
unverified metadata in the audit record only.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from remora.errors import RemoraError
from remora.execution.ports import (
    AuditChainPort,
    ReviewQueuePort,
    TransactionalAppendPort,
    appender,
    audit_ref,
)
from remora.governance.audit_outbox import encode_key
from remora.governance.execution_identity import (
    ExecutionContextRefused,
    historical_context,
)
from remora.governance.review_queue import (
    ApproverAlreadyApproved,
    ApproverRoleRefused,
    ItemStatus,
    RevocationAuthorityRefused,
)
from remora.policy.decision_engine import (
    non_waivable_reasons_fired,
    unresolved_safety_signals,
)


class ReviewNotFound(RemoraError):
    """The item does not exist for this tenant (route maps to 404)."""

    code = "review_not_found"
    category = "execution"


class ApprovalRoleRefused(RemoraError):
    """The approver's role is not one the requirement names (route maps to 403).

    The deployment's hook resolves the requirement; the queue compares the
    approver's role with it where the approval is written. A hook that
    resolves a requirement and admits a role outside it ends here.
    """

    code = "approval_role_refused"
    category = "execution"
    reason = "approver_role_not_authorized"


class RevocationRefused(RemoraError):
    """The caller may not revoke this approval (route maps to 403)."""

    code = "revocation_refused"
    category = "execution"
    reason = "revocation_not_authorized"


class SeparationOfDutiesRefused(RemoraError):
    """The approver is the principal that proposed the call (route maps to 403).

    RMR-CR-004. A role check alone let one ``admin`` credential propose a
    call, approve its own escalation and execute it, and the chain then
    recorded a "human" approval. Under a strict profile the approver must be
    a different principal from the proposer, whatever its role.
    """

    code = "separation_of_duties_refused"
    category = "execution"

    def __init__(self, message: str, *, reason: str) -> None:
        super().__init__(message)
        self.reason = reason


def proposer_of(chain: AuditChainPort, tenant: str, proposal_id: str) -> str | None:
    """The authenticated principal that proposed ``proposal_id``.

    Read from the proposal's ``assessed`` event, written by the assess path
    from the authenticated credential, never from a request body. ``None``
    when there is no single such event.
    """
    actors = {
        str(e.payload.get("actor", ""))
        for e in chain.entries(tenant)
        if e.payload.get("proposal_id") == proposal_id
        and e.payload.get("event") == "assessed"
    }
    actors.discard("")
    return actors.pop() if len(actors) == 1 else None


def delegate_of(chain: AuditChainPort, tenant: str, proposal_id: str) -> str:
    """The delegated executor ``proposal_id`` named, or "" when none.

    Read from the same ``assessed`` record as :func:`proposer_of`, where the
    assess path wrote it after admitting the delegation. "" also when the
    record is missing or not unique; execution refuses those separately.
    """
    delegates = {
        str(e.payload.get("delegated_executor") or "")
        for e in chain.entries(tenant)
        if e.payload.get("proposal_id") == proposal_id
        and e.payload.get("event") == "assessed"
    }
    return delegates.pop() if len(delegates) == 1 else ""


@dataclass(frozen=True)
class ApprovalAuthority:
    """The authority an approval is granted under, as the deployment resolved it.

    Returned by the injected ``authorize_approval`` hook after it admitted the
    approver, and stored on the approval, so execution can tell whether the
    requirement that admitted this approver still holds.
    """

    approver_role: str
    required_role: str | None
    policy_hash: str


#: Published reason when approval would waive a non-waivable invariant (X-20).
NON_WAIVABLE_INVARIANT = "non_waivable_safety_invariant"
#: An approval, or an execution, of a call on which a safety signal stands that nothing resolved.
UNRESOLVED_SAFETY_SIGNAL = "unresolved_safety_signal"


class ReviewConflict(RemoraError):
    """The item is not in an approvable/rejectable state (route maps to 409).

    ``reason`` is the published, constant string the route returns; the
    exception message is for logs and never reaches a client.
    """

    code = "review_conflict"
    category = "execution"

    def __init__(self, message: str, *, reason: str | None = None) -> None:
        super().__init__(message)
        # Generic construction (``raise conflict(str(exc))`` in the service)
        # falls back to the class code, so the wire detail is a constant in
        # every case and the exception text stays server-side.
        self.reason = reason or self.code


#: What the execute route adds to ``review_conflict`` for an item that cannot
#: run. After a redemption the authorization is spent whatever the dispatch
#: came to; the proposal's lifecycle says what that was.
_NOT_EXECUTABLE_BECAUSE: dict[ItemStatus, str] = {
    ItemStatus.PENDING: "not_approved",
    ItemStatus.AUTHORIZED: "in_flight",
    ItemStatus.EXECUTED: "already_redeemed",
    ItemStatus.DISPATCH_REFUSED: "already_redeemed",
    ItemStatus.DISPATCH_FAILED: "already_redeemed",
    ItemStatus.DISPATCH_UNKNOWN: "already_redeemed",
}


def not_executable_reason(status: ItemStatus) -> str:
    """The published reason for refusing to execute an item in ``status``."""
    because = _NOT_EXECUTABLE_BECAUSE.get(status)
    return f"{ReviewConflict.code}:{because}" if because else ReviewConflict.code


def approve_item(
    *,
    tenant: str,
    principal: str,
    item_id: str,
    approval_ttl_seconds: int,
    on_behalf_of: str | None,
    transaction: Callable[[str], AbstractContextManager[ReviewQueuePort]],
    item_tenant: dict[str, str],
    chain: AuditChainPort,
    authorize_approval: Callable[[Any], ApprovalAuthority | None],
    lifecycle_guard: Callable[..., None],
    note_proposal_id: Callable[[Any], None],
    transactional_append: TransactionalAppendPort | None = None,
    require_execution_context: bool = False,
    require_distinct_approver: bool = False,
    evidence_gate: Callable[..., tuple[str | None, dict[str, str] | None]] | None = None,
    authority_binder: Callable[..., dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Record an approval by the authenticated reviewer.

    An approval does not lift a safety signal (owner decision 2026-12-11). While coercion, a
    blackmail pattern, a failed counterfactual or contradicted evidence stands for the call, the
    approval is refused as ``unresolved_safety_signal``, whoever approves. A reviewer adds
    authority inside the policy boundary; a reviewer does not overrule a safety invariant. The
    way a mistaken signal is corrected is new evidence and a new decision, and both are someone
    else's acts: ``evidence_gate`` (X-23) is called with the item's observation and the approver
    and returns ``(refusal_reason, binding)``. A reason refuses the approval before anything is
    written; a binding (record id and digest of the evidence resolution the approval rests on)
    is written into the approval event and returned in the response. Without a gate there is no
    resolution to rest on, so there is no approval.

    The tenant-binding check runs INSIDE the transaction: after a process
    restart the item→tenant mirror is rehydrated from the durable store by
    the transaction load, so checking before the load 404s real items
    (review finding 2a). The approval itself runs inside the durable
    transaction (external review 2026-07-27): mutating only in-process
    state was silently discarded when the next transaction reloaded the
    queue — approve→execute was broken in Postgres/SQLite mode.
    """
    try:
        with transaction(tenant) as q:
            if item_tenant.get(item_id) != tenant:
                raise KeyError(item_id)
            item = q.item(item_id)
    except KeyError as exc:
        raise ReviewNotFound(item_id) from exc

    # Profile-specific approval role (review-8 finding): injected — the
    # deployment's policy decides who may approve at this risk tier. What it
    # resolved is kept with the approval, so a later change to that policy
    # voids the approval at execution instead of being inherited by it.
    authority = authorize_approval(item)

    # Human approval never waives a non-waivable safety invariant (X-20): the
    # item may be pending for another reason, but a malformed call, a forbidden
    # tool or an admission-firewall block is not something a reviewer can lift.
    if non_waivable_reasons_fired(item.observation):
        raise ReviewConflict(
            "approval refused: a non-waivable safety invariant holds for this call",
            reason=NON_WAIVABLE_INVARIANT)

    proposal_id = getattr(item.observation, "proposal_id", None)
    proposer = proposer_of(chain, tenant, str(proposal_id or ""))
    delegate = delegate_of(chain, tenant, str(proposal_id or ""))
    if delegate and delegate == principal:
        # Whatever the profile: the identity that will execute must not be
        # the one that approved, or delegation is a way to approve oneself.
        raise SeparationOfDutiesRefused(
            "the approver is the delegated executor of this call",
            reason="approver_is_delegated_executor")
    if require_distinct_approver:
        # Before anything is written: a refused self-approval leaves the item
        # pending for a different principal. Unknown is refused too; a
        # separation that cannot be checked is not separation.
        if proposer is None:
            raise SeparationOfDutiesRefused(
                "the proposing principal could not be established",
                reason="proposer_unknown")
        if proposer == principal:
            raise SeparationOfDutiesRefused(
                "the approver proposed this call", reason="approver_is_proposer")
    if getattr(item, "required_approvers", 1) > 1:
        # Dual control asks for two people besides the one who proposed, in
        # every profile: a proposer counted as one of the two would make it
        # one human and the agent. Unknown is refused, as above.
        if proposer is None:
            raise SeparationOfDutiesRefused(
                "the proposing principal could not be established",
                reason="proposer_unknown")
        if proposer == principal:
            raise SeparationOfDutiesRefused(
                "the approver proposed this call", reason="approver_is_proposer")
    context = historical_context(
        chain, tenant, str(proposal_id or ""), required=require_execution_context)
    if (context.digest() if context is not None else "") != item.observation.execution_context_hash:
        raise ExecutionContextRefused("execution_context_review_mismatch")
    # Evidence resolution is a separate act from this approval (X-23): a call on which a safety
    # signal stands is not approvable without a valid resolution. With no gate to ask there is
    # no resolution, and the approval is refused. Before 2026-12-11 it went through.
    evidence_binding: dict[str, str] | None = None
    if evidence_gate is None:
        if unresolved_safety_signals(item.observation):
            raise ReviewConflict(
                "approval refused: a safety signal stands for this call and approval does not "
                "lift it", reason=UNRESOLVED_SAFETY_SIGNAL)
    else:
        gate_reason, evidence_binding = evidence_gate(item.observation, approver=principal)
        if gate_reason:
            raise ReviewConflict(
                "approval refused: unresolved safety evidence", reason=gate_reason)
    # Deterministic per approval, not per item (RMR-AUD-005). An expired or
    # invalidated approval returns the item to pending, so one item can be
    # approved more than once. A key naming only the item made every later
    # approval collide with the first, and the outbox dropped it. The issue
    # instant identifies this approval and is the same on a retried append.
    key = ""
    append = appender(chain, transactional_append)
    entry: Any = None
    authority_binding: dict[str, Any] | None = None
    try:
        with transaction(tenant) as q:
            # REM-032 lazy sweep; an expired target then fails q.approve
            # with "not pending", surfaced as a conflict.
            q.expire_due()
            approval = q.approve(
                item_id, approver=principal,
                approval_ttl=timedelta(seconds=approval_ttl_seconds),
                approver_role=authority.approver_role if authority else None,
                required_role=authority.required_role if authority else None,
                approval_policy_hash=authority.policy_hash if authority else None,
            )
            settled = q.item(item_id)
            # Dual control: an approval short of the item's quorum leaves it
            # pending, and is recorded as one approval towards it.
            partial = settled.status is ItemStatus.PENDING
            quorum: dict[str, Any] = {}
            if settled.required_approvers > 1:
                quorum = {
                    "approvals_received": len({a.approver for a in settled.approvals}),
                    "approvals_required": settled.required_approvers,
                    **({} if partial else
                       {"approvers": [a.approver for a in settled.approvals]}),
                }
            event = "approval_recorded" if partial else "approved"
            # X-22 (opt-in; None binds nothing): the requirement this approval rests on, derived by the
            # caller from server-side facts and stored with the final approval event.
            authority_binding = (
                authority_binder(
                    item.observation, proposer=proposer,
                    approvers=tuple(a.approver for a in settled.approvals) or (principal,),
                    evidence_binding=evidence_binding)
                if authority_binder is not None and not partial else None)
            key = encode_key(tenant, event, item_id,
                             approval.issued_at.isoformat())
            # REM-047: INSIDE the transaction that records the approval. It
            # used to be appended after the commit, so a crash in between left
            # an approved item with no audit event and a verifier unable to
            # tell that from a chain nobody had written to.
            entry = append(tenant, {
                "event": event,
                "proposal_id": proposal_id,
                "actor": principal,
                # Both principals on the approval record, so a reader can
                # check the separation without joining events (RMR-CR-004).
                "proposer": proposer,
                "on_behalf_of": on_behalf_of,
                "item_id": item_id,
                "expires_at": approval.expires_at.isoformat(),
                # The authority the approval was granted under, so the record
                # shows which requirement admitted this approver.
                "approver_role": approval.approver_role,
                "required_role": approval.required_role,
                "approval_policy_hash": approval.approval_policy_hash,
                # The reasons approved; an approved ESCALATE survives
                # re-decision only within them.
                "approved_reasons": (list(approval.approved_reasons)
                                     if approval.approved_reasons is not None
                                     else None),
                # What the reviewer approved includes who may execute it.
                **({"delegated_executor": delegate} if delegate else {}),
                **({"evidence_resolution": evidence_binding} if evidence_binding else {}),
                **({"authority_requirement": authority_binding} if authority_binding else {}),
                **quorum,
            }, key=key)
    except ApproverRoleRefused as exc:
        raise ApprovalRoleRefused(
            "the approver's role is not authorized to approve this item") from exc
    except ApproverAlreadyApproved as exc:
        # Dual control needs a second person; the same one twice is not that.
        raise ReviewConflict(
            "the approver already approved this item",
            reason="approver_already_approved") from exc
    except (KeyError, ValueError) as exc:
        # The queue's own message is not repeated to the caller: it is raised
        # from internal state handling and can name item keys and internal
        # fields, and this reaches an HTTP 409 detail (CodeQL
        # py/stack-trace-exposure). The state the caller can act on is the
        # one this endpoint contracts on, and the original rides the
        # exception chain for the log.
        raise ReviewConflict(
            "item is not in an approvable state", reason="item_not_approvable"
        ) from exc

    # FT-01 conformance, AFTER the queue accepted: the move the queue just
    # performed (pending → approved) must be one the declared machine allows.
    # An approval short of a dual-control quorum moved nothing.
    if not partial:
        lifecycle_guard("REVIEW_PENDING", "human_approval")

    note_proposal_id(proposal_id)
    response: dict[str, Any] = {
        "status": "approval_recorded" if partial else "approved",
        "proposal_id": proposal_id,
        "item_id": item_id,
        "expires_at": approval.expires_at.isoformat(),
        "audit": audit_ref(entry, key=key),
        **{k: v for k, v in quorum.items() if k != "approvers"},
    }
    if delegate:
        response["delegated_executor"] = delegate
    if evidence_binding:
        response["evidence_resolution"] = evidence_binding
    if authority_binding:
        response["authority_requirement"] = authority_binding
    return response


def reject_item(
    *,
    tenant: str,
    principal: str,
    item_id: str,
    reason: str,
    transaction: Callable[[str], AbstractContextManager[ReviewQueuePort]],
    item_tenant: dict[str, str],
    chain: AuditChainPort,
    lifecycle_guard: Callable[..., None],
    note_proposal_id: Callable[[Any], None],
    transactional_append: TransactionalAppendPort | None = None,
    revoker_role: str | None = None,
) -> dict[str, Any]:
    """Refuse a review item, terminally: a pending one, or an approved one before it runs.

    A rejected item can never be approved or executed afterwards — the
    queue refuses any later transition, so a refusal cannot be worked
    around by calling approve again.

    An item that is already approved, and that the re-gate has not yet
    authorized, is revoked instead: the same terminal state, reached only by
    one of its approvers or by a principal whose role (``revoker_role``, from
    the credential) the approval's requirement names. The chain records it as
    ``rejected`` with ``revokes_approval`` and the approvers it withdraws, so
    a reader sees a refusal and sees that it ended an approval.
    """
    key = encode_key(tenant, "rejected", item_id)
    append = appender(chain, transactional_append)
    entry: Any = None
    revoked_approvers: list[str] | None = None
    try:
        with transaction(tenant) as q:
            if item_tenant.get(item_id) != tenant:
                raise KeyError(item_id)
            q.expire_due()
            before = q.item(item_id)
            if getattr(before, "status", None) is ItemStatus.APPROVED:
                revoked_approvers = [
                    a.approver for a in
                    before.approvals or ((before.approval,) if before.approval is not None else ())]
                item = q.revoke_approval(
                    item_id, revoker=principal, reason=reason, revoker_role=revoker_role)
                entry = append(tenant, {
                    "event": "rejected",
                    "proposal_id": getattr(item.observation, "proposal_id", None),
                    "actor": principal,
                    "item_id": item_id,
                    "reason": reason,
                    "revokes_approval": True,
                    "revoked_approvers": sorted(set(revoked_approvers)),
                    "revoker_role": revoker_role,
                }, key=key)
                lifecycle_guard("AUTHORIZED", "approval_revoked")
                proposal_id = getattr(item.observation, "proposal_id", None)
                note_proposal_id(proposal_id)
                return {
                    "status": "rejected",
                    "revoked_approval": True,
                    "proposal_id": proposal_id,
                    "item_id": item_id,
                    "reason": reason,
                    "audit": audit_ref(entry, key=key),
                }
            item = q.reject(item_id, reviewer=principal, reason=reason)
            # REM-047: the refusal and its audit event commit together. A
            # rejection is terminal, so a lost audit post could never be
            # inferred from a later transition.
            entry = append(tenant, {
                "event": "rejected",
                "proposal_id": getattr(item.observation, "proposal_id", None),
                "actor": principal,
                "item_id": item_id,
                "reason": reason,
            }, key=key)
    except KeyError as exc:
        raise ReviewNotFound(item_id) from exc
    except RevocationAuthorityRefused as exc:
        raise RevocationRefused(
            "the caller may not revoke this approval") from exc
    except ValueError as exc:
        # See approve_item: the queue's message stays out of the response.
        raise ReviewConflict(
            "item is not in a rejectable state", reason="item_not_rejectable"
        ) from exc

    lifecycle_guard("REVIEW_PENDING", "human_rejection")
    proposal_id = getattr(item.observation, "proposal_id", None)
    note_proposal_id(proposal_id)
    return {
        "status": "rejected",
        "proposal_id": proposal_id,
        "item_id": item_id,
        "reason": reason,
        "audit": audit_ref(entry, key=key),
    }
