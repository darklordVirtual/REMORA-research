# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Create a store's tables on PostgreSQL, one creator at a time.

``CREATE TABLE IF NOT EXISTS`` is not safe under concurrency there: two
transactions that both find the table missing collide on the catalog's unique
index (``pg_type_typname_nsp_index``), and one of them fails. Every store
creates its table on first use, so replicas or threads that started together
on an empty database refused their first calls.
"""
from __future__ import annotations

from typing import Any

#: The value of ``psycopg.IsolationLevel.READ_COMMITTED``; psycopg is optional.
_READ_COMMITTED: Any = 2


def connect(dsn: str) -> Any:
    """A psycopg connection whose transactions are READ COMMITTED.

    Set, not assumed: a database, role or DSN may default to a stricter level.
    The stores wait for a row another call holds and then decide on what it
    left there; under a stricter default the wait ends in a serialization
    failure, and a call was refused with its approval spent.
    """
    import psycopg  # type: ignore[import-not-found]

    conn = psycopg.connect(dsn)
    conn.isolation_level = _READ_COMMITTED
    return conn


def lock(conn: Any, table: str) -> None:
    """Wait until no other transaction is creating ``table``; held until this one ends.

    One lock per table, not one for all: a creator can also wait for a table
    lock, and with a shared key it would hold up stores that have nothing to
    do with it.
    """
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"remora_ddl:{table}",))


def create(conn: Any, table: str, *statements: str) -> None:
    """Run ``statements`` under :func:`lock` in a transaction that starts here.

    The caller commits at once. Not for a transaction someone else opened: the
    isolation level can only be set by a transaction's first statement, and a
    default of REPEATABLE READ would fail on what the previous creator wrote.
    """
    conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    lock(conn, table)
    for statement in statements:
        conn.execute(statement)
