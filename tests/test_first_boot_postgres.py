# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The first requests on an empty PostgreSQL database, several at once.

``CREATE TABLE IF NOT EXISTS`` is not safe when two transactions create the
same table: both find it missing, and one fails on the catalog's own unique
index. Every store creates its table on first use, so replicas or threads
that started together refused their first calls.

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

BASE_DSN = os.environ.get("REMORA_PG_DSN", "")
pytestmark = pytest.mark.skipif(not BASE_DSN, reason="REMORA_PG_DSN not set")

_CONN: contextvars.ContextVar = contextvars.ContextVar("test_first_boot_conn", default=None)


@pytest.fixture()
def fresh():
    """A maker of empty schemas; every wait is bounded."""
    made: list[str] = []

    def make(options: str = "") -> str:
        schema = f"boot_{uuid.uuid4().hex[:12]}"
        with psycopg.connect(BASE_DSN, autocommit=True) as conn:
            conn.execute(f"CREATE SCHEMA {schema}")
        made.append(schema)
        return conninfo.make_conninfo(
            BASE_DSN, options=f"-c search_path={schema} -c lock_timeout=5000 {options}")

    yield make
    with psycopg.connect(BASE_DSN, autocommit=True) as conn:
        for schema in made:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")


def _epochs(dsn):
    from remora.governance.authority_epochs import AuthorityEpochs
    AuthorityEpochs(dsn=dsn).read(("s",), tenant_id="t")


def _revocations(dsn):
    from remora.governance.revocation_store import DurableRevocationStore
    DurableRevocationStore(dsn=dsn).is_revoked("p", tenant_id="t")


def _nonces(dsn):
    from remora.enforcement.nonce_store import DurableNonceStore
    DurableNonceStore(dsn=dsn).consumed("n", tenant_id="t")


def _gate(dsn):
    from remora.enforcement.gate import EnforcementGate
    EnforcementGate(dsn=dsn)


def _idempotency(dsn):
    from remora.persistence.idempotency import PostgresIdempotencyStore
    PostgresIdempotencyStore(dsn).get("t", "k")


def _loop_safety(dsn):
    from remora.governance.loop_safety import DurableLoopSafetyStore
    DurableLoopSafetyStore(dsn=dsn).append(
        tenant_id="t", context_id="c", task_id="", tool_name="x", signals=())


def _flow(dsn):
    from remora.flow.context import DurableFlowEventStore
    DurableFlowEventStore(dsn=dsn).events(tenant_id="t", context_id="c")


def _chain(dsn):
    from remora.governance.tenant_chain import PostgresTenantChain
    PostgresTenantChain(dsn).entries("t")


def _outbox(dsn):
    from remora.enforcement.outbox import PostgresExecutionOutbox
    PostgresExecutionOutbox(dsn)


def _control_plane(dsn):
    from remora.adapters.storage.control_plane import PostgresControlPlaneStore
    PostgresControlPlaneStore(dsn)


def _limits(dsn):
    from remora.enforcement.cumulative_limits import LimitLedger
    LimitLedger(dsn).charges("op")


def _audit_outbox(dsn):
    from remora.governance import audit_outbox
    with psycopg.connect(dsn) as conn:
        audit_outbox.pending(conn, tenant="t")


def _in_a_state_transaction(dsn):
    """The tables written on the review-state transaction's own connection."""
    from remora.governance import audit_outbox
    from remora.governance.authority_epochs import AuthorityEpochs
    from remora.governance.review_queue import ReviewQueue
    from remora.governance.revocation_store import DurableRevocationStore
    from remora.persistence.execution_state import transaction_state

    tenant = uuid.uuid4().hex
    with transaction_state(tenant, queue=ReviewQueue(), item_tenant={},
                           active_tx_connection=_CONN, dsn=dsn, db_path=""):
        DurableRevocationStore(dsn=dsn, connection_provider=_CONN.get).revoke(
            "p", tenant_id=tenant)
        AuthorityEpochs(dsn=dsn, connection_provider=_CONN.get).advance(
            "s", tenant_id=tenant, revoked=True)
        audit_outbox.enqueue(_CONN.get(), tenant=tenant, key=tenant, payload={})


_STORES = [_epochs, _revocations, _nonces, _gate, _idempotency, _loop_safety, _flow,
           _chain, _outbox, _limits, _audit_outbox, _control_plane,
           _in_a_state_transaction]


@pytest.mark.parametrize("options", ["", "-c default_transaction_isolation=repeatable\\ read"],
                         ids=["read-committed", "repeatable-read"])
@pytest.mark.parametrize("first_use", _STORES, ids=lambda f: f.__name__.strip("_"))
def test_postgres_first_uses_at_once_all_succeed(fresh, first_use, options) -> None:
    errors: list[BaseException] = []
    for _ in range(4):
        dsn, barrier = fresh(options), threading.Barrier(6)

        def boot(dsn: str = dsn, barrier: threading.Barrier = barrier) -> None:
            barrier.wait(30)
            try:
                first_use(dsn)
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=boot) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
    assert errors == []


def test_postgres_a_starting_replica_does_not_wait_for_a_live_writer(fresh) -> None:
    """The outbox constructor altered its table on every start, which needs
    the table to itself: a replica starting under load waited for every open
    transaction, and could be aborted as deadlocked with one."""
    dsn = fresh()
    _outbox(dsn)
    with psycopg.connect(dsn) as writer:
        writer.execute("DELETE FROM execution_outbox WHERE tenant_id = 't'")
        _outbox(conninfo.make_conninfo(
            dsn, options=conninfo.conninfo_to_dict(dsn)["options"] + " -c lock_timeout=500"))


def test_postgres_an_older_outbox_still_gains_its_columns(fresh) -> None:
    dsn = fresh()
    _outbox(dsn)
    with psycopg.connect(dsn) as conn:
        conn.execute("ALTER TABLE execution_outbox DROP COLUMN requested_by")
    _outbox(dsn)
    with psycopg.connect(dsn) as conn:
        conn.execute("SELECT requested_by FROM execution_outbox")
