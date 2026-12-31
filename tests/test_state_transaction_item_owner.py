# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""One tenant's transaction leaves another tenant's items alone.

``item_tenant`` (item id to owning tenant) is one dict for the whole process,
while review state is locked per tenant. A transaction that failed cleared it
and put back its own snapshot, so an item another tenant had enqueued in the
meantime lost its owner: it was committed to the queue, and every later
approval of it answered 404.
"""
from __future__ import annotations

import contextvars
import json
import os
import sqlite3
import uuid

import pytest

from remora.governance.review_queue import ReviewQueue
from remora.persistence import execution_state
from remora.policy.observation import PolicyObservation
from remora.policy.report import DecisionAction

_CONN: contextvars.ContextVar = contextvars.ContextVar("test_owner_conn", default=None)


@pytest.fixture(params=["in-process", "sqlite", "postgres"])
def store(request, tmp_path):
    """Per tenant, where its state lives. SQLite locks the file, so two open
    transactions need a file each; the shared dict is what is under test."""
    if request.param == "in-process":
        yield lambda tenant: {"dsn": "", "db_path": ""}
    elif request.param == "sqlite":
        yield lambda tenant: {"dsn": "", "db_path": str(tmp_path / f"{tenant}.db")}
    else:
        base = os.environ.get("REMORA_PG_DSN", "")
        if not base:
            pytest.skip("REMORA_PG_DSN not set")
        psycopg = pytest.importorskip("psycopg")
        conninfo = pytest.importorskip("psycopg.conninfo")
        schema = f"owner_{uuid.uuid4().hex[:12]}"
        with psycopg.connect(base, autocommit=True) as conn:
            conn.execute(f"CREATE SCHEMA {schema}")
        dsn = conninfo.make_conninfo(base, options=f"-c search_path={schema} -c lock_timeout=3000")
        yield lambda tenant: {"dsn": dsn, "db_path": ""}
        with psycopg.connect(base, autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")


def _enqueue(q, owners, tenant):
    item = q.enqueue(PolicyObservation(question="q"), DecisionAction.VERIFY)
    owners[item.item_id] = tenant
    return item.item_id


def _state(store, tenant, owners, queue=None):
    return execution_state.transaction_state(
        tenant, queue=queue or ReviewQueue(), item_tenant=owners,
        active_tx_connection=_CONN, **store(tenant))


def test_a_failed_transaction_leaves_another_tenants_items_alone(store) -> None:
    owners: dict[str, str] = {}
    acme = _state(store, "acme", owners)
    aborted = _enqueue(acme.__enter__(), owners, "acme")
    with _state(store, "beta", owners) as q:
        item = _enqueue(q, owners, "beta")
    refused = KeyError("refused")
    assert not acme.__exit__(KeyError, refused, None)
    assert owners.get(item) == "beta"
    assert aborted not in owners        # its own work is still rolled back


def test_an_item_that_lost_its_owner_is_recovered_from_its_queue(store) -> None:
    if not any(store("beta").values()):
        pytest.skip("nothing is stored in-process")
    owners: dict[str, str] = {}
    with _state(store, "beta", owners) as q:
        item = _enqueue(q, owners, "beta")
        del owners[item]                # what the lost update left behind
    owners.clear()
    with _state(store, "beta", owners):
        assert owners == {item: "beta"}


def test_a_tenants_row_neither_holds_nor_restores_anothers_items(tmp_path) -> None:
    db = str(tmp_path / "state.db")

    def store(tenant):
        return {"dsn": "", "db_path": db}

    owners = {"beta-item": "beta"}
    with _state(store, "acme", owners) as q:
        mine = _enqueue(q, owners, "acme")
    with sqlite3.connect(db) as conn:
        [stored] = conn.execute("SELECT it_json FROM global_state").fetchone()
        assert json.loads(stored) == {mine: "acme"}
        # As older versions wrote it: every tenant's entries in each row.
        conn.execute("UPDATE global_state SET it_json = ?",
                     (json.dumps({mine: "acme", "beta-item": "someone-else"}),))
    with _state(store, "acme", owners):
        assert owners == {mine: "acme", "beta-item": "beta"}
