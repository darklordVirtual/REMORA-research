# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Review-state transaction adapter (issue #241, extraction slice 2).

Moved from servers/execution_api.py with the module globals turned into
explicit parameters — the transaction semantics (all-or-nothing across the
database row AND the in-memory mirrors, ambient connection for the outbox via
a contextvar) are byte-for-byte the behavior the fault-injection suite pins.

No HTTP knowledge: the API layer passes its queue, its item→tenant mirror,
its contextvar and the durability configuration.
"""
from __future__ import annotations

import copy
import dataclasses
import json
from contextlib import contextmanager
from datetime import datetime
from enum import Enum
from typing import Any

from remora.governance.review_queue import Approval, ItemStatus, PendingReview
from remora.policy.observation import PolicyObservation
from remora.policy.report import DecisionAction


def to_dict(obj):
    # Recurse into containers: dataclasses.asdict() leaves datetimes and
    # Enums untouched inside NESTED dataclasses (e.g. PendingReview.approval),
    # and the previous version never descended into plain dicts — approvals
    # were unserializable, which went unnoticed exactly because they were
    # never persisted (external review 2026-07-27, finding 2).
    if dataclasses.is_dataclass(obj):
        obj = dataclasses.asdict(obj)
    if isinstance(obj, dict):
        return {k: to_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_dict(v) for v in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, Enum):
        return obj.value
    return obj


def _approval_from_dict(v: dict) -> Approval:
    v = dict(v)
    v['expires_at'] = datetime.fromisoformat(v['expires_at'])
    v['issued_at'] = datetime.fromisoformat(v['issued_at'])
    v['approved_action'] = DecisionAction(v['approved_action'])
    if isinstance(v.get('approved_reasons'), list):
        v['approved_reasons'] = tuple(v['approved_reasons'])
    return Approval(**v)


def from_dict(d, cls):
    if hasattr(cls, "__dataclass_fields__"):
        kwargs = {}
        for k, v in d.items():
            field_type = cls.__dataclass_fields__[k].type
            if k == 'approvals' and isinstance(v, list):
                # The approvals towards a dual-control quorum (PendingReview).
                kwargs[k] = tuple(_approval_from_dict(a) for a in v)
            elif 'datetime' in str(field_type) and isinstance(v, str):
                kwargs[k] = datetime.fromisoformat(v)
            elif 'ItemStatus' in str(field_type):
                kwargs[k] = ItemStatus(v)
            elif 'DecisionAction' in str(field_type):
                kwargs[k] = DecisionAction(v)
            elif 'Observation' in str(field_type) and isinstance(v, dict):
                kwargs[k] = PolicyObservation(**v)
            elif 'Approval' in str(field_type) and isinstance(v, dict):
                kwargs[k] = _approval_from_dict(v)
            elif k == 'requested_reasons' and isinstance(v, list):
                kwargs[k] = tuple(v)
            else:
                kwargs[k] = v
        return cls(**kwargs)
    return d


#: Normalized read-model projection of the review queue (Phase 8, slice 1).
#: Written in the SAME transaction as global_state; reads still come from
#: global_state, so authorization semantics are untouched while the
#: normalized model accumulates. Historical facts stay in the append-only
#: audit chain — this table is a rebuildable projection, never the record.
_PROJECTION_DDL = (
    "CREATE TABLE IF NOT EXISTS review_items_projection ("
    "item_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, "
    "status TEXT NOT NULL, proposal_id TEXT, tool_name TEXT, "
    "updated_at TEXT NOT NULL)"
)
_PROJECTION_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_review_proj_tenant "
    "ON review_items_projection(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_review_proj_status "
    "ON review_items_projection(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_review_proj_proposal "
    "ON review_items_projection(proposal_id)",
    "CREATE INDEX IF NOT EXISTS idx_review_proj_updated "
    "ON review_items_projection(updated_at)",
)


def _projection_rows(tenant: str, items: dict[str, Any]) -> list[tuple]:
    from datetime import UTC, datetime

    now = datetime.now(UTC).isoformat()
    rows: list[tuple] = []
    for item_id, item in items.items():
        status = getattr(getattr(item, "status", None), "value", None) or str(
            getattr(item, "status", "")
        )
        obs = getattr(item, "observation", None)
        rows.append((
            str(item_id),
            tenant,
            status,
            getattr(obs, "proposal_id", None),
            getattr(obs, "proposed_tool_name", None),
            now,
        ))
    return rows


def _persist_projection(conn: Any, tenant: str, items: dict[str, Any],
                        placeholder: str) -> None:
    if placeholder == "?":
        # SQLite and D1 create the projection here. Postgres must not: its
        # CREATE INDEX IF NOT EXISTS takes a SHARE lock on the table even when
        # the index exists, so two tenants committing at once each held it,
        # each needed ROW EXCLUSIVE for the writes below, and one of them was
        # aborted as deadlocked. _ensure_pg_schema has already run there.
        conn.execute(_PROJECTION_DDL)
        for ddl in _PROJECTION_INDEXES:
            conn.execute(ddl)
    conn.execute(
        f"DELETE FROM review_items_projection WHERE tenant_id = {placeholder}",
        (tenant,),
    )
    for row in _projection_rows(tenant, items):
        conn.execute(
            "INSERT INTO review_items_projection "
            "(item_id, tenant_id, status, proposal_id, tool_name, updated_at) "
            f"VALUES ({placeholder},{placeholder},{placeholder},"
            f"{placeholder},{placeholder},{placeholder})",
            row,
        )


_GLOBAL_STATE_DDL = ("CREATE TABLE IF NOT EXISTS global_state "
                     "(tenant_id TEXT PRIMARY KEY, qs_json TEXT, it_json TEXT)")
#: DSNs whose tables exist and are committed (see _ensure_pg_schema).
_PG_SCHEMA_READY: set[str] = set()


#: The value of ``psycopg.IsolationLevel.READ_COMMITTED``; psycopg is optional.
_READ_COMMITTED: Any = 2


def _ensure_pg_schema(dsn: str) -> None:
    """Create the review-state tables once, outside any state transaction.

    Concurrent creators take turns (:mod:`remora.persistence.pg_schema`), and
    each table is committed before a state transaction needs it. Found by the
    WS1-M4 admission contention tests. The tables of the stores that write on
    the state transaction's own connection are created here too: made inside
    it, they would be neither.
    """
    if dsn in _PG_SCHEMA_READY:
        return
    import psycopg  # type: ignore

    from remora.governance import audit_outbox, authority_epochs, revocation_store
    from remora.persistence import pg_schema

    with psycopg.connect(dsn, autocommit=True) as conn:
        for table, *statements in (
            ("global_state", _GLOBAL_STATE_DDL, _PROJECTION_DDL, *_PROJECTION_INDEXES),
            ("principal_revocations", revocation_store._CREATE),
            ("authority_revision", authority_epochs._CREATE),
        ):
            with conn.transaction():
                pg_schema.create(conn, table, *statements)
        with conn.transaction():
            audit_outbox._ensure_table_postgres(conn)
    _PG_SCHEMA_READY.add(dsn)


def _owned(item_tenant: dict[str, str], tenant: str) -> dict[str, str]:
    """This tenant's entries of the process-wide item-to-tenant map.

    A transaction holds its own tenant's row and no other, so it may load,
    roll back and persist only these. ``list`` first: another tenant's request
    may be adding entries.
    """
    return {k: t for k, t in list(item_tenant.items()) if t == tenant}


def _load_owned(item_tenant: dict[str, str], tenant: str, it_json: str | None,
                items: dict[str, Any]) -> None:
    """Load ``tenant``'s entries from its row, and from its own queue.

    Rows written before the map was kept per tenant carry every tenant's
    entries, and may lack some of their own; an item in this tenant's queue
    is this tenant's.
    """
    if it_json:
        item_tenant.update(_owned(json.loads(it_json), tenant))
    item_tenant.update(dict.fromkeys(items, tenant))


def _restore_owned(item_tenant: dict[str, str], tenant: str,
                   snapshot: dict[str, str]) -> None:
    for item_id in _owned(item_tenant, tenant).keys() - snapshot.keys():
        item_tenant.pop(item_id, None)
    item_tenant.update(snapshot)


@contextmanager
def transaction_state(
    tenant: str,
    *,
    queue: Any,
    item_tenant: dict[str, str],
    active_tx_connection: Any,
    dsn: str,
    db_path: str,
):
    """One all-or-nothing review-state transaction for *tenant*.

    Postgres (``dsn``) and SQLite (``db_path``) branches load the persisted
    queue state, expose the open connection through ``active_tx_connection``
    (so the outbox row joins the SAME transaction), and on exception roll back
    both the database and the in-memory mirrors. The in-process branch keeps
    the identical all-or-nothing promise via deep-copied snapshots.
    """
    q = queue

    # Durable state over the Worker's D1 binding, for a container with no
    # writable disk. Checked before dsn/db_path because those are absent in
    # that deployment by design: there is no credential and no local file.
    from remora.persistence import d1_connection

    if d1_connection.endpoint():
        with d1_connection.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS global_state ("
                         "tenant_id TEXT PRIMARY KEY, qs_json TEXT, it_json TEXT)")
            conn.commit()
            row = conn.execute(
                "SELECT qs_json, it_json FROM global_state WHERE tenant_id = ?",
                (tenant,)).fetchone()
            if row and row[0]:
                q._items = {k: from_dict(v, PendingReview)
                            for k, v in json.loads(row[0]).items()}
            _load_owned(item_tenant, tenant, row[1] if row else None, q._items)
            # Same snapshot discipline as the other durable branches: the
            # write set is discarded on exception, but the in-memory mirrors
            # would otherwise carry aborted mutations into the next commit.
            items_snapshot = dict(q._items)
            tenant_snapshot = _owned(item_tenant, tenant)
            _tx_token = active_tx_connection.set(conn)
            try:
                yield q
            except BaseException:
                conn.rollback()
                q._items = items_snapshot
                _restore_owned(item_tenant, tenant, tenant_snapshot)
                raise
            else:
                conn.execute(
                    "INSERT INTO global_state (tenant_id, qs_json, it_json) "
                    "VALUES (?, ?, ?) ON CONFLICT (tenant_id) DO UPDATE SET "
                    "qs_json = excluded.qs_json, it_json = excluded.it_json",
                    (tenant,
                     json.dumps({k: to_dict(v) for k, v in q._items.items()}),
                     json.dumps(_owned(item_tenant, tenant))))
                _persist_projection(conn, tenant, q._items, "?")
                conn.commit()
            finally:
                active_tx_connection.reset(_tx_token)
    elif dsn:
        import psycopg  # type: ignore
        _ensure_pg_schema(dsn)
        with psycopg.connect(dsn) as conn:
            # A state transaction waits for its tenant's row and then reads it.
            # Where the database defaults to REPEATABLE READ, the wait ends in
            # a serialization failure: nothing wrong is written, but the call
            # is refused, or its outcome is not recorded.
            conn.isolation_level = _READ_COMMITTED
            with conn.transaction():
                # FOR UPDATE locks nothing when the tenant's row does not exist
                # yet, so two concurrent first transactions would both read an
                # empty queue and last-writer-win. Create the (empty) row first
                # so the lock below always has a row to hold; the insert itself
                # serialises concurrent creators on the primary key.
                conn.execute(
                    "INSERT INTO global_state (tenant_id, qs_json, it_json) "
                    "VALUES (%s, NULL, NULL) ON CONFLICT (tenant_id) DO NOTHING",
                    (tenant,),
                )
                row = conn.execute("SELECT qs_json, it_json FROM global_state WHERE tenant_id = %s FOR UPDATE", (tenant,)).fetchone()
                if row and row[0]:
                    q._items = {k: from_dict(v, PendingReview) for k, v in json.loads(row[0]).items()}
                _load_owned(item_tenant, tenant, row[1] if row else None, q._items)
                # Snapshot the in-memory mirrors: the DB transaction rolls
                # back on exception, but q._items / item_tenant would keep
                # aborted mutations and leak them into the NEXT successful
                # commit (self-review 2026-07-28).
                items_snapshot = dict(q._items)
                tenant_snapshot = _owned(item_tenant, tenant)
                _tx_token = active_tx_connection.set(conn)
                try:
                    yield q
                except BaseException:
                    q._items = items_snapshot
                    _restore_owned(item_tenant, tenant, tenant_snapshot)
                    raise
                else:
                    conn.execute(
                        "INSERT INTO global_state (tenant_id, qs_json, it_json) VALUES (%s, %s, %s) "
                        "ON CONFLICT (tenant_id) DO UPDATE SET qs_json = EXCLUDED.qs_json, it_json = EXCLUDED.it_json",
                        (tenant, json.dumps({k: to_dict(v) for k, v in q._items.items()}), json.dumps(_owned(item_tenant, tenant)))
                    )
                    _persist_projection(conn, tenant, q._items, "%s")
                finally:
                    active_tx_connection.reset(_tx_token)
    elif db_path:
        import sqlite3
        with sqlite3.connect(db_path) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS global_state (tenant_id TEXT PRIMARY KEY, qs_json TEXT, it_json TEXT)")
            conn.commit()
            conn.execute("BEGIN EXCLUSIVE TRANSACTION")
            row = conn.execute("SELECT qs_json, it_json FROM global_state WHERE tenant_id = ?", (tenant,)).fetchone()
            if row and row[0]:
                q._items = {k: from_dict(v, PendingReview) for k, v in json.loads(row[0]).items()}
            _load_owned(item_tenant, tenant, row[1] if row else None, q._items)
            # Snapshot in-memory mirrors (see Postgres branch comment).
            items_snapshot = dict(q._items)
            tenant_snapshot = _owned(item_tenant, tenant)
            _tx_token = active_tx_connection.set(conn)
            try:
                yield q
            except BaseException:
                # An exception inside the handler must roll the WHOLE
                # transaction back — the DB via rollback(), and the
                # in-memory mirrors via snapshot restore — never persist
                # partially mutated queue state (external review
                # 2026-07-28, N1 + self-review follow-up).
                conn.rollback()
                q._items = items_snapshot
                _restore_owned(item_tenant, tenant, tenant_snapshot)
                raise
            else:
                conn.execute(
                    "INSERT INTO global_state (tenant_id, qs_json, it_json) VALUES (?, ?, ?) "
                    "ON CONFLICT (tenant_id) DO UPDATE SET qs_json = excluded.qs_json, it_json = excluded.it_json",
                    (tenant, json.dumps({k: to_dict(v) for k, v in q._items.items()}), json.dumps(_owned(item_tenant, tenant)))
                )
                _persist_projection(conn, tenant, q._items, "?")
                conn.commit()
            finally:
                active_tx_connection.reset(_tx_token)
    else:
        # In-process branch: no database to roll back, but the SAME
        # all-or-nothing promise must hold or crash-matrix row 1 is false
        # here — a failed authorization would leave the item AUTHORIZED and
        # not re-executable (found by the fault-injection suite, 2026-08-05).
        with q._lock:
            # DEEP copy: q.execute() mutates the PendingReview in place, so a
            # shallow dict copy restores the mapping while leaving the item
            # itself mutated. The durable branches survive this because their
            # next transaction reloads every item from the store; in-process
            # has no such reload, so the snapshot must own its objects.
            items_snapshot = copy.deepcopy(q._items)
            tenant_snapshot = _owned(item_tenant, tenant)
            try:
                yield q
            except BaseException:
                q._items = items_snapshot
                _restore_owned(item_tenant, tenant, tenant_snapshot)
                raise
