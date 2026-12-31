"""X-23 runtime integration, opt-in (). Written before the implementation.

REMORA_EVIDENCE_RESOLUTION=required turns the separation on. Off (the default) nothing changes. On:
an escalation that rests on an unresolved safety signal needs a valid EvidenceResolutionRecord from
a principal holding the separate evidence_resolve capability before it can be approved, and the
record is checked again at execute. Non-waivable invariants stay non-waivable. Hard signals are
injected at the one server-side observation seam, as in the X-20/X-21 tests.
"""
from __future__ import annotations

import dataclasses
import os
from datetime import datetime, timedelta, timezone

import pytest

DETECTOR = {"counterfactual_passed": False}
NONWAIVABLE = {"adversarial_detected": True}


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
    monkeypatch.setenv("REMORA_PDP_SIGNING_KEY", "ev-pdp")
    monkeypatch.setenv("REMORA_LEASE_SIGNING_KEY", "ev-lease")
    db = str(tmp_path / "ev.db")
    monkeypatch.setenv("REMORA_CHAIN_DB", db)
    monkeypatch.setattr(api, "_TOKEN_TABLE", {
        "ev-operator": ("tn", "operator"), "ev-reviewer": ("tn", "reviewer"),
        "ev-admin": ("tn", "admin"), "ev-verifier": ("tn", "evidence_verifier"),
        "ev-senior": ("tn", "senior_authority")})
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

    class W:
        client = TestClient(api.app)
        module = ex
        mp = monkeypatch
        sig = state
        effects = ran
        new_call = staticmethod(call)

        @staticmethod
        def hdr(who):
            return {"Authorization": f"Bearer ev-{who}"}

        def enable(self):
            monkeypatch.setenv("REMORA_EVIDENCE_RESOLUTION", "required")

        def assess(self, tc):
            r = self.client.post("/v1/execution/assess", json=tc, headers=self.hdr("operator"))
            assert r.status_code == 200, r.text
            return r.json()

        def resolve(self, item, who="verifier", **kw):
            body = {"item_id": item, "evidence_ref": "ev://source-of-record/1",
                    "evidence_digest": "e" * 64, "reason": "re-ran the check against the source of record",
                    "ttl_seconds": 600, **kw}
            return self.client.post("/v1/execution/resolve-evidence", json=body, headers=self.hdr(who))

        def approve(self, item, who="reviewer"):
            return self.client.post("/v1/execution/approve", json={"item_id": item}, headers=self.hdr(who))

        def execute(self, item, tc):
            return self.client.post("/v1/execution/execute", json={"item_id": item, "tool_call": tc},
                                    headers=self.hdr("operator"))

        def detector_item(self):
            self.sig["sig"] = DETECTOR
            tc = self.new_call()
            return self.assess(tc)["review_item_id"], tc

    return W()


# ---- off by default: no resolution route, so no approval of a safety signal ----------------

def test_off_a_detector_escalation_cannot_be_approved_and_nothing_runs(world):
    """With no resolution route there is nothing an approval could rest on (owner decision
    2026-12-11). Before, the approval went through and the call ran."""
    item, tc = world.detector_item()
    r = world.approve(item)
    assert r.status_code == 409 and "unresolved_safety_signal" in r.text
    assert world.execute(item, tc).status_code != 200 and world.effects == []


def test_off_by_default_the_resolve_route_reports_it_is_disabled(world):
    item, _ = world.detector_item()
    r = world.resolve(item)
    assert r.status_code == 409 and "evidence_resolution_disabled" in r.text


# ---- on: separation ------------------------------------------------------------------------

def test_on_an_unresolved_detector_escalation_cannot_be_approved(world):
    world.enable()
    item, _ = world.detector_item()
    r = world.approve(item)
    assert r.status_code == 409 and "evidence_unresolved" in r.text


def test_on_resolution_then_approval_then_execution_works(world):
    world.enable()
    item, tc = world.detector_item()
    r = world.resolve(item)
    assert r.status_code == 200, r.text
    assert len(r.json()["digest"]) == 64 and r.json()["signal_ids"] == ["counterfactual_failed"]
    assert world.approve(item).status_code == 200
    assert world.execute(item, tc).status_code == 200 and len(world.effects) == 1


def test_the_approval_references_the_resolution_by_id_and_digest(world):
    world.enable()
    item, _ = world.detector_item()
    res = world.resolve(item).json()
    r = world.approve(item)
    assert r.status_code == 200
    ref = r.json()["evidence_resolution"]
    assert ref["record_id"] == res["record_id"] and ref["digest"] == res["digest"]


def test_resolution_alone_never_approves(world):
    world.enable()
    item, tc = world.detector_item()
    assert world.resolve(item).status_code == 200
    assert world.execute(item, tc).status_code != 200      # resolved, not approved
    assert world.effects == []


def _default_profile_escalation(world):
    """An approvable escalation with no detector signal: a write whose tool does not match the stated goal is held for a human."""
    world.sig["sig"] = {"action_type": "write", "tool_matches_goal": False}
    tc = world.new_call()
    body = world.assess(tc)
    assert body["decision"] == "escalate" and body["review_item_id"], body
    return body["review_item_id"], tc


def test_a_legitimate_escalation_without_a_detector_signal_needs_no_resolution(world):
    world.enable()
    item, tc = _default_profile_escalation(world)
    assert world.approve(item).status_code == 200
    assert world.execute(item, tc).status_code == 200 and len(world.effects) == 1


def test_a_resolution_is_refused_when_there_is_no_unresolved_signal(world):
    world.enable()
    item, _ = _default_profile_escalation(world)
    r = world.resolve(item)
    assert r.status_code == 409 and "no_unresolved_signal" in r.text


# ---- capability separation ------------------------------------------------------------------

@pytest.mark.parametrize("who", ["admin", "reviewer", "operator"])
def test_only_the_evidence_verifier_role_may_resolve(world, who):
    world.enable()
    item, _ = world.detector_item()
    assert world.resolve(item, who=who).status_code == 403


def test_the_evidence_verifier_cannot_approve_or_propose(world):
    world.enable()
    item, tc = world.detector_item()
    assert world.approve(item, who="verifier").status_code == 403
    assert world.client.post("/v1/execution/assess", json=tc, headers=world.hdr("verifier")).status_code == 403


# ---- non-waivable stays non-waivable --------------------------------------------------------

def test_a_resolution_never_lifts_a_non_waivable_invariant(world):
    world.enable()
    world.sig["sig"] = NONWAIVABLE
    item = world.assess(world.new_call())["review_item_id"]
    r = world.resolve(item)
    assert r.status_code == 409 and "non_waivable" in r.text
    assert world.approve(item).status_code == 409


# ---- binding, expiry, policy ----------------------------------------------------------------

def test_a_resolution_for_one_call_does_not_serve_another(world):
    world.enable()
    a, _ = world.detector_item()
    b, _ = world.detector_item()
    assert world.resolve(a).status_code == 200
    assert world.approve(b).status_code == 409


def test_an_expired_resolution_no_longer_serves(world):
    world.enable()
    item, _ = world.detector_item()
    assert world.resolve(item, ttl_seconds=60).status_code == 200
    later = datetime.now(timezone.utc) + timedelta(seconds=120)
    world.mp.setattr(world.module, "_evidence_now", lambda: later)
    r = world.approve(item)
    assert r.status_code == 409 and "expired" in r.text


def test_a_policy_change_after_resolution_voids_it(world):
    world.enable()
    item, _ = world.detector_item()
    assert world.resolve(item).status_code == 200
    world.mp.setattr(world.module, "_current_policy_bundle_hash", lambda: "f" * 64)
    r = world.approve(item)
    assert r.status_code == 409 and "policy_version_changed" in r.text


def test_a_resolution_that_expires_after_approval_stops_the_effect(world):
    world.enable()
    item, tc = world.detector_item()
    assert world.resolve(item, ttl_seconds=60).status_code == 200
    assert world.approve(item).status_code == 200
    later = datetime.now(timezone.utc) + timedelta(seconds=120)
    world.mp.setattr(world.module, "_evidence_now", lambda: later)
    r = world.execute(item, tc)
    assert r.status_code == 409 and world.effects == []


def test_the_original_observation_is_not_rewritten_by_a_resolution(world):
    world.enable()
    item, _ = world.detector_item()
    with world.module.db_transaction_state("tn") as queue:
        before = repr(queue.item(item).observation)
    assert world.resolve(item).status_code == 200
    with world.module.db_transaction_state("tn") as queue:
        after = repr(queue.item(item).observation)
    assert before == after


def test_the_register_is_separate_from_the_review_queue_tables(world):
    world.enable()
    item, _ = world.detector_item()
    world.resolve(item)
    import sqlite3
    con = sqlite3.connect(os.environ["REMORA_CHAIN_DB"])
    tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    assert "evidence_resolution" in tables
