# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Crash-consistent execution outbox (FT-02 / issue #82, slice 1).

The outbox is the durable record of **dispatch intent**. Today's execution
path commits authorization, burns the PDP grant, dispatches the tool and
records the outcome across separate transactions, leaving three crash
windows in which a side effect may have happened with nothing durable
saying so. The outbox closes that by making one row the source of truth
for "a dispatch was authorized and what became of it".

State machine (mirrors ``schemas/execution_lifecycle_v1.yaml``; the state
NAMES are the lifecycle model's, asserted by test)::

    DISPATCH_PENDING --claim--> DISPATCHING --+--> SUCCEEDED
                                              +--> FAILED
                                              +--> REFUSED
                                              +--> UNKNOWN

All four right-hand states are terminal and **none auto-retries**.
``UNKNOWN`` is first-class: it is what reconciliation produces when it
cannot prove ``SUCCEEDED`` vs ``FAILED``, and re-running a call that may
already have taken effect is the one thing this component must never do.
Resolving an ``UNKNOWN`` is a manual operator decision that produces a
NEW record (maintainer contract decision 2026-08-05) — it never rewrites
the terminal state, because the uncertainty genuinely happened.

Three adapters, one contract: :class:`ExecutionOutbox` (in-process
reference, for tests and development), :class:`SQLiteExecutionOutbox`
(durable single-node) and :class:`PostgresExecutionOutbox` (durable
multi-worker, contract-tested against a real service in CI).

**Realization status (updated 2026-08-26):** this module is the store,
its state machine, the transactional enlistment path
(``record_intent_enlisted`` on both durable adapters — a rollback of the
authorization removes the row), the persisted call material
(``tool_call_json``, issue #82) and the terminal projection payload
(``projection_json``/``projected_at``, issue #416). The execution API
writes intents on every governed dispatch; the standalone dispatch
worker (``scripts/run_dispatch_worker.py``, opt-in) and reconciler
(``scripts/run_outbox_reconciler.py``) consume it, and the idempotent
terminal projector finishes downstream records a crashed process left
behind. The fasttrack register remains the status authority.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from remora.observability.events import governance_event
from remora.timebase import utc_now

__all__ = [
    "ExecutionOutbox",
    "OutboxClaimTerminal",
    "OutboxRow",
    "OutboxState",
    "PostgresExecutionOutbox",
    "SQLiteExecutionOutbox",
    "UnbackedExecutionOutbox",
    "idempotency_key",
]

POSTGRES_DDL = """
-- FT-02: crash-consistent dispatch intent (multi-worker adapter).
CREATE TABLE IF NOT EXISTS execution_outbox (
    outbox_id       TEXT PRIMARY KEY,
    proposal_id     TEXT NOT NULL,
    tenant_id       TEXT NOT NULL,
    item_id         TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    tool_name       TEXT NOT NULL,
    tool_call_hash  TEXT NOT NULL,
    grant_jti       TEXT NOT NULL,
    state           TEXT NOT NULL,
    attempt_no      INTEGER NOT NULL,
    created_at      TEXT NOT NULL,
    worker_id       TEXT,
    claimed_at      TEXT,
    settled_at      TEXT,
    detail          TEXT,
    tool_call_json  TEXT,
    projection_json TEXT,
    projected_at    TEXT,
    authorization_expires_at TEXT,
    requested_by    TEXT,
    UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS execution_outbox_pending_idx
    ON execution_outbox (tenant_id, state, created_at);
"""

_COLUMNS = (
    "outbox_id", "proposal_id", "tenant_id", "item_id", "idempotency_key",
    "tool_name", "tool_call_hash", "grant_jti", "state", "attempt_no",
    "created_at", "worker_id", "claimed_at", "settled_at", "detail",
    "tool_call_json", "projection_json", "projected_at",
    "authorization_expires_at", "requested_by",
)


class OutboxState(str, Enum):
    """Dispatch-intent states. Values are lifecycle-model state names."""

    DISPATCH_PENDING = "DISPATCH_PENDING"
    DISPATCHING = "DISPATCHING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REFUSED = "REFUSED"
    UNKNOWN = "UNKNOWN"


TERMINAL_STATES = frozenset({
    OutboxState.SUCCEEDED,
    OutboxState.FAILED,
    OutboxState.REFUSED,
    OutboxState.UNKNOWN,
})


def idempotency_key(proposal_id: str, tool_call_hash: str, attempt_no: int) -> str:
    """SHA-256 over (proposal_id, tool_call_hash, attempt_no).

    ``attempt_no`` is folded in deliberately: a legitimately re-approved
    identical call after ``APPROVAL_INVALIDATED`` is a NEW dispatch
    intent and must not collide with the stale row from the previous
    approval cycle. Fields are length-prefixed so no concatenation of
    different components can produce the same preimage.
    """
    hasher = hashlib.sha256()
    for part in (proposal_id, tool_call_hash, str(attempt_no)):
        hasher.update(f"{len(part)}:{part}".encode())
    return hasher.hexdigest()


@dataclass(frozen=True)
class OutboxRow:
    """One dispatch intent and everything known about its fate."""

    outbox_id: str
    proposal_id: str
    tenant_id: str
    item_id: str
    idempotency_key: str
    tool_name: str
    tool_call_hash: str
    grant_jti: str
    state: OutboxState
    attempt_no: int
    created_at: datetime
    worker_id: str | None = None
    claimed_at: datetime | None = None
    settled_at: datetime | None = None
    detail: str | None = None
    #: The exact call payload (canonical JSON: arguments +
    #: target_environment), persisted so a SEPARATE dispatch worker can
    #: reconstruct and dispatch the call the authorization bound
    #: (issue #82). Nullable: rows written before this column, and rows
    #: from the synchronous path that never needs it, carry None. The
    #: hash next to it remains the binding; this is the material.
    tool_call_json: str | None = None
    #: Complete, deterministic downstream-projection payload written
    #: ATOMICALLY with terminal settlement (issue #416 / RMR-CR-001):
    #: everything needed to rebuild the review-queue outcome and the
    #: execution_result chain record if the process dies between
    #: settlement and projection — grant_jti, authorization sequence,
    #: actor, outcome, result digest metadata, refusal, timestamps.
    projection_json: str | None = None
    #: When the downstream projection (queue outcome + chain record) was
    #: confirmed written. NULL on a terminal row means the projector owes
    #: work; the idempotent projector scans exactly that condition.
    projected_at: datetime | None = None
    #: Hard upper bound on when this authorization may still be honoured
    #: (issue #418 / RMR-CR-003). Set at authorization time; a worker
    #: refuses rows past it — and rows without it — and a freshly minted
    #: token is capped at it, so dispatch can never extend the original
    #: authorization's lifetime.
    authorization_expires_at: datetime | None = None
    #: The authenticated principal the authorization was granted FOR
    #: (issue #420 / RMR-CR-005). The worker acts on their behalf: records
    #: carry this as the actor, with the worker's own identity reported
    #: separately as executed_by — never substituted for the requester.
    requested_by: str | None = None

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL_STATES


def _now(now: datetime | None) -> datetime:
    return now or utc_now()


def _in_window(
    rows: Iterable[OutboxRow], tenant_id: str, start: datetime, end: datetime
) -> list[OutboxRow]:
    """Rows of one tenant created in ``[start, end)``, in a stable order.

    The window is compared on parsed datetimes, not on the stored text, so a
    row written with a different UTC offset spelling is still placed right.
    """
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("window bounds need an explicit UTC offset")
    if end <= start:
        raise ValueError("window end must be after its start")
    return sorted(
        (r for r in rows
         if r.tenant_id == tenant_id and start <= r.created_at < end),
        key=lambda r: (r.created_at, r.outbox_id),
    )


class OutboxClaimTerminal(ValueError):
    """A claim arrived after the row reached an absorbing terminal state."""


def _check_claimable(row: OutboxRow) -> None:
    if row.is_terminal:
        raise OutboxClaimTerminal(
            f"outbox row {row.outbox_id} is terminal ({row.state.value}); "
            "a settled dispatch is never re-claimed"
        )


_UNKNOWN_DETAIL = "reconciler: dispatch outcome undeterminable"
_NEVER_DISPATCHED_DETAIL = "reconciler: authorized but never dispatched"


def _reconciled_projection(row: OutboxRow, event: str, detail: str) -> str:
    """The audit event a reconciled settlement owes, committed WITH it.

    The projector (``project_terminal_intent``) appends it to the tenant
    chain under a key made from the outbox id. A sweeper that dies after
    settling, or loses a later row to another sweeper, therefore leaves the
    event owed on the row instead of losing it.
    """
    return json.dumps({
        "reconciled_event": event,
        "proposal_id": row.proposal_id,
        "outbox_id": row.outbox_id,
        "item_id": row.item_id,
        "tool_name": row.tool_name,
        "tool_call_hash": row.tool_call_hash,
        "claimed_by": row.worker_id,
        "detail": detail,
    }, sort_keys=True)


def _never_dispatched_projection(row: OutboxRow) -> str | None:
    """The payload to settle an unclaimed row with, or None for a lost race.

    The scan and the settlement are separate transactions: a worker may have
    claimed the row in between, or another sweeper settled it. Neither is a
    reconciler failure, and raising would abandon every later row.
    """
    if row.state is not OutboxState.DISPATCH_PENDING:
        return None
    _check_settleable(row, OutboxState.FAILED, from_pending=True)
    return _reconciled_projection(
        row, "dispatch_never_dispatched", _NEVER_DISPATCHED_DETAIL)


def _unknown_if_still_dispatching(
    settle: Any,
    row: OutboxRow,
    moment: datetime,
) -> OutboxRow | None:
    """Settle a stale claim as UNKNOWN, or skip a row another worker finished.

    The scan and the update are separate transactions on the durable
    adapters. A worker can reach SUCCEEDED between them. That is a lost
    race, not a reconciler failure: raising would abandon every later stale
    row in the same pass. An already-terminal row is left untouched.
    """
    try:
        return settle(
            row.outbox_id,
            OutboxState.UNKNOWN,
            detail=_UNKNOWN_DETAIL,
            now=moment,
            projection_json=_reconciled_projection(
                row, "dispatch_unknown", _UNKNOWN_DETAIL),
        )
    except ValueError as exc:
        if "already terminal" not in str(exc):
            raise
        return None


def _check_settleable(
    row: OutboxRow, state: OutboxState, *, from_pending: bool = False
) -> None:
    if row.is_terminal:
        raise ValueError(
            f"outbox row {row.outbox_id} is already terminal "
            f"({row.state.value}); terminal states are absorbing"
        )
    if from_pending:
        # The declared reconciled_never_dispatched transition: an intent
        # that was never claimed was never dispatched (claim strictly
        # precedes invocation), so it settles straight from
        # DISPATCH_PENDING. Only the reconciler may use this path.
        if row.state is not OutboxState.DISPATCH_PENDING:
            raise ValueError(
                f"outbox row {row.outbox_id} is {row.state.value}; the "
                "never-dispatched transition starts at DISPATCH_PENDING"
            )
        if state is not OutboxState.FAILED:
            raise ValueError(
                "an unclaimed intent reconciles to FAILED, never "
                f"{state.value}: nothing was dispatched"
            )
        return
    if row.state is not OutboxState.DISPATCHING:
        raise ValueError(
            f"outbox row {row.outbox_id} is {row.state.value}; only a claimed "
            "(DISPATCHING) row can be settled"
        )
    if state not in TERMINAL_STATES:
        raise ValueError(f"{state.value} is not a terminal outbox state")


class ExecutionOutbox:
    """In-process reference implementation of the outbox contract.

    Not durable: a restart loses every row, and with it the record that a
    dispatch was authorized. Development and tests only — the same
    honesty the rest of the execution layer applies to its in-process
    stores.
    """

    def __init__(self) -> None:
        self._rows: dict[str, OutboxRow] = {}
        self._by_key: dict[tuple[str, str], str] = {}
        self._lock = threading.RLock()

    # -- writes ------------------------------------------------------------

    def record_intent(
        self,
        *,
        proposal_id: str,
        tenant_id: str,
        item_id: str,
        tool_name: str,
        tool_call_hash: str,
        grant_jti: str,
        attempt_no: int = 1,
        now: datetime | None = None,
        tool_call_json: str | None = None,
        authorization_expires_at: datetime | None = None,
        requested_by: str | None = None,
    ) -> OutboxRow:
        """Insert a dispatch intent, or return the existing one.

        Idempotent by ``(tenant_id, idempotency_key)``: a retried
        authorization can never create a second dispatch intent for the
        same attempt.
        """
        key = idempotency_key(proposal_id, tool_call_hash, attempt_no)
        with self._lock:
            existing = self._by_key.get((tenant_id, key))
            if existing is not None:
                return self._rows[existing]
            row = OutboxRow(
                outbox_id=str(uuid.uuid4()),
                proposal_id=proposal_id,
                tenant_id=tenant_id,
                item_id=item_id,
                idempotency_key=key,
                tool_name=tool_name,
                tool_call_hash=tool_call_hash,
                grant_jti=grant_jti,
                state=OutboxState.DISPATCH_PENDING,
                attempt_no=attempt_no,
                created_at=_now(now),
                tool_call_json=tool_call_json,
                authorization_expires_at=authorization_expires_at,
                requested_by=requested_by,
            )
            self._rows[row.outbox_id] = row
            self._by_key[(tenant_id, key)] = row.outbox_id
            return row

    def record_intent_enlisted(
        self,
        connection: sqlite3.Connection,
        *,
        proposal_id: str,
        tenant_id: str,
        item_id: str,
        tool_name: str,
        tool_call_hash: str,
        grant_jti: str,
        attempt_no: int = 1,
        now: datetime | None = None,
        tool_call_json: str | None = None,
        authorization_expires_at: datetime | None = None,
        requested_by: str | None = None,
    ) -> OutboxRow:
        """Not available in-process: there is no transaction to join.

        Refusing is the honest answer. Silently ignoring *connection* would
        let a caller believe the row is atomic with their authorization
        write when it is not — precisely the false guarantee FT-02 exists
        to remove.
        """
        raise NotImplementedError(
            "the in-process outbox cannot enlist in a database transaction; "
            "use SQLiteExecutionOutbox (or configure REMORA_CHAIN_DB)"
        )

    def claim(
        self, outbox_id: str, *, worker_id: str, now: datetime | None = None
    ) -> OutboxRow | None:
        """Claim a pending row for dispatch; ``None`` if another worker won.

        A lost race is normal concurrency and returns ``None``. Claiming a
        SETTLED row is a caller bug and raises — the two must never be
        confused, or a retried dispatch could look like a lost race.
        """
        with self._lock:
            row = self._require(outbox_id)
            _check_claimable(row)
            if row.state is not OutboxState.DISPATCH_PENDING:
                return None
            claimed = replace(
                row,
                state=OutboxState.DISPATCHING,
                worker_id=worker_id,
                claimed_at=_now(now),
            )
            self._rows[outbox_id] = claimed
            return claimed

    def claim_enlisted(
        self, connection: Any, outbox_id: str, *, worker_id: str,
        now: datetime | None = None,
    ) -> OutboxRow | None:
        """Claim inside the caller's open transaction (WS1-M4 admission).

        Not available in-process, for the reason :meth:`record_intent_enlisted`
        gives: there is no transaction to join, and pretending to join one
        would make the claim look atomic with the grant spend when it is not.
        """
        raise NotImplementedError(
            "the in-process outbox cannot enlist in a database transaction; "
            "use SQLiteExecutionOutbox (or configure REMORA_CHAIN_DB)"
        )

    def settle(
        self,
        outbox_id: str,
        state: OutboxState,
        *,
        detail: str | None = None,
        now: datetime | None = None,
        projection_json: str | None = None,
    ) -> OutboxRow:
        """Drive a claimed row to a terminal state. Terminals are absorbing.

        ``projection_json`` (issue #416) is persisted in the SAME operation
        as the terminal state: a crash immediately after settlement leaves
        everything the projector needs to finish the downstream records.
        """
        with self._lock:
            row = self._require(outbox_id)
            _check_settleable(row, state)
            settled = replace(
                row, state=state, detail=detail, settled_at=_now(now),
                projection_json=projection_json,
            )
            self._rows[outbox_id] = settled
            governance_event(
                "dispatch.settled",
                level=logging.INFO if state is OutboxState.SUCCEEDED
                else logging.WARNING,
                outbox_id=outbox_id,
                tenant_id=settled.tenant_id,
                proposal_id=settled.proposal_id,
                tool_name=settled.tool_name,
                state=state.value,
                attempt_no=settled.attempt_no,
                detail=detail,
            )
            return settled

    def reconcile_stale(
        self,
        tenant_id: str,
        *,
        older_than: timedelta,
        now: datetime | None = None,
    ) -> list[OutboxRow]:
        """Settle stale ``DISPATCHING`` rows as ``UNKNOWN``.

        A row claimed longer ago than *older_than* has an undeterminable
        side effect: the worker may have invoked the tool before dying.
        The honest outcome is ``UNKNOWN`` — never a retry, and never a
        return to the pending set.
        """
        moment = _now(now)
        cutoff = moment - older_than
        out: list[OutboxRow] = []
        with self._lock:
            for row in list(self._rows.values()):
                if row.tenant_id != tenant_id:
                    continue
                if row.state is not OutboxState.DISPATCHING:
                    continue
                if row.claimed_at is not None and row.claimed_at > cutoff:
                    continue
                settled = _unknown_if_still_dispatching(
                    self.settle, row, moment)
                if settled is not None:
                    out.append(settled)
        return out

    def reconcile_unclaimed(
        self,
        tenant_id: str,
        *,
        older_than: timedelta,
        now: datetime | None = None,
    ) -> list[OutboxRow]:
        """Settle intents that were authorized but never claimed as FAILED.

        Crash matrix row 2. Claiming strictly precedes tool invocation, so
        an unclaimed intent provably produced no side effect — FAILED is
        the honest terminal, and calling it UNKNOWN would overstate the
        uncertainty.
        """
        moment = _now(now)
        cutoff = moment - older_than
        out: list[OutboxRow] = []
        with self._lock:
            for row in list(self._rows.values()):
                if row.tenant_id != tenant_id:
                    continue
                if row.state is not OutboxState.DISPATCH_PENDING:
                    continue
                if row.created_at > cutoff:
                    continue
                settled = replace(
                    row, state=OutboxState.FAILED, settled_at=moment,
                    detail=_NEVER_DISPATCHED_DETAIL,
                    projection_json=_never_dispatched_projection(row),
                )
                self._rows[row.outbox_id] = settled
                out.append(settled)
        return out

    def mark_projected(
        self, outbox_id: str, *, now: datetime | None = None
    ) -> OutboxRow:
        """Record that the downstream projection is confirmed written.

        Only meaningful on a terminal row; marking a non-terminal row is a
        caller bug and raises — projection follows settlement, never
        precedes it (issue #416).
        """
        with self._lock:
            row = self._require(outbox_id)
            if not row.is_terminal:
                raise ValueError(
                    f"outbox row {outbox_id} is {row.state.value}; only a "
                    "terminal row can be marked projected"
                )
            marked = replace(row, projected_at=_now(now))
            self._rows[outbox_id] = marked
            return marked

    def unprojected_terminal(self, tenant_id: str) -> list[OutboxRow]:
        """Terminal rows whose downstream projection is not confirmed.

        The idempotent projector's work queue (issue #416): each row here
        was settled but the review-queue outcome and/or the
        execution_result chain record may be missing.
        """
        with self._lock:
            return sorted(
                (r for r in self._rows.values()
                 if r.tenant_id == tenant_id and r.is_terminal
                 and r.projected_at is None),
                key=lambda r: r.created_at,
            )

    # -- reads -------------------------------------------------------------

    def get(self, outbox_id: str) -> OutboxRow:
        with self._lock:
            return self._require(outbox_id)

    def pending(self, tenant_id: str) -> list[OutboxRow]:
        with self._lock:
            return sorted(
                (r for r in self._rows.values()
                 if r.tenant_id == tenant_id
                 and r.state is OutboxState.DISPATCH_PENDING),
                key=lambda r: r.created_at,
            )

    def tenants(self) -> list[str]:
        """Every tenant with at least one recorded intent (reconciler sweep)."""
        with self._lock:
            return sorted({r.tenant_id for r in self._rows.values()})

    def rows_for_proposal(self, tenant_id: str, proposal_id: str) -> list[OutboxRow]:
        """Every dispatch intent recorded for one proposal, oldest first.

        More than one row means more than one authorized attempt (a
        re-approval after invalidation), which is legitimate and must stay
        visible rather than be collapsed into a single "last" row.
        """
        with self._lock:
            return sorted(
                (r for r in self._rows.values()
                 if r.tenant_id == tenant_id and r.proposal_id == proposal_id),
                key=lambda r: r.created_at,
            )

    def rows_created_in(
        self, tenant_id: str, *, start: datetime, end: datetime
    ) -> list[OutboxRow]:
        """Every intent for *tenant_id* created in ``[start, end)``, any state.

        Read-only inventory for evidence-obligation assessment (REAS G1):
        nothing is filtered by state, so a row stuck in DISPATCHING is listed
        next to the settled ones. Ordered by (created_at, outbox_id).
        """
        with self._lock:
            return _in_window(self._rows.values(), tenant_id, start, end)

    def _require(self, outbox_id: str) -> OutboxRow:
        row = self._rows.get(outbox_id)
        if row is None:
            raise KeyError(f"unknown outbox row: {outbox_id}")
        return row


_SQLITE_DDL = """
CREATE TABLE IF NOT EXISTS execution_outbox (
    outbox_id       TEXT PRIMARY KEY,
    proposal_id     TEXT NOT NULL,
    tenant_id       TEXT NOT NULL,
    item_id         TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    tool_name       TEXT NOT NULL,
    tool_call_hash  TEXT NOT NULL,
    grant_jti       TEXT NOT NULL,
    state           TEXT NOT NULL,
    attempt_no      INTEGER NOT NULL,
    created_at      TEXT NOT NULL,
    worker_id       TEXT,
    claimed_at      TEXT,
    settled_at      TEXT,
    detail          TEXT,
    tool_call_json  TEXT,
    projection_json TEXT,
    projected_at    TEXT,
    authorization_expires_at TEXT,
    requested_by    TEXT,
    UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS execution_outbox_pending_idx
    ON execution_outbox (tenant_id, state, created_at);
"""


class UnbackedExecutionOutbox(ExecutionOutbox):
    """The in-process outbox, selected under a durable-looking configuration.

    A deployment whose only durable switch is ``REMORA_STATE_ENDPOINT`` keeps
    its ledgers durable, but the endpoint has no outbox adapter. Until the
    #744 probes that deployment silently got ``ExecutionOutbox``; this class
    gives the same rows a name that cannot be mistaken for the reference
    default, so telemetry and tests can tell the two apart. Production refuses
    the configuration at startup (``servers/api.py``) and at construction.
    """

    durable = False
    reason = (
        "REMORA_STATE_ENDPOINT has no dispatch-outbox adapter; rows are held "
        "in process memory"
    )


class SQLiteExecutionOutbox(ExecutionOutbox):
    """Durable single-node outbox. Same contract, survives restart.

    Atomicity comes from ``BEGIN IMMEDIATE``: the write lock covers the
    read-then-write of every state transition, so two workers cannot both
    claim the same row and a retried authorization cannot insert a second
    intent (the ``UNIQUE (tenant_id, idempotency_key)`` constraint is the
    second line of defense).

    Multi-worker deployments need the Postgres adapter (next slice); this
    one is single-node by construction.
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._local = threading.local()
        self._conn().executescript(_SQLITE_DDL)
        # Additive migration (issue #82): databases created before the
        # tool_call_json column gain it here; existing rows read as None.
        cols = {r[1] for r in
                self._conn().execute("PRAGMA table_info(execution_outbox)")}
        for col in ("tool_call_json", "projection_json", "projected_at",
                    "authorization_expires_at", "requested_by"):
            if col not in cols:
                self._conn().execute(
                    f"ALTER TABLE execution_outbox ADD COLUMN {col} TEXT")

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self._db_path, timeout=30, isolation_level=None)
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return conn

    @staticmethod
    def _row(record: sqlite3.Row) -> OutboxRow:
        def _dt(value: str | None) -> datetime | None:
            return datetime.fromisoformat(value) if value else None

        return OutboxRow(
            outbox_id=record["outbox_id"],
            proposal_id=record["proposal_id"],
            tenant_id=record["tenant_id"],
            item_id=record["item_id"],
            idempotency_key=record["idempotency_key"],
            tool_name=record["tool_name"],
            tool_call_hash=record["tool_call_hash"],
            grant_jti=record["grant_jti"],
            state=OutboxState(record["state"]),
            attempt_no=int(record["attempt_no"]),
            created_at=_dt(record["created_at"]),  # type: ignore[arg-type]
            worker_id=record["worker_id"],
            claimed_at=_dt(record["claimed_at"]),
            settled_at=_dt(record["settled_at"]),
            detail=record["detail"],
            tool_call_json=record["tool_call_json"],
            projection_json=record["projection_json"],
            projected_at=_dt(record["projected_at"]),
            authorization_expires_at=_dt(record["authorization_expires_at"]),
            requested_by=record["requested_by"],
        )

    def record_intent(
        self,
        *,
        proposal_id: str,
        tenant_id: str,
        item_id: str,
        tool_name: str,
        tool_call_hash: str,
        grant_jti: str,
        attempt_no: int = 1,
        now: datetime | None = None,
        tool_call_json: str | None = None,
        authorization_expires_at: datetime | None = None,
        requested_by: str | None = None,
    ) -> OutboxRow:
        key = idempotency_key(proposal_id, tool_call_hash, attempt_no)
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            found = conn.execute(
                "SELECT * FROM execution_outbox "
                "WHERE tenant_id = ? AND idempotency_key = ?",
                (tenant_id, key),
            ).fetchone()
            if found is not None:
                conn.execute("COMMIT")
                return self._row(found)
            outbox_id = str(uuid.uuid4())
            created = _now(now)
            conn.execute(
                "INSERT INTO execution_outbox (outbox_id, proposal_id, "
                "tenant_id, item_id, idempotency_key, tool_name, "
                "tool_call_hash, grant_jti, state, attempt_no, created_at, "
                "tool_call_json, authorization_expires_at, requested_by) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (outbox_id, proposal_id, tenant_id, item_id, key, tool_name,
                 tool_call_hash, grant_jti,
                 OutboxState.DISPATCH_PENDING.value, attempt_no,
                 created.isoformat(), tool_call_json,
                 authorization_expires_at.isoformat()
                 if authorization_expires_at else None, requested_by),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        return self.get(outbox_id)

    def claim(
        self, outbox_id: str, *, worker_id: str, now: datetime | None = None
    ) -> OutboxRow | None:
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._require_conn(conn, outbox_id)
            _check_claimable(row)
            if row.state is not OutboxState.DISPATCH_PENDING:
                conn.execute("COMMIT")
                return None
            conn.execute(
                "UPDATE execution_outbox SET state = ?, worker_id = ?, "
                "claimed_at = ? WHERE outbox_id = ?",
                (OutboxState.DISPATCHING.value, worker_id,
                 _now(now).isoformat(), outbox_id),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        return self.get(outbox_id)

    def settle(
        self,
        outbox_id: str,
        state: OutboxState,
        *,
        detail: str | None = None,
        now: datetime | None = None,
        projection_json: str | None = None,
    ) -> OutboxRow:
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._require_conn(conn, outbox_id)
            _check_settleable(row, state)
            conn.execute(
                "UPDATE execution_outbox SET state = ?, detail = ?, "
                "settled_at = ?, projection_json = ? WHERE outbox_id = ?",
                (state.value, detail, _now(now).isoformat(), projection_json,
                 outbox_id),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        return self.get(outbox_id)

    def reconcile_stale(
        self,
        tenant_id: str,
        *,
        older_than: timedelta,
        now: datetime | None = None,
    ) -> list[OutboxRow]:
        moment = _now(now)
        cutoff = moment - older_than
        rows = self._conn().execute(
            "SELECT * FROM execution_outbox WHERE tenant_id = ? AND state = ?",
            (tenant_id, OutboxState.DISPATCHING.value),
        ).fetchall()
        out: list[OutboxRow] = []
        for record in rows:
            row = self._row(record)
            if row.claimed_at is not None and row.claimed_at > cutoff:
                continue
            settled = _unknown_if_still_dispatching(
                self.settle, row, moment)
            if settled is not None:
                out.append(settled)
        return out

    def mark_projected(
        self, outbox_id: str, *, now: datetime | None = None
    ) -> OutboxRow:
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._require_conn(conn, outbox_id)
            if not row.is_terminal:
                raise ValueError(
                    f"outbox row {outbox_id} is {row.state.value}; only a "
                    "terminal row can be marked projected"
                )
            conn.execute(
                "UPDATE execution_outbox SET projected_at = ? "
                "WHERE outbox_id = ?",
                (_now(now).isoformat(), outbox_id),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        return self.get(outbox_id)

    def unprojected_terminal(self, tenant_id: str) -> list[OutboxRow]:
        rows = self._conn().execute(
            "SELECT * FROM execution_outbox WHERE tenant_id = ? "
            "AND state IN (?,?,?,?) AND projected_at IS NULL "
            "ORDER BY created_at",
            (tenant_id, *(s.value for s in sorted(
                TERMINAL_STATES, key=lambda s: s.value))),
        ).fetchall()
        return [self._row(r) for r in rows]

    def get(self, outbox_id: str) -> OutboxRow:
        return self._require_conn(self._conn(), outbox_id)

    def pending(self, tenant_id: str) -> list[OutboxRow]:
        rows = self._conn().execute(
            "SELECT * FROM execution_outbox WHERE tenant_id = ? AND state = ? "
            "ORDER BY created_at",
            (tenant_id, OutboxState.DISPATCH_PENDING.value),
        ).fetchall()
        return [self._row(r) for r in rows]

    def reconcile_unclaimed(
        self,
        tenant_id: str,
        *,
        older_than: timedelta,
        now: datetime | None = None,
    ) -> list[OutboxRow]:
        """Durable twin of the in-process never-dispatched reconciliation."""
        moment = _now(now)
        cutoff = moment - older_than
        records = self._conn().execute(
            "SELECT * FROM execution_outbox WHERE tenant_id = ? AND state = ?",
            (tenant_id, OutboxState.DISPATCH_PENDING.value),
        ).fetchall()
        out: list[OutboxRow] = []
        for record in records:
            row = self._row(record)
            if row.created_at > cutoff:
                continue
            settled = self._settle_unclaimed(row.outbox_id, moment)
            if settled is not None:
                out.append(settled)
        return out

    def _settle_unclaimed(self, outbox_id: str, moment: datetime) -> OutboxRow | None:
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._require_conn(conn, outbox_id)
            projection = _never_dispatched_projection(row)
            if projection is None:
                conn.execute("COMMIT")
                return None
            conn.execute(
                "UPDATE execution_outbox SET state = ?, detail = ?, "
                "settled_at = ?, projection_json = ? WHERE outbox_id = ?",
                (OutboxState.FAILED.value, _NEVER_DISPATCHED_DETAIL,
                 moment.isoformat(), projection, outbox_id),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        return self.get(outbox_id)

    def tenants(self) -> list[str]:
        rows = self._conn().execute(
            "SELECT DISTINCT tenant_id FROM execution_outbox ORDER BY tenant_id"
        ).fetchall()
        return [str(r[0]) for r in rows]

    def rows_for_proposal(self, tenant_id: str, proposal_id: str) -> list[OutboxRow]:
        rows = self._conn().execute(
            "SELECT * FROM execution_outbox WHERE tenant_id = ? AND "
            "proposal_id = ? ORDER BY created_at",
            (tenant_id, proposal_id),
        ).fetchall()
        return [self._row(r) for r in rows]

    def rows_created_in(
        self, tenant_id: str, *, start: datetime, end: datetime
    ) -> list[OutboxRow]:
        rows = self._conn().execute(
            "SELECT * FROM execution_outbox WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchall()
        return _in_window((self._row(r) for r in rows), tenant_id, start, end)

    def _require_conn(
        self, conn: sqlite3.Connection, outbox_id: str
    ) -> OutboxRow:
        record = conn.execute(
            "SELECT * FROM execution_outbox WHERE outbox_id = ?", (outbox_id,)
        ).fetchone()
        if record is None:
            raise KeyError(f"unknown outbox row: {outbox_id}")
        return self._row(record)

    def record_intent_enlisted(
        self,
        connection: sqlite3.Connection,
        *,
        proposal_id: str,
        tenant_id: str,
        item_id: str,
        tool_name: str,
        tool_call_hash: str,
        grant_jti: str,
        attempt_no: int = 1,
        now: datetime | None = None,
        tool_call_json: str | None = None,
        authorization_expires_at: datetime | None = None,
        requested_by: str | None = None,
    ) -> OutboxRow:
        """Record the intent INSIDE the caller's open transaction.

        This is what makes "the outbox row is written in the same
        transaction that authorizes the call" true rather than aspirational:
        the row commits with the caller's authorization write and is rolled
        back with it. The caller owns the transaction — this method never
        commits, never rolls back, and never opens one of its own.

        Requires the connection to address the same database file as this
        adapter, whose constructor already created the table. Idempotent by
        ``(tenant_id, idempotency_key)`` exactly like :meth:`record_intent`,
        including against rows committed earlier by another connection.

        Deliberately issues NO transaction-control statement, not even DDL:
        ``executescript`` implicitly commits, which would silently end the
        caller's transaction and turn the atomicity guarantee into a lie
        while every test still passed. Pinned by the rollback test.
        """
        key = idempotency_key(proposal_id, tool_call_hash, attempt_no)
        found = connection.execute(
            "SELECT * FROM execution_outbox "
            "WHERE tenant_id = ? AND idempotency_key = ?",
            (tenant_id, key),
        ).fetchone()
        if found is not None:
            return self._row_any(found)
        outbox_id = str(uuid.uuid4())
        created = _now(now)
        connection.execute(
            "INSERT INTO execution_outbox (outbox_id, proposal_id, tenant_id, "
            "item_id, idempotency_key, tool_name, tool_call_hash, grant_jti, "
            "state, attempt_no, created_at, tool_call_json, "
            "authorization_expires_at, requested_by) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (outbox_id, proposal_id, tenant_id, item_id, key, tool_name,
             tool_call_hash, grant_jti, OutboxState.DISPATCH_PENDING.value,
             attempt_no, created.isoformat(), tool_call_json,
             authorization_expires_at.isoformat()
             if authorization_expires_at else None, requested_by),
        )
        return OutboxRow(
            outbox_id=outbox_id,
            proposal_id=proposal_id,
            tenant_id=tenant_id,
            item_id=item_id,
            idempotency_key=key,
            tool_name=tool_name,
            tool_call_hash=tool_call_hash,
            grant_jti=grant_jti,
            state=OutboxState.DISPATCH_PENDING,
            attempt_no=attempt_no,
            created_at=created,
            tool_call_json=tool_call_json,
            authorization_expires_at=authorization_expires_at,
            requested_by=requested_by,
        )

    def claim_enlisted(
        self, connection: Any, outbox_id: str, *, worker_id: str,
        now: datetime | None = None,
    ) -> OutboxRow | None:
        """:meth:`claim` on the caller's open transaction; never commits.

        The caller's ``BEGIN EXCLUSIVE`` already serializes every writer, so
        no lock of its own is taken. ``None`` when another worker holds the
        row, exactly as :meth:`claim`.
        """
        record = connection.execute(
            "SELECT * FROM execution_outbox WHERE outbox_id = ?", (outbox_id,)
        ).fetchone()
        if record is None:
            raise KeyError(f"unknown outbox row: {outbox_id}")
        row = self._row_any(record)
        _check_claimable(row)
        if row.state is not OutboxState.DISPATCH_PENDING:
            return None
        moment = _now(now)
        connection.execute(
            "UPDATE execution_outbox SET state = ?, worker_id = ?, "
            "claimed_at = ? WHERE outbox_id = ?",
            (OutboxState.DISPATCHING.value, worker_id, moment.isoformat(), outbox_id),
        )
        return replace(row, state=OutboxState.DISPATCHING, worker_id=worker_id,
                       claimed_at=moment)

    @classmethod
    def _row_any(cls, record: sqlite3.Row | tuple) -> OutboxRow:
        """Parse a row from a caller connection, which may lack row_factory."""
        if not isinstance(record, sqlite3.Row):
            columns = (
                "outbox_id", "proposal_id", "tenant_id", "item_id",
                "idempotency_key", "tool_name", "tool_call_hash", "grant_jti",
                "state", "attempt_no", "created_at", "worker_id", "claimed_at",
                "settled_at", "detail", "tool_call_json", "projection_json",
                "projected_at", "authorization_expires_at", "requested_by",
            )
            record = dict(zip(columns, record, strict=True))  # type: ignore[assignment]
        return cls._row(record)  # type: ignore[arg-type]


# Each of these waits for a row another process is changing, then decides on
# what it reads. Under a database default of REPEATABLE READ the wait ends in
# a serialization failure instead, and a worker whose tool has already run
# could not record the outcome.
_READ_COMMITTED = "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"


class PostgresExecutionOutbox(ExecutionOutbox):
    """Multi-worker durable outbox.

    Atomicity comes from ``SELECT ... FOR UPDATE`` on the row inside one
    transaction — the same contract ``PostgresTenantChain`` uses: two
    workers cannot both claim a row, and a retried authorization cannot
    insert a second intent (``UNIQUE (tenant_id, idempotency_key)`` is the
    second line of defense).

    This is the adapter a multi-worker deployment needs; the SQLite one is
    single-node by construction. Contract-tested against a real Postgres
    service in CI with a hard no-skip check, so "the multi-worker adapter
    is unverified" cannot quietly become true.
    """

    _SELECT = "SELECT " + ", ".join(_COLUMNS) + " FROM execution_outbox"

    def __init__(self, dsn: str) -> None:
        import psycopg  # type: ignore[import-not-found]

        from remora.persistence import pg_schema

        self._psycopg = psycopg
        self._dsn = dsn
        with psycopg.connect(dsn) as conn:
            if self._schema_complete(conn):
                # The statements below need the table to themselves even when
                # they change nothing: a replica starting under load waited
                # for every open transaction, or deadlocked with one.
                return
            conn.rollback()
            # Additive migration (issue #82): pre-existing tables gain the
            # columns; existing rows read as NULL.
            pg_schema.create(conn, "execution_outbox", POSTGRES_DDL, *(
                f"ALTER TABLE execution_outbox ADD COLUMN IF NOT EXISTS {column} TEXT"
                for column in ("tool_call_json", "projection_json", "projected_at",
                               "authorization_expires_at", "requested_by")))
            conn.commit()

    @staticmethod
    def _schema_complete(conn: Any) -> bool:
        columns = {row[0] for row in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE "
            "table_schema = current_schema() AND table_name = 'execution_outbox'").fetchall()}
        index = conn.execute(
            "SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND "
            "indexname = 'execution_outbox_pending_idx'").fetchone()
        return index is not None and columns.issuperset(_COLUMNS)

    @staticmethod
    def _row_tuple(record: tuple) -> OutboxRow:
        data = dict(zip(_COLUMNS, record, strict=True))

        def _dt(value: str | None) -> datetime | None:
            return datetime.fromisoformat(value) if value else None

        return OutboxRow(
            outbox_id=data["outbox_id"],
            proposal_id=data["proposal_id"],
            tenant_id=data["tenant_id"],
            item_id=data["item_id"],
            idempotency_key=data["idempotency_key"],
            tool_name=data["tool_name"],
            tool_call_hash=data["tool_call_hash"],
            grant_jti=data["grant_jti"],
            state=OutboxState(data["state"]),
            attempt_no=int(data["attempt_no"]),
            created_at=_dt(data["created_at"]),  # type: ignore[arg-type]
            worker_id=data["worker_id"],
            claimed_at=_dt(data["claimed_at"]),
            settled_at=_dt(data["settled_at"]),
            detail=data["detail"],
            tool_call_json=data.get("tool_call_json"),
            projection_json=data.get("projection_json"),
            projected_at=_dt(data.get("projected_at")),
            authorization_expires_at=_dt(data.get("authorization_expires_at")),
            requested_by=data.get("requested_by"),
        )

    def record_intent(
        self,
        *,
        proposal_id: str,
        tenant_id: str,
        item_id: str,
        tool_name: str,
        tool_call_hash: str,
        grant_jti: str,
        attempt_no: int = 1,
        now: datetime | None = None,
        tool_call_json: str | None = None,
        authorization_expires_at: datetime | None = None,
        requested_by: str | None = None,
    ) -> OutboxRow:
        with self._psycopg.connect(self._dsn) as conn:
            with conn.transaction():
                conn.execute(_READ_COMMITTED)
                return self.record_intent_enlisted(
                    conn,
                    proposal_id=proposal_id,
                    tenant_id=tenant_id,
                    item_id=item_id,
                    tool_name=tool_name,
                    tool_call_hash=tool_call_hash,
                    grant_jti=grant_jti,
                    attempt_no=attempt_no,
                    now=now,
                    tool_call_json=tool_call_json,
                    authorization_expires_at=authorization_expires_at,
                    requested_by=requested_by,
                )

    def record_intent_enlisted(
        self,
        connection: Any,  # psycopg.Connection; loose to avoid a hard import
        *,
        proposal_id: str,
        tenant_id: str,
        item_id: str,
        tool_name: str,
        tool_call_hash: str,
        grant_jti: str,
        attempt_no: int = 1,
        now: datetime | None = None,
        tool_call_json: str | None = None,
        authorization_expires_at: datetime | None = None,
        requested_by: str | None = None,
    ) -> OutboxRow:
        """Record the intent inside the caller's open transaction.

        Same guarantee as the SQLite adapter: the row commits with the
        caller's authorization write and rolls back with it. Issues no
        transaction-control statement of its own — the caller owns the
        transaction.
        """
        key = idempotency_key(proposal_id, tool_call_hash, attempt_no)
        stored = (self._SELECT + " WHERE tenant_id = %s AND idempotency_key = %s",
                  (tenant_id, key))
        found = connection.execute(*stored).fetchone()
        if found is not None:
            return self._row_tuple(found)
        connection.execute(
            "INSERT INTO execution_outbox (outbox_id, proposal_id, tenant_id, "
            "item_id, idempotency_key, tool_name, tool_call_hash, grant_jti, "
            "state, attempt_no, created_at, tool_call_json, "
            "authorization_expires_at, requested_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            # A concurrent retry may insert between the read and this. A
            # unique violation would abort the caller's transaction too.
            "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING",
            (str(uuid.uuid4()), proposal_id, tenant_id, item_id, key, tool_name,
             tool_call_hash, grant_jti, OutboxState.DISPATCH_PENDING.value,
             attempt_no, _now(now).isoformat(), tool_call_json,
             authorization_expires_at.isoformat()
             if authorization_expires_at else None, requested_by),
        )
        return self._row_tuple(connection.execute(*stored).fetchone())

    def claim_enlisted(
        self, connection: Any, outbox_id: str, *, worker_id: str,
        now: datetime | None = None,
    ) -> OutboxRow | None:
        """:meth:`claim` on the caller's open transaction; never commits.

        The row lock (``FOR UPDATE``) is held until the caller commits or
        rolls back, so a second admitter waits and then sees the row claimed.
        """
        record = connection.execute(
            self._SELECT + " WHERE outbox_id = %s FOR UPDATE", (outbox_id,),
        ).fetchone()
        if record is None:
            raise KeyError("unknown outbox row: " + outbox_id)
        row = self._row_tuple(record)
        _check_claimable(row)
        if row.state is not OutboxState.DISPATCH_PENDING:
            return None
        moment = _now(now)
        connection.execute(
            "UPDATE execution_outbox SET state = %s, worker_id = %s, "
            "claimed_at = %s WHERE outbox_id = %s",
            (OutboxState.DISPATCHING.value, worker_id, moment.isoformat(), outbox_id),
        )
        return replace(row, state=OutboxState.DISPATCHING, worker_id=worker_id,
                       claimed_at=moment)

    def claim(
        self, outbox_id: str, *, worker_id: str, now: datetime | None = None
    ) -> OutboxRow | None:
        with self._psycopg.connect(self._dsn) as conn:
            with conn.transaction():
                conn.execute(_READ_COMMITTED)
                record = conn.execute(
                    self._SELECT + " WHERE outbox_id = %s FOR UPDATE",
                    (outbox_id,),
                ).fetchone()
                if record is None:
                    raise KeyError("unknown outbox row: " + outbox_id)
                row = self._row_tuple(record)
                _check_claimable(row)
                if row.state is not OutboxState.DISPATCH_PENDING:
                    return None
                conn.execute(
                    "UPDATE execution_outbox SET state = %s, worker_id = %s, "
                    "claimed_at = %s WHERE outbox_id = %s",
                    (OutboxState.DISPATCHING.value, worker_id,
                     _now(now).isoformat(), outbox_id),
                )
        return self.get(outbox_id)

    def settle(
        self,
        outbox_id: str,
        state: OutboxState,
        *,
        detail: str | None = None,
        now: datetime | None = None,
        projection_json: str | None = None,
    ) -> OutboxRow:
        with self._psycopg.connect(self._dsn) as conn:
            with conn.transaction():
                conn.execute(_READ_COMMITTED)
                record = conn.execute(
                    self._SELECT + " WHERE outbox_id = %s FOR UPDATE",
                    (outbox_id,),
                ).fetchone()
                if record is None:
                    raise KeyError("unknown outbox row: " + outbox_id)
                _check_settleable(self._row_tuple(record), state)
                conn.execute(
                    "UPDATE execution_outbox SET state = %s, detail = %s, "
                    "settled_at = %s, projection_json = %s "
                    "WHERE outbox_id = %s",
                    (state.value, detail, _now(now).isoformat(),
                     projection_json, outbox_id),
                )
        return self.get(outbox_id)

    def reconcile_stale(
        self,
        tenant_id: str,
        *,
        older_than: timedelta,
        now: datetime | None = None,
    ) -> list[OutboxRow]:
        moment = _now(now)
        cutoff = moment - older_than
        with self._psycopg.connect(self._dsn) as conn:
            records = conn.execute(
                self._SELECT + " WHERE tenant_id = %s AND state = %s",
                (tenant_id, OutboxState.DISPATCHING.value),
            ).fetchall()
        out: list[OutboxRow] = []
        for record in records:
            row = self._row_tuple(record)
            if row.claimed_at is not None and row.claimed_at > cutoff:
                continue
            settled = _unknown_if_still_dispatching(
                self.settle, row, moment)
            if settled is not None:
                out.append(settled)
        return out

    def mark_projected(
        self, outbox_id: str, *, now: datetime | None = None
    ) -> OutboxRow:
        with self._psycopg.connect(self._dsn) as conn:
            with conn.transaction():
                conn.execute(_READ_COMMITTED)
                record = conn.execute(
                    self._SELECT + " WHERE outbox_id = %s FOR UPDATE",
                    (outbox_id,),
                ).fetchone()
                if record is None:
                    raise KeyError("unknown outbox row: " + outbox_id)
                if not self._row_tuple(record).is_terminal:
                    raise ValueError(
                        f"outbox row {outbox_id} is not terminal; only a "
                        "terminal row can be marked projected"
                    )
                conn.execute(
                    "UPDATE execution_outbox SET projected_at = %s "
                    "WHERE outbox_id = %s",
                    (_now(now).isoformat(), outbox_id),
                )
        return self.get(outbox_id)

    def unprojected_terminal(self, tenant_id: str) -> list[OutboxRow]:
        states = tuple(sorted(s.value for s in TERMINAL_STATES))
        with self._psycopg.connect(self._dsn) as conn:
            records = conn.execute(
                self._SELECT + " WHERE tenant_id = %s "
                "AND state = ANY(%s) AND projected_at IS NULL "
                "ORDER BY created_at",
                (tenant_id, list(states)),
            ).fetchall()
        return [self._row_tuple(r) for r in records]

    def get(self, outbox_id: str) -> OutboxRow:
        with self._psycopg.connect(self._dsn) as conn:
            record = conn.execute(
                self._SELECT + " WHERE outbox_id = %s", (outbox_id,)
            ).fetchone()
        if record is None:
            raise KeyError("unknown outbox row: " + outbox_id)
        return self._row_tuple(record)

    def pending(self, tenant_id: str) -> list[OutboxRow]:
        with self._psycopg.connect(self._dsn) as conn:
            records = conn.execute(
                self._SELECT + " WHERE tenant_id = %s AND state = %s "
                "ORDER BY created_at",
                (tenant_id, OutboxState.DISPATCH_PENDING.value),
            ).fetchall()
        return [self._row_tuple(r) for r in records]

    def tenants(self) -> list[str]:
        with self._psycopg.connect(self._dsn) as conn:
            records = conn.execute(
                "SELECT DISTINCT tenant_id FROM execution_outbox "
                "ORDER BY tenant_id"
            ).fetchall()
        return [str(r[0]) for r in records]

    def rows_for_proposal(self, tenant_id: str, proposal_id: str) -> list[OutboxRow]:
        with self._psycopg.connect(self._dsn) as conn:
            records = conn.execute(
                self._SELECT + " WHERE tenant_id = %s AND proposal_id = %s "
                "ORDER BY created_at",
                (tenant_id, proposal_id),
            ).fetchall()
        return [self._row_tuple(r) for r in records]

    def rows_created_in(
        self, tenant_id: str, *, start: datetime, end: datetime
    ) -> list[OutboxRow]:
        with self._psycopg.connect(self._dsn) as conn:
            records = conn.execute(
                self._SELECT + " WHERE tenant_id = %s", (tenant_id,)
            ).fetchall()
        return _in_window((self._row_tuple(r) for r in records), tenant_id,
                          start, end)

    def reconcile_unclaimed(
        self,
        tenant_id: str,
        *,
        older_than: timedelta,
        now: datetime | None = None,
    ) -> list[OutboxRow]:
        """Multi-worker twin of the never-dispatched reconciliation."""
        moment = _now(now)
        cutoff = moment - older_than
        with self._psycopg.connect(self._dsn) as conn:
            records = conn.execute(
                self._SELECT + " WHERE tenant_id = %s AND state = %s",
                (tenant_id, OutboxState.DISPATCH_PENDING.value),
            ).fetchall()
        out: list[OutboxRow] = []
        for record in records:
            row = self._row_tuple(record)
            if row.created_at > cutoff:
                continue
            with self._psycopg.connect(self._dsn) as conn:
                with conn.transaction():
                    conn.execute(_READ_COMMITTED)
                    locked = conn.execute(
                        self._SELECT + " WHERE outbox_id = %s FOR UPDATE",
                        (row.outbox_id,),
                    ).fetchone()
                    if locked is None:
                        continue
                    projection = _never_dispatched_projection(
                        self._row_tuple(locked))
                    if projection is None:
                        continue
                    conn.execute(
                        "UPDATE execution_outbox SET state = %s, detail = %s, "
                        "settled_at = %s, projection_json = %s "
                        "WHERE outbox_id = %s",
                        (OutboxState.FAILED.value, _NEVER_DISPATCHED_DETAIL,
                         moment.isoformat(), projection, row.outbox_id),
                    )
            out.append(self.get(row.outbox_id))
        return out
