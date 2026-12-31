"""The approval role is an invariant of approval, whichever caller reaches the queue.

The route resolves which roles may approve an item and refuses the others.
The queue repeats the comparison where the approval is written, and again
where it is read back at execution, so a hook that resolves a requirement
without enforcing it records nothing the requirement excludes.

Membership is exact: no role stands in for another. ``admin`` and a more
senior role approve only where the requirement names them.
"""
from __future__ import annotations

import dataclasses
from datetime import timedelta

import pytest

from remora.governance.review_queue import (
    ApproverRoleRefused,
    ExecutionDecision,
    ItemStatus,
    ReviewQueue,
    required_roles,
    role_authorized,
)
from remora.policy.report import DecisionAction
from tests.test_review_queue import _obs

TTL = timedelta(seconds=60)


def _item(queue: ReviewQueue, approvers: int = 1) -> str:
    return queue.enqueue(_obs(), DecisionAction.VERIFY, required_approvers=approvers).item_id


@pytest.mark.parametrize("role", ["operator", "admin", "senior_authority", None, ""])
def test_a_role_the_requirement_does_not_name_is_refused_and_nothing_is_recorded(role):
    q = ReviewQueue()
    item_id = _item(q)
    with pytest.raises(ApproverRoleRefused):
        q.approve(item_id, "alice", TTL, approver_role=role, required_role="domain_expert")
    item = q.item(item_id)
    assert item.status is ItemStatus.PENDING and item.approval is None and not item.approvals


@pytest.mark.parametrize("role", ["domain_expert", " Domain_Expert "])
def test_the_named_role_is_admitted(role):
    q = ReviewQueue()
    item_id = _item(q)
    q.approve(item_id, "alice", TTL, approver_role=role, required_role="domain_expert")
    assert q.item(item_id).status is ItemStatus.APPROVED


def test_admin_approves_only_where_the_requirement_names_it():
    q = ReviewQueue()
    with pytest.raises(ApproverRoleRefused):
        q.approve(_item(q), "root", TTL, approver_role="admin", required_role="senior_authority")
    item_id = _item(q)
    q.approve(item_id, "root", TTL, approver_role="admin", required_role="admin,senior_authority")
    assert q.item(item_id).status is ItemStatus.APPROVED


def test_a_quorum_cannot_be_assembled_from_roles_the_requirement_excludes():
    q = ReviewQueue()
    item_id = _item(q, approvers=2)
    for who in ("alice", "bob"):
        with pytest.raises(ApproverRoleRefused):
            q.approve(item_id, who, TTL, approver_role="operator", required_role="security")
    assert q.item(item_id).status is ItemStatus.PENDING


def test_without_a_requirement_every_role_is_authorized():
    q = ReviewQueue()
    item_id = _item(q)
    q.approve(item_id, "alice", TTL, approver_role="operator", required_role=None)
    assert q.item(item_id).status is ItemStatus.APPROVED


def test_required_roles_reads_one_role_or_a_list():
    assert required_roles(None) == frozenset() == required_roles(" ")
    assert required_roles("Reviewer") == {"reviewer"}
    assert required_roles("admin, senior_authority,") == {"admin", "senior_authority"}
    assert role_authorized("senior_authority", "admin,senior_authority")
    assert not role_authorized("reviewer", "admin,senior_authority")


def test_an_approval_restored_with_a_role_outside_its_requirement_does_not_execute():
    """An approval written before the check existed can be in this state; execution voids it."""
    q = ReviewQueue()
    obs = _obs()
    item_id = q.enqueue(obs, DecisionAction.VERIFY).item_id
    approval = q.approve(item_id, "alice", TTL, approver_role="domain_expert", required_role="domain_expert")
    item = q.item(item_id)
    item.approval = dataclasses.replace(approval, approver_role="reviewer")
    item.approvals = ()
    outcome = q.execute(item_id, obs)
    assert outcome.decision is ExecutionDecision.APPROVAL_INVALIDATED
    assert q.item(item_id).status is ItemStatus.PENDING


def test_the_service_refuses_what_a_permissive_hook_admits():
    """A hook that resolves the requirement and enforces nothing: the service answers 403's reason."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    from remora.execution import review_service as rs

    q = ReviewQueue()
    item = q.enqueue(dataclasses.replace(_obs(), proposal_id="P1"), DecisionAction.VERIFY)
    chain = SimpleNamespace(
        entries=lambda tenant: (SimpleNamespace(payload={"event": "assessed", "proposal_id": "P1", "actor": "agent"}),),
        append=lambda tenant, payload: SimpleNamespace(sequence_no=1, entry_hash="h", prev_hash="p", payload=payload))

    @contextmanager
    def transaction(tenant):
        yield q

    with pytest.raises(rs.ApprovalRoleRefused) as refused:
        rs.approve_item(
            tenant="t", principal="alice", item_id=item.item_id, approval_ttl_seconds=60, on_behalf_of=None,
            transaction=transaction, item_tenant={item.item_id: "t"}, chain=chain,
            authorize_approval=lambda it: rs.ApprovalAuthority(
                approver_role="reviewer", required_role="senior_authority", policy_hash="h"),
            lifecycle_guard=lambda *a, **k: None, note_proposal_id=lambda x: None)
    assert refused.value.reason == "approver_role_not_authorized"
    assert q.item(item.item_id).status is ItemStatus.PENDING


def test_the_route_rule_names_roles_exactly(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi import HTTPException

    import servers.api as api_mod

    monkeypatch.setattr(api_mod, "_tenant_access_policy", lambda tenant_id: {
        "reviewer_roles": ["reviewer", "domain_expert", "senior_authority", "admin"]})

    def enforce(role, approval_role):
        api_mod._enforce_review_approval_role(
            role=role, tenant_id="t", decision="approved",
            review_requirements=api_mod._extract_review_requirements({"action": {"approval_role": approval_role}}))

    enforce("senior_authority", "senior_authority")
    enforce("admin", ["senior_authority", "admin"])
    for role in ("admin", "domain_expert", "reviewer"):
        with pytest.raises(HTTPException) as refused:
            enforce(role, "senior_authority")
        assert refused.value.status_code == 403
    assert api_mod._approval_roles(["B", "a ", "a"]) == "a,b"
    assert api_mod._approval_roles(None) is None
