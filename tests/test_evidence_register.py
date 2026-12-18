"""X-23: the evidence register is append-only and tamper-evident (separate from the review queue)."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from remora.execution.evidence_register import SQLiteEvidenceRegister, record_digest
from remora.execution.evidence_resolution import EvidenceResolutionRecord

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def rec(rid="r1", obs="a" * 64, **kw):
    base = dict(record_id=rid, observation_hash=obs, signal_ids=("counterfactual_failed",),
                evidence_ref="ev://1", evidence_digest="b" * 64, policy_version="pv1",
                verifier="v-1", reason="checked", issued_at=NOW, expires_at=NOW + timedelta(minutes=10))
    base.update(kw)
    return EvidenceResolutionRecord(**base)


@pytest.fixture
def reg(tmp_path):
    return SQLiteEvidenceRegister(str(tmp_path / "e.db"))


def test_append_returns_a_digest_and_get_returns_the_same_record(reg):
    d = reg.append("tn", rec())
    got = reg.get("tn", "r1")
    assert got is not None and got[0] == rec() and got[1] == d and len(d) == 64


def test_records_are_found_by_observation_and_tenant(reg):
    reg.append("tn", rec("r1")); reg.append("tn", rec("r2")); reg.append("tn", rec("r3", obs="c" * 64))
    reg.append("other", rec("r4"))
    assert [r.record_id for r, _ in reg.for_observation("tn", "a" * 64)] == ["r1", "r2"]
    assert reg.for_observation("other", "a" * 64)[0][0].record_id == "r4"
    assert reg.get("other", "r1") is None


def test_a_record_id_cannot_be_reused(reg):
    reg.append("tn", rec())
    with pytest.raises(Exception):
        reg.append("tn", rec(reason="different"))


def test_update_and_delete_are_refused_by_the_database(reg, tmp_path):
    reg.append("tn", rec())
    con = sqlite3.connect(str(tmp_path / "e.db"))
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE evidence_resolution SET reason='x'")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM evidence_resolution")


def test_a_tampered_row_is_not_returned(reg, tmp_path):
    reg.append("tn", rec())
    con = sqlite3.connect(str(tmp_path / "e.db"))
    con.execute("DROP TRIGGER evidence_resolution_no_update")
    con.execute("UPDATE evidence_resolution SET reason='changed' WHERE record_id='r1'")
    con.commit()
    assert reg.get("tn", "r1") is None
    assert reg.for_observation("tn", "a" * 64) == []


def test_the_digest_binds_every_field_one_at_a_time():
    base = record_digest(rec())
    variants = [{"reason": "x"}, {"verifier": "v-2"}, {"policy_version": "pv2"},
                {"signal_ids": ("coercion_detected",)}, {"expires_at": NOW + timedelta(minutes=11)},
                {"issued_at": NOW + timedelta(seconds=1)}, {"evidence_digest": "d" * 64},
                {"evidence_ref": "ev://2"}, {"observation_hash": "c" * 64}]
    changed = {record_digest(rec(**v)) for v in variants}
    assert base not in changed and len(changed) == len(variants)
    assert record_digest(rec()) == base
