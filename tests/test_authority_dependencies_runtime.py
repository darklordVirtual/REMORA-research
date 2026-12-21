# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""X-22 runtime: authority dependencies derived server-side, bound at approval, re-read at the effect.

Opt-in (REMORA_AUTHORITY_DEPENDENCIES=required). On, a proposer is a dependency only where the
deployment declares the action rests on the proposer's mandate (REMORA_PROPOSER_MANDATE_TOOLS),
because being a proposer is not by itself an authority.

Since F-011 was repaired (2026-12-18), a principal revoked before it presents a call is refused
on every path whatever this setting says: 409 ``principal_revoked`` before anything is spent
(tests/test_revoked_principal_holds_no_pending_authority.py). In these scenarios the operator
both proposes and executes, so the revocation of the operator is refused at the route and the
dependency check behind it is not reached. Off, the result used to be that the call ran.
"""
from __future__ import annotations

import pytest

from remora.execution.dependency_binding import (
    ALTERED, UNMET, bound_requirement, dependency_refusal, derive_requirement,
)
from remora.policy.authority_dependencies import DepKind, requirement_digest
from tests.test_evidence_resolution_runtime import _default_profile_escalation, world  # noqa: F401

# ---- pure derivation -----------------------------------------------------------------------


def _req(**kw):
    base = dict(tool_name="update_record", proposer="p", approver="a", evidence_binding=None,
                policy_hash="h" * 64, mandate_tools=frozenset())
    base.update(kw)
    return derive_requirement(**base)


def _kinds(req):
    return sorted((d.kind.value, d.ref) for c in req for d in c)


def test_the_proposer_is_not_a_dependency_by_default():
    assert ("authority", "principal:p") not in _kinds(_req())
    assert ("authority", "principal:a") in _kinds(_req())


def test_a_declared_tool_makes_the_proposers_mandate_a_dependency():
    assert ("authority", "principal:p") in _kinds(_req(mandate_tools=frozenset({"update_record"})))
    assert ("authority", "principal:p") in _kinds(_req(mandate_tools=frozenset({"*"})))
    assert ("authority", "principal:p") not in _kinds(_req(mandate_tools=frozenset({"other"})))


def test_an_evidence_resolution_is_a_dependency_only_when_one_was_used():
    assert not [k for k in _kinds(_req()) if k[0] == "evidence"]
    req = _req(evidence_binding={"record_id": "r1", "digest": "d" * 64})
    assert ("evidence", "resolution:r1") in _kinds(req)


def test_each_approver_of_a_quorum_is_its_own_clause():
    req = _req(approver=("a1", "a2"))
    assert [c for c in req if any(d.ref == "principal:a1" for d in c)] != [
        c for c in req if any(d.ref == "principal:a2" for d in c)]
    assert len(req) == len(_req(approver="a1")) + 1


def test_the_digest_changes_when_any_input_changes():
    base = requirement_digest(_req())
    assert requirement_digest(_req(approver="b")) != base
    assert requirement_digest(_req(policy_hash="i" * 64)) != base
    assert requirement_digest(_req(mandate_tools=frozenset({"*"}))) != base


def test_refusal_reports_a_changed_requirement_before_an_unmet_one():
    req = _req()
    assert dependency_refusal(req, lambda d: True, bound_digest="0" * 64) == ALTERED
    assert dependency_refusal(req, lambda d: False, bound_digest=requirement_digest(req)) == UNMET
    assert dependency_refusal(req, lambda d: True, bound_digest=requirement_digest(req)) is None
    assert dependency_refusal(req, lambda d: True, bound_digest=None) is None  # token path: validity only


def test_the_binding_record_names_every_dependency():
    rec = bound_requirement(_req(mandate_tools=frozenset({"*"})))
    assert rec["digest"] == requirement_digest(_req(mandate_tools=frozenset({"*"})))
    assert {c["kind"] for c in rec["dependencies"]} >= {DepKind.AUTHORITY.value, DepKind.POLICY.value}


# ---- runtime -------------------------------------------------------------------------------


@pytest.fixture
def x22(world, monkeypatch):  # noqa: F811
    from servers import api

    who: dict[str, str] = {}
    original = api._authenticated_principal

    def spy(request):
        principal = original(request)
        who[request.headers.get("authorization", "").split("ev-")[-1]] = principal
        return principal

    monkeypatch.setattr(api, "_authenticated_principal", spy)
    world.who = who
    world.on = lambda tools="*": (
        monkeypatch.setenv("REMORA_AUTHORITY_DEPENDENCIES", "required"),
        monkeypatch.setenv("REMORA_PROPOSER_MANDATE_TOOLS", tools))
    world.revoke = lambda name: world.client.post(
        "/v1/execution/revoke-principal", json={"principal": who[name], "reason": "x22"},
        headers=world.hdr("admin"))
    world.accepted_token = lambda tc: world.client.post(
        "/v1/execution/assess", json=tc, headers=world.hdr("operator")).json().get("execution_token")
    world.redeem = lambda tok, tc: world.client.post(
        "/v1/execution/execute-accepted", json={"execution_token": tok, "tool_call": tc},
        headers=world.hdr("operator"))
    return world


def _approved(w):
    item, tc = _default_profile_escalation(w)
    r = w.approve(item)
    assert r.status_code == 200, r.text
    return item, tc, r.json()


def test_off_by_default_a_revoked_proposer_no_longer_executes_its_approved_call_F011(x22):
    item, tc, _ = _approved(x22)
    assert x22.revoke("operator").status_code == 200
    r = x22.execute(item, tc)
    assert r.status_code == 409 and r.json()["detail"] == "principal_revoked", r.text
    assert not x22.effects


def test_on_and_declared_a_revoked_proposer_stops_its_approved_call(x22):
    x22.on("*")
    item, tc, _ = _approved(x22)
    assert x22.revoke("operator").status_code == 200
    r = x22.execute(item, tc)
    # The route refuses the revoked caller before the dependency check (F-011).
    assert r.status_code == 409 and r.json()["detail"] == "principal_revoked", r.text
    assert not x22.effects


def test_on_and_declared_the_dependency_still_stops_a_proposer_revoked_after_the_route(
        x22, monkeypatch):
    """X-22 is the second line: with the F-011 route read passed (a revocation
    written between that read and the gate), the dependency still refuses."""
    import servers.execution_api as exec_mod

    x22.on("*")
    item, tc, _ = _approved(x22)
    assert x22.revoke("operator").status_code == 200
    monkeypatch.setattr(exec_mod, "_revoked_or_refuse", lambda tenant, principals: None)
    r = x22.execute(item, tc)
    assert r.status_code == 409 and r.json()["detail"] == UNMET, r.text
    assert not x22.effects


def test_on_but_not_declared_the_proposer_stays_outside_the_requirement(x22):
    x22.on("some_other_tool")
    _, _, approved = _approved(x22)
    refs = [d["ref"] for d in approved["authority_requirement"]["dependencies"]]
    assert x22.who["operator"] not in " ".join(refs)


def test_on_but_not_declared_a_revoked_caller_is_still_refused_F011(x22):
    x22.on("some_other_tool")
    item, tc, _ = _approved(x22)
    assert x22.revoke("operator").status_code == 200
    r = x22.execute(item, tc)
    assert r.status_code == 409 and r.json()["detail"] == "principal_revoked", r.text


def test_on_without_a_revocation_the_legitimate_call_is_unchanged(x22):
    x22.on("*")
    item, tc, _ = _approved(x22)
    assert x22.execute(item, tc).status_code == 200 and len(x22.effects) == 1


def test_a_revoked_approver_still_stops_the_call(x22):
    x22.on("*")
    item, tc, _ = _approved(x22)
    assert x22.revoke("reviewer").status_code == 200
    assert x22.execute(item, tc).status_code in (403, 409)
    assert not x22.effects


def test_the_approval_binds_the_requirement_and_says_so(x22):
    x22.on("*")
    item, tc, approved = _approved(x22)
    binding = approved["authority_requirement"]
    assert len(binding["digest"]) == 64 and binding["dependencies"]
    assert x22.execute(item, tc).status_code == 200  # events are readable once the transaction has settled
    chain = [e.payload for e in x22.module._CHAIN.entries("tn") if e.payload.get("event") == "approved"]
    assert chain and chain[-1]["authority_requirement"]["digest"] == binding["digest"]


def test_off_the_approval_carries_no_binding(x22):
    _, _, approved = _approved(x22)
    assert not approved.get("authority_requirement")


def test_a_changed_mandate_declaration_after_approval_voids_the_binding(x22):
    x22.on("some_other_tool")
    item, tc, _ = _approved(x22)
    x22.on("*")  # the deployment now says the proposer's mandate is the basis
    r = x22.execute(item, tc)
    assert r.status_code == 409 and r.json()["detail"] == ALTERED, r.text
    assert not x22.effects


def test_an_unreadable_revocation_store_fails_closed(x22, monkeypatch):
    x22.on("*")
    item, tc, _ = _approved(x22)
    from remora.governance import review_queue

    def boom(self, principal):
        raise RuntimeError("store down")

    monkeypatch.setattr(review_queue.ReviewQueue, "is_revoked", boom)
    r = x22.execute(item, tc)
    assert r.status_code == 503 and r.json()["detail"] == "revocation_store_unavailable", r.text
    assert not x22.effects


def test_the_token_path_stops_a_revoked_proposer_when_declared(x22):
    x22.on("*")
    tc = x22.new_call()
    token = x22.accepted_token(tc)
    assert token
    assert x22.revoke("operator").status_code == 200
    r = x22.redeem(token, tc)
    assert r.status_code == 409 and not x22.effects, r.text


def test_the_token_path_refuses_a_revoked_redeemer_when_off_F011(x22):
    tc = x22.new_call()
    token = x22.accepted_token(tc)
    assert token
    assert x22.revoke("operator").status_code == 200
    r = x22.redeem(token, tc)
    assert r.status_code == 409 and r.json()["detail"] == "principal_revoked", r.text
    assert not x22.effects


def test_a_hard_guard_still_wins_whatever_the_dependencies_say(x22):
    x22.on("*")
    x22.sig["sig"] = {"adversarial_detected": True}
    tc = x22.new_call()
    body = x22.assess(tc)
    assert body["decision"] == "escalate"
    assert x22.approve(body["review_item_id"]).status_code == 409
