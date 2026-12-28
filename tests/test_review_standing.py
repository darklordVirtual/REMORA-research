# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Standing among holders of the ``review`` capability.

Until 2026-12-21 every role that held ``review`` was equal on the execution
surface. A plain ``reviewer`` revoked both admins and the operator of a
tenant, and lifted a stop an admin had set, with one credential.

Now:

- ``admin`` stands above ``senior_authority``, which stands above every other
  role that holds ``review``. A role without ``review`` has no standing.
- ``/revoke-principal`` refuses a target that outranks the caller
  (403 ``revocation_outranked``). Equals may revoke each other.
- ``/stop`` stays open to every review holder. ``/resume`` refuses a caller
  below the standing the stop is held at (403 ``stop_outranked``).

The target's standing comes from the token table, never from the request.
"""
from __future__ import annotations

import hashlib

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from remora.governance.authority_epochs import EXECUTION_STOP_SUBJECT  # noqa: E402
from remora.governance.tenant_chain import TenantAuditChain  # noqa: E402

NO_ACTOR = "bearer-without-an-actor-id"
NO_ACTOR_PRINCIPAL = "cred-" + hashlib.sha256(NO_ACTOR.encode("utf-8")).hexdigest()[:12]

#: bearer -> (tenant, role, actor id or "")
_CREDENTIALS = {
    "b-rev-1": ("acme", "reviewer", "rev-1"),
    "b-rev-2": ("acme", "reviewer", "rev-2"),
    "b-soc-1": ("acme", "soc_analyst", "soc-1"),
    "b-sen-1": ("acme", "senior_authority", "sen-1"),
    "b-sen-2": ("acme", "senior_authority", "sen-2"),
    "b-adm-1": ("acme", "admin", "adm-1"),
    "b-adm-2": ("acme", "admin", "adm-2"),
    "b-op-1": ("acme", "operator", "op-1"),
    "b-view-1": ("acme", "viewer", "view-1"),
    # One person, two credentials: the higher one is their standing.
    "b-dual-low": ("acme", "reviewer", "dual-1"),
    "b-dual-high": ("acme", "admin", "dual-1"),
    NO_ACTOR: ("acme", "admin", ""),
    # Another tenant's admin shares a name with an acme reviewer.
    "b-other-adm": ("other", "admin", "rev-2"),
}


@pytest.fixture()
def api(monkeypatch, tmp_path):
    monkeypatch.setenv("REMORA_ENV", "development")
    monkeypatch.setenv("REMORA_PDP_SIGNING_KEY", "standing-key")
    monkeypatch.setenv("REMORA_TOOL_REGISTRY_MODULE", "servers.tool_registry_research")
    monkeypatch.setenv("REMORA_EXECUTION_ARTIFACT_DIR", str(tmp_path / "art"))
    monkeypatch.setenv("REMORA_CHAIN_DB", str(tmp_path / "state.db"))
    monkeypatch.setenv("REMORA_EXECUTION_RATE_LIMIT_PER_MIN", "0")
    for name in ("REMORA_SEMANTIC_BUNDLE_MODULE", "REMORA_PG_DSN", "REMORA_STATE_ENDPOINT",
                 "REMORA_WS1_ADMISSION", "REMORA_FLOW_CONTROL", "REMORA_API_BEARER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    import servers.api as api_mod
    import servers.execution_api as exec_mod

    monkeypatch.setattr(api_mod, "_TOKEN_TABLE",
                        {b: (t, r) for b, (t, r, _) in _CREDENTIALS.items()})
    monkeypatch.setattr(api_mod, "_TOKEN_ACTOR_IDS",
                        {b: a for b, (_, _, a) in _CREDENTIALS.items() if a})
    exec_mod._QUEUES.clear()
    exec_mod._ITEM_TENANT.clear()
    exec_mod._CHAIN = TenantAuditChain()
    monkeypatch.setattr(exec_mod, "_STOP_EPOCHS", None)
    exec_mod._reset_semantic_bundle()
    exec_mod._reset_tool_dispatcher()
    exec_mod._reset_outbox()
    yield TestClient(api_mod.app)
    monkeypatch.undo()
    exec_mod._reset_tool_dispatcher()
    exec_mod._reset_outbox()


def _mods():
    import servers.api as api_mod
    import servers.execution_api as exec_mod

    return api_mod, exec_mod


def _as(bearer: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {bearer}"}


def _revoke(api, bearer: str, principal: str):
    return api.post("/v1/execution/revoke-principal",
                    json={"principal": principal, "reason": "standing"}, headers=_as(bearer))


def _is_revoked(principal: str, tenant: str = "acme") -> bool:
    with _mods()[1].db_transaction_state(tenant) as q:
        return bool(q.is_revoked(principal))


def _events(*names: str) -> list[dict]:
    return [e.payload for e in _mods()[1]._CHAIN.entries("acme")
            if e.payload.get("event") in names]


def _stop(api, bearer: str):
    return api.post("/v1/execution/stop", json={"reason": "standing"}, headers=_as(bearer))


def _resume(api, bearer: str):
    return api.post("/v1/execution/resume", json={"reason": "standing"}, headers=_as(bearer))


def _stopped(api) -> bool:
    r = api.get("/v1/execution/stop", headers=_as("b-view-1"))
    assert r.status_code == 200, r.text
    return bool(r.json()["stopped"])


# The order itself ----------------------------------------------------------
@pytest.mark.parametrize(("role", "standing"), [
    ("admin", 3), ("senior_authority", 2), ("reviewer", 1), ("domain_expert", 1),
    ("soc_analyst", 1), ("legal_counsel", 1),
    ("operator", 0), ("viewer", 0), ("effect_verifier", 0), ("evidence_verifier", 0),
    ("no-such-role", 0), ("", 0), ("ADMIN ", 3),
])
def test_standing_of_each_role(api, role, standing) -> None:
    assert _mods()[0]._review_standing(role) == standing


def test_a_role_that_cannot_review_has_no_standing_whatever_its_name(api, monkeypatch) -> None:
    """Standing follows the capability, so a tenant map that takes ``review``
    from admin takes its standing too."""
    api_mod = _mods()[0]
    monkeypatch.setattr(api_mod, "_role_permissions_map",
                        lambda: {"admin": {"read"}, "auditor": {"review", "read"}})
    assert api_mod._review_standing("admin") == 0
    assert api_mod._review_standing("auditor") == 1


def test_every_named_standing_belongs_to_a_role_that_exists(api) -> None:
    api_mod = _mods()[0]
    assert set(api_mod._REVIEW_STANDING) <= set(api_mod._BUILTIN_ROLE_PERMISSIONS)
    assert max(api_mod._REVIEW_STANDING.values()) == api_mod._MAX_REVIEW_STANDING
    assert min(api_mod._REVIEW_STANDING.values()) > 1


@pytest.mark.parametrize(("tenant", "principal", "standing"), [
    ("acme", "adm-1", 3), ("acme", "sen-1", 2), ("acme", "rev-1", 1), ("acme", "soc-1", 1),
    ("acme", "op-1", 0), ("acme", "view-1", 0),
    ("acme", "dual-1", 3),                 # highest of two credentials
    ("acme", NO_ACTOR_PRINCIPAL, 3),       # named by credential fingerprint
    ("acme", "agent-nobody-provisioned", 0),
    ("acme", "", 0),
    ("acme", "rev-2", 1),                  # the other tenant's admin of that name does not count
    ("other", "rev-2", 3),
    ("other", "adm-1", 0),
])
def test_standing_of_a_principal_is_read_from_the_token_table(
        api, tenant, principal, standing) -> None:
    assert _mods()[0]._principal_review_standing(tenant, principal) == standing


# Revocation ----------------------------------------------------------------
@pytest.mark.parametrize(("bearer", "target"), [
    ("b-rev-1", "adm-1"), ("b-rev-1", "sen-1"), ("b-soc-1", "adm-1"),
    ("b-sen-1", "adm-1"), ("b-rev-1", "dual-1"), ("b-sen-1", NO_ACTOR_PRINCIPAL),
])
def test_a_principal_is_not_revoked_from_below(api, bearer, target) -> None:
    r = _revoke(api, bearer, target)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == "revocation_outranked"
    assert _is_revoked(target) is False
    assert _events("principal_revoked") == []


@pytest.mark.parametrize(("bearer", "target"), [
    ("b-rev-1", "rev-2"), ("b-rev-1", "soc-1"),       # equals
    ("b-sen-1", "sen-2"), ("b-adm-1", "adm-2"),       # equals
    ("b-sen-1", "rev-1"), ("b-adm-1", "sen-1"), ("b-adm-1", "rev-1"),   # from above
    ("b-rev-1", "op-1"), ("b-rev-1", "view-1"),       # no standing
    ("b-rev-1", "agent-nobody-provisioned"),
])
def test_an_equal_or_a_superior_revokes(api, bearer, target) -> None:
    r = _revoke(api, bearer, target)
    assert r.status_code == 200, r.text
    assert _is_revoked(target) is True


def test_the_reviewer_of_the_finding_no_longer_takes_out_the_tenant(api) -> None:
    """One reviewer credential revoked both admins and the operator."""
    for target in ("adm-1", "adm-2"):
        assert _revoke(api, "b-rev-1", target).status_code == 403
    assert _is_revoked("adm-1") is False and _is_revoked("adm-2") is False
    # The admins can still act, including on that reviewer.
    assert _revoke(api, "b-adm-1", "rev-1").status_code == 200
    assert _revoke(api, "b-rev-1", "op-1").json()["detail"] == "principal_revoked"


def test_another_tenants_admin_of_the_same_name_gives_no_protection(api) -> None:
    assert _revoke(api, "b-rev-1", "rev-2").status_code == 200


def test_standing_is_not_taken_from_a_header(api) -> None:
    r = api.post("/v1/execution/revoke-principal",
                 json={"principal": "adm-1", "reason": "standing"},
                 headers={**_as("b-rev-1"), "X-Remora-Role": "admin"})
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == "revocation_outranked"


def test_a_role_without_review_is_refused_before_standing_is_read(api) -> None:
    r = _revoke(api, "b-op-1", "rev-1")
    assert r.status_code == 403, r.text
    assert r.json()["detail"] != "revocation_outranked"
    assert _is_revoked("rev-1") is False


# The stop switch -----------------------------------------------------------
def test_every_review_holder_can_stop(api) -> None:
    for bearer, standing in (("b-rev-1", 1), ("b-sen-1", 2), ("b-adm-1", 3)):
        r = _stop(api, bearer)
        assert r.status_code == 200, r.text
        assert r.json()["stopped"] is True
        assert r.json()["held_at_standing"] >= standing
        assert _resume(api, "b-adm-2").status_code == 200


def test_a_stop_is_lifted_by_an_equal(api) -> None:
    assert _stop(api, "b-rev-1").json()["held_at_standing"] == 1
    r = _resume(api, "b-rev-2")
    assert r.status_code == 200, r.text
    assert r.json() == {"stopped": False, "epoch": r.json()["epoch"],
                        "stopped_by": "rev-2", "held_at_standing": 0}
    assert _stopped(api) is False


@pytest.mark.parametrize("bearer", ["b-rev-1", "b-soc-1", "b-sen-1"])
def test_an_admins_stop_is_not_lifted_from_below(api, bearer) -> None:
    assert _stop(api, "b-adm-1").json()["held_at_standing"] == 3
    r = _resume(api, bearer)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == "stop_outranked"
    assert _stopped(api) is True
    assert _events("execution_resumed") == []
    assert _resume(api, "b-adm-2").status_code == 200
    assert _stopped(api) is False


def test_a_senior_authoritys_stop_is_lifted_by_a_senior_or_an_admin_only(api) -> None:
    for lifter in ("b-sen-2", "b-adm-1"):
        assert _stop(api, "b-sen-1").json()["held_at_standing"] == 2
        assert _resume(api, "b-rev-1").json()["detail"] == "stop_outranked"
        assert _resume(api, lifter).status_code == 200
        assert _stopped(api) is False


def test_a_lower_stop_on_top_does_not_lower_the_hold(api) -> None:
    """Otherwise a reviewer would stop again and then lift their own stop."""
    _stop(api, "b-adm-1")
    r = _stop(api, "b-rev-1")
    assert r.status_code == 200, r.text
    assert r.json()["held_at_standing"] == 3
    assert _resume(api, "b-rev-1").json()["detail"] == "stop_outranked"
    assert _stopped(api) is True


def test_a_higher_stop_on_top_raises_the_hold(api) -> None:
    assert _stop(api, "b-rev-1").json()["held_at_standing"] == 1
    assert _stop(api, "b-adm-1").json()["held_at_standing"] == 3
    assert _resume(api, "b-rev-2").json()["detail"] == "stop_outranked"


def test_a_lift_clears_the_hold_for_the_next_stop(api) -> None:
    _stop(api, "b-adm-1")
    assert _resume(api, "b-adm-1").status_code == 200
    _stop(api, "b-rev-1")
    assert _resume(api, "b-rev-2").status_code == 200
    assert _stopped(api) is False


def test_a_refused_lift_moves_no_epoch(api) -> None:
    epoch = _stop(api, "b-adm-1").json()["epoch"]
    assert _resume(api, "b-rev-1").status_code == 403
    r = api.get("/v1/execution/stop", headers=_as("b-view-1")).json()
    assert r == {"stopped": True, "epoch": epoch}


def test_the_hold_is_durable_not_process_state(api, monkeypatch) -> None:
    _stop(api, "b-adm-1")
    monkeypatch.setattr(_mods()[1], "_STOP_EPOCHS", None)    # a fresh store on the same file
    assert _resume(api, "b-rev-1").json()["detail"] == "stop_outranked"


def test_a_stop_that_carries_no_hold_is_lifted_as_before(api) -> None:
    """A stop written before holds existed must not become unliftable."""
    exec_mod = _mods()[1]
    api.get("/v1/execution/stop", headers=_as("b-view-1"))      # builds the store
    exec_mod._stop_epochs().advance(EXECUTION_STOP_SUBJECT, tenant_id="acme", revoked=True)
    assert _stopped(api) is True
    assert _resume(api, "b-rev-1").status_code == 200
    assert _stopped(api) is False


def test_the_chain_records_who_moved_the_stop_and_at_what_standing(api) -> None:
    _stop(api, "b-adm-1")
    _resume(api, "b-rev-1")          # refused: leaves no event
    _resume(api, "b-adm-2")
    stopped, resumed = _events("execution_stopped", "execution_resumed")
    assert (stopped["stopped_by"], stopped["role"], stopped["standing"],
            stopped["held_at_standing"]) == ("adm-1", "admin", 3, 3)
    assert (resumed["stopped_by"], resumed["role"], resumed["standing"],
            resumed["held_at_standing"]) == ("adm-2", "admin", 3, 0)


def test_one_tenants_hold_does_not_bind_another(api) -> None:
    _stop(api, "b-adm-1")
    r = _stop(api, "b-other-adm")
    assert r.status_code == 200, r.text
    assert _resume(api, "b-other-adm").status_code == 200
    assert _stopped(api) is True


def test_a_revoked_admin_cannot_lift_their_own_stop(api) -> None:
    """Standing does not outlive revocation."""
    _stop(api, "b-adm-1")
    assert _revoke(api, "b-adm-2", "adm-1").status_code == 200
    r = _resume(api, "b-adm-1")
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "principal_revoked"
    assert _stopped(api) is True
