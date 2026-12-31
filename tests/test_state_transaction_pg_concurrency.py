# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Two tenants on one PostgreSQL database do not get in each other's way.

Review state is locked per tenant row, so transactions of two tenants have
nothing to wait for. Every one of them ran ``CREATE INDEX IF NOT EXISTS`` on
the shared projection table, which takes a SHARE lock on the table even when
the index exists: two tenants committing at once each held it, each needed
ROW EXCLUSIVE to write, and PostgreSQL aborted one as deadlocked.

Every test needs ``REMORA_PG_DSN`` and carries "postgres" in its name, so the
``postgres-contract`` CI job selects it and fails on a skip.
"""
from __future__ import annotations

import contextvars
import os
import threading
import uuid

import pytest

psycopg = pytest.importorskip("psycopg")
conninfo = pytest.importorskip("psycopg.conninfo")

from remora.governance.review_queue import ReviewQueue  # noqa: E402
from remora.persistence import execution_state  # noqa: E402

BASE_DSN = os.environ.get("REMORA_PG_DSN", "")
pytestmark = pytest.mark.skipif(not BASE_DSN, reason="REMORA_PG_DSN not set")


@pytest.fixture()
def dsn():
    """A schema of its own. A lock wait past 3 s is an error, never a hang."""
    schema = f"state_pg_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(BASE_DSN, autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    try:
        yield conninfo.make_conninfo(
            BASE_DSN, options=f"-c search_path={schema} -c lock_timeout=3000")
    finally:
        with psycopg.connect(BASE_DSN, autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")


_CONN: contextvars.ContextVar = contextvars.ContextVar("test_state_conn", default=None)


def _state(dsn, tenant, queue=None, item_tenant=None):
    return execution_state.transaction_state(
        tenant, queue=queue or ReviewQueue(),
        item_tenant={} if item_tenant is None else item_tenant,
        active_tx_connection=_CONN, dsn=dsn, db_path="")


def test_postgres_a_state_transaction_does_not_wait_for_another_tenants(dsn) -> None:
    with _state(dsn, "acme"):
        pass
    with psycopg.connect(dsn) as other:
        # beta, in the middle of its own commit: rows written, not committed.
        other.execute("DELETE FROM review_items_projection WHERE tenant_id = 'beta'")
        with _state(dsn, "acme"):
            pass


def test_postgres_two_tenants_committing_together_never_deadlock(dsn) -> None:
    with _state(dsn, "warm-up"):
        pass
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def work(tenant: str) -> None:
        try:
            for _ in range(40):
                barrier.wait(30)
                with _state(dsn, tenant):
                    pass
        except BaseException as exc:
            errors.append(exc)
            barrier.abort()

    threads = [threading.Thread(target=work, args=(t,)) for t in ("acme", "beta")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    real = [e for e in errors if not isinstance(e, threading.BrokenBarrierError)]
    assert real == []


def test_postgres_a_state_transaction_runs_no_ddl(dsn, monkeypatch) -> None:
    with _state(dsn, "acme"):
        pass
    seen: list[str] = []
    real = psycopg.Connection.execute

    def spy(self, query, *args, **kwargs):
        seen.append(str(query).split(None, 1)[0].upper())
        return real(self, query, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "execute", spy)
    with _state(dsn, "acme"):
        pass
    assert seen
    assert not {"CREATE", "ALTER", "DROP"} & set(seen)


def test_postgres_the_projection_and_its_indexes_exist_after_first_use(dsn) -> None:
    with _state(dsn, "acme"):
        pass
    with psycopg.connect(dsn) as conn:
        names = {r[0] for r in conn.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema() "
            "AND tablename = 'review_items_projection'")}
    assert {"idx_review_proj_tenant", "idx_review_proj_status",
            "idx_review_proj_proposal", "idx_review_proj_updated"} <= names


def test_postgres_revoking_twice_leaves_the_callers_transaction_usable(dsn) -> None:
    """The duplicate row used to abort the transaction the audit event joins."""
    from remora.governance import audit_outbox
    from remora.governance.revocation_store import DurableRevocationStore

    store = DurableRevocationStore(dsn=dsn, connection_provider=_CONN.get)
    for reason in ("left the company", "credential leaked"):
        with _state(dsn, "acme"):
            store.revoke("alice", tenant_id="acme", reason=reason)
            audit_outbox.enqueue(_CONN.get(), tenant="acme", key=reason,
                                 payload={"event": "principal_revoked", "reason": reason})
    assert store.is_revoked("alice", tenant_id="acme")
    with psycopg.connect(dsn) as conn:
        reasons = [p["reason"] for _, _, p in audit_outbox.pending(conn, tenant="acme")]
        kept = conn.execute("SELECT reason FROM principal_revocations").fetchall()
    assert reasons == ["left the company", "credential leaked"]
    assert kept == [("left the company",)], "the first reason is not overwritten"


def test_postgres_waiting_transactions_succeed_under_a_stricter_default(dsn) -> None:
    """Where the database defaults to REPEATABLE READ, a transaction that
    waited for the tenant's row was aborted instead of served: no wrong
    result, but refused calls, and a lost record when the tool had run."""
    from remora.governance.tenant_chain import PostgresTenantChain

    options = conninfo.conninfo_to_dict(dsn)["options"]
    strict = conninfo.make_conninfo(
        dsn, options=options + " -c default_transaction_isolation=repeatable\\ read")
    chain = PostgresTenantChain(strict)
    chain.append("acme", {"event": "first"})
    with _state(strict, "acme"):
        pass
    errors: list[BaseException] = []
    barrier = threading.Barrier(4)

    def work(i: int) -> None:
        for n in range(8):
            barrier.wait(30)
            for step in (lambda: chain.append("acme", {"event": f"{i}.{n}"}),
                         lambda: chain.append_once("acme", f"key-{n}", {"event": f"once-{n}"})):
                try:
                    step()
                except BaseException as exc:
                    errors.append(exc)
            try:
                with _state(strict, "acme"):
                    pass
            except BaseException as exc:
                errors.append(exc)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert errors == []
    assert len(chain.entries("acme")) == 1 + 4 * 8 + 8
    assert chain.verify("acme")[0] is True


def test_postgres_a_tenants_first_signed_events_write_one_transition(dsn, monkeypatch) -> None:
    """Two first appends at once each found no v2 entry before either held the
    head row, and each wrote the transition record. The chain then failed
    verification for good."""
    from remora.governance.tenant_chain import PostgresTenantChain

    monkeypatch.setenv("REMORA_AUDIT_SIGNING_KEY", "k" * 40)
    monkeypatch.setenv("REMORA_SIGNATURE_FORMAT", "v2")
    chain = PostgresTenantChain(dsn)
    for n in range(5):
        tenant, barrier = f"tenant-{n}", threading.Barrier(4)

        def first(i: int, tenant: str = tenant, barrier: threading.Barrier = barrier) -> None:
            barrier.wait(30)
            chain.append(tenant, {"event": f"e{i}"})

        threads = [threading.Thread(target=first, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        assert chain.verify(tenant) == (True, [])
        assert len(chain.entries(tenant)) == 5
