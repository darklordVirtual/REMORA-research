# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A committed audit event that cannot reach the chain is not silent.

Security review of 2026-12-21: Postgres JSONB refuses U+0000. A reviewer's
``reason`` containing one was committed to the outbox, failed on every drain,
and held back every later approval and revocation of the tenant, while
``/audit/verify`` answered ``valid: true``. The Postgres half is in
``test_a_nul_reaches_a_postgres_chain`` and needs ``REMORA_TEST_PG_DSN``.
"""
from __future__ import annotations

import os
import sqlite3
import uuid

import pytest

from remora.governance import audit_outbox
from remora.governance.tenant_chain import SQLiteTenantChain, TenantAuditChain


class _JsonbChain(TenantAuditChain):
    """Refuses what Postgres JSONB refuses."""

    def append_once(self, tenant_id, idempotency_key, payload):
        if "\0" in repr(payload).replace("\\x00", "\0"):
            raise ValueError("unsupported Unicode escape sequence")
        return super().append_once(tenant_id, idempotency_key, payload)


def _enqueue(path, *events: tuple[str, dict]) -> None:
    conn = sqlite3.connect(path)
    for key, payload in events:
        audit_outbox.enqueue(conn, tenant="acme", key=key, payload=payload)
    conn.commit()
    conn.close()


def test_a_nul_does_not_hold_back_the_events_after_it(tmp_path):
    path = tmp_path / "chain.db"
    _enqueue(path, ("k1", {"event": "rejected", "reason": "no\0", "n": {"a\0": ["\0"]}}),
             ("k2", {"event": "approved"}))
    chain = _JsonbChain()
    with sqlite3.connect(path) as conn:
        assert audit_outbox.drain(conn, chain, tenant="acme") == 2
    first, second = [e.payload for e in chain.entries("acme")]
    # Kept as visible text, not dropped.
    assert first == {"event": "rejected", "reason": "no\\u0000", "n": {"a\\u0000": ["\\u0000"]}}
    assert second == {"event": "approved"}


def test_an_event_without_such_characters_is_projected_unchanged(tmp_path):
    payload = {"event": "approved", "reason": "blåbær ✓", "n": [1, 2.5, None, True]}
    _enqueue(tmp_path / "chain.db", ("k", payload))
    chain = TenantAuditChain()
    with sqlite3.connect(tmp_path / "chain.db") as conn:
        audit_outbox.drain(conn, chain)
    assert [e.payload for e in chain.entries("acme")] == [payload]


@pytest.fixture
def api(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import servers.api as api_mod
    import servers.execution_api as exec_mod

    path = tmp_path / "chain.db"
    monkeypatch.delenv("REMORA_PG_DSN", raising=False)
    monkeypatch.setenv("REMORA_CHAIN_DB", str(path))
    monkeypatch.setattr(exec_mod, "_CHAIN", SQLiteTenantChain(str(path)))
    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", "reviewer"))
    monkeypatch.setattr(api_mod, "_require_tenant_capability", lambda role, tenant, cap: None)
    client = TestClient(api_mod.app)
    return exec_mod, path, lambda: client.get("/v1/execution/audit/verify").json()


def test_verify_projects_what_is_pending(api):
    _exec_mod, path, verify = api
    _enqueue(path, ("k", {"event": "approved"}))
    body = verify()
    assert (body["valid"], body["unprojected_events"], body["records_checked"]) == (True, 0, 1)


def test_verify_is_not_valid_while_an_event_is_stuck(api, monkeypatch, caplog):
    exec_mod, path, verify = api
    exec_mod._CHAIN.append("acme", {"event": "assessed"})
    _enqueue(path, ("k1", {"event": "approved"}), ("k2", {"event": "principal_revoked"}))

    def refuse(*_args):
        raise RuntimeError("store refuses the row")

    monkeypatch.setattr(exec_mod._CHAIN, "append_once", refuse)
    body = verify()
    assert body["valid"] is False
    assert body["unprojected_events"] == 2
    assert body["problems"] == ["audit_projection_pending:2"]
    # The chain itself is intact; it is not the whole history.
    assert body["hash_chain_status"] == "INTACT"
    assert "audit outbox drain failed" in caplog.text


def test_verify_is_not_valid_when_the_outbox_cannot_be_read(api, monkeypatch):
    exec_mod, _path, verify = api

    def broken(*_args, **_kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(exec_mod._audit_outbox, "pending", broken)
    body = verify()
    assert body["valid"] is False
    assert body["unprojected_events"] is None
    assert body["problems"] == ["audit_projection_unverifiable"]


@pytest.mark.skipif(not os.environ.get("REMORA_TEST_PG_DSN"), reason="REMORA_TEST_PG_DSN not set")
def test_a_nul_reaches_a_postgres_chain():
    psycopg = pytest.importorskip("psycopg")
    from remora.governance.tenant_chain import PostgresTenantChain

    dsn = os.environ["REMORA_TEST_PG_DSN"]
    tenant = f"nul-{uuid.uuid4().hex}"
    chain = PostgresTenantChain(dsn)
    with psycopg.connect(dsn) as conn:
        for i, reason in enumerate(["no\0", "ok"]):
            audit_outbox.enqueue(conn, tenant=tenant, key=f"{tenant}|{i}",
                                 payload={"event": "rejected", "reason": reason})
        conn.commit()
        assert audit_outbox.drain(conn, chain, tenant=tenant) == 2
    assert [e.payload["reason"] for e in chain.entries(tenant)] == ["no\\u0000", "ok"]
    assert chain.verify(tenant) == (True, [])
