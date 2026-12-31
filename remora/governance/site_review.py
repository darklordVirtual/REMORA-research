# SPDX-License-Identifier: BUSL-1.1
"""Opt-in, additional review at dispatch. The deployment owns the snapshot.

No part of this interface creates an approval or grants a mandate. A trusted
provider resolves the current rules, votes and financial units for one call.
"""
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from remora.governance.action_binding import (
    CappedApproval,
    CoverageOutcome,
    ExecutedAction,
    verify_action_coverage,
)
from remora.governance.mandate_statements import (
    Issuer,
    Statement,
    evaluate_mandate,
    transfer_restrictions_v1,
)
from remora.governance.quorum import QuorumOutcome, QuorumVote, evaluate_quorum
from remora.policy.combining import Outcome, Rule, combine


@dataclass(frozen=True)
class ReviewSubject:
    """The call under review. ``principal`` is the agent that proposed it,
    whoever dispatches it; quorum excludes its vote and the mandate is its."""

    tenant: str
    principal: str
    proposal_id: str
    tool: str
    call_hash: str


@dataclass(frozen=True)
class SiteMandate:
    statements: Sequence[Statement]
    issuers: Sequence[Issuer]
    contract: str
    transfers: Mapping[str, bool]
    first_seen: Mapping[str, int]


@dataclass(frozen=True)
class SiteReview:
    subject: ReviewSubject
    expires: datetime
    rules: tuple[Rule, ...]
    votes: tuple[QuorumVote, ...]
    threshold: int
    vote_ttl: timedelta
    required_role: str | None
    target: str
    amount: int | Decimal
    approvals: tuple[CappedApproval, ...]
    mandate: SiteMandate | None = None


Provider = Callable[[ReviewSubject, datetime], SiteReview]


def assess(subject: ReviewSubject, now: datetime, provider: Provider) -> str | None:
    """Return a refusal or None to continue through the existing checks."""
    if not all((subject.tenant, subject.principal, subject.proposal_id, subject.tool, subject.call_hash)):
        return "site_subject_missing"
    snapshot = provider(subject, now)
    if snapshot.subject != subject or now >= snapshot.expires:
        return "site_review_stale"
    if combine(snapshot.rules, "deny_overrides").outcome is not Outcome.PERMIT:
        return "site_policy_refused"
    quorum = evaluate_quorum(
        snapshot.votes, requester=subject.principal, threshold=snapshot.threshold,
        ttl=snapshot.vote_ttl, now=now, required_role=snapshot.required_role,
    )
    if quorum.outcome is not QuorumOutcome.ALLOW:
        return "site_quorum_refused"
    action = ExecutedAction(subject.tool, snapshot.target, snapshot.amount)
    if verify_action_coverage(snapshot.approvals, (action,)).outcome is not CoverageOutcome.VERIFIED:
        return "site_coverage_refused"
    mandate = snapshot.mandate
    if mandate is not None:
        statements = tuple(mandate.statements)
        restrictions = transfer_restrictions_v1(statements, site_policy=mandate.transfers)
        finding = evaluate_mandate(
            statements, mandate.issuers, subject.principal, mandate.contract,
            int(now.timestamp() * 1000), first_seen=mandate.first_seen,
            non_transferable_ids=restrictions,
        )
        if not finding.established or not finding.holds:
            return "site_mandate_refused"
    return None
