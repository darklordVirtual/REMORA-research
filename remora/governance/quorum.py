# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Opt-in quorum evaluation over a vote log, with explicit rejection semantics.

``ReviewQueue`` is a state machine: votes arrive one at a time, a repeat
approval by the same approver is refused (``ApproverAlreadyApproved``), a
reject before approval closes the item, and a reject after approval is a
revocation that needs revocation authority (``revoke_approval``). That is the
execution path and is not changed here.

This module answers a different question for a deployment that keeps its own
approval log (a ticketing system, a signed vote record) and wants one rule to
read it by. Given the entries, the decision is:

1. An entry is **valid** iff its approver is not the requester and
   ``at <= now < at + ttl``. Entries in the future (``at > now``) have not
   happened and are ignored, as are expired ones.
2. **Each approver counts once**, through their valid entry with the latest
   ``at``. A later vote replaces an earlier one, so an approver can change
   their mind inside the window. If that latest instant holds both an APPROVE
   and a REJECT by the same approver, the approver counts as REJECT.
3. **Any counted REJECT gives DENY.** Every valid voter other than the
   requester holds a veto. This is stricter than the queue for a reviewer
   without revocation authority, whose reject after an approval the queue
   refuses; a deployment that wants that veto states it by using this rule.
4. Otherwise **ALLOW** iff the counted approvals reach ``threshold`` and at
   least one counted approver holds a role ``required_role`` names (exact
   membership, as ``review_queue.role_authorized``); else **ESCALATE**.

Library only: no route, queue or execution path calls it. ESCALATE is not a
refusal and not a permission; what follows it is the caller's process.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from remora.governance.review_queue import required_roles, role_authorized

__all__ = [
    "QuorumDecision",
    "QuorumError",
    "QuorumOutcome",
    "QuorumVote",
    "Vote",
    "evaluate_quorum",
]


class Vote(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class QuorumOutcome(str, Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    ESCALATE = "ESCALATE"


class QuorumError(ValueError):
    """The input is not a quorum this module evaluates."""


@dataclass(frozen=True)
class QuorumVote:
    approver: str
    vote: Vote
    at: datetime
    role: str | None = None


@dataclass(frozen=True)
class QuorumDecision:
    outcome: QuorumOutcome
    counted_approvals: int
    #: Approvers whose counted vote is REJECT, sorted.
    rejected_by: tuple[str, ...]
    #: Approvers whose counted vote is APPROVE, sorted.
    approved_by: tuple[str, ...]
    #: Whether a counted approver holds a required role.
    role_satisfied: bool
    #: Entries ignored: by the requester, expired, or not yet happened.
    ignored: int


def _aware(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise QuorumError(f"{name} must be a timezone-aware datetime")
    return value


def evaluate_quorum(votes: Iterable[QuorumVote], *, requester: str, threshold: int,
                    ttl: timedelta, now: datetime,
                    required_role: str | None = None) -> QuorumDecision:
    """The decision for ``votes`` at ``now``. See the module docstring."""
    if not isinstance(threshold, int) or isinstance(threshold, bool) or threshold < 1:
        raise QuorumError("threshold is a positive integer")
    if not isinstance(ttl, timedelta) or ttl <= timedelta(0):
        raise QuorumError("ttl is a positive timedelta")
    if not isinstance(requester, str) or not requester:
        raise QuorumError("requester is a non-empty string")
    _aware(now, "now")
    latest: dict[str, tuple[datetime, set[Vote], set[str]]] = {}
    ignored = 0
    for entry in votes:
        if not isinstance(entry, QuorumVote) or not isinstance(entry.vote, Vote):
            raise QuorumError("votes must be QuorumVote objects with a Vote")
        if not isinstance(entry.approver, str) or not entry.approver:
            raise QuorumError("approver is a non-empty string")
        at = _aware(entry.at, "at")
        if entry.approver == requester or not (at <= now < at + ttl):
            ignored += 1
            continue
        held = latest.get(entry.approver)
        if held is None or at > held[0]:
            latest[entry.approver] = (at, {entry.vote}, {entry.role or ""})
        elif at == held[0]:
            held[1].add(entry.vote)
            held[2].add(entry.role or "")
    approved = sorted(a for a, (_, v, _r) in latest.items() if v == {Vote.APPROVE})
    rejected = sorted(a for a, (_, v, _r) in latest.items() if Vote.REJECT in v)
    role_ok = not required_roles(required_role) or any(
        role_authorized(role, required_role)
        for a in approved for role in latest[a][2])
    if rejected:
        outcome = QuorumOutcome.DENY
    elif len(approved) >= threshold and role_ok:
        outcome = QuorumOutcome.ALLOW
    else:
        outcome = QuorumOutcome.ESCALATE
    return QuorumDecision(outcome, len(approved), tuple(rejected), tuple(approved),
                          role_ok and bool(approved), ignored)
