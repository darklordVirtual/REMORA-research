# SPDX-License-Identifier: BUSL-1.1
"""Refused attempts on the authority routes are recorded, and
``/execute-accepted`` takes an idempotency key.

Two gaps the MGAV portable conformance scenarios reported against ``dev``
9b4c350 (Vault ``remora/CONFORMANCE.md``):

* AUD-EARLY-001: a principal whose role lacks the capability was refused
  with a 403 before any proposal existed, and the tenant chain had no record
  of the attempt.
* EXEC-CONFLICT-001: ``/execute-accepted`` had no idempotency key, so a
  client could not tell a retry of its own request from a different request.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tests.test_execute_accepted import READ_CALL, _mint_token, _mod  # noqa: E402


def _reset_execution_state(exec_mod) -> None:
    from remora.governance.tenant_chain import TenantAuditChain

    exec_mod._QUEUES.clear()
    exec_mod._ITEM_TENANT.clear()
    exec_mod._CHAIN = TenantAuditChain()
    exec_mod._GATE = exec_mod.EnforcementGate(strict=True, audience=exec_mod.PEP_AUDIENCE)
    exec_mod._reset_semantic_bundle()
    exec_mod._reset_tool_dispatcher()
    exec_mod._reset_outbox()
    exec_mod._reset_idempotency_store()


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("REMORA_PDP_SIGNING_KEY", "accept-contract-key")
    monkeypatch.setenv("REMORA_ENV", "development")
    monkeypatch.setenv("REMORA_TOOL_REGISTRY_MODULE", "servers.tool_registry_research")
    monkeypatch.setenv("REMORA_EXECUTION_ARTIFACT_DIR", str(tmp_path / "art"))
    monkeypatch.delenv("REMORA_SEMANTIC_BUNDLE_MODULE", raising=False)
    import servers.api as api_mod
    import servers.execution_api as exec_mod

    monkeypatch.setattr(api_mod, "_authenticated_principal", lambda request: "agent-1")
    _reset_execution_state(exec_mod)
    return monkeypatch, api_mod, exec_mod


@pytest.fixture()
def viewer(env):
    """A real role check: the viewer role holds read and nothing else."""
    monkeypatch, api_mod, _exec = env
    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", "viewer"))
    return TestClient(api_mod.app)


@pytest.fixture()
def client(env):
    monkeypatch, api_mod, _exec = env
    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", "operator"))
    monkeypatch.setattr(api_mod, "_require_tenant_capability", lambda role, tenant, cap: None)
    return TestClient(api_mod.app)


def _refusals() -> list[dict]:
    return [entry.payload for entry in _mod()._CHAIN.entries("acme")
            if entry.payload.get("event") == "attempt_refused"]


# ── AUD-EARLY: a refused attempt leaves a record ──────────────────────────

@pytest.mark.parametrize(("route", "body", "capability"), [
    ("/v1/execution/assess", READ_CALL, "assess"),
    ("/v1/execution/execute-accepted", {"execution_token": {}, "tool_call": READ_CALL}, "execute"),
    ("/v1/execution/execute", {"item_id": "missing", "tool_call": READ_CALL}, "execute"),
])
def test_forbidden_attempt_is_refused_and_recorded(viewer, route, body, capability) -> None:
    response = viewer.post(route, json=body)
    assert response.status_code == 403, response.text
    correlation_id = response.headers.get("X-Remora-Correlation-Id")
    assert correlation_id
    [event] = _refusals()
    assert event["proposal_id"] == event["correlation_id"] == correlation_id
    assert event["principal"] == "agent-1"
    assert event["role"] == "viewer"
    assert event["capability"] == capability
    assert event["route"] == route
    assert event["tool_name"] == "read_telemetry"
    assert event["reason"] == "forbidden"
    # Nothing else happened: no assessment, no authorization, no dispatch.
    events = [entry.payload.get("event") for entry in _mod()._CHAIN.entries("acme")]
    assert events == ["attempt_refused"]
    assert _mod()._CHAIN.verify("acme")[0] is True


def test_the_403_answer_itself_is_unchanged(viewer) -> None:
    response = viewer.post("/v1/execution/assess", json=READ_CALL)
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail == "role viewer cannot perform assess" or detail == "role not allowed for tenant"


def test_a_permitted_role_writes_no_refusal(client) -> None:
    response = client.post("/v1/execution/assess", json=READ_CALL)
    assert response.status_code == 200, response.text
    assert _refusals() == []


def test_an_unrecordable_refusal_is_503_and_still_refused(viewer, monkeypatch) -> None:
    def broken(tenant, payload):
        raise RuntimeError("chain down")

    monkeypatch.setattr(_mod()._CHAIN, "append", broken)
    response = viewer.post("/v1/execution/assess", json=READ_CALL)
    assert response.status_code == 503
    assert "refused" in response.json()["detail"]


def test_an_unauthenticated_caller_writes_nothing(env) -> None:
    from fastapi import HTTPException

    monkeypatch, api_mod, _exec = env

    def unauthenticated(request):
        raise HTTPException(status_code=401, detail="missing token")

    monkeypatch.setattr(api_mod, "_authenticate", unauthenticated)
    response = TestClient(api_mod.app).post("/v1/execution/assess", json=READ_CALL)
    assert response.status_code == 401
    assert list(_mod()._CHAIN.entries("acme")) == []


# ── EXEC-CONFLICT: one key, one redemption ────────────────────────────────

def _redeem(client, token, call=None, key=None):
    body = {"execution_token": token, "tool_call": call or READ_CALL}
    if key is not None:
        body["idempotency_key"] = key
    return client.post("/v1/execution/execute-accepted", json=body)


def _results(proposal_id: str) -> int:
    return sum(1 for entry in _mod()._CHAIN.entries("acme")
               if entry.payload.get("event") == "execution_result"
               and entry.payload.get("proposal_id") == proposal_id)


def test_same_key_same_request_returns_the_recorded_answer(client) -> None:
    token = _mint_token(client)
    first = _redeem(client, token, key="request-1")
    assert first.status_code == 200, first.text
    again = _redeem(client, token, key="request-1")
    assert again.status_code == 200, again.text
    assert again.json() == first.json()
    proposal_id = first.json()["proposal_id"]
    assert len(_mod()._outbox().rows_for_proposal("acme", proposal_id)) == 1
    assert _results(proposal_id) == 1


def test_same_key_different_request_conflicts_and_runs_nothing(client) -> None:
    token = _mint_token(client)
    first = _redeem(client, token, key="request-1")
    assert first.status_code == 200, first.text
    changed = dict(READ_CALL, arguments={"asset": "P-2"})
    conflict = _redeem(client, token, call=changed, key="request-1")
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["detail"] == "idempotency_key request_mismatch"
    proposal_id = first.json()["proposal_id"]
    assert len(_mod()._outbox().rows_for_proposal("acme", proposal_id)) == 1
    assert _results(proposal_id) == 1


def test_without_a_key_a_second_redemption_is_still_refused_as_consumed(client) -> None:
    token = _mint_token(client)
    assert _redeem(client, token).status_code == 200
    second = _redeem(client, token)
    assert second.status_code == 409
    assert "consumed" in second.json()["detail"].lower() or "replay" in second.json()["detail"].lower()


def test_a_refused_redemption_releases_the_key(client) -> None:
    """A refusal reserves nothing: the same key can carry the corrected call."""
    token = _mint_token(client)
    changed = dict(READ_CALL, arguments={"asset": "P-2"})
    refused = _redeem(client, token, call=changed, key="request-1")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "binding_refused"
    # A different request under the released key is a new reservation.
    ok = _redeem(client, token, key="request-1")
    assert ok.status_code == 200, ok.text


def test_an_assess_key_does_not_answer_execute_accepted(client) -> None:
    assessed = client.post("/v1/execution/assess", json=dict(READ_CALL, idempotency_key="shared"))
    assert assessed.status_code == 200, assessed.text
    token = _mint_token(client)
    redeemed = _redeem(client, token, key="shared")
    assert redeemed.status_code == 200, redeemed.text
    assert "tool_execution" in redeemed.json()


def test_the_key_is_scoped_to_the_principal(client, env) -> None:
    monkeypatch, api_mod, _exec = env
    token = _mint_token(client)
    assert _redeem(client, token, key="request-1").status_code == 200
    monkeypatch.setattr(api_mod, "_authenticated_principal", lambda request: "agent-2")
    other = _redeem(client, token, key="request-1")
    # Another principal's key is a fresh reservation; the token is then refused
    # on its own terms and never answered from agent-1's record.
    assert other.status_code == 409, other.text
    assert "idempotency_key" not in other.json()["detail"]
