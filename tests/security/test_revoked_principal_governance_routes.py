# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A revoked principal is refused on the governance routes as well.

``/v1/execution/*`` read revocation before it acted. ``/v1/assess``,
``/v1/rerun``, ``/v1/review``, ``/v1/evidence`` and ``/v1/follow-up`` did not,
so a revoked credential could still record reviews, evidence and follow-ups in
its own name and have actions assessed.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from tests.security.test_server_startup_and_ingress import api  # noqa: E402,F401

_ID = "a-request-nobody-made"
_ROUTES = {
    "/v1/assess": {"question": "Restart the staging worker?"},
    "/v1/rerun": {"request_id": _ID},
    "/v1/review": {"request_id": _ID, "reviewer_id": "carol", "decision": "approved",
                   "reason": "looks fine"},
    "/v1/evidence": {"request_id": _ID, "evidence_type": "log", "payload": {}},
    "/v1/follow-up": {"request_id": _ID, "follow_up_type": "override_request", "payload": {}},
}


def _revoke(principal: str, tenant: str = "acme") -> None:
    from servers import execution_api
    with execution_api.db_transaction_state(tenant) as queue:
        queue.revoke_principal(principal, reason="compromised")


@pytest.fixture()
def carol(api, monkeypatch):  # noqa: F811
    """A call by an admin, and the list of engine starts it caused."""
    ran: list[str] = []

    def engine():
        ran.append("engine")
        raise RuntimeError("the engine is not under test")

    monkeypatch.setattr(api, "_make_engine", engine)
    client = TestClient(api.app, raise_server_exceptions=False)

    def post(path: str):
        return client.post(path, json=_ROUTES[path], headers={"X-Test-Caller": "admin"})

    return post, ran


@pytest.mark.parametrize("path", sorted(_ROUTES))
def test_a_revoked_principal_is_refused_before_anything_runs(carol, path):
    post, ran = carol
    _revoke("carol")
    answer = post(path)
    assert (answer.status_code, answer.json()["detail"]) == (409, "principal_revoked")
    assert ran == []


@pytest.mark.parametrize("path", sorted(_ROUTES))
def test_a_revocation_of_someone_else_changes_nothing(carol, path):
    post, _ran = carol
    _revoke("alice")
    _revoke("carol", tenant="beta")
    answer = post(path)
    assert "revo" not in answer.text
    assert answer.status_code == (500 if path == "/v1/assess" else 404), answer.text


@pytest.mark.parametrize("path", sorted(_ROUTES))
def test_a_store_that_cannot_answer_refuses(carol, monkeypatch, path):
    from remora.governance.revocation_store import DurableRevocationStore
    post, ran = carol

    def down(self, principal, *, tenant_id):
        raise RuntimeError("store down")

    monkeypatch.setattr(DurableRevocationStore, "is_revoked", down)
    answer = post(path)
    assert (answer.status_code, answer.json()["detail"]) == (503, "revocation_store_unavailable")
    assert ran == []


def test_a_stored_answer_is_not_given_to_a_revoked_principal(carol, monkeypatch):
    """The idempotent replay comes after the check, as on the execution route."""
    import servers.api as api_mod
    post, _ran = carol
    monkeypatch.setitem(_ROUTES, "/v1/assess", {
        **_ROUTES["/v1/assess"], "idempotency_key": "key-0001"})
    monkeypatch.setattr(api_mod, "_assess_idempotency_claim",
                        lambda *a: pytest.fail("the stored answer was read"))
    _revoke("carol")
    assert post("/v1/assess").status_code == 409
