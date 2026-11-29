# SPDX-License-Identifier: BUSL-1.1
"""Vacuous success in the offline envelope-chain verifier (AUD-VAC).

A verifier that reports success after examining nothing is worse than no
verifier: the green result is read as evidence. Before this change,
``scripts/verify_envelope_chain.py`` exited 0 ("chain valid") for

* a Worker export with no rows (``[]`` or ``{"rows": []}``),
* a SQLite store with no records for the tenant (a typo in ``--tenant``),
* a ``--store-db`` path that did not exist: the store created an empty
  database at that path, and the empty database then verified.

It also had no way to say whether the records it verified were all the
records: a chain with its tail removed is still internally consistent.
Integrity of what was supplied and completeness of what was expected are
different claims, and only the first can be established from the records
alone. ``--expect-count`` and ``--expect-head`` take an expectation held
outside the trail (an anchor, a checkpoint, a count the producer signed); the
verifier cannot know whether that source is trustworthy, and says so.

Exit codes after the change: 0 verified, 1 broken or incomplete against the
expectation, 2 unreadable input, 3 nothing verified (empty trail).
``--allow-empty`` lets a caller that knows a session was legitimately empty
accept that, and the result still says ``EMPTY``, never ``VERIFIED``.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from remora.adapters.storage import SQLiteControlPlaneStore
from remora.governance.tenant_chain import compute_entry_hash_from_canonical

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "verify_envelope_chain.py"


def _canonical(data: object) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def _worker_rows(count: int, tenant: str = "t1") -> list[dict]:
    rows: list[dict] = []
    previous = "0" * 64
    for seq in range(count):
        canonical = _canonical({
            "audit": {"tenant_id": tenant, "hash": None, "previous_hash": previous},
            "gate": {"outcome": "accept"},
            "request": {"request_id": f"req-{seq}"},
        })
        created_at = f"2026-08-03T10:{seq:02d}:00.000Z"
        entry_hash = compute_entry_hash_from_canonical(previous, canonical, tenant, seq, created_at)
        rows.append({"sequence_no": seq, "created_at": created_at,
                     "envelope_canonical": canonical, "previous_hash": previous,
                     "entry_hash": entry_hash, "signature": ""})
        previous = entry_hash
    return rows


def _write(tmp_path: Path, name: str, payload: object) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _store(tmp_path: Path, count: int, tenant: str = "shadow") -> Path:
    db = tmp_path / "store.db"
    store = SQLiteControlPlaneStore(db_path=str(db))
    previous: str | None = None
    for i in range(count):
        current = f"{i + 1:064x}"
        store.save_decision(
            request_id=f"req-{i}", tenant_id=tenant, envelope={"i": i},
            audit_record={"request_id": f"req-{i}", "tenant_id": tenant,
                          "envelope_audit_hash": current,
                          "envelope_previous_hash": previous})
        previous = current
    return db


def _run(*args: str) -> tuple[int, dict]:
    proc = subprocess.run([sys.executable, str(_SCRIPT), *args, "--json"],
                          capture_output=True, text=True, cwd=_REPO)
    try:
        body = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        body = {"_stdout": proc.stdout}
    body["_stderr"] = proc.stderr
    return proc.returncode, body


# -- empty and missing input -------------------------------------------------

@pytest.mark.parametrize("payload", [[], {"rows": []}])
def test_empty_worker_export_is_not_verified(tmp_path: Path, payload: object) -> None:
    code, body = _run("--worker-export", str(_write(tmp_path, "e.json", payload)))
    assert code == 3, body
    assert body["verification_status"] == "EMPTY"
    assert body["records_checked"] == 0
    assert body["chain_valid"] is False


def test_empty_tenant_in_store_is_not_verified(tmp_path: Path) -> None:
    db = _store(tmp_path, 2, tenant="shadow")
    code, body = _run("--store-db", str(db), "--tenant", "shadw")  # typo
    assert code == 3, body
    assert body["verification_status"] == "EMPTY"


def test_missing_store_db_is_an_input_error_and_is_not_created(tmp_path: Path) -> None:
    db = tmp_path / "does-not-exist.db"
    code, body = _run("--store-db", str(db))
    assert code == 2, body
    assert not db.exists(), "the verifier must not create the evidence it verifies"


def test_store_db_that_is_not_sqlite_is_an_input_error(tmp_path: Path) -> None:
    db = tmp_path / "garbage.db"
    db.write_bytes(b"this is not a database" * 100)
    code, body = _run("--store-db", str(db))
    assert code == 2, body


def test_missing_worker_export_is_an_input_error(tmp_path: Path) -> None:
    code, _ = _run("--worker-export", str(tmp_path / "missing.json"))
    assert code == 2


def test_malformed_worker_export_is_an_input_error(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    assert _run("--worker-export", str(path))[0] == 2


def test_worker_export_rows_that_are_not_objects_are_an_input_error(tmp_path: Path) -> None:
    assert _run("--worker-export", str(_write(tmp_path, "s.json", ["a", "b"])))[0] == 2


def test_empty_jsonl_trail_is_not_verified(tmp_path: Path) -> None:
    path = tmp_path / "e.jsonl"
    path.write_text("\n", encoding="utf-8")
    code, body = _run("--envelopes", str(path))
    assert code == 3, body
    assert body["verification_status"] == "EMPTY"


def test_allow_empty_accepts_a_legitimately_empty_session_without_calling_it_verified(
        tmp_path: Path) -> None:
    code, body = _run("--worker-export", str(_write(tmp_path, "e.json", [])),
                      "--allow-empty", "--expect-count", "0")
    assert code == 0, body
    assert body["verification_status"] == "EMPTY"
    assert body["completeness"] == "MATCHED"


def test_allow_empty_does_not_hide_a_missing_store(tmp_path: Path) -> None:
    code, _ = _run("--store-db", str(tmp_path / "nope.db"), "--allow-empty")
    assert code == 2


# -- positive controls ---------------------------------------------------------

def test_single_record_chain_verifies(tmp_path: Path) -> None:
    code, body = _run("--worker-export", str(_write(tmp_path, "c.json", _worker_rows(1))))
    assert code == 0, body
    assert body["verification_status"] == "VERIFIED"
    assert body["records_checked"] == 1
    # Nothing outside the trail was compared: integrity only.
    assert body["completeness"] == "NOT_CHECKED"
    assert body["signature_status"] == "UNSIGNED"


def test_complete_chain_matches_its_independent_expectation(tmp_path: Path) -> None:
    rows = _worker_rows(4)
    code, body = _run("--worker-export", str(_write(tmp_path, "c.json", {"rows": rows})),
                      "--expect-count", "4", "--expect-head", rows[-1]["entry_hash"])
    assert code == 0, body
    assert body["verification_status"] == "VERIFIED"
    assert body["completeness"] == "MATCHED"
    assert body["head_hash"] == rows[-1]["entry_hash"]


def test_store_chain_verifies_and_reports_head(tmp_path: Path) -> None:
    db = _store(tmp_path, 3)
    code, body = _run("--store-db", str(db), "--expect-count", "3")
    assert code == 0, body
    assert body["verification_status"] == "VERIFIED"
    assert body["completeness"] == "MATCHED"


# -- truncation, removal, reordering, duplication -------------------------------

def test_truncated_tail_is_consistent_but_incomplete_against_expectation(tmp_path: Path) -> None:
    rows = _worker_rows(4)
    head = rows[-1]["entry_hash"]
    path = _write(tmp_path, "t.json", rows[:3])
    # Without an expectation the prefix verifies: integrity, not completeness.
    code, body = _run("--worker-export", str(path))
    assert code == 0 and body["completeness"] == "NOT_CHECKED"
    code, body = _run("--worker-export", str(path), "--expect-count", "4")
    assert code == 1, body
    assert body["verification_status"] == "INCOMPLETE"
    assert body["completeness"] == "MISMATCH"
    code, body = _run("--worker-export", str(path), "--expect-head", head)
    assert code == 1 and body["verification_status"] == "INCOMPLETE"


def test_truncated_store_is_incomplete_against_expected_head(tmp_path: Path) -> None:
    db = _store(tmp_path, 3)
    code, body = _run("--store-db", str(db), "--expect-head", f"{9:064x}")
    assert code == 1, body
    assert body["verification_status"] == "INCOMPLETE"


def test_removed_intermediate_record_is_broken(tmp_path: Path) -> None:
    rows = _worker_rows(4)
    del rows[1]
    code, body = _run("--worker-export", str(_write(tmp_path, "r.json", rows)))
    assert code == 1 and body["verification_status"] == "BROKEN"


def test_reordered_rows_in_transport_are_put_back_by_sequence(tmp_path: Path) -> None:
    """The sequence number is inside the hash, so transport order is not evidence."""
    rows = _worker_rows(3)
    code, body = _run("--worker-export", str(_write(tmp_path, "o.json", rows[::-1])))
    assert code == 0 and body["verification_status"] == "VERIFIED"


def test_reordered_sequence_numbers_are_broken(tmp_path: Path) -> None:
    rows = _worker_rows(3)
    rows[0]["sequence_no"], rows[1]["sequence_no"] = 1, 0
    code, body = _run("--worker-export", str(_write(tmp_path, "o.json", rows)))
    assert code == 1 and body["verification_status"] == "BROKEN"


def test_duplicated_record_is_broken(tmp_path: Path) -> None:
    rows = _worker_rows(3)
    rows.insert(2, dict(rows[1]))
    code, body = _run("--worker-export", str(_write(tmp_path, "d.json", rows)))
    assert code == 1 and body["verification_status"] == "BROKEN"


# -- signatures ------------------------------------------------------------------

def _signed(rows: list[dict], key: str) -> list[dict]:
    from remora.governance.tenant_chain import entry_signature

    return [dict(r, signature=entry_signature(r["entry_hash"], key.encode(), v2=False))
            for r in rows]


def test_broken_signature_is_broken(tmp_path: Path) -> None:
    rows = _signed(_worker_rows(2), "k" * 32)
    rows[1]["signature"] = "0" * len(rows[1]["signature"])
    code, body = _run("--worker-export", str(_write(tmp_path, "s.json", rows)),
                      "--signing-key", "k" * 32)
    assert code == 1 and body["verification_status"] == "BROKEN"
    assert body["signature_status"] == "CHECKED"


def test_unknown_signer_is_broken(tmp_path: Path) -> None:
    rows = _signed(_worker_rows(2), "a" * 32)
    code, body = _run("--worker-export", str(_write(tmp_path, "s.json", rows)),
                      "--signing-key", "b" * 32)
    assert code == 1 and body["verification_status"] == "BROKEN"


def test_signed_chain_without_a_key_says_signatures_were_not_checked(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = _signed(_worker_rows(2), "a" * 32)
    code, body = _run("--worker-export", str(_write(tmp_path, "s.json", rows)))
    assert code == 0, body
    assert body["signature_status"] == "NOT_CHECKED_NO_KEY"


# -- GET /v1/audit/chain/verify ---------------------------------------------------

def _control_plane_body(monkeypatch: pytest.MonkeyPatch, records: list[dict],
                        mode: str = "links") -> dict:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import servers.api as api_mod

    class _Store:
        def list_audit_records_for_tenant(self, tenant_id):
            return list(records)

        def get_envelope(self, *, request_id, tenant_id):
            return None

    monkeypatch.setenv("REMORA_ENV", "development")
    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("t", "operator"))
    monkeypatch.setattr(api_mod, "_CONTROL_PLANE_STORE", _Store())
    return TestClient(api_mod.app).get(f"/v1/audit/chain/verify?mode={mode}").json()


def test_endpoint_says_an_empty_trail_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _control_plane_body(monkeypatch, [])
    assert body["records_checked"] == 0
    assert body["empty"] is True


def test_endpoint_recompute_of_nothing_is_not_full_recompute(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero links-only records and zero recomputed records is not 'fully recomputed'."""
    body = _control_plane_body(monkeypatch, [], mode="recompute")
    assert body["recompute"]["recomputed"] == 0
    assert body["recompute"]["fully_recomputed"] is False
    assert body["empty"] is True


def test_endpoint_non_empty_trail_is_not_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _control_plane_body(monkeypatch, [
        {"request_id": "r0", "envelope_audit_hash": "a" * 64, "envelope_previous_hash": None}])
    assert body["empty"] is False
    assert body["records_checked"] == 1
    assert body["chain_valid"] is True


def test_endpoint_recompute_with_missing_envelopes_is_invalid(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing execution evidence is never read as verified evidence."""
    body = _control_plane_body(monkeypatch, [
        {"request_id": "r0", "envelope_audit_hash": "a" * 64, "envelope_previous_hash": None}],
        mode="recompute")
    assert body["chain_valid"] is False
    assert body["recompute"]["envelopes_missing"] == ["r0"]
    assert body["recompute"]["fully_recomputed"] is False


# -- remora.audit.anchor.AuditAnchor ---------------------------------------------

@pytest.mark.parametrize("content", ["", "\n\n", "   \n"])
def test_audit_anchor_of_an_empty_log_is_not_a_valid_chain(tmp_path: Path, content: str) -> None:
    from remora.audit.anchor import AuditAnchor

    path = tmp_path / "audit.jsonl"
    path.write_text(content, encoding="utf-8")
    record = AuditAnchor(str(path)).anchor()
    assert record.chain_valid is False
    assert record.entry_count == 0
    assert record.error_message == "empty_chain"


def _anchor_cli(log: Path, record: dict, tmp_path: Path) -> subprocess.CompletedProcess:
    rec = tmp_path / "anchor.json"
    rec.write_text(json.dumps(record), encoding="utf-8")
    return subprocess.run([sys.executable, str(_REPO / "scripts" / "verify_audit_anchor.py"),
                           "--audit-jsonl", str(log), "--anchor-record", str(rec)],
                          capture_output=True, text=True, cwd=_REPO)


def test_verify_audit_anchor_cli_refuses_an_empty_log(tmp_path: Path) -> None:
    """The record an empty log produced before this change no longer verifies."""
    log = tmp_path / "audit.jsonl"
    log.write_text("", encoding="utf-8")
    proc = _anchor_cli(log, {"root_hash": "", "entry_count": 0, "chain_valid": True}, tmp_path)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "succeeded" not in proc.stdout


def test_verify_audit_anchor_cli_refuses_a_broken_log_even_when_the_record_matches(
        tmp_path: Path) -> None:
    """A record that faithfully captured a broken chain is not a verified chain."""
    from remora.audit.anchor import AuditAnchor

    log = tmp_path / "audit.jsonl"
    log.write_text(json.dumps({"entry_hash": "a" * 64, "previous_hash": "b" * 64}) + "\n",
                   encoding="utf-8")
    observed = AuditAnchor(str(log)).anchor()
    assert observed.chain_valid is False
    record = {k: getattr(observed, k) for k in
              ("root_hash", "entry_count", "chain_valid", "broken_at_index", "error_message")}
    proc = _anchor_cli(log, record, tmp_path)
    assert proc.returncode == 1, proc.stdout + proc.stderr
