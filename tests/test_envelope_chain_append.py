# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Reading the chain head, sealing onto it and inserting is one step.

Each ``/v1/assess`` and ``/v1/rerun`` seals its envelope onto the tenant's
latest one. The head was read in one store operation and the record inserted
in another, so two requests at the same time sealed onto the same head and the
chain verified as broken, with nobody having touched it.
"""
from __future__ import annotations

import importlib
import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from remora.adapters.storage.control_plane import (
    InMemoryControlPlaneStore,
    PostgresControlPlaneStore,
    SQLiteControlPlaneStore,
    verify_audit_record_chain,
)


_DURABLE = ["sqlite", "sqlite-two-processes", "postgres",
            "postgres-repeatable-read", "postgres-serializable"]


@pytest.fixture(params=["memory", *_DURABLE])
def stores(request, tmp_path):
    """The store as each worker sees it: one object, or one per process."""
    if request.param == "memory":
        store = InMemoryControlPlaneStore()
        return [store, store]
    if request.param.startswith("postgres"):
        dsn = os.environ.get("REMORA_PG_DSN", "").strip()
        if not dsn:
            pytest.skip("REMORA_PG_DSN not set")
        level = request.param.partition("-")[2].replace("-", r"\ ")
        if level:  # what a server or a role can have as its default
            from psycopg2.extensions import make_dsn

            dsn = make_dsn(dsn, options=f"-c default_transaction_isolation={level}")
        return [PostgresControlPlaneStore(dsn), PostgresControlPlaneStore(dsn)]
    path = str(tmp_path / "cp.db")
    if request.param == "sqlite":
        store = SQLiteControlPlaneStore(db_path=path)
        return [store, store]
    return [SQLiteControlPlaneStore(db_path=path), SQLiteControlPlaneStore(db_path=path)]


def _append(store, tenant: str, name: str) -> None:
    with store.chain_append(tenant_id=tenant):
        head = store.get_latest_audit_record_for_tenant(tenant_id=tenant)
        previous = head["envelope_audit_hash"] if head else None
        time.sleep(0.002)  # room for another append to read the same head
        store.save_decision(
            request_id=name, tenant_id=tenant, envelope={"name": name},
            audit_record={"request_id": name, "tenant_id": tenant,
                          "envelope_audit_hash": f"hash-of-{name}",
                          "envelope_previous_hash": previous})


def test_concurrent_appends_form_one_chain(stores):
    tenants = [f"a-{uuid.uuid4().hex}", f"b-{uuid.uuid4().hex}"]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: _append(stores[i % 2], tenants[i // 2 % 2], f"r{i}"), range(48)))
    for tenant in tenants:
        records = stores[0].list_audit_records_for_tenant(tenant_id=tenant)
        assert len(records) == 24
        valid, breaks = verify_audit_record_chain(records)
        assert valid, breaks


def test_a_failed_append_writes_nothing_and_frees_the_chain(stores):
    tenant = f"t-{uuid.uuid4().hex}"
    _append(stores[0], tenant, "first")
    with pytest.raises(RuntimeError, match="sealing failed"):
        with stores[0].chain_append(tenant_id=tenant):
            raise RuntimeError("sealing failed")
    # From another worker: the lock is gone.
    worker = threading.Thread(target=_append, args=(stores[1], tenant, "second"), daemon=True)
    worker.start()
    worker.join(20)
    assert not worker.is_alive()
    assert [r["request_id"] for r in
            stores[0].list_audit_records_for_tenant(tenant_id=tenant)] == ["first", "second"]


# Not the in-memory store: it keeps no transaction, and is no audit store.
@pytest.mark.parametrize("stores", _DURABLE, indirect=True)
def test_a_durable_append_that_fails_after_the_insert_is_rolled_back(stores):
    tenant = f"t-{uuid.uuid4().hex}"
    with pytest.raises(RuntimeError):
        with stores[0].chain_append(tenant_id=tenant):
            stores[0].save_decision(request_id="r", tenant_id=tenant, envelope={},
                                    audit_record={"tenant_id": tenant})
            raise RuntimeError("after the insert")
    assert stores[0].list_audit_records_for_tenant(tenant_id=tenant) == []
    # A plain write outside a chain append still commits on its own.
    stores[0].save_decision(request_id="r", tenant_id=tenant, envelope={},
                            audit_record={"tenant_id": tenant})
    assert len(stores[1].list_audit_records_for_tenant(tenant_id=tenant)) == 1


# ---------------------------------------------------------------------------
# Through the API
# ---------------------------------------------------------------------------

_HEADERS = {"Authorization": "Bearer op"}


@pytest.fixture()
def api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    monkeypatch.setenv("REMORA_ENV", "development")
    monkeypatch.setenv("REMORA_API_TOKENS", json.dumps(
        {"op": {"tenant": "acme", "role": "operator"}}))
    monkeypatch.setenv("REMORA_CONTROL_PLANE_DB", str(tmp_path / "cp.db"))
    monkeypatch.setenv("REMORA_ENVELOPE_SIGNING_KEY", "ab" * 32)
    monkeypatch.setenv("REMORA_ASSESS_RATE_LIMIT_PER_MIN", "0")
    monkeypatch.setenv("REMORA_ORACLE_BACKEND", "mock")
    for name in ("REMORA_CONTROL_PLANE_DSN", "REMORA_PG_DSN", "REMORA_CHAIN_DB"):
        monkeypatch.delenv(name, raising=False)
    import servers.api as module

    yield importlib.reload(module)
    monkeypatch.undo()
    importlib.reload(module)


def _slow_head(api, monkeypatch, concurrent: int):
    """Hold every reader of the head until the others have read it too, or the
    store has made them wait. Widens the race so that the test does not rest on
    timing; it cannot make a correct append fail."""
    barrier = threading.Barrier(concurrent)
    original = api._CONTROL_PLANE_STORE.get_latest_audit_record_for_tenant

    def read(*, tenant_id):
        head = original(tenant_id=tenant_id)
        try:
            barrier.wait(0.3)
        except threading.BrokenBarrierError:
            pass
        return head

    monkeypatch.setattr(api._CONTROL_PLANE_STORE, "get_latest_audit_record_for_tenant", read)


@pytest.mark.parametrize("route", ["assess", "rerun"])
def test_concurrent_requests_leave_a_chain_that_verifies(api, monkeypatch, route):
    from fastapi.testclient import TestClient

    client = TestClient(api.app)
    first = client.post("/v1/assess", json={"question": "Close it?", "risk_tier": "low"},
                        headers=_HEADERS)
    assert first.status_code == 200, first.text
    request_id = first.json()["request_id"]
    _slow_head(api, monkeypatch, 4)

    def call(i: int) -> int:
        if route == "assess":
            return client.post("/v1/assess", json={"question": f"Close {i}?", "risk_tier": "low"},
                               headers=_HEADERS).status_code
        return client.post("/v1/rerun", json={"request_id": request_id},
                           headers=_HEADERS).status_code

    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(call, range(4))) == [200] * 4
    for mode in ("links", "recompute"):
        verified = client.get(f"/v1/audit/chain/verify?mode={mode}", headers=_HEADERS).json()
        assert verified["records_checked"] == 5
        assert verified["chain_valid"] is True, verified["breaks"]


def test_the_engine_does_not_run_inside_the_chain_append(api, monkeypatch):
    """An oracle call can take seconds; it must not hold up the tenant's chain."""
    from contextlib import contextmanager

    from fastapi.testclient import TestClient

    inside: list[bool] = []
    held = threading.local()
    store, append, make = api._CONTROL_PLANE_STORE, api._CONTROL_PLANE_STORE.chain_append, api._make_engine

    @contextmanager
    def tracked(*, tenant_id):
        with append(tenant_id=tenant_id):
            held.now = True
            try:
                yield
            finally:
                held.now = False

    def engine():
        built = make()
        run = built.run

        def recorded(*args, **kwargs):
            inside.append(getattr(held, "now", False))
            return run(*args, **kwargs)

        monkeypatch.setattr(built, "run", recorded)
        return built

    monkeypatch.setattr(store, "chain_append", tracked)
    monkeypatch.setattr(api, "_make_engine", engine)
    client = TestClient(api.app)
    done = client.post("/v1/assess", json={"question": "Close it?", "risk_tier": "low"},
                       headers=_HEADERS)
    assert client.post("/v1/rerun", json={"request_id": done.json()["request_id"]},
                       headers=_HEADERS).status_code == 200
    assert inside == [False, False]
