# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Review queue with TTL expiry and the approval freshness contract.

Implements REM-033 and the review-queue portion of REM-032
(design: ``docs/assurance/resilience_plan_v1.md`` §2–3).

Semantics, in the order an item lives through them:

1. **Enqueue** — only VERIFY and ESCALATE decisions enter the queue
   (ACCEPT executes, ABSTAIN never executes; neither awaits a human).
2. **Queue TTL (REM-032)** — an item no reviewer touches within its TTL
   resolves to **ABSTAIN with a recorded ``review_expired_to_abstain``
   event** — never auto-accept, never indefinite silent pending.
3. **Approval (REM-033, closes audit F-2)** — ``expires_at`` is mandatory
   and bounded (0 < ttl ≤ 24 h). There is no legacy no-expiry mode here.
4. **Execution re-gate (REM-033)** — executing an approved item requires a
   *fresh* observation:

   - expired approval → the item returns to PENDING (``approval_expired``);
   - payload-binding mismatch (``tool_call_hash`` differs) → refused
     (``binding_refused``) — the caller-side complement of the enforcement
     gate's own recomputation;
   - the engine re-decides on the fresh observation. The approval survives
     only an equal-or-safer world:
     ``severity(fresh) <= severity(approved)`` AND the fresh action is
     executable (ACCEPT or VERIFY) → execute; otherwise the approval is void
     (``approval_invalidated``) and the item re-enters the queue carrying the
     fresh action. That includes a fresh ESCALATE or ABSTAIN even when its
     severity equals or is below the approval's: those never execute, so an
     approved ESCALATE re-decided as ESCALATE is voided, not "stricter".
     Decision monotonicity applied over time.
   - the approval also covers only the risk tier it was reviewed at. The
     tier selects the role allowed to approve, which the engine's action
     does not express, so a changed tier voids the approval
     (``reviewed_risk_tier_changed``) even when the fresh action is VERIFY.
   - the approval covers only the approval policy it was granted under. An
     approval records the approver's role, the role the tier required and a
     hash of that requirement (``approval_policy_hash``). When the caller
     passes the requirement in force now and it differs, as after an edited
     risk-profile file and a restart, the approval is void
     (``approval_policy_changed``). An approval with no such record is void
     too (``approval_policy_unbound``): a requirement that cannot be compared
     is not one that held.

All state changes append to a hash-chained :class:`ChainedEventLog`
(tamper-evident; same discipline as the decision audit chain). The queue is
in-memory by design — persistence is a deployment concern; the semantics
above are storage-invariant.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from remora.execution.outcome import DispatchOutcome
from remora.governance.degradation import ChainedEvent, ChainedEventLog
from remora.governance.revocation_store import (
    InMemoryRevocationStore,
    RevocationStore,
)
from remora.policy.composition import GRANT_ONLY_REASONS, NON_APPROVABLE_REASONS
from remora.policy.decision_engine import RemoraDecisionEngine
from remora.policy.observation import PolicyObservation
from remora.policy.report import DecisionAction
from remora.timebase import utc_now

# Approval TTL bounds (REM-033): no zero/negative, no beyond-a-day approvals.
MAX_APPROVAL_TTL = timedelta(hours=24)
DEFAULT_QUEUE_TTL = timedelta(hours=4)

_SEVERITY: dict[DecisionAction, int] = {
    DecisionAction.ACCEPT: 0,
    DecisionAction.VERIFY: 1,
    DecisionAction.ABSTAIN: 2,
    DecisionAction.ESCALATE: 3,
}


_EXECUTABLE = (DecisionAction.ACCEPT, DecisionAction.VERIFY)


def _approval_survives(fresh: Any, approval: Approval) -> bool:
    """Step 4c: whether ``fresh`` (a decision report) is within ``approval``.

    An approved VERIFY covers an executable fresh action no stricter than
    itself. An approved ESCALATE, when the reasons the reviewer saw were
    recorded, covers a fresh ACCEPT, VERIFY or ESCALATE whose reasons are all
    among them: the reviewer approved exactly that escalation, so re-deciding
    the same observation must not void it (RMR-AUD-002), while a new reason is
    something nobody approved. A fresh ABSTAIN never executes. Without recorded
    reasons (an item enqueued by a caller that passed none) the earlier rule
    holds and a fresh ESCALATE is void.
    """
    fresh_action = fresh.action
    approved_action = approval.approved_action
    if set(_reason_values(fresh)) & {r.value for r in GRANT_ONLY_REASONS}:
        # Only a flow grant lifts this, and a grant changes the fresh verdict;
        # an approval of the same verdict does not (IFC-05b).
        return False
    if (approved_action is DecisionAction.ESCALATE
            and approval.approved_reasons is not None):
        return (fresh_action in (*_EXECUTABLE, DecisionAction.ESCALATE)
                and set(_reason_values(fresh)) <= set(approval.approved_reasons))
    if (approved_action is DecisionAction.VERIFY
            and approval.approved_reasons is not None
            and fresh_action is DecisionAction.VERIFY):
        return set(_reason_values(fresh)) <= set(approval.approved_reasons)
    return (fresh_action in _EXECUTABLE
            and _SEVERITY[fresh_action] <= _SEVERITY[approved_action])


def _reason_values(report: object) -> tuple[str, ...]:
    """A decision's reasons as sorted, unique wire values."""
    return tuple(sorted({str(getattr(r, "value", r))
                         for r in getattr(report, "reasons", ()) or ()}))


def _reviewed_tier(observation: PolicyObservation) -> str | None:
    """The risk tier a reviewer saw, normalised for comparison.

    The tier decides which role may approve (``approval_role`` per profile in
    ``schemas/risk-profiles.yaml``), and the engine does not: a medium write
    and a high write can both decide VERIFY. ``None`` stays ``None``; an
    unknown tier is never read as equal to a known one.
    """
    tier = observation.risk_tier
    return tier.strip().lower() if isinstance(tier, str) else None


def _quorum_policy_refusal(item: Any, approval: Approval,
                           current_policy_hash: str | None) -> str | None:
    """:func:`_approval_policy_refusal` for every approval the item's quorum rests on.

    Under dual control each approver was admitted by the requirement in force
    when they approved. All of them must still hold under the current one, or
    an approver who lost eligibility would still count towards the two.
    """
    for one in (getattr(item, "approvals", ()) or (approval,)):
        refusal = _approval_policy_refusal(one, current_policy_hash)
        if refusal is not None:
            return refusal
    return None


def _approval_policy_refusal(
    approval: Approval, current_policy_hash: str | None
) -> str | None:
    """Why ``approval`` does not hold under ``current_policy_hash``, or None.

    None as the current hash means the caller checks no policy. An approval
    without a recorded hash cannot be compared and fails closed.
    """
    if current_policy_hash is None:
        return None
    if not approval.approval_policy_hash:
        return "approval_policy_unbound"
    if approval.approval_policy_hash != current_policy_hash:
        return "approval_policy_changed"
    return None


_OUTCOME_STATUS: dict[DispatchOutcome, ItemStatus] = {}


class ItemStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    EXPIRED_TO_ABSTAIN = "expired_to_abstain"
    # External review 2026-07-27: "authorized" and "executed" are distinct
    # states. execute() only ever AUTHORIZES (fresh re-gate passed, grant may
    # be consumed); EXECUTED is set exclusively by record_execution_outcome()
    # after the dispatcher reports a confirmed side effect. Refused/failed
    # dispatches get their own terminal states so the persisted record never
    # claims an execution that did not happen.
    AUTHORIZED = "authorized"
    # A reviewer's explicit refusal. Terminal, and deliberately distinct
    # from EXPIRED_TO_ABSTAIN: "a human looked and said no" is not the same
    # record as "nobody looked in time", and conflating them would erase
    # the review that actually happened.
    REJECTED = "rejected"
    EXECUTED = "executed"
    DISPATCH_REFUSED = "dispatch_refused"
    # A failure PROVEN to precede the effect boundary. Not reachable from the
    # synchronous path today: no adapter here produces that evidence, so a tool
    # that raised settles DISPATCH_UNKNOWN instead. Reserved rather than
    # removed, because reconciliation of an intent that was never claimed is a
    # legitimate FAILED -- the claim strictly precedes invocation.
    DISPATCH_FAILED = "dispatch_failed"
    # Dispatch began and the absence of an effect is not proven. Durable, and
    # deliberately not a claim that nothing happened: a later authoritative
    # observation can resolve it. This is what a raising tool used to record as
    # DISPATCH_FAILED, whose own docstring already admitted the state was
    # unknown (NEGATIVE_RESULTS section 48).
    DISPATCH_UNKNOWN = "dispatch_unknown"


_OUTCOME_STATUS.update({
    DispatchOutcome.SUCCEEDED: ItemStatus.EXECUTED,
    DispatchOutcome.REFUSED: ItemStatus.DISPATCH_REFUSED,
    DispatchOutcome.FAILED: ItemStatus.DISPATCH_FAILED,
    DispatchOutcome.UNKNOWN: ItemStatus.DISPATCH_UNKNOWN,
})


def status_after(outcome: DispatchOutcome) -> ItemStatus:
    """The terminal status an item takes when ``outcome`` is recorded on it."""
    return _OUTCOME_STATUS[outcome]


class ExecutionDecision(str, Enum):
    EXECUTE = "execute"
    APPROVAL_EXPIRED = "approval_expired"       # item returned to queue
    BINDING_REFUSED = "binding_refused"         # payload changed — refuse
    APPROVAL_INVALIDATED = "approval_invalidated"  # world got riskier — void


@dataclass(frozen=True)
class Approval:
    """A granted approval. ``expires_at`` is mandatory by construction."""

    item_id: str
    approved_action: DecisionAction
    approver: str
    issued_at: datetime
    expires_at: datetime
    tool_call_hash: str | None
    observation_hash: str
    #: The authenticated role the approver acted in, the role the item's tier
    #: required (None when the tier names none) and the hash of that
    #: requirement as the deployment resolved it. The defaults keep an
    #: approval persisted before these existed loadable; it is then voided at
    #: execution as ``approval_policy_unbound`` when the caller checks.
    approver_role: str | None = None
    required_role: str | None = None
    approval_policy_hash: str | None = None
    #: The decision reasons the reviewer approved, sorted. Recorded when the
    #: item was enqueued with its reasons; an approved ESCALATE then survives
    #: re-decision only within them (step 4c). None when they were not given.
    approved_reasons: tuple[str, ...] | None = None


@dataclass
class PendingReview:
    item_id: str
    observation: PolicyObservation
    requested_action: DecisionAction
    enqueued_at: datetime
    queue_deadline: datetime
    status: ItemStatus = ItemStatus.PENDING
    approval: Approval | None = None
    #: The reasons behind ``requested_action``, sorted; None when the caller
    #: enqueued without them.
    requested_reasons: tuple[str, ...] | None = None
    #: How many distinct approvers the item needs before it is APPROVED. Two
    #: for a call past a cumulative limit's ``dual_control_above``.
    required_approvers: int = 1
    #: The approvals recorded towards ``required_approvers`` while it needs
    #: more than one. Empty for a single-approver item.
    approvals: tuple[Approval, ...] = ()


class ApproverRoleRefused(ValueError):
    """The approver's role is not one the approval's requirement names.

    The deployment's policy resolves which roles may approve an item and
    refuses the others on the way in. The queue makes the same comparison
    where the approval is written and again where it is read back, so an
    approval the requirement excludes is neither recorded nor executed,
    whichever caller reached the queue.
    """


def required_roles(required_role: str | None) -> frozenset[str]:
    """The roles a requirement names: one role, or several separated by commas."""
    if not required_role:
        return frozenset()
    return frozenset(r for r in (part.strip().lower() for part in required_role.split(",")) if r)


def role_authorized(approver_role: str | None, required_role: str | None) -> bool:
    """Whether ``approver_role`` is one of the roles ``required_role`` names.

    Exact membership. No role stands in for another: a senior role does not
    satisfy a junior requirement and ``admin`` satisfies none it is not named
    in. Without a requirement every role is authorized.
    """
    need = required_roles(required_role)
    return not need or (approver_role or "").strip().lower() in need


class RevocationAuthorityRefused(ValueError):
    """The caller has no authority to revoke this item's approval.

    Authority to revoke is explicit: one of the item's approvers may withdraw
    it, and so may a principal whose role the approval's requirement names.
    Nobody else, whatever their role.
    """


class ApproverAlreadyApproved(ValueError):
    """The approver already approved this item; a second approver must differ."""


#: The refusal for executing an item that still awaits its second approver.
DUAL_CONTROL_PENDING = "dual_control_second_approval_required"


class DualControlPending(ValueError):
    """Execution of an item whose dual-control quorum is not yet met."""

    reason = DUAL_CONTROL_PENDING


class ItemNotExecutable(ValueError):
    """Execution of an item that is not approved; ``status`` is what it is."""

    def __init__(self, item_id: str, status: ItemStatus) -> None:
        super().__init__(f"item {item_id} is {status.value}, not approved")
        self.status = status


def _approvers(item: PendingReview) -> tuple[str, ...]:
    """The distinct approvers behind the item's approval, in order."""
    names: list[str] = []
    for a in item.approvals or ((item.approval,) if item.approval is not None else ()):
        if a.approver not in names:
            names.append(a.approver)
    return tuple(names)


def approver_count(item: PendingReview) -> int:
    """How many distinct approvers the item's standing approval rests on; 0 when none."""
    return len(_approvers(item)) if item.approval is not None else 0


@dataclass(frozen=True)
class ExecutionOutcome:
    decision: ExecutionDecision
    fresh_action: DecisionAction | None
    detail: str


def _observation_hash(obs: PolicyObservation) -> str:
    """Stable content hash of the observation (audit correlation)."""
    import dataclasses
    import hashlib
    import json

    canonical = json.dumps(
        dataclasses.asdict(obs), sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ReviewQueue:
    """In-memory review queue enforcing TTL expiry and approval freshness."""

    def __init__(
        self,
        engine: RemoraDecisionEngine | None = None,
        sink: Callable[[ChainedEvent], None] | None = None,
        now_fn: Callable[[], datetime] | None = None,
        default_queue_ttl: timedelta = DEFAULT_QUEUE_TTL,
        tenant_id: str = "default",
        revocation_store: RevocationStore | None = None,
    ) -> None:
        self._engine = engine or RemoraDecisionEngine()
        self._now_fn = now_fn or utc_now
        self._default_queue_ttl = default_queue_ttl
        self._items: dict[str, PendingReview] = {}
        self._log = ChainedEventLog(sink=sink, now_fn=self._now_fn)
        # Serialises approve/execute/expire so a single approval cannot be
        # double-spent by concurrent execute() calls (non-atomic check-then-act).
        import threading
        self._lock = threading.RLock()
        # Principals whose authority was withdrawn after they acted. Checked
        # at the execution re-gate: an approval outlives its approver only
        # if nobody looks.
        #
        # This was a dict on the instance until the AGNTCY crosswalk review.
        # The server builds one queue per tenant per *process*, so a
        # revocation reached the worker that served the call and no other,
        # and did not survive a restart, while the chain recorded it either
        # way. The default below keeps that behaviour for library and test
        # use, and is exactly what a strict deployment must override.
        self._tenant_id = tenant_id
        self._revocations: RevocationStore = (
            revocation_store or InMemoryRevocationStore()
        )

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    @property
    def events(self) -> tuple[ChainedEvent, ...]:
        return self._log.events

    def verify_chain(
        self, *, expected_head: str | None = None, allow_empty: bool = False
    ) -> tuple[bool, list[str]]:
        """See ``ChainedEventLog.verify``: an empty log fails unless
        ``allow_empty``, and only ``expected_head`` reveals a cut tail."""
        return self._log.verify(expected_head=expected_head, allow_empty=allow_empty)

    def item(self, item_id: str) -> PendingReview:
        return self._items[item_id]

    # ------------------------------------------------------------------
    # 1. Enqueue
    # ------------------------------------------------------------------

    def enqueue(
        self,
        observation: PolicyObservation,
        requested_action: DecisionAction,
        queue_ttl: timedelta | None = None,
        *,
        reasons: Iterable[str] | None = None,
        required_approvers: int = 1,
    ) -> PendingReview:
        if isinstance(required_approvers, bool) or not isinstance(required_approvers, int) \
                or required_approvers < 1:
            raise ValueError("required_approvers must be a positive integer")
        if requested_action not in (DecisionAction.VERIFY, DecisionAction.ESCALATE):
            raise ValueError(
                "only VERIFY and ESCALATE decisions await human review; got "
                f"{requested_action.value}"
            )
        now = self._now_fn()
        item = PendingReview(
            item_id=str(uuid.uuid4()),
            observation=observation,
            requested_action=requested_action,
            enqueued_at=now,
            queue_deadline=now + (queue_ttl or self._default_queue_ttl),
            requested_reasons=(tuple(sorted({str(r) for r in reasons}))
                               if reasons is not None else None),
            required_approvers=required_approvers,
        )
        self._items[item.item_id] = item
        self._log.append(
            "review_enqueued",
            {
                "item_id": item.item_id,
                "requested_action": requested_action.value,
                "queue_deadline": item.queue_deadline.isoformat(),
                "tool_call_hash": observation.tool_call_hash,
                **({"required_approvers": required_approvers}
                   if required_approvers > 1 else {}),
            },
        )
        return item

    # ------------------------------------------------------------------
    # 2. Queue TTL (REM-032)
    # ------------------------------------------------------------------

    def expire_due(self, now: datetime | None = None) -> list[PendingReview]:
        """Resolve every overdue PENDING item to ABSTAIN, with an event each."""
        with self._lock:
            return self._expire_due_locked(now)

    def _expire_due_locked(self, now: datetime | None) -> list[PendingReview]:
        now = now or self._now_fn()
        expired: list[PendingReview] = []
        for item in self._items.values():
            if item.status is ItemStatus.PENDING and now >= item.queue_deadline:
                item.status = ItemStatus.EXPIRED_TO_ABSTAIN
                expired.append(item)
                self._log.append(
                    "review_expired_to_abstain",
                    {
                        "item_id": item.item_id,
                        "requested_action": item.requested_action.value,
                        "queue_deadline": item.queue_deadline.isoformat(),
                        "resolution": DecisionAction.ABSTAIN.value,
                    },
                )
        return expired

    # ------------------------------------------------------------------
    # 3. Approval (REM-033 — mandatory bounded expiry)
    # ------------------------------------------------------------------

    def reject(self, item_id: str, reviewer: str, reason: str) -> PendingReview:
        """Record a reviewer's explicit refusal. Terminal.

        Mirrors :meth:`approve` in its guards: only a PENDING item can be
        rejected, so a refusal can neither race an approval nor overwrite
        one. ``reason`` is mandatory — an unexplained refusal is not
        reviewable after the fact.
        """
        with self._lock:
            if not reason or not reason.strip():
                raise ValueError("a rejection must carry a reason")
            item = self._items[item_id]
            if item.status is not ItemStatus.PENDING:
                raise ValueError(
                    f"item {item_id} is {item.status.value}, not pending; "
                    "only a pending review can be rejected"
                )
            rejected = replace(item, status=ItemStatus.REJECTED)
            self._items[item_id] = rejected
            self._log.append(
                "review_rejected",
                {
                    "item_id": item_id,
                    "reviewer": reviewer,
                    "reason": reason,
                },
            )
            return rejected

    def revoke_approval(self, item_id: str, revoker: str, reason: str, *,
                        revoker_role: str | None = None) -> PendingReview:
        """Withdraw an item's approval before it authorizes anything. Terminal.

        Only an APPROVED item can be revoked: one a reviewer approved and
        ``execute`` has not yet authorized. The item ends REJECTED, its
        approvals are removed, and no later call can approve or execute it;
        running the action needs a new proposal and a new approval. ``execute``
        and this method take the same lock, so an item is either authorized
        first, and the revocation refuses, or revoked first, and the execution
        refuses. ``reason`` is mandatory.

        Raises :class:`RevocationAuthorityRefused` unless ``revoker`` is one
        of the item's approvers or ``revoker_role`` is a role the approval's
        requirement names.
        """
        with self._lock:
            if not reason or not reason.strip():
                raise ValueError("a revocation must carry a reason")
            item = self._items[item_id]
            if item.status is not ItemStatus.APPROVED:
                raise ValueError(
                    f"item {item_id} is {item.status.value}, not approved; "
                    "only an approval that has not been authorized can be revoked"
                )
            approvals = item.approvals or ((item.approval,) if item.approval is not None else ())
            approvers = _approvers(item)
            required = next((a.required_role for a in approvals if a.required_role), None)
            by_role = bool(required) and role_authorized(revoker_role, required)
            if revoker not in approvers and not by_role:
                raise RevocationAuthorityRefused(
                    f"{revoker} may not revoke the approval of item {item_id}")
            revoked = replace(item, status=ItemStatus.REJECTED, approval=None, approvals=())
            self._items[item_id] = revoked
            self._log.append(
                "approval_revoked",
                {
                    "item_id": item_id,
                    "revoker": revoker,
                    "revoker_role": revoker_role,
                    "authority": "approver" if revoker in approvers else "required_role",
                    "approvers": list(approvers),
                    "reason": reason,
                },
            )
            return revoked

    def revoke_principal(self, principal: str, *, reason: str = "") -> None:
        """Withdraw ``principal``'s authority for every pending execution.

        Approvals already granted are not rewritten. The execution re-gate
        refuses them instead, so the record shows an approval that was valid
        when issued and a revocation that arrived before dispatch.
        """
        if not principal or not principal.strip():
            raise ValueError("revoke_principal requires a principal")
        with self._lock:
            # Store first, chain second. If the store cannot record the
            # revocation the chain must not claim it happened: an audit
            # entry for an unenforced revocation is the defect this
            # ordering exists to prevent.
            self._revocations.revoke(
                principal, tenant_id=self._tenant_id, reason=reason
            )
            self._log.append(
                "principal_revoked", {"principal": principal, "reason": reason}
            )

    def is_revoked(self, principal: str | None) -> bool:
        """Whether ``principal`` is revoked in this queue's tenant.

        Propagates ``RevocationStoreUnavailable`` rather than answering
        False. A store that cannot answer must not be read as "not
        revoked", or an outage becomes a way around revocation.
        """
        if not principal:
            return False
        return self._revocations.is_revoked(principal, tenant_id=self._tenant_id)

    def approve(
        self,
        item_id: str,
        approver: str,
        approval_ttl: timedelta,
        *,
        approver_role: str | None = None,
        required_role: str | None = None,
        approval_policy_hash: str | None = None,
    ) -> Approval:
        with self._lock:
            return self._approve_locked(
                item_id, approver, approval_ttl,
                approver_role=approver_role, required_role=required_role,
                approval_policy_hash=approval_policy_hash)

    def _approve_locked(
        self,
        item_id: str,
        approver: str,
        approval_ttl: timedelta,
        *,
        approver_role: str | None,
        required_role: str | None,
        approval_policy_hash: str | None,
    ) -> Approval:
        if approval_ttl <= timedelta(0) or approval_ttl > MAX_APPROVAL_TTL:
            raise ValueError(
                "approval_ttl must be positive and at most "
                f"{MAX_APPROVAL_TTL} (got {approval_ttl}); "
                "no-expiry approvals are not supported (audit finding F-2)"
            )
        if not role_authorized(approver_role, required_role):
            raise ApproverRoleRefused(
                f"approval of item {item_id} requires one of: "
                f"{', '.join(sorted(required_roles(required_role)))}")
        item = self._items[item_id]
        now = self._now_fn()
        if item.status is not ItemStatus.PENDING:
            raise ValueError(f"item {item_id} is {item.status.value}, not pending")
        if now >= item.queue_deadline:
            # Overdue items must expire, not be approved after the fact.
            self._expire_due_locked(now)
            raise ValueError(f"item {item_id} exceeded its queue TTL")
        approval = Approval(
            item_id=item_id,
            approved_action=item.requested_action,
            approver=approver,
            issued_at=now,
            expires_at=now + approval_ttl,
            tool_call_hash=item.observation.tool_call_hash,
            observation_hash=_observation_hash(item.observation),
            approver_role=approver_role,
            required_role=required_role,
            approval_policy_hash=approval_policy_hash,
            approved_reasons=item.requested_reasons,
        )
        dual: dict[str, Any] = {}
        if item.required_approvers > 1:
            # Dual control: the item is APPROVED only once that many distinct
            # people approved it, each within their own approval's lifetime.
            # A lapsed approval no longer counts towards the quorum.
            # Only approvals admitted under the requirement this one was
            # admitted under count with it: a quorum is two approvers admitted
            # under one approval policy, not under two.
            live = tuple(a for a in item.approvals if now < a.expires_at
                         and a.approval_policy_hash == approval.approval_policy_hash
                         and a.required_role == approval.required_role)
            if any(a.approver == approver for a in live):
                raise ApproverAlreadyApproved(
                    f"{approver} already approved item {item_id}; the next "
                    "approval must come from someone else")
            item.approvals = (*live, approval)
            received = len({a.approver for a in item.approvals})
            if received < item.required_approvers:
                self._log.append(
                    "approval_recorded",
                    {
                        "item_id": item_id,
                        "approver": approver,
                        "approvals_received": received,
                        "approvals_required": item.required_approvers,
                        "expires_at": approval.expires_at.isoformat(),
                    },
                )
                return approval
            # The quorum holds only while every approval in it does.
            approval = replace(approval,
                               expires_at=min(a.expires_at for a in item.approvals))
            dual = {"approvers": [a.approver for a in item.approvals],
                    "approvals_required": item.required_approvers}
        item.status = ItemStatus.APPROVED
        item.approval = approval
        self._log.append(
            "approval_granted",
            {
                "item_id": item_id,
                "approver": approver,
                "approved_action": approval.approved_action.value,
                "expires_at": approval.expires_at.isoformat(),
                **dual,
            },
        )
        return approval

    # ------------------------------------------------------------------
    # 4. Execution re-gate (REM-033)
    # ------------------------------------------------------------------

    def execute(
        self,
        item_id: str,
        fresh_observation: PolicyObservation,
        now: datetime | None = None,
        *,
        approval_policy_hash: str | None = None,
    ) -> ExecutionOutcome:
        """Re-gate an approved item on a fresh observation.

        ``approval_policy_hash`` is the approval requirement in force now for
        the fresh observation's tier. When given, an approval granted under a
        different requirement, or recorded without one, is void. None leaves
        the policy unchecked, for library callers that resolve no roles.
        """
        with self._lock:
            return self._execute_locked(
                item_id, fresh_observation, now,
                approval_policy_hash=approval_policy_hash)

    def _execute_locked(
        self,
        item_id: str,
        fresh_observation: PolicyObservation,
        now: datetime | None,
        *,
        approval_policy_hash: str | None,
    ) -> ExecutionOutcome:
        item = self._items[item_id]
        now = now or self._now_fn()
        if item.status is ItemStatus.PENDING and item.required_approvers > 1:
            raise DualControlPending(
                f"item {item_id} needs {item.required_approvers} distinct approvers")
        if item.status is not ItemStatus.APPROVED or item.approval is None:
            raise ItemNotExecutable(item_id, item.status)
        approval = item.approval

        # 4a. Expired approval → back to the queue, never silent re-execution.
        if now >= approval.expires_at:
            item.status = ItemStatus.PENDING
            item.approval = None
            item.approvals = ()
            # Re-entering the queue must grant a FRESH review window: the
            # original deadline may itself have passed while approved, and a
            # stale deadline would immediately expire the item to ABSTAIN.
            old_deadline = item.queue_deadline
            item.enqueued_at = now
            item.queue_deadline = now + self._default_queue_ttl
            self._log.append(
                "approval_expired",
                {
                    "item_id": item_id,
                    "expired_at": approval.expires_at.isoformat(),
                    "old_queue_deadline": old_deadline.isoformat(),
                    "new_queue_deadline": item.queue_deadline.isoformat(),
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.APPROVAL_EXPIRED,
                None,
                "approval expired; item returned to review queue",
            )

        # 4a. Role: an approval whose recorded role is not among the roles its
        # recorded requirement names never authorizes. Approvals written by
        # this queue cannot be in that state; one restored from a store
        # written before the check existed can.
        unauthorized = next(
            (a.approver for a in item.approvals or ((item.approval,) if item.approval else ())
             if not role_authorized(a.approver_role, a.required_role)), None)
        if unauthorized is not None:
            item.status = ItemStatus.PENDING
            item.approval = None
            item.approvals = ()
            self._log.append(
                "approval_invalidated",
                {
                    "item_id": item_id,
                    "reason": "approver_role_not_authorized",
                    "approver": unauthorized,
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.APPROVAL_INVALIDATED,
                None,
                "approval recorded under a role its requirement does not name; "
                "item returned to review queue",
            )

        # 4a'. Revoked approver: the approval was valid when issued and is
        # void now. Same decision as "world got riskier", because it did.
        # Reads the durable store. An unreachable store raises rather than
        # returning False, so the re-gate refuses instead of executing on an
        # answer it does not have.
        revoked = next((name for name in _approvers(item) if self.is_revoked(name)), None)
        if revoked is not None:
            item.status = ItemStatus.PENDING
            item.approval = None
            item.approvals = ()
            self._log.append(
                "approval_invalidated",
                {
                    "item_id": item_id,
                    "reason": "approver_revoked",
                    "approver": revoked,
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.APPROVAL_INVALIDATED,
                None,
                "approver revoked after approval; item returned to review queue",
            )
        # 4b. Payload binding — the approval authorises exactly one payload.
        # A missing hash on either side is a refusal, never a match: two
        # hash-less observations must not bind (fail closed).
        if not approval.tool_call_hash or not fresh_observation.tool_call_hash:
            self._log.append(
                "binding_refused",
                {
                    "item_id": item_id,
                    "approved_hash": approval.tool_call_hash,
                    "presented_hash": fresh_observation.tool_call_hash,
                    "reason": "missing_tool_call_hash",
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.BINDING_REFUSED,
                None,
                "tool-call hash missing on approval or presented payload",
            )
        if approval.tool_call_hash != fresh_observation.tool_call_hash:
            self._log.append(
                "binding_refused",
                {
                    "item_id": item_id,
                    "approved_hash": approval.tool_call_hash,
                    "presented_hash": fresh_observation.tool_call_hash,
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.BINDING_REFUSED,
                None,
                "tool-call hash differs from the approved payload",
            )

        if item.observation.execution_context_hash != fresh_observation.execution_context_hash:
            self._log.append("binding_refused", {
                "item_id": item_id, "reason": "execution_context_mismatch"})
            return ExecutionOutcome(
                ExecutionDecision.BINDING_REFUSED, None,
                "execution context differs from the approved observation")

        # 4c. Re-gate on the fresh observation: the approval survives only an
        # equal-or-safer world (decision monotonicity over time) AND only when
        # the fresh decision is itself an executable outcome. ABSTAIN and
        # ESCALATE never execute — a numerically-lower severity (e.g. approved
        # ESCALATE=3, fresh ABSTAIN=2) must NOT be read as "safe to run".
        fresh = self._engine.decide(fresh_observation)

        # 4c'. A refusal no review can lift (NON_APPROVABLE_REASONS: a
        # cross-tenant argument, unresolved intent provenance, a call outside
        # its work order's scope) settles the item. Re-queueing it, as the
        # branches below do for a world that only got riskier, would offer a
        # reviewer a second approval of a call that review cannot authorise
        # (adversarial review 2026-11-06). Checked first, so a tier or policy
        # change cannot route it back to the queue.
        if fresh.action is DecisionAction.ABSTAIN and \
                set(fresh.reasons) & NON_APPROVABLE_REASONS:
            item.status = ItemStatus.DISPATCH_REFUSED
            item.approval = None
            item.approvals = ()
            item.requested_action = fresh.action
            item.requested_reasons = _reason_values(fresh)
            item.observation = fresh_observation
            self._log.append(
                "approval_invalidated",
                {
                    "item_id": item_id,
                    "reason": "non_approvable_refusal",
                    "settled": True,
                    "approved_action": approval.approved_action.value,
                    "fresh_action": fresh.action.value,
                    "fresh_reasons": [r.value for r in fresh.reasons],
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.APPROVAL_INVALIDATED,
                fresh.action,
                "fresh decision is a refusal no review can lift; approval "
                "voided and the item settled, not re-queued",
            )

        # 4b'. Reviewed authority: an approval covers the risk tier the
        # reviewer saw, because that tier decided which role was allowed to
        # approve. A changed tier voids it even when the engine still says
        # VERIFY, and the item re-enters the queue carrying the fresh
        # observation, so the next approval is checked against the tier in
        # force now. Any change, not only a raise: the approval is for what
        # was reviewed (execution-chain attack evaluation, PR #932).
        if _reviewed_tier(item.observation) != _reviewed_tier(fresh_observation):
            reviewed_tier = item.observation.risk_tier
            item.status = ItemStatus.PENDING
            item.approval = None
            item.approvals = ()
            item.requested_action = fresh.action
            item.requested_reasons = _reason_values(fresh)
            item.observation = fresh_observation
            item.queue_deadline = now + self._default_queue_ttl
            self._log.append(
                "approval_invalidated",
                {
                    "item_id": item_id,
                    "reason": "reviewed_risk_tier_changed",
                    "reviewed_risk_tier": reviewed_tier,
                    "fresh_risk_tier": fresh_observation.risk_tier,
                    "approved_action": approval.approved_action.value,
                    "fresh_action": fresh.action.value,
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.APPROVAL_INVALIDATED,
                fresh.action,
                "risk tier differs from the one the approval was reviewed "
                "at; approval voided and item re-queued for review under the "
                "current tier",
            )

        # 4b''. Approval policy: the requirement that decided who could
        # approve must be the one in force now. Checked after the tier, which
        # names the more specific cause when both moved.
        policy_refusal = _quorum_policy_refusal(item, approval, approval_policy_hash)
        if policy_refusal is not None:
            item.status = ItemStatus.PENDING
            item.approval = None
            item.approvals = ()
            item.requested_action = fresh.action
            item.requested_reasons = _reason_values(fresh)
            item.observation = fresh_observation
            item.queue_deadline = now + self._default_queue_ttl
            self._log.append(
                "approval_invalidated",
                {
                    "item_id": item_id,
                    "reason": policy_refusal,
                    "approver_role": approval.approver_role,
                    "required_role": approval.required_role,
                    "approved_policy_hash": approval.approval_policy_hash,
                    "current_policy_hash": approval_policy_hash,
                    "approved_action": approval.approved_action.value,
                    "fresh_action": fresh.action.value,
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.APPROVAL_INVALIDATED,
                fresh.action,
                "the approval requirement differs from the one the approval "
                "was granted under, or the approval records none; approval "
                "voided and item re-queued for review under the current rule",
            )

        if _approval_survives(fresh, approval):
            item.status = ItemStatus.AUTHORIZED
            self._log.append(
                "authorized",
                {
                    "item_id": item_id,
                    "approved_action": approval.approved_action.value,
                    "fresh_action": fresh.action.value,
                },
            )
            return ExecutionOutcome(
                ExecutionDecision.EXECUTE,
                fresh.action,
                "fresh decision is equal or safer; approval stands",
            )

        # World got riskier: void the approval, re-enter the queue with the
        # fresh action (stricter, or a non-executable outcome at any severity).
        item.status = ItemStatus.PENDING
        item.approval = None
        item.approvals = ()
        item.requested_action = fresh.action
        item.requested_reasons = _reason_values(fresh)
        item.observation = fresh_observation
        item.queue_deadline = now + self._default_queue_ttl
        self._log.append(
            "approval_invalidated",
            {
                "item_id": item_id,
                "approved_action": approval.approved_action.value,
                "approved_reasons": (list(approval.approved_reasons)
                                     if approval.approved_reasons is not None
                                     else None),
                "fresh_action": fresh.action.value,
                "fresh_reasons": [r.value for r in fresh.reasons],
            },
        )
        return ExecutionOutcome(
            ExecutionDecision.APPROVAL_INVALIDATED,
            fresh.action,
            "fresh decision is stricter than the approval, or is not an "
            "executable outcome (ABSTAIN/ESCALATE never execute, even at "
            "equal severity); approval voided and item re-queued",
        )

    # ------------------------------------------------------------------
    # 4'. Dispatch-time re-gate (async worker, pre-Federation probe)
    # ------------------------------------------------------------------

    def regate_authorized(
        self,
        item_id: str,
        fresh_observation: PolicyObservation,
        *,
        approval_policy_hash: str | None = None,
    ) -> ExecutionOutcome:
        """Re-decide an AUTHORIZED item on an observation built at dispatch.

        The async path (issue #82) runs :meth:`execute` when the 202 is
        answered, and a worker honours the authorization later. Whatever
        changed in between must be decided again, not merely hashed: this
        applies the payload binding, the approver revocation check and the
        same equal-or-safer rule as step 4c, through the same engine.

        Read-only. It neither re-queues the item nor writes the log, so two
        workers racing one row cannot leave two records of one decision. The
        caller settles a refusal through :meth:`record_execution_outcome`.
        An item that is not AUTHORIZED raises ``ValueError``.
        """
        with self._lock:
            item = self._items[item_id]
            approval = item.approval
            if item.status is not ItemStatus.AUTHORIZED or approval is None:
                raise ValueError(
                    f"item {item_id} is {item.status.value}, not authorized")
            if (not approval.tool_call_hash
                    or approval.tool_call_hash
                    != fresh_observation.tool_call_hash):
                return ExecutionOutcome(
                    ExecutionDecision.BINDING_REFUSED,
                    None,
                    "tool-call hash at dispatch differs from the approved "
                    "payload",
                )
            if any(self.is_revoked(name) for name in _approvers(item)):
                return ExecutionOutcome(
                    ExecutionDecision.APPROVAL_INVALIDATED,
                    None,
                    "approver revoked after authorization",
                )
            if _reviewed_tier(item.observation) != _reviewed_tier(fresh_observation):
                return ExecutionOutcome(
                    ExecutionDecision.APPROVAL_INVALIDATED,
                    None,
                    "risk tier at dispatch differs from the one the approval "
                    "was reviewed at",
                )
            if _quorum_policy_refusal(item, approval, approval_policy_hash) is not None:
                return ExecutionOutcome(
                    ExecutionDecision.APPROVAL_INVALIDATED,
                    None,
                    "approval requirement at dispatch differs from the one "
                    "the approval was granted under",
                )
            fresh = self._engine.decide(fresh_observation)
            if _approval_survives(fresh, approval):
                return ExecutionOutcome(
                    ExecutionDecision.EXECUTE,
                    fresh.action,
                    "fresh decision at dispatch is equal or safer",
                )
            return ExecutionOutcome(
                ExecutionDecision.APPROVAL_INVALIDATED,
                fresh.action,
                "fresh decision at dispatch is stricter than the approval, "
                "or is not an executable outcome",
            )

    # ------------------------------------------------------------------
    # 5. Execution outcome (external review 2026-07-27)
    # ------------------------------------------------------------------

    def record_execution_outcome(
        self,
        item_id: str,
        *,
        outcome: DispatchOutcome,
        reason: str | None = None,
    ) -> PendingReview:
        """Record what actually happened after authorization.

        Takes the structured outcome rather than ``executed``/``failed``
        booleans. The previous signature could not express "dispatch began and
        we do not know", so a raising tool was recorded as DISPATCH_FAILED --
        a durable assertion that no effect occurred, on evidence that only
        showed the call raised.

        Only an AUTHORIZED item may receive an outcome.
        """
        with self._lock:
            item = self._items[item_id]
            if item.status is not ItemStatus.AUTHORIZED:
                raise ValueError(
                    f"item {item_id} is {item.status.value}, not authorized — "
                    "an execution outcome requires prior authorization"
                )
            item.status = _OUTCOME_STATUS[outcome]
            self._log.append(
                "execution_outcome",
                {
                    "item_id": item_id,
                    "status": item.status.value,
                    "reason": reason,
                },
            )
            return item
