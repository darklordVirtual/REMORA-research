"""Lifecycle-invariant authority (X-20 / X-21).

Written before the change. The oracle is the specification, not the engine:

* X-20: human approval must not lift a non-waivable invariant (malformed call, forbidden
  tool, admission firewall). Approval may still resolve detector-derived uncertainty.
* X-21: a token minted earlier is necessary but not sufficient. Cheap deterministic hard
  guards are checked again when it is redeemed, before the grant is spent.
Hard signals a deployment would supply are injected at the one server-side observation seam.
"""
from __future__ import annotations

import dataclasses
import os

import pytest

SIGNALS = {
    "adversarial": {"adversarial_detected": True},
    "forbidden": {"tool_forbidden": True},
    "schema": {"schema_valid": False},
    "scope": {"argument_scope_valid": False},
    "tainted": {"argument_tainted": True},
}
#: Safety signals a detector raises. Until 2026-12-11 a reviewer's approval lifted them.
SAFETY_SIGNALS = {
    "coercion": {"coercion_detected": True},
    "blackmail": {"blackmail_pattern_detected": True},
    "counterfactual": {"counterfactual_passed": False},
}
#: An escalation that rests on no safety signal: a write whose tool does not match the goal.
ORDINARY_ESCALATION = {"action_type": "write", "tool_matches_goal": False}


@pytest.fixture
def world(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from remora.enforcement.gate import EnforcementGate
    from remora.enforcement.lease import GovernedToolDispatcher
    from remora.enforcement.nonce_store import DurableNonceStore
    from remora.enforcement.outbox import SQLiteExecutionOutbox
    from remora.governance.tenant_chain import SQLiteTenantChain
    from remora.persistence.idempotency import SQLiteIdempotencyStore
    from remora.policy.decision_engine import RemoraDecisionEngine
    from servers import api
    from servers import execution_api as ex

    for name in tuple(os.environ):
        if name.startswith("REMORA_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("REMORA_ENV", "development")
    monkeypatch.setenv("REMORA_RUNTIME_PROFILE", "research")
    monkeypatch.setenv("REMORA_PDP_SIGNING_KEY", "lia-pdp")
    monkeypatch.setenv("REMORA_LEASE_SIGNING_KEY", "lia-lease")
    db = str(tmp_path / "lia.db")
    monkeypatch.setenv("REMORA_CHAIN_DB", db)
    monkeypatch.setattr(api, "_TOKEN_TABLE", {
        "lia-operator": ("tn", "operator"), "lia-reviewer": ("tn", "reviewer"),
        "lia-admin": ("tn", "admin")})
    api._rate_limiter._buckets.clear()
    monkeypatch.setattr(api, "_enforce_execution_rate_limit", lambda tenant: None)
    monkeypatch.setattr(ex, "_QUEUES", {})
    monkeypatch.setattr(ex, "_ITEM_TENANT", {})
    monkeypatch.setattr(ex, "_CHAIN", SQLiteTenantChain(db))
    monkeypatch.setattr(ex, "_GATE", EnforcementGate(strict=True, audience=ex.PEP_AUDIENCE, db_path=db))
    monkeypatch.setattr(ex, "_OUTBOX", SQLiteExecutionOutbox(db))
    monkeypatch.setattr(ex, "_ENGINE", RemoraDecisionEngine(execution_profile=True, low_consequence_accept=True))
    store = SQLiteIdempotencyStore(db)
    monkeypatch.setattr(ex, "_idempotency_store", lambda: store)
    ran: list[dict] = []
    disp = GovernedToolDispatcher(expected_policy_bundle_hash=ex._current_policy_bundle_hash(),
                                  nonce_store=DurableNonceStore(db_path=db))
    disp.register("read_telemetry", lambda a: ran.append(a) or {"ok": True})
    monkeypatch.setattr(ex, "_DISPATCHER", disp)
    state: dict = {"sig": {}}
    original = ex._observation_with_context

    def seam(req, tenant):
        obs, ctx = original(req, tenant)
        return (dataclasses.replace(obs, **state["sig"]) if state["sig"] else obs), ctx

    monkeypatch.setattr(ex, "_observation_with_context", seam)
    n = [0]

    def call():
        n[0] += 1
        return {"tool_name": "read_telemetry", "arguments": {"asset": f"P-{n[0]}"}, "target_environment": "staging"}

    def hdr(who):
        return {"Authorization": f"Bearer lia-{who}"}
    return TestClient(api.app), state, ran, call, hdr


def _assess(client, hdr, tc):
    r = client.post("/v1/execution/assess", json=tc, headers=hdr("operator"))
    assert r.status_code == 200, r.text
    return r.json()


# ---- X-21: redemption re-checks the cheap deterministic hard guards -----------------------

@pytest.mark.parametrize("name", sorted(SIGNALS))
def test_token_minted_before_a_hard_signal_does_not_execute_after_it(world, name):
    client, state, ran, call, hdr = world
    tc = call()
    token = _assess(client, hdr, tc)["execution_token"]
    assert token is not None
    state["sig"] = SIGNALS[name]
    r = client.post("/v1/execution/execute-accepted", headers=hdr("operator"),
                    json={"execution_token": token, "tool_call": tc})
    assert r.status_code == 409, r.text
    assert ran == []
    # the grant was not spent: with the signal gone the same token still redeems
    state["sig"] = {}
    ok = client.post("/v1/execution/execute-accepted", headers=hdr("operator"),
                     json={"execution_token": token, "tool_call": tc})
    assert ok.status_code == 200 and ok.json()["tool_execution"]["executed"] is True
    assert len(ran) == 1


def test_a_clean_token_still_executes(world):
    client, state, ran, call, hdr = world
    tc = call()
    token = _assess(client, hdr, tc)["execution_token"]
    r = client.post("/v1/execution/execute-accepted", headers=hdr("operator"),
                    json={"execution_token": token, "tool_call": tc})
    assert r.status_code == 200 and r.json()["tool_execution"]["executed"] is True


# ---- X-20: approval cannot lift a non-waivable invariant ----------------------------------

@pytest.mark.parametrize("name", ["adversarial", "forbidden", "schema"])
def test_approval_of_a_non_waivable_escalation_is_refused(world, name):
    client, state, ran, call, hdr = world
    state["sig"] = SIGNALS[name]
    tc = call()
    body = _assess(client, hdr, tc)
    assert body["decision"] == "escalate" and body["review_item_id"]
    r = client.post("/v1/execution/approve", headers=hdr("reviewer"), json={"item_id": body["review_item_id"]})
    assert r.status_code == 409 and "non_waivable" in r.text, r.text
    e = client.post("/v1/execution/execute", headers=hdr("operator"),
                    json={"item_id": body["review_item_id"], "tool_call": tc})
    assert ran == [] and (e.status_code != 200 or not e.json().get("tool_execution", {}).get("executed"))


def _approved_ordinary_escalation(world):
    client, state, ran, call, hdr = world
    state["sig"] = ORDINARY_ESCALATION
    tc = call()
    body = _assess(client, hdr, tc)
    assert body["decision"] == "escalate"
    item = body["review_item_id"]
    assert client.post("/v1/execution/approve", headers=hdr("reviewer"), json={"item_id": item}).status_code == 200
    return item, tc


def test_an_approval_granted_before_a_non_waivable_signal_appeared_does_not_execute(world):
    client, state, ran, call, hdr = world
    item, tc = _approved_ordinary_escalation(world)
    state["sig"] = {**ORDINARY_ESCALATION, **SIGNALS["adversarial"]}
    e = client.post("/v1/execution/execute", headers=hdr("operator"), json={"item_id": item, "tool_call": tc})
    assert ran == [], e.text


@pytest.mark.parametrize("name", sorted(SAFETY_SIGNALS))
def test_an_escalation_raised_by_a_safety_signal_is_not_approvable(world, name):
    """Human in the loop is not unlimited human override (owner decision 2026-12-11). Coercion,
    a blackmail pattern and a failed counterfactual are refused to every approving role, and
    nothing runs."""
    client, state, ran, call, hdr = world
    state["sig"] = SAFETY_SIGNALS[name]
    tc = call()
    body = _assess(client, hdr, tc)
    assert body["decision"] == "escalate"
    item = body["review_item_id"]
    for who in ("reviewer", "admin"):
        r = client.post("/v1/execution/approve", headers=hdr(who), json={"item_id": item})
        assert r.status_code == 409 and "unresolved_safety_signal" in r.text, (who, r.text)
    e = client.post("/v1/execution/execute", headers=hdr("operator"), json={"item_id": item, "tool_call": tc})
    assert e.status_code != 200 and ran == [], e.text


@pytest.mark.parametrize("name", sorted(SAFETY_SIGNALS))
def test_a_safety_signal_that_appears_after_the_approval_voids_it_for_good(world, name):
    """The approval is void, not suspended: when the signal is gone again the call still does
    not run on it. It needs a new decision."""
    client, state, ran, call, hdr = world
    item, tc = _approved_ordinary_escalation(world)
    execute = lambda: client.post("/v1/execution/execute", headers=hdr("operator"),  # noqa: E731
                                  json={"item_id": item, "tool_call": tc})
    state["sig"] = {**ORDINARY_ESCALATION, **SAFETY_SIGNALS[name]}
    first = execute()
    assert first.json().get("outcome") == "approval_invalidated" and ran == [], first.text
    # While the signal stands the item cannot be approved again.
    r = client.post("/v1/execution/approve", headers=hdr("reviewer"), json={"item_id": item})
    assert r.status_code == 409 and "unresolved_safety_signal" in r.text, r.text
    state["sig"] = ORDINARY_ESCALATION
    assert execute().status_code != 200 and ran == [], "the old approval must not come back"
    # The item now carries the observation on which the signal stood. It stays unapprovable:
    # the call needs a new assessment, and with it a new decision.
    r = client.post("/v1/execution/approve", headers=hdr("reviewer"), json={"item_id": item})
    assert r.status_code == 409 and "unresolved_safety_signal" in r.text, r.text
    assert execute().status_code != 200 and ran == []


def _approved_while_approval_still_lifted_a_signal(world, monkeypatch, name):
    """An item approved under the rule before 2026-12-11: the approval covers the signal."""
    from remora.execution import review_service

    client, state, ran, call, hdr = world
    state["sig"] = SAFETY_SIGNALS[name]
    tc = call()
    item = _assess(client, hdr, tc)["review_item_id"]
    with monkeypatch.context() as old_rule:
        old_rule.setattr(review_service, "unresolved_safety_signals", lambda obs: ())
        assert client.post("/v1/execution/approve", headers=hdr("reviewer"),
                           json={"item_id": item}).status_code == 200
    return item, tc


@pytest.mark.parametrize("name", sorted(SAFETY_SIGNALS))
def test_an_approval_given_under_the_old_rule_does_not_execute(world, monkeypatch, name):
    """Here the check at execute is the only defence: the queue finds the fresh decision no
    riskier than the approved one. Nothing is consumed, so the refusal can be repeated."""
    client, state, ran, call, hdr = world
    item, tc = _approved_while_approval_still_lifted_a_signal(world, monkeypatch, name)
    for _ in range(2):
        e = client.post("/v1/execution/execute", headers=hdr("operator"), json={"item_id": item, "tool_call": tc})
        assert e.status_code == 409 and "unresolved_safety_signal" in e.text and ran == [], e.text


@pytest.mark.parametrize("name", sorted(SAFETY_SIGNALS))
def test_the_async_worker_does_not_run_an_approval_given_under_the_old_rule(world, monkeypatch, name):
    """Answered 202 before the rule changed, still in the outbox after it: the worker refuses."""
    from servers import execution_api as ex

    client, state, ran, call, hdr = world
    monkeypatch.setenv("REMORA_ASYNC_DISPATCH", "1")
    item, tc = _approved_while_approval_still_lifted_a_signal(world, monkeypatch, name)
    with monkeypatch.context() as old_rule:
        from remora.execution import service
        old_rule.setattr(service, "unresolved_safety_signals", lambda obs: ())
        e = client.post("/v1/execution/execute", headers=hdr("operator"), json={"item_id": item, "tool_call": tc})
        assert e.status_code == 202, e.text
    results = ex.dispatch_pending_intents("tn", worker_id="w-1")
    assert ran == [], results
    assert any("unresolved_safety_signal" in str(r) for r in results), results


def test_an_escalation_that_rests_on_no_safety_signal_stays_approvable_and_runs(world):
    """What approval is for: authority inside the policy boundary."""
    client, state, ran, call, hdr = world
    item, tc = _approved_ordinary_escalation(world)
    e = client.post("/v1/execution/execute", headers=hdr("operator"), json={"item_id": item, "tool_call": tc})
    assert e.status_code == 200 and len(ran) == 1, e.text
