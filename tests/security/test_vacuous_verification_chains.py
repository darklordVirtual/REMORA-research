# SPDX-License-Identifier: BUSL-1.1
"""Vacuous success in the library chain verifiers (AUD-VAC, second round).

Every verifier below returned success for an empty chain, and none could see
a chain whose newest entries were removed. An empty chain now fails unless
the caller says an empty one is expected (``allow_empty``), the first entry
must be a genesis entry, and an ``expected_head`` held outside the chain
makes a cut tail visible. Integrity of what is present is still all a chain
can show by itself; completeness needs that outside expectation.
"""
from __future__ import annotations

import dataclasses
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from remora.audit.anchor import AnchorRecord, verify_anchor_signature
from remora.audit.checkpoint import make_checkpoint, verify_checkpoint_chain
from remora.audit.hash_chain import AuditHashChain
from remora.audit.merkle import sign_root, verify_root_record, verify_signed_root
from remora.audit.provenance_dag import ProvenanceDAG
from remora.enforcement.gate import EnforcementGate
from remora.governance.audit_chain import RemoraAuditChain
from remora.governance.degradation import ChainedEventLog, DegradationRecorder, GovernanceLink
from remora.governance.tenant_chain import verify_exported_chain
from remora.shadow.replay import verify_envelope_hash_chain
from tests.test_review_fixes_chain import _env

_REPO = Path(__file__).resolve().parents[2]


# -- AuditHashChain --------------------------------------------------------------

def _hash_chain(n: int) -> AuditHashChain:
    chain = AuditHashChain()
    for i in range(n):
        chain.append(timestamp=f"t{i}", question_hash="q", action="accept",
                     trust_score=0.5, phase="p")
    return chain


def test_hash_chain_empty_is_not_verified() -> None:
    assert AuditHashChain().verify() is False
    assert AuditHashChain().verify(allow_empty=True) is True


def test_hash_chain_cut_head_is_not_verified() -> None:
    chain = _hash_chain(4)
    chain._entries = chain._entries[1:]
    assert chain.verify() is False


def test_hash_chain_cut_tail_needs_the_expected_head() -> None:
    chain = _hash_chain(4)
    head = chain.entries()[-1].entry_hash
    assert chain.verify(expected_head=head) is True
    chain._entries = chain._entries[:2]
    assert chain.verify() is True  # integrity of the prefix only
    assert chain.verify(expected_head=head) is False


# -- RemoraAuditChain --------------------------------------------------------------

def test_audit_chain_empty_is_not_verified() -> None:
    ok, problems = RemoraAuditChain().verify()
    assert not ok and problems == ["empty_chain: no entry to verify"]
    assert RemoraAuditChain().verify(allow_empty=True) == (True, [])


def test_audit_chain_cut_tail_needs_the_expected_head() -> None:
    chain = RemoraAuditChain()
    for i in range(3):
        chain.append(_env(f"r{i}"))
    head = chain.prev_hash
    chain._entries = chain._entries[:2]
    assert chain.verify()[0] is True
    ok, problems = chain.verify(expected_head=head)
    assert not ok and problems[0].startswith("head_mismatch")


def test_audit_chain_signature_without_a_key_is_not_a_pass() -> None:
    keyed = RemoraAuditChain(secret_key=b"k" * 32)
    keyed.append(_env())
    unkeyed = RemoraAuditChain()
    unkeyed._entries = list(keyed)
    ok, problems = unkeyed.verify()
    assert not ok and "signature_unverifiable" in problems[0]
    forged = RemoraAuditChain()
    forged.append(_env())
    forged._entries[0] = dataclasses.replace(forged._entries[0], signature="forged")
    assert forged.verify()[0] is False


# -- ChainedEventLog, DegradationRecorder ------------------------------------------

def test_event_log_empty_and_cut_tail() -> None:
    log = ChainedEventLog()
    assert log.verify() == (False, ["empty_chain"])
    assert log.verify(allow_empty=True) == (True, [])
    for i in range(3):
        log.append("k", {"i": i})
    head = log.events[-1].entry_hash
    log._events = log._events[:2]
    assert log.verify()[0] is True
    assert log.verify(expected_head=head) == (False, ["head_mismatch"])


def test_degradation_recorder_passes_the_expectation_through() -> None:
    rec = DegradationRecorder()
    assert rec.verify_chain() == (False, ["empty_chain"])
    assert rec.verify_chain(allow_empty=True) == (True, [])
    rec.link_down(GovernanceLink.TELEMETRY, "probe")
    assert rec.verify_chain(expected_head=rec.events[-1].entry_hash) == (True, [])


# -- checkpoints ------------------------------------------------------------------

_L = ["a" * 64, "b" * 64, "c" * 64, "d" * 64]


def _checkpoints():
    c1 = make_checkpoint(_L[:2], 0)
    c2 = make_checkpoint(_L[2:3], 2, c1)
    c3 = make_checkpoint(_L[3:], 3, c2)
    return c1, c2, c3


def test_checkpoint_chain_empty_is_not_verified() -> None:
    assert verify_checkpoint_chain([]) == (False, ["empty_chain"])
    assert verify_checkpoint_chain([], allow_empty=True) == (True, [])


def test_checkpoint_chain_without_its_first_checkpoint_is_unanchored() -> None:
    c1, c2, c3 = _checkpoints()
    assert verify_checkpoint_chain([c1, c2, c3]) == (True, [])
    ok, problems = verify_checkpoint_chain([c2, c3])
    assert not ok and problems == ["unanchored_start_at:0"]
    assert verify_checkpoint_chain([c2, c3], first_prev_root=c1.root) == (True, [])
    ok, problems = verify_checkpoint_chain([c2, c3], first_prev_root="f" * 64)
    assert not ok and problems == ["linkage_break_at:0"]


def test_checkpoint_chain_cut_tail_needs_the_expected_root() -> None:
    c1, c2, c3 = _checkpoints()
    assert verify_checkpoint_chain([c1, c2], expected_last_root=c3.root) == (
        False, ["head_mismatch"])


def test_checkpoint_generator_refuses_an_empty_log(tmp_path: Path) -> None:
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    proc = subprocess.run([sys.executable, str(_REPO / "scripts" / "generate_audit_checkpoints.py"),
                           "--input", str(empty), "--output", str(tmp_path / "cp.jsonl")],
                          capture_output=True, text=True, cwd=_REPO)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert not (tmp_path / "cp.jsonl").exists()


def test_envelope_hash_chain_of_nothing_is_not_verified() -> None:
    assert verify_envelope_hash_chain([]) is False


# -- consumed-grant ledger -----------------------------------------------------------

def _gate(tmp_path: Path) -> tuple[EnforcementGate, str]:
    db = str(tmp_path / "ledger.db")
    return EnforcementGate(strict=False, db_path=db), db


def test_ledger_wiped_with_its_watermark_is_not_intact(tmp_path: Path) -> None:
    gate, db = _gate(tmp_path)
    fresh = gate.verify_ledger()
    assert fresh["intact"] is True and fresh["empty"] is True
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO pep_consumed(jti) VALUES('j')")
        conn.execute("UPDATE pep_ledger_watermark SET issued_count = 1 WHERE id = 1")
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM pep_consumed")
        conn.execute("DELETE FROM pep_ledger_watermark")
    report = gate.verify_ledger()
    assert report["intact"] is False
    assert any(p.startswith("watermark_missing") for p in report["problems"])


def test_ledger_rewound_in_place_needs_the_external_mark(tmp_path: Path) -> None:
    gate, db = _gate(tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO pep_consumed(jti) VALUES('j')")
        conn.execute("UPDATE pep_ledger_watermark SET issued_count = 1 WHERE id = 1")
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM pep_consumed")
        conn.execute("UPDATE pep_ledger_watermark SET issued_count = 0 WHERE id = 1")
    assert gate.verify_ledger()["intact"] is True  # consistent with itself
    report = gate.verify_ledger(expected_high_water_mark=1)
    assert report["intact"] is False


# -- empty keys ------------------------------------------------------------------------

def test_an_empty_key_verifies_nothing() -> None:
    root = "e" * 64
    assert verify_signed_root(root, sign_root(root, key=""), key="") is False
    assert verify_root_record({"merkle_root": root, "signature": sign_root(root, key="")},
                              key="") is False
    record = AnchorRecord(root_hash=root, entry_count=1, chain_valid=True,
                          signature="x", signature_algorithm="hmac-sha256")
    assert verify_anchor_signature(record, signing_key="") is False


# -- provenance DAG ------------------------------------------------------------------------

def test_provenance_dag_detects_an_edited_node_and_refuses_empty() -> None:
    assert ProvenanceDAG().verify_integrity() == (False, ["empty DAG: nothing to verify"])
    assert ProvenanceDAG().verify_integrity(allow_empty=True) == (True, [])
    dag = ProvenanceDAG()
    root = dag.add_node("h1", outcome="ESCALATED")
    child = dag.add_node("h2", parent_ids=[root.node_id], edge_types=["evidence"])
    assert dag.verify_integrity() == (True, [])
    assert dag.extract_subtree(child.node_id).verify_integrity() == (True, [])
    dag._nodes[root.node_id] = dataclasses.replace(root, outcome="ACCEPTED")
    ok, problems = dag.verify_integrity()
    assert not ok and any("content does not match" in p for p in problems)


# -- exported chain, anchor CLI ------------------------------------------------------------

def test_exported_chain_with_no_rows_is_not_verified() -> None:
    assert verify_exported_chain([]) == (False, ["empty_chain"])


def test_anchor_cli_refuses_an_unsigned_record_unless_told(tmp_path: Path) -> None:
    from remora.audit.anchor import AuditAnchor
    from remora.audit.hash_chain import AuditHashChain as _Chain

    chain = _Chain()
    chain.append(timestamp="t0", question_hash="q", action="accept", trust_score=0.5, phase="p")
    log = tmp_path / "audit.jsonl"
    log.write_text("\n".join(json.dumps(d) for d in chain.to_dicts()) + "\n", encoding="utf-8")
    observed = AuditAnchor(str(log)).anchor()
    assert observed.chain_valid is True, observed
    rec = tmp_path / "anchor.json"
    rec.write_text(json.dumps({k: getattr(observed, k) for k in
                               ("root_hash", "entry_count", "chain_valid",
                                "broken_at_index", "error_message")}), encoding="utf-8")
    cmd = [sys.executable, str(_REPO / "scripts" / "verify_audit_anchor.py"),
           "--audit-jsonl", str(log), "--anchor-record", str(rec)]
    assert subprocess.run(cmd, capture_output=True, text=True, cwd=_REPO).returncode == 1
    allowed = subprocess.run([*cmd, "--allow-unsigned"], capture_output=True, text=True, cwd=_REPO)
    assert allowed.returncode == 0, allowed.stdout + allowed.stderr
    assert "not checked" in allowed.stdout


@pytest.mark.parametrize("n", [1, 3])
def test_positive_controls_still_verify(n: int) -> None:
    assert _hash_chain(n).verify() is True
    log = ChainedEventLog()
    for i in range(n):
        log.append("k", {"i": i})
    assert log.verify() == (True, [])
