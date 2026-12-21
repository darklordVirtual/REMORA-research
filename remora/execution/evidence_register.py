# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Append-only register of EvidenceResolutionRecords (X-23).

Separate from the review queue by design: a resolution is a record of evidence, not a state of an
item, and the item only REFERENCES it (record id and digest). Rows are written once; the database
refuses UPDATE and DELETE; every read recomputes the digest from the stored columns and returns
nothing for a row whose digest no longer matches (tamper evidence, not tamper prevention for
someone with write access to the file). SQLite only in this slice; a PostgreSQL backend is not
implemented, and the route refuses to enable the feature without a SQLite database.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime

from remora.execution.evidence_resolution import EvidenceResolutionRecord

__all__ = ["SQLiteEvidenceRegister", "record_digest"]


def _canonical(record: EvidenceResolutionRecord) -> str:
    return json.dumps({
        "record_id": record.record_id,
        "observation_hash": record.observation_hash,
        "signal_ids": list(record.signal_ids),
        "evidence_ref": record.evidence_ref,
        "evidence_digest": record.evidence_digest,
        "policy_version": record.policy_version,
        "verifier": record.verifier,
        "reason": record.reason,
        "issued_at": record.issued_at.isoformat(),
        "expires_at": record.expires_at.isoformat(),
    }, sort_keys=True, separators=(",", ":"))


def record_digest(record: EvidenceResolutionRecord) -> str:
    return hashlib.sha256(_canonical(record).encode("utf-8")).hexdigest()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS evidence_resolution (
    tenant TEXT NOT NULL,
    record_id TEXT NOT NULL,
    observation_hash TEXT NOT NULL,
    signal_ids TEXT NOT NULL,
    evidence_ref TEXT NOT NULL,
    evidence_digest TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    verifier TEXT NOT NULL,
    reason TEXT NOT NULL,
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    digest TEXT NOT NULL,
    PRIMARY KEY (tenant, record_id)
);
CREATE INDEX IF NOT EXISTS evidence_resolution_obs ON evidence_resolution (tenant, observation_hash);
CREATE TRIGGER IF NOT EXISTS evidence_resolution_no_update BEFORE UPDATE ON evidence_resolution
BEGIN SELECT RAISE(ABORT, 'evidence register is append-only'); END;
CREATE TRIGGER IF NOT EXISTS evidence_resolution_no_delete BEFORE DELETE ON evidence_resolution
BEGIN SELECT RAISE(ABORT, 'evidence register is append-only'); END;
"""


class SQLiteEvidenceRegister:
    def __init__(self, path: str) -> None:
        self._path = path
        self._lock = threading.Lock()
        with self._connect() as con:
            con.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=30)

    def append(self, tenant: str, record: EvidenceResolutionRecord) -> str:
        digest = record_digest(record)
        with self._lock, self._connect() as con:
            con.execute(
                "INSERT INTO evidence_resolution VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (tenant, record.record_id, record.observation_hash, json.dumps(list(record.signal_ids)),
                 record.evidence_ref, record.evidence_digest, record.policy_version, record.verifier,
                 record.reason, record.issued_at.isoformat(), record.expires_at.isoformat(), digest))
        return digest

    @staticmethod
    def _row(row: tuple) -> tuple[EvidenceResolutionRecord, str] | None:
        rec = EvidenceResolutionRecord(
            record_id=row[1], observation_hash=row[2], signal_ids=tuple(json.loads(row[3])),
            evidence_ref=row[4], evidence_digest=row[5], policy_version=row[6], verifier=row[7],
            reason=row[8], issued_at=datetime.fromisoformat(row[9]), expires_at=datetime.fromisoformat(row[10]))
        return (rec, row[11]) if record_digest(rec) == row[11] else None

    def get(self, tenant: str, record_id: str) -> tuple[EvidenceResolutionRecord, str] | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM evidence_resolution WHERE tenant=? AND record_id=?",
                              (tenant, record_id)).fetchone()
        return self._row(row) if row else None

    def for_observation(self, tenant: str, observation_hash: str) -> list[tuple[EvidenceResolutionRecord, str]]:
        with self._connect() as con:
            rows = con.execute("SELECT * FROM evidence_resolution WHERE tenant=? AND observation_hash=? "
                               "ORDER BY issued_at, record_id", (tenant, observation_hash)).fetchall()
        return [x for x in (self._row(r) for r in rows) if x is not None]
