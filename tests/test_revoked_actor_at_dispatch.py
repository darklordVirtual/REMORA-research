# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A lease does not outlive the authority of the principal it was issued for.

Revocation was read on the routes that mint, so a lease issued before the
actor was revoked still ran at ``/v1/execution/dispatch-leased`` until it
expired. The governed dispatcher now reads revocation next to the stop switch:
before the nonce, so a refusal spends nothing, and a store that cannot answer
refuses. An executor that does not share the authority's store cannot know,
and is not made to refuse.
"""
from __future__ import annotations

from remora.enforcement.lease import GovernedToolDispatcher
from remora.governance.revocation_store import DurableRevocationStore
from tests.test_execution_stop import _dispatch, _lease, _resume, _stop, rig  # noqa: F401


def test_a_lease_whose_actor_was_revoked_does_not_run(rig):  # noqa: F811
    lease = _lease(rig)
    rig.exec_mod._queue("acme").revoke_principal(lease.actor_identity, reason="compromised")
    body = _dispatch(rig, lease)
    assert body["executed"] is False
    assert body["refusal_reason"] == "principal_revoked"
    assert rig.registry.CALLS == []


def test_revoking_someone_else_or_in_another_tenant_changes_nothing(rig):  # noqa: F811
    lease = _lease(rig)
    rig.exec_mod._queue("acme").revoke_principal("somebody-else", reason="x")
    rig.exec_mod._queue("beta").revoke_principal(lease.actor_identity, reason="x")
    assert _dispatch(rig, lease)["executed"] is True


def test_an_unreadable_revocation_store_refuses_and_spends_nothing(rig):  # noqa: F811
    lease = _lease(rig)

    def down(self, principal, *, tenant_id):
        raise RuntimeError("store down")

    with rig.monkeypatch.context() as outage:
        outage.setattr(DurableRevocationStore, "is_revoked", down)
        body = _dispatch(rig, lease)
        assert body["executed"] is False
        assert body["refusal_reason"] == "revocation_store_unavailable"
        assert rig.registry.CALLS == []
    # The nonce was not spent on the refusal: the same lease runs now, once.
    assert _dispatch(rig, lease)["executed"] is True
    assert _dispatch(rig, lease)["refusal_reason"] == "nonce_already_consumed"


def test_the_revocation_outlives_a_stop_and_its_resume(rig):  # noqa: F811
    """The case that ran: refused while stopped, actor revoked, then resumed."""
    lease = _lease(rig)
    _stop(rig, "incident")
    assert _dispatch(rig, lease)["refusal_reason"] == "execution_stopped"
    r = rig.client.post("/v1/execution/revoke-principal",
                        json={"principal": lease.actor_identity, "reason": "compromised"})
    assert r.status_code == 200, r.text
    _resume(rig)
    assert _dispatch(rig, lease)["refusal_reason"] == "principal_revoked"
    assert rig.registry.CALLS == []


def test_a_dispatcher_with_no_source_makes_no_claim():
    dispatcher = GovernedToolDispatcher(expected_policy_bundle_hash="b")
    assert dispatcher._revocation_refusal("acme", "alice") is None
