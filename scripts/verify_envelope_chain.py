#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Verify a persisted REMORA DecisionEnvelope trail.

Shadow mode is only evidence if a third party can re-check the record after
the run. This script does exactly that: it reads a stored trail and
recomputes the hash chain from scratch, so a deleted, reordered, or edited
decision is detected rather than assumed absent.

Three sources are supported:

  * a replay envelope JSONL (``artifacts/shadow_mode/decision_envelopes.jsonl``)
  * a SQLite control-plane store written by the API or by
    ``shadow_replay.py --store-db`` (linkage check across a tenant)
  * an export from the agent-control Worker's ``GET /envelopes`` endpoint,
    re-derived here so an auditor never has to trust the Worker's own
    verify endpoint

What a result establishes (``verification_status``):

  VERIFIED    at least one record was supplied and every check passed.
  BROKEN      a link, hash, sequence or signature check failed.
  INCOMPLETE  the records are consistent with each other but disagree with
              ``--expect-count`` or ``--expect-head``.
  EMPTY       no record was supplied, so nothing was verified.

Integrity is not completeness. A trail with its newest records removed is
still internally consistent; only an expectation held outside the trail (an
anchor, a signed checkpoint, a count the producer published) can show that
records are missing. ``--expect-count`` and ``--expect-head`` take that
expectation, and ``completeness`` says whether one was compared. This script
cannot judge whether the expectation itself is trustworthy.

Exit codes: 0 = verified (or EMPTY with ``--allow-empty``), 1 = broken or
incomplete, 2 = usage/IO error (missing, unreadable or malformed input),
3 = empty trail, nothing verified.

Example — verify a live Worker chain off-platform::

    curl -sH "Authorization: Bearer $CONTROL_SECRET" \\
      "https://<worker>/envelopes?limit=200" > chain.json
    python scripts/verify_envelope_chain.py --worker-export chain.json
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from remora.adapters.storage import (  # noqa: E402
    SQLiteControlPlaneStore,
    verify_audit_record_chain,
)
from remora.governance.tenant_chain import verify_exported_chain  # noqa: E402
from remora.shadow.replay import (  # noqa: E402
    describe_envelope_hash_chain_breaks,
    load_envelopes_jsonl,
)

EXIT_VERIFIED = 0
EXIT_BROKEN = 1
EXIT_INPUT_ERROR = 2
EXIT_EMPTY = 3

STATUS_VERIFIED = "VERIFIED"
STATUS_BROKEN = "BROKEN"
STATUS_INCOMPLETE = "INCOMPLETE"
STATUS_EMPTY = "EMPTY"


class InputError(Exception):
    """The input could not be read as a trail; nothing was verified."""


@dataclass
class TrailCheck:
    method: str
    count: int
    breaks: list[str]
    head_hash: str | None
    signature_status: str
    extra: dict[str, Any] = field(default_factory=dict)


def _verify_jsonl(path: str) -> TrailCheck:
    if not Path(path).is_file():
        raise InputError(f"{path}: no such file")
    envelopes = load_envelopes_jsonl(path)
    breaks = describe_envelope_hash_chain_breaks(envelopes)
    head = envelopes[-1].audit.hash if envelopes else None
    return TrailCheck("full_payload_recompute", len(envelopes), breaks, head,
                      # The replay chain is hash-linked only; it carries no signature.
                      "UNSIGNED")


def _verify_sqlite(db_path: str, tenant_id: str) -> TrailCheck:
    # The store creates a database at a path that does not exist. A verifier
    # must never create the evidence it is asked to verify, and an empty
    # database made that way verified as a clean trail.
    if not Path(db_path).is_file():
        raise InputError(f"{db_path}: no such database file")
    try:
        store = SQLiteControlPlaneStore(db_path=db_path)
        records = store.list_audit_records_for_tenant(tenant_id=tenant_id)
    except sqlite3.Error as exc:
        raise InputError(f"{db_path}: not a readable control-plane store ({exc})") from exc
    result = verify_audit_record_chain(records)
    return TrailCheck("chain_linkage", result.count, [str(b) for b in result.breaks],
                      result.head_hash,
                      # Linkage only: no payload hash is recomputed and no
                      # envelope signature is compared on this path.
                      "NOT_CHECKED",
                      {"genesis_ok": result.genesis_ok, "scope": result.scope})


def _verify_worker_export(path: str, signing_key: str | None) -> TrailCheck:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    # Accept either the raw endpoint response {"rows": [...]} or a bare list.
    rows = payload.get("rows", payload) if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise InputError(f"{path}: expected a list of chain rows or an object with 'rows'")
    if not all(isinstance(r, dict) for r in rows):
        raise InputError(f"{path}: every chain row must be an object")
    try:
        # The sequence number is inside each entry hash, so transport order is
        # not evidence; a forged order shows up as a sequence or link break.
        rows = sorted(rows, key=lambda r: int(r.get("sequence_no", 0)))
    except (TypeError, ValueError) as exc:
        raise InputError(f"{path}: a row has a non-integer sequence_no ({exc})") from exc
    key = (signing_key or os.environ.get("REMORA_AUDIT_SIGNING_KEY", "")).strip()
    _ok, problems = verify_exported_chain(rows, signing_key=key or None)
    if not rows:
        problems = []  # reported as EMPTY below, not as a break
    if key:
        signature_status = "CHECKED"
    elif any(r.get("signature") for r in rows):
        signature_status = "NOT_CHECKED_NO_KEY"
    else:
        signature_status = "UNSIGNED"
    head = (str(rows[-1].get("entry_hash") or "") or None) if rows else None
    return TrailCheck("worker_chain_recompute", len(rows), list(problems), head,
                      signature_status)


def _completeness(check: TrailCheck, expect_count: int | None,
                  expect_head: str | None) -> tuple[str, list[str]]:
    if expect_count is None and expect_head is None:
        return "NOT_CHECKED", []
    gaps: list[str] = []
    if expect_count is not None and check.count != expect_count:
        gaps.append(f"expected_count_mismatch: expected {expect_count}, got {check.count}")
    if expect_head is not None and (check.head_hash or "") != expect_head.strip():
        gaps.append(f"expected_head_mismatch: expected {expect_head.strip()!r}, "
                    f"got {check.head_hash!r}")
    return ("MISMATCH" if gaps else "MATCHED"), gaps


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify a persisted REMORA DecisionEnvelope trail",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--envelopes",
        help="Path to a DecisionEnvelope JSONL produced by shadow replay.",
    )
    source.add_argument(
        "--store-db",
        help="Path to a SQLite control-plane store.",
    )
    source.add_argument(
        "--worker-export",
        help="JSON saved from the agent-control Worker's GET /envelopes endpoint.",
    )
    parser.add_argument(
        "--signing-key",
        default=None,
        help=(
            "HMAC key for --worker-export signature checks. Falls back to "
            "REMORA_AUDIT_SIGNING_KEY. Omit to check linkage and payload "
            "hashes only."
        ),
    )
    parser.add_argument(
        "--tenant",
        default="shadow",
        help="Tenant id to verify when reading a SQLite store (default: shadow).",
    )
    parser.add_argument(
        "--expect-count", type=int, default=None,
        help="Number of records an independent source says the trail holds.",
    )
    parser.add_argument(
        "--expect-head", default=None,
        help="Hash of the last record according to an independent source.",
    )
    parser.add_argument(
        "--allow-empty", action="store_true",
        help="Exit 0 on an empty trail. The result still reports EMPTY, never VERIFIED.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a machine-readable result instead of human-readable text.",
    )
    args = parser.parse_args()

    try:
        if args.envelopes:
            source_label = args.envelopes
            check = _verify_jsonl(args.envelopes)
        elif args.worker_export:
            source_label = args.worker_export
            check = _verify_worker_export(args.worker_export, args.signing_key)
        else:
            source_label = f"{args.store_db}[tenant={args.tenant}]"
            check = _verify_sqlite(args.store_db, args.tenant)
    except (OSError, ValueError, InputError) as exc:
        print(f"verify_envelope_chain: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR

    completeness, gaps = _completeness(check, args.expect_count, args.expect_head)
    if check.breaks:
        status, code = STATUS_BROKEN, EXIT_BROKEN
    elif gaps:
        status, code = STATUS_INCOMPLETE, EXIT_BROKEN
    elif check.count == 0:
        status = STATUS_EMPTY
        code = EXIT_VERIFIED if args.allow_empty else EXIT_EMPTY
    else:
        status, code = STATUS_VERIFIED, EXIT_VERIFIED
    # chain_valid is true only when records were checked and none failed; an
    # empty trail is not a valid chain, it is no chain.
    chain_valid = status == STATUS_VERIFIED

    if args.json:
        print(json.dumps(
            {
                "source": source_label,
                "method": check.method,
                "verification_status": status,
                "records_checked": check.count,
                "chain_valid": chain_valid,
                "head_hash": check.head_hash,
                "signature_status": check.signature_status,
                "completeness": completeness,
                "breaks": check.breaks + gaps,
                **check.extra,
            },
            indent=2,
        ))
    else:
        print(f"Source:          {source_label}")
        print(f"Method:          {check.method}")
        print(f"Records checked: {check.count}")
        print(f"Status:          {status}")
        print(f"Head hash:       {check.head_hash}")
        print(f"Signatures:      {check.signature_status}")
        print(f"Completeness:    {completeness}")
        for key, value in check.extra.items():
            print(f"{key + ':':<17}{value}")
        for line in check.breaks + gaps:
            print(f"  - {line}")
        if status == STATUS_EMPTY:
            print("Note: no records found. An empty trail proves nothing about "
                  "what the system decided.")
        elif completeness == "NOT_CHECKED":
            print("Note: integrity of the supplied records only. Whether records "
                  "are missing needs --expect-count or --expect-head from a "
                  "source outside the trail.")

    return code


if __name__ == "__main__":
    raise SystemExit(main())
