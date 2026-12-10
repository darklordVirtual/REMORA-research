# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""EvidenceResolutionRecord and its validation (X-23; evidence-authority separation).

Resolving uncertain safety evidence is a different act from approving an action. This is the
pure core of that separation: a record type and one function that says why a record may not be
relied on. It stores nothing, grants no capability and is not yet called by the approval route.

Rules (owner decisions 2026-12-10): the record is bound to the observation, the policy version
and the signals it resolves; it expires; the verifier is neither the proposer nor, by default,
the approver; it carries evidence and a reason; and it never lifts a non-waivable invariant. The
record is immutable and the observation it cites is never rewritten.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

__all__ = ["EvidenceResolutionRecord", "resolution_refusal"]


@dataclass(frozen=True)
class EvidenceResolutionRecord:
    record_id: str
    observation_hash: str
    signal_ids: tuple[str, ...]
    evidence_ref: str
    evidence_digest: str
    policy_version: str
    verifier: str
    reason: str
    issued_at: datetime
    expires_at: datetime


def resolution_refusal(
    record: EvidenceResolutionRecord,
    *,
    observation_hash: str,
    policy_version: str,
    required_signals: Iterable[str],
    now: datetime,
    proposer: str,
    approver: str | None = None,
    non_waivable_fired: Iterable[str] = (),
    allow_verifier_is_approver: bool = False,
) -> str | None:
    """The first reason the record cannot be relied on, or None. Order is fixed and tested."""
    if tuple(non_waivable_fired):
        return "non_waivable_not_resolvable"
    for moment in (record.issued_at, record.expires_at, now):
        if moment.tzinfo is None or moment.utcoffset() is None:
            return "naive_time"
    if record.observation_hash != observation_hash:
        return "observation_mismatch"
    if record.policy_version != policy_version:
        return "policy_version_changed"
    if not record.evidence_ref.strip() or not record.evidence_digest.strip():
        return "no_evidence"
    if not record.reason.strip():
        return "no_reason"
    if record.issued_at > now:
        return "not_yet_valid"
    if record.expires_at <= now:
        return "expired"
    if not set(required_signals) <= set(record.signal_ids):
        return "signal_not_covered"
    if record.verifier == proposer:
        return "self_resolution"
    if approver is not None and record.verifier == approver and not allow_verifier_is_approver:
        return "verifier_is_approver"
    return None
