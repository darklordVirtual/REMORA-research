"""An approval can be revoked before it authorizes anything, terminally, by whoever has the authority.

Approval is not irrevocable authorization. Between the approval and the
re-gate that authorizes the dispatch, one of the item's approvers, or a
principal whose role the approval's requirement names, can withdraw it. The
item ends refused; running the action needs a new proposal and a new approval.
"""
from __future__ import annotations

import threading
from datetime import timedelta

import pytest

from remora.governance.review_queue import (
    ExecutionDecision,
    ItemStatus,
    ReviewQueue,
    RevocationAuthorityRefused,
)
from remora.policy.report import DecisionAction
from tests.test_execution_api import PROD_WRITE, client  # noqa: F401  (fixture)
from tests.test_review_queue import _obs

TTL = timedelta(seconds=600)


def _approved(q: ReviewQueue, *, approvers=("alice",), role="security", required="security"):
    obs = _obs()
    item_id = q.enqueue(obs, DecisionAction.VERIFY, required_approvers=len(approvers)).item_id
    for who in approvers:
        q.approve(item_id, who, TTL, approver_role=role, required_role=required)
    assert q.item(item_id).status is ItemStatus.APPROVED
    return item_id, obs


# ── the queue ───────────────────────────────────────────────────────────────

def test_an_approver_withdraws_their_approval_and_the_item_is_terminal():
    q = ReviewQueue()
    item_id, obs = _approved(q)
    item = q.revoke_approval(item_id, "alice", "the work order was cancelled")
    assert item.status is ItemStatus.REJECTED and item.approval is None and item.approvals == ()
    with pytest.raises(ValueError):
        q.approve(item_id, "bob", TTL, approver_role="security", required_role="security")
    with pytest.raises(ValueError):
        q.execute(item_id, obs)
    with pytest.raises(ValueError):
        q.revoke_approval(item_id, "alice", "again")


def test_a_reviewer_holding_the_required_role_revokes_an_approval_they_did_not_give():
    q = ReviewQueue()
    item_id, _ = _approved(q)
    assert q.revoke_approval(item_id, "carol", "unsafe", revoker_role="security").status is ItemStatus.REJECTED


@pytest.mark.parametrize("role", [None, "operator", "admin", "senior_authority"])
def test_nobody_else_revokes(role):
    q = ReviewQueue()
    item_id, _ = _approved(q)
    with pytest.raises(RevocationAuthorityRefused):
        q.revoke_approval(item_id, "mallory", "no", revoker_role=role)
    assert q.item(item_id).status is ItemStatus.APPROVED


def test_without_a_recorded_requirement_only_an_approver_revokes():
    q = ReviewQueue()
    item_id, _ = _approved(q, role=None, required=None)
    with pytest.raises(RevocationAuthorityRefused):
        q.revoke_approval(item_id, "carol", "no", revoker_role="reviewer")
    assert q.revoke_approval(item_id, "alice", "mine to withdraw").status is ItemStatus.REJECTED


def test_one_of_two_approvers_ends_a_dual_control_approval():
    q = ReviewQueue()
    item_id, obs = _approved(q, approvers=("alice", "bob"))
    q.revoke_approval(item_id, "bob", "second thoughts")
    with pytest.raises(ValueError):
        q.execute(item_id, obs)


def test_a_pending_item_is_rejected_not_revoked_and_an_authorized_one_is_past_revoking():
    q = ReviewQueue()
    pending = q.enqueue(_obs(), DecisionAction.VERIFY).item_id
    with pytest.raises(ValueError):
        q.revoke_approval(pending, "alice", "no", revoker_role="security")
    item_id, obs = _approved(q)
    assert q.execute(item_id, obs).decision is ExecutionDecision.EXECUTE
    assert q.item(item_id).status is ItemStatus.AUTHORIZED
    with pytest.raises(ValueError):
        q.revoke_approval(item_id, "alice", "too late")


def test_a_revocation_needs_a_reason_and_is_logged_with_who_and_by_what_authority():
    q = ReviewQueue()
    item_id, _ = _approved(q)
    with pytest.raises(ValueError):
        q.revoke_approval(item_id, "alice", "  ")
    q.revoke_approval(item_id, "carol", "unsafe", revoker_role="security")
    [event] = [e for e in q.events if e.kind == "approval_revoked"]
    assert event.payload["revoker"] == "carol" and event.payload["authority"] == "required_role"
    assert event.payload["approvers"] == ["alice"] and event.payload["reason"] == "unsafe"
    assert q.verify_chain()


def test_revocation_and_execution_race_and_exactly_one_wins():
    for _ in range(40):
        q = ReviewQueue()
        item_id, obs = _approved(q)
        results: dict[str, object] = {}
        start = threading.Barrier(2)

        def revoke():
            start.wait()
            try:
                q.revoke_approval(item_id, "alice", "stop")
                results["revoke"] = True
            except ValueError:
                results["revoke"] = False

        def execute():
            start.wait()
            try:
                results["execute"] = q.execute(item_id, obs).decision is ExecutionDecision.EXECUTE
            except ValueError:
                results["execute"] = False

        threads = [threading.Thread(target=revoke), threading.Thread(target=execute)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert results["revoke"] != results["execute"], results
        assert q.item(item_id).status is (ItemStatus.REJECTED if results["revoke"] else ItemStatus.AUTHORIZED)


# ── the route ───────────────────────────────────────────────────────────────

def _approve(client):  # noqa: F811
    item_id = client.post("/v1/execution/assess", json=PROD_WRITE).json()["review_item_id"]
    r = client.post("/v1/execution/approve", json={"item_id": item_id, "approval_ttl_seconds": 900})
    assert r.status_code == 200, r.text
    return item_id


def test_reject_on_an_approved_item_revokes_it_and_it_never_executes(client, monkeypatch):  # noqa: F811
    import servers.api as api_mod
    import servers.execution_api as exec_mod

    item_id = _approve(client)
    # Another reviewer, holding the role the requirement names.
    monkeypatch.setattr(api_mod, "_authenticated_principal", lambda request: "employee-2")
    r = client.post("/v1/execution/reject", json={"item_id": item_id, "reason": "target is wrong"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected" and r.json()["revoked_approval"] is True

    blocked = client.post("/v1/execution/execute", json={"item_id": item_id, "tool_call": PROD_WRITE})
    assert blocked.status_code == 409, "a revoked approval must never execute"
    again = client.post("/v1/execution/approve", json={"item_id": item_id, "approval_ttl_seconds": 900})
    assert again.status_code == 409, "a revoked item is terminal; a new proposal is needed"

    [event] = [e.payload for e in exec_mod._CHAIN.entries("acme")
               if e.payload.get("event") == "rejected"]
    assert event["revokes_approval"] is True and event["revoked_approvers"] == ["employee-1"]
    assert event["actor"] == "employee-2" and event["revoker_role"] == "reviewer"
    assert exec_mod._CHAIN.verify("acme")


def test_a_reviewer_without_the_required_role_cannot_revoke(client, monkeypatch):  # noqa: F811
    import servers.api as api_mod

    item_id = _approve(client)
    monkeypatch.setattr(api_mod, "_authenticated_principal", lambda request: "employee-3")
    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", "soc_analyst"))
    r = client.post("/v1/execution/reject", json={"item_id": item_id, "reason": "no"})
    assert r.status_code == 403 and r.json()["detail"] == "revocation_not_authorized"
    # The approval stands and still executes.
    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", "reviewer"))
    monkeypatch.setattr(api_mod, "_authenticated_principal", lambda request: "employee-1")
    ok = client.post("/v1/execution/execute", json={"item_id": item_id, "tool_call": PROD_WRITE})
    assert ok.json()["outcome"] == "execute", ok.text


def test_the_declared_lifecycle_has_the_transition():
    from remora.governance.lifecycle import check_transition

    assert check_transition("AUTHORIZED", "approval_revoked") == "REFUSED"
