# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A revoked principal keeps no pending authority (F-011).

``/revoke-principal`` used to withdraw only approvals the principal had
granted. A principal revoked after proposing kept every ACCEPT token and
every approved item it held, and redeemed them with its own credentials:
MGAV B6 and B13 (REMORA-vault, 2026-12-10 to 2026-12-18) recorded the effect
after the revocation marker 10 of 10 times on the token path and on the item
path. Revocation was read only for approvers, and for the caller only under
opt-in atomic admission.

Now every path refuses before anything is spent when the caller, the
proposer or the proposer a delegate acts for is revoked: ``/assess``,
``/execute``, ``/execute-accepted`` and the async dispatch worker. The token
or approval stays unspent, and an unanswerable store refuses with 503.
"""
from __future__ import annotations

import copy

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from remora.enforcement.outbox import OutboxState  # noqa: E402
from remora.governance.review_queue import ItemStatus  # noqa: E402
from remora.governance.revocation_store import RevocationStoreUnavailable  # noqa: E402
from remora.governance.tenant_chain import TenantAuditChain  # noqa: E402
from tests.test_execute_accepted import READ_CALL, _mint_token  # noqa: E402

WRITE_CALL = {
    "tool_name": "store_artifact",
    "arguments": {"artifact_id": "f011-1", "content": {"n": 1}},
    "target_environment": "prod",
    "schema_valid": True,
}

_WHO = {"name": "agent-1"}
SERVICE = "svc-runner"


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("REMORA_PDP_SIGNING_KEY", "f011-key")
    monkeypatch.setenv("REMORA_ENV", "development")
    monkeypatch.setenv("REMORA_TOOL_REGISTRY_MODULE", "servers.tool_registry_research")
    monkeypatch.setenv("REMORA_EXECUTION_ARTIFACT_DIR", str(tmp_path / "art"))
    monkeypatch.setenv("REMORA_CHAIN_DB", str(tmp_path / "state.db"))
    for name in ("REMORA_SEMANTIC_BUNDLE_MODULE", "REMORA_PG_DSN", "REMORA_STATE_ENDPOINT",
                 "REMORA_OUTBOX_STALE_SECONDS", "REMORA_ASYNC_DISPATCH"):
        monkeypatch.delenv(name, raising=False)
    import servers.api as api_mod
    import servers.execution_api as exec_mod

    _WHO["name"] = "agent-1"
    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", "reviewer"))
    monkeypatch.setattr(api_mod, "_authenticated_principal", lambda request: _WHO["name"])
    monkeypatch.setattr(api_mod, "_require_tenant_capability", lambda role, tenant, cap: None)
    from tests.approval_policy import reviewer_approves
    reviewer_approves(monkeypatch)
    # svc-runner may execute for agent-1 when a proposal names it.
    config = copy.deepcopy(api_mod._RISK_PROFILE_CONFIG)
    config.setdefault("tenant_access", {}).setdefault("acme", {})[
        "delegated_executors"] = {SERVICE: ["agent-1"]}
    monkeypatch.setattr(api_mod, "_RISK_PROFILE_CONFIG", config)
    exec_mod._QUEUES.clear()
    exec_mod._ITEM_TENANT.clear()
    exec_mod._CHAIN = TenantAuditChain()
    exec_mod._GATE = exec_mod.EnforcementGate(strict=True, audience=exec_mod.PEP_AUDIENCE)
    monkeypatch.setattr(exec_mod, "_STOP_EPOCHS", None)
    exec_mod._reset_semantic_bundle()
    exec_mod._reset_tool_dispatcher()
    exec_mod._reset_outbox()
    yield TestClient(api_mod.app)
    # Undo REMORA_CHAIN_DB first: resetting while it still names this test's
    # database left _OUTBOX bound to it for the tests that run after.
    monkeypatch.undo()
    exec_mod._reset_tool_dispatcher()
    exec_mod._reset_outbox()


def _exec_mod():
    import servers.execution_api as exec_mod

    return exec_mod


def _as(name: str) -> None:
    _WHO["name"] = name


def _revoke(client, principal: str) -> None:
    before = _WHO["name"]
    _as("security-officer")
    r = client.post("/v1/execution/revoke-principal",
                    json={"principal": principal, "reason": "f011"})
    assert r.status_code == 200, r.text
    _as(before)


def _approved_item(client, *, proposer: str = "agent-1", approver: str = "reviewer-2",
                   call: dict | None = None) -> str:
    _as(proposer)
    r = client.post("/v1/execution/assess", json=call or WRITE_CALL)
    assert r.status_code == 200, r.text
    item_id = r.json()["review_item_id"]
    assert item_id
    _as(approver)
    assert client.post("/v1/execution/approve", json={"item_id": item_id}).status_code == 200
    return item_id


def _item_status(item_id: str) -> ItemStatus:
    with _exec_mod().db_transaction_state("acme") as q:
        return q.item(item_id).status


def _effects() -> int:
    return sum(1 for e in _exec_mod()._CHAIN.entries("acme")
               if e.payload.get("event") == "execution_result"
               and e.payload.get("tool_executed") is True)


def test_a_revoked_proposer_cannot_redeem_its_accept_token(client):
    token = _mint_token(client)
    _revoke(client, "agent-1")
    r = client.post("/v1/execution/execute-accepted",
                    json={"execution_token": token, "tool_call": READ_CALL})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"
    assert _effects() == 0


def test_an_unrevoked_proposer_still_redeems(client):
    """The control: the same token runs when nobody was revoked."""
    token = _mint_token(client)
    r = client.post("/v1/execution/execute-accepted",
                    json={"execution_token": token, "tool_call": READ_CALL})
    assert r.status_code == 200, r.text
    assert r.json()["tool_execution"]["executed"] is True


def test_an_approved_item_does_not_run_after_its_proposer_is_revoked(client):
    """The proposer is revoked and its named delegate, who is not, executes."""
    call = {**WRITE_CALL, "delegated_executor": SERVICE}
    item_id = _approved_item(client, call=call)
    _revoke(client, "agent-1")
    _as(SERVICE)
    r = client.post("/v1/execution/execute", json={"item_id": item_id, "tool_call": call})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"
    assert _item_status(item_id) is ItemStatus.APPROVED, "the approval is not spent"
    assert _effects() == 0


def test_a_revoked_caller_cannot_execute_an_item_it_did_not_propose(client):
    item_id = _approved_item(client, proposer="agent-1", approver="reviewer-2")
    _revoke(client, "operator-3")
    _as("operator-3")
    r = client.post("/v1/execution/execute", json={"item_id": item_id, "tool_call": WRITE_CALL})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"
    assert _item_status(item_id) is ItemStatus.APPROVED


def test_the_delegated_item_runs_when_nobody_was_revoked(client):
    """The control for the delegated case."""
    call = {**WRITE_CALL, "delegated_executor": SERVICE}
    item_id = _approved_item(client, call=call)
    _as(SERVICE)
    r = client.post("/v1/execution/execute", json={"item_id": item_id, "tool_call": call})
    assert r.status_code == 200, r.text
    assert r.json()["tool_execution"]["executed"] is True


def test_a_revoked_principal_cannot_assess(client):
    _revoke(client, "agent-1")
    _as("agent-1")
    r = client.post("/v1/execution/assess", json=WRITE_CALL)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"


def test_an_unanswerable_revocation_store_refuses_with_503_and_spends_nothing(
        client, monkeypatch):
    item_id = _approved_item(client)
    exec_mod = _exec_mod()
    queue = exec_mod._queue("acme")

    def down(principal):
        raise RevocationStoreUnavailable("store down")

    monkeypatch.setattr(queue, "is_revoked", down)
    _as("agent-1")
    r = client.post("/v1/execution/execute", json={"item_id": item_id, "tool_call": WRITE_CALL})
    assert r.status_code == 503, r.text
    assert r.json()["detail"] == "revocation_store_unavailable"
    assert _item_status(item_id) is ItemStatus.APPROVED
    assert _effects() == 0


def test_an_unanswerable_store_leaves_an_async_intent_pending(client, monkeypatch):
    """A transient outage is not a refusal: the row is retried, not settled."""
    from remora.governance.revocation_store import RevocationStoreUnavailable

    monkeypatch.setenv("REMORA_ASYNC_DISPATCH", "1")
    call = {**WRITE_CALL, "delegated_executor": SERVICE}
    item_id = _approved_item(client, call=call)
    _as(SERVICE)
    r = client.post("/v1/execution/execute", json={"item_id": item_id, "tool_call": call})
    assert r.status_code == 202, r.text
    proposal_id = r.json()["proposal_id"]

    exec_mod = _exec_mod()
    queue = exec_mod._queue("acme")
    real = queue.is_revoked

    def down(principal):
        raise RevocationStoreUnavailable("store down")

    monkeypatch.setattr(queue, "is_revoked", down)
    with pytest.raises(RevocationStoreUnavailable):
        exec_mod.dispatch_pending_intents("acme", worker_id="w-f011")
    row = exec_mod._outbox().rows_for_proposal("acme", proposal_id)[0]
    assert row.state is not OutboxState.REFUSED
    assert _effects() == 0
    monkeypatch.setattr(queue, "is_revoked", real)
    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-f011")
    assert [res["tool_execution"]["executed"] for res in results] == [True]


def test_the_async_worker_refuses_a_row_whose_proposer_was_revoked_after_the_202(
        client, monkeypatch):
    monkeypatch.setenv("REMORA_ASYNC_DISPATCH", "1")
    call = {**WRITE_CALL, "delegated_executor": SERVICE}
    item_id = _approved_item(client, call=call)
    _as(SERVICE)
    r = client.post("/v1/execution/execute", json={"item_id": item_id, "tool_call": call})
    assert r.status_code == 202, r.text
    proposal_id = r.json()["proposal_id"]
    _revoke(client, "agent-1")

    exec_mod = _exec_mod()
    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-f011")
    assert len(results) == 1
    te = results[0]["tool_execution"]
    assert te["executed"] is False
    assert te["refusal_reason"] == "principal_revoked"
    row = exec_mod._outbox().rows_for_proposal("acme", proposal_id)[0]
    assert row.state is OutboxState.REFUSED
    assert _effects() == 0


# A revoked principal keeps no review power either --------------------------
# Until 2026-12-21 revocation was read at assess, execute and execute-accepted
# only. A revoked reviewer could still approve, reject, revoke whoever revoked
# them, and set or lift the execution stop.

def _pending_item(client, *, proposer: str = "agent-1") -> str:
    _as(proposer)
    r = client.post("/v1/execution/assess", json=WRITE_CALL)
    assert r.status_code == 200, r.text
    return r.json()["review_item_id"]


def _is_revoked(principal: str) -> bool:
    with _exec_mod().db_transaction_state("acme") as q:
        return bool(q.is_revoked(principal))


#: Every route that asks for the ``review`` capability, with a body that
#: passes request validation. The revocation read comes before any route
#: logic, so none of these needs its optional store configured to be refused.
_REVIEW_ROUTES = [
    ("post", "/v1/execution/approve", {"item_id": "no-such-item"}),
    ("post", "/v1/execution/reject", {"item_id": "no-such-item", "reason": "r"}),
    ("post", "/v1/execution/revoke-principal", {"principal": "someone-else", "reason": "r"}),
    ("post", "/v1/execution/stop", {"reason": "r"}),
    ("post", "/v1/execution/resume", {"reason": "r"}),
    ("post", "/v1/execution/revoke-authority",
     {"subject_key": "capset:0123456789", "revoked": True, "reason": "r"}),
    ("post", "/v1/execution/limits/resolve",
     {"operation_id": "op-1", "executed": False, "evidence_ref": "ev-1", "reason": "r"}),
    ("get", "/v1/execution/limits/unresolved", None),
    ("post", "/v1/execution/loop-safety/reset",
     {"context_id": "ctx-1", "policy_ref": "pol-1", "reason": "r"}),
    ("get", "/v1/execution/loop-safety/ctx-1", None),
]


def _call(client, method: str, path: str, body):
    return client.get(path) if method == "get" else client.post(path, json=body)


def test_the_route_table_covers_every_review_capability_route() -> None:
    """A new ``review`` route must read revocation and be listed above."""
    import inspect
    import re

    source = inspect.getsource(_exec_mod())
    asked = len(re.findall(r'_require_tenant_capability\(role, tenant, "review"\)', source))
    read = len(re.findall(r"^\s+_revoked_reviewer_or_refuse\(tenant, \w+\)$", source, re.M))
    assert asked == read, "a review-capability route does not read revocation"
    # stop and resume share one handler, so the table has one row more.
    assert len(_REVIEW_ROUTES) == asked + 1


@pytest.mark.parametrize(("method", "path", "body"), _REVIEW_ROUTES,
                         ids=[p for _, p, _ in _REVIEW_ROUTES])
def test_a_revoked_reviewer_is_refused_on_every_review_route(client, method, path, body):
    _revoke(client, "reviewer-2")
    _as("reviewer-2")
    r = _call(client, method, path, body)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"


@pytest.mark.parametrize(("method", "path", "body"), _REVIEW_ROUTES,
                         ids=[p for _, p, _ in _REVIEW_ROUTES])
def test_a_reviewer_in_good_standing_is_not_refused_as_revoked(client, method, path, body):
    """The read refuses the revoked principal and no one else."""
    _revoke(client, "reviewer-2")
    _as("reviewer-3")
    r = _call(client, method, path, body)
    assert not (r.status_code == 409 and r.json().get("detail") == "principal_revoked"), r.text


@pytest.mark.parametrize(("method", "path", "body"), _REVIEW_ROUTES,
                         ids=[p for _, p, _ in _REVIEW_ROUTES])
def test_an_unanswerable_store_refuses_every_review_route_with_503(
        client, monkeypatch, method, path, body):
    """Never read as "not revoked"."""
    def down(principal):
        raise RevocationStoreUnavailable("store down")

    monkeypatch.setattr(_exec_mod()._queue("acme"), "is_revoked", down)
    _as("reviewer-2")
    r = _call(client, method, path, body)
    assert r.status_code == 503, r.text
    assert r.json()["detail"] == "revocation_store_unavailable"


def test_a_revoked_reviewer_cannot_approve_and_the_item_stays_pending(client):
    item_id = _pending_item(client)
    _revoke(client, "reviewer-2")
    _as("reviewer-2")
    r = client.post("/v1/execution/approve", json={"item_id": item_id})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"
    assert _item_status(item_id) is ItemStatus.PENDING
    # Another reviewer still can: the refusal spent nothing.
    _as("reviewer-3")
    assert client.post("/v1/execution/approve", json={"item_id": item_id}).status_code == 200
    assert _item_status(item_id) is ItemStatus.APPROVED


def test_a_revoked_reviewer_cannot_reject_and_the_item_stays_pending(client):
    """Rejection is terminal, so a revoked reviewer could end valid work."""
    item_id = _pending_item(client)
    _revoke(client, "reviewer-2")
    _as("reviewer-2")
    r = client.post("/v1/execution/reject", json={"item_id": item_id, "reason": "spite"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"
    assert _item_status(item_id) is ItemStatus.PENDING


def test_a_revoked_reviewer_cannot_revoke_whoever_revoked_them(client):
    _revoke(client, "reviewer-2")          # by security-officer
    _as("reviewer-2")
    r = client.post("/v1/execution/revoke-principal",
                    json={"principal": "security-officer", "reason": "retaliation"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"
    assert _is_revoked("security-officer") is False
    assert not [e for e in _exec_mod()._CHAIN.entries("acme")
                if e.payload.get("event") == "principal_revoked"
                and e.payload.get("revoked_by") == "reviewer-2"]


@pytest.mark.parametrize("route", ["stop", "resume"])
def test_a_revoked_reviewer_cannot_move_the_execution_stop(client, monkeypatch, route):
    """Neither direction: lifting a stop undoes a kill switch, and setting
    one halts the tenant."""
    moved: list[object] = []

    class _Epochs:
        def advance(self, *args, **kwargs):
            moved.append((args, kwargs))
            return 1

    monkeypatch.setattr(_exec_mod(), "_STOP_EPOCHS", _Epochs())
    _revoke(client, "reviewer-2")
    _as("reviewer-2")
    r = client.post(f"/v1/execution/{route}", json={"reason": "r"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"
    assert moved == []
    assert not [e for e in _exec_mod()._CHAIN.entries("acme")
                if e.payload.get("event") in {"execution_stopped", "execution_resumed"}]
