# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Issue #82: the async dispatch boundary and the standalone worker.

With REMORA_ASYNC_DISPATCH the API answers 202 after durable
authorization — queue EXECUTE outcome + dispatch-intent row in one
transaction, no grant minted, no PEP consumed, no side effect — and the
worker performs the dispatch half via
``servers.execution_api.dispatch_pending_intents`` with record shapes
identical to the synchronous path. This suite pins the boundary from both
sides: what the 202 response promises, what the worker does with the row,
and what neither may ever do (dispatch a mutated payload, touch a row
without material, retry a settled outcome).
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from remora.enforcement.outbox import OutboxState  # noqa: E402

CALL = {
    "tool_name": "store_artifact",
    "arguments": {"artifact_id": "worker-1", "content": {"n": 1}},
    "target_environment": "prod",
    "schema_valid": True,
}


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("REMORA_PDP_SIGNING_KEY", "dispatch-worker-key")
    monkeypatch.setenv("REMORA_ENV", "development")
    monkeypatch.setenv(
        "REMORA_TOOL_REGISTRY_MODULE", "servers.tool_registry_research"
    )
    monkeypatch.setenv("REMORA_EXECUTION_ARTIFACT_DIR", str(tmp_path / "art"))
    monkeypatch.delenv("REMORA_SEMANTIC_BUNDLE_MODULE", raising=False)
    monkeypatch.setenv("REMORA_ASYNC_DISPATCH", "1")
    import servers.api as api_mod
    import servers.execution_api as exec_mod

    from remora.governance.tenant_chain import TenantAuditChain

    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", "reviewer"))
    monkeypatch.setattr(api_mod, "_authenticated_principal",
                        lambda request: "employee-1")
    monkeypatch.setattr(api_mod, "_require_tenant_capability",
                        lambda role, tenant, cap: None)
    from tests.approval_policy import reviewer_approves
    reviewer_approves(monkeypatch)
    exec_mod._QUEUES.clear()
    exec_mod._ITEM_TENANT.clear()
    exec_mod._CHAIN = TenantAuditChain()
    exec_mod._reset_semantic_bundle()
    exec_mod._reset_tool_dispatcher()
    exec_mod._reset_outbox()
    return TestClient(api_mod.app)


def _exec_mod():
    import servers.execution_api as exec_mod

    return exec_mod


def _chain_events(tenant: str = "acme") -> list[str]:
    chain = _exec_mod()._CHAIN
    return [e.payload.get("event") for e in chain.entries(tenant)]


def _authorized_pending(client) -> tuple[str, object]:
    r = client.post("/v1/execution/assess", json=CALL)
    assert r.status_code == 200, r.text
    item_id = r.json()["review_item_id"]
    assert client.post(
        "/v1/execution/approve", json={"item_id": item_id}
    ).status_code == 200
    r = client.post("/v1/execution/execute",
                    json={"item_id": item_id, "tool_call": CALL})
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["dispatch"] == "pending"
    rows = _exec_mod()._outbox().rows_for_proposal("acme", body["proposal_id"])
    assert len(rows) == 1
    return body["proposal_id"], rows[0]


def test_async_execute_answers_202_after_durable_authorization(client) -> None:
    """The 202 contract: EXECUTE outcome + intent row exist, the payload is
    persisted for the worker, and NOTHING execution-side has happened — no
    grant, no execution_authorized entry, no side effect."""
    _proposal, row = _authorized_pending(client)
    assert row.state is OutboxState.DISPATCH_PENDING
    assert row.tool_call_json, "the worker needs the exact call material"
    events = _chain_events()
    assert "execution_authorized" not in events
    assert "execution_result" not in events


def test_the_worker_dispatches_with_the_synchronous_record_shapes(client) -> None:
    proposal_id, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-1")
    assert len(results) == 1
    te = results[0]["tool_execution"]
    assert te["executed"] is True, te

    settled = exec_mod._outbox().rows_for_proposal("acme", proposal_id)[0]
    assert settled.state is OutboxState.SUCCEEDED
    assert settled.worker_id == "w-1"

    events = _chain_events()
    assert "execution_authorized" in events
    assert "execution_result" in events
    # The grant is minted and consumed at the moment of honouring.
    authorized = [e.payload for e in exec_mod._CHAIN.entries("acme")
                  if e.payload.get("event") == "execution_authorized"][0]
    assert authorized["grant_jti"]
    assert authorized["pep_allowed"] is True


def test_records_carry_the_requester_not_the_worker_identity(client) -> None:
    """Issue #420 (RMR-CR-005): the authorization was granted FOR the
    authenticated principal; the worker acts on their behalf. Records
    carry that principal as actor, with the worker id reported separately
    as executed_by — never substituted."""
    _proposal, row = _authorized_pending(client)
    assert row.requested_by == "employee-1", "persisted at authorization time"
    exec_mod = _exec_mod()
    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-9")
    assert results[0]["tool_execution"]["executed"] is True

    events = {e.payload.get("event"): e.payload
              for e in exec_mod._CHAIN.entries("acme")}
    for name in ("execution_authorized", "execution_result"):
        assert events[name]["actor"] == "employee-1", name
        assert events[name]["executed_by"] == "w-9", name


def test_refusals_also_carry_the_requester_and_worker_split(client) -> None:
    import dataclasses

    _proposal, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    exec_mod._outbox()._rows[row.outbox_id] = dataclasses.replace(
        row, tool_call_json="{not json")
    exec_mod.dispatch_pending_intents("acme", worker_id="w-9")
    result_events = [e.payload for e in exec_mod._CHAIN.entries("acme")
                     if e.payload.get("event") == "execution_result"]
    assert result_events[0]["actor"] == "employee-1"
    assert result_events[0]["executed_by"] == "w-9"


def test_racing_workers_consume_exactly_one_grant(client, monkeypatch) -> None:
    """Issue #417 (RMR-CR-002): two workers racing one intent must produce
    exactly one consumed grant, one execution_authorized event and one
    dispatch. The exclusive claim comes FIRST, so the loser consumes and
    asserts nothing — the previous order left a second consumed grant and
    a second authorization event for a dispatch that never happened."""
    import threading

    proposal_id, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    outbox = exec_mod._outbox()
    real_claim = outbox.claim
    barrier = threading.Barrier(2, timeout=10)

    def racing_claim(outbox_id, *, worker_id, now=None):
        barrier.wait()  # both workers reach the claim simultaneously
        return real_claim(outbox_id, worker_id=worker_id, now=now)

    monkeypatch.setattr(outbox, "claim", racing_claim)

    results: dict[str, object] = {}
    errors: dict[str, Exception] = {}

    def run(wid: str) -> None:
        try:
            results[wid] = exec_mod.dispatch_pending_intents("acme", worker_id=wid)
        except Exception as exc:
            errors[wid] = exc

    t1 = threading.Thread(target=run, args=("w-1",))
    t2 = threading.Thread(target=run, args=("w-2",))
    t1.start(); t2.start(); t1.join(); t2.join()

    assert not errors
    assert len(results) == 2
    dispatched = [r for r in results.values() if r]
    assert len(dispatched) == 1, "exactly one worker dispatches"

    events = [e.payload for e in exec_mod._CHAIN.entries("acme")]
    authorized = [e for e in events if e.get("event") == "execution_authorized"]
    assert len(authorized) == 1, (
        "one authorization at the moment of honouring — never one per racer")
    result_events = [e for e in events if e.get("event") == "execution_result"]
    assert len(result_events) == 1
    jtis = {e["grant_jti"] for e in authorized}
    assert len(jtis) == 1 and "" not in jtis

    settled = outbox.rows_for_proposal("acme", proposal_id)[0]
    assert settled.state is OutboxState.SUCCEEDED
    assert settled.worker_id in {"w-1", "w-2"}


def test_a_second_sweep_finds_nothing_to_do(client) -> None:
    _authorized_pending(client)
    exec_mod = _exec_mod()
    assert len(exec_mod.dispatch_pending_intents("acme", worker_id="w-1")) == 1
    assert exec_mod.dispatch_pending_intents("acme", worker_id="w-2") == []


def test_a_mutated_payload_is_refused_never_dispatched(client) -> None:
    """The worker re-hashes the persisted payload against the binding the
    authorization recorded; a row whose material no longer matches settles
    REFUSED without any dispatch."""
    proposal_id, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    # Corrupt the persisted material (simulating storage tamper).
    import dataclasses
    tampered = dataclasses.replace(
        row, tool_call_json='{"tool_name": "store_artifact", '
                            '"arguments": {"artifact_id": "EVIL"}, '
                            '"target_environment": "prod", '
                            '"schema_valid": true}')
    outbox = exec_mod._outbox()
    outbox._rows[row.outbox_id] = tampered  # in-process store, direct swap
    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-1")
    assert len(results) == 1
    assert results[0]["tool_execution"]["executed"] is False
    assert results[0]["tool_execution"]["refusal_reason"] == "payload_hash_mismatch"
    settled = outbox.rows_for_proposal("acme", proposal_id)[0]
    assert settled.state is OutboxState.REFUSED


def test_an_expired_authorization_is_refused_never_redispatched(client) -> None:
    """Issue #418 (RMR-CR-003): a stale pending intent must not gain a new
    lifetime by being picked up late — a 30-day-old authorization refuses
    with its own reason and terminalises the review item."""
    import dataclasses
    from datetime import timedelta

    proposal_id, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    stale = dataclasses.replace(
        row, authorization_expires_at=row.created_at - timedelta(days=30))
    exec_mod._outbox()._rows[row.outbox_id] = stale

    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-1")
    assert len(results) == 1
    assert results[0]["tool_execution"]["refusal_reason"] == "authorization_expired"
    settled = exec_mod._outbox().rows_for_proposal("acme", proposal_id)[0]
    assert settled.state is OutboxState.REFUSED
    assert settled.projected_at is not None


def test_a_row_without_a_requester_is_not_honoured_as_the_worker(client) -> None:
    """Issue #420: a pending row that cannot name its requester must not be
    dispatched under the worker process identity."""
    import dataclasses

    proposal_id, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    unbound = dataclasses.replace(row, requested_by=None)
    exec_mod._outbox()._rows[row.outbox_id] = unbound

    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-9")
    assert results[0]["tool_execution"]["executed"] is False
    assert results[0]["tool_execution"]["refusal_reason"] == (
        "requester_identity_missing")
    settled = exec_mod._outbox().rows_for_proposal("acme", proposal_id)[0]
    assert settled.state is OutboxState.REFUSED
    result_events = [e.payload for e in exec_mod._CHAIN.entries("acme")
                     if e.payload.get("event") == "execution_result"]
    assert result_events[0]["actor"] == ""
    assert result_events[0]["executed_by"] == "w-9"
    assert "worker:w-9" not in result_events[0].values()


def test_a_row_without_an_expiry_cannot_prove_freshness(client) -> None:
    """Pre-#418 rows carry no authorization_expires_at: refused, never
    dispatched on a guess about their age."""
    import dataclasses

    proposal_id, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    legacy = dataclasses.replace(row, authorization_expires_at=None)
    exec_mod._outbox()._rows[row.outbox_id] = legacy

    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-1")
    assert results[0]["tool_execution"]["refusal_reason"] == (
        "authorization_expiry_missing")
    assert exec_mod._outbox().rows_for_proposal(
        "acme", proposal_id)[0].state is OutboxState.REFUSED


def test_the_minted_token_is_capped_at_the_authorization_expiry(
    client, monkeypatch
) -> None:
    """A late-but-still-valid pickup must not mint a token outliving the
    original authorization."""
    import dataclasses
    from datetime import UTC, datetime, timedelta

    from remora.execution import service as service_mod

    _proposal, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    cap = datetime.now(UTC) + timedelta(seconds=30)  # far below the TTL
    exec_mod._outbox()._rows[row.outbox_id] = dataclasses.replace(
        row, authorization_expires_at=cap)

    minted: dict[str, str] = {}
    real_issue = service_mod.PolicyDecisionToken.issue

    def spying_issue(*args, **kwargs):
        minted.update(kwargs)
        return real_issue(*args, **kwargs)

    monkeypatch.setattr(service_mod.PolicyDecisionToken, "issue", spying_issue)
    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-1")
    assert results[0]["tool_execution"]["executed"] is True
    assert minted["expires_at"] == cap.isoformat(), (
        "the token expiry must be the authorization's cap, not now+TTL")


def test_unparseable_material_is_refused_not_crashed_on(client) -> None:
    """A row whose payload no longer parses settles REFUSED — the worker
    loop must survive it and must never dispatch on a guess."""
    proposal_id, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    import dataclasses
    broken = dataclasses.replace(row, tool_call_json="{not json")
    exec_mod._outbox()._rows[row.outbox_id] = broken
    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-1")
    assert len(results) == 1
    assert results[0]["tool_execution"]["refusal_reason"] == "payload_invalid"
    assert exec_mod._outbox().rows_for_proposal(
        "acme", proposal_id)[0].state is OutboxState.REFUSED


def test_rows_without_material_are_left_to_the_reconciler(client) -> None:
    proposal_id, row = _authorized_pending(client)
    exec_mod = _exec_mod()
    import dataclasses
    stripped = dataclasses.replace(row, tool_call_json=None)
    exec_mod._outbox()._rows[row.outbox_id] = stripped
    assert exec_mod.dispatch_pending_intents("acme", worker_id="w-1") == []
    assert exec_mod._outbox().rows_for_proposal(
        "acme", proposal_id)[0].state is OutboxState.DISPATCH_PENDING


def test_the_synchronous_default_is_unchanged(client, monkeypatch) -> None:
    monkeypatch.delenv("REMORA_ASYNC_DISPATCH", raising=False)
    r = client.post("/v1/execution/assess", json=CALL)
    item_id = r.json()["review_item_id"]
    client.post("/v1/execution/approve", json={"item_id": item_id})
    r = client.post("/v1/execution/execute",
                    json={"item_id": item_id, "tool_call": CALL})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "dispatch" not in body
    assert body["tool_execution"]["executed"] is True
    row = _exec_mod()._outbox().rows_for_proposal("acme", body["proposal_id"])[0]
    assert row.is_terminal


def test_a_worker_outcome_after_reconciliation_is_recorded_not_lost(
    client, monkeypatch
) -> None:
    """The worker path of fault-injection row 7: the sweep settles the claim
    UNKNOWN while the worker is inside the tool call. The UNKNOWN stands
    (terminals are absorbing); the worker's outcome lands as the
    execution_result beside it, marked as reported after the terminal,
    instead of the worker raising and the outcome being lost."""
    from datetime import UTC, datetime, timedelta

    proposal_id, _row = _authorized_pending(client)
    exec_mod = _exec_mod()
    original = exec_mod._dispatch_under_lease

    def slow_dispatch(**kwargs):
        exec_mod.reconcile_stale_dispatches(
            "acme", now=datetime.now(UTC) + timedelta(hours=1))
        return original(**kwargs)

    monkeypatch.setattr(exec_mod, "_dispatch_under_lease", slow_dispatch)
    results = exec_mod.dispatch_pending_intents("acme", worker_id="w-1")
    assert len(results) == 1
    assert results[0]["tool_execution"]["executed"] is True

    row = exec_mod._outbox().rows_for_proposal("acme", proposal_id)[0]
    assert row.state is OutboxState.UNKNOWN
    events = [e.payload for e in exec_mod._CHAIN.entries("acme")]
    assert [e["event"] for e in events
            if e.get("event") in ("dispatch_unknown", "execution_result")] == [
        "dispatch_unknown", "execution_result"]
    result = next(e for e in events if e.get("event") == "execution_result")
    assert result["tool_executed"] is True
    assert result["outbox_terminal_state"] == "UNKNOWN"
    assert result["reported_after_terminal"] is True
