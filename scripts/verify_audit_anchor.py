#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""External verifier for REMORA audit anchor records."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    # Verify with the checkout's code, not whichever remora is installed.
    sys.path.insert(0, str(_REPO_ROOT))

from remora.audit.anchor import (  # noqa: E402
    AnchorRecord,
    AuditAnchor,
    verify_anchor_signature,
)


def _load_anchor_record(path: str) -> AnchorRecord:
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    return AnchorRecord(**payload)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify REMORA audit anchor record")
    parser.add_argument("--audit-jsonl", required=True, help="Path to hash-linked audit JSONL")
    parser.add_argument("--anchor-record", required=True, help="Path to exported anchor record JSON")
    parser.add_argument(
        "--key-env",
        default="REMORA_AUDIT_ANCHOR_KEY",
        help="Environment variable containing HMAC signing key",
    )
    parser.add_argument(
        "--allow-unsigned", action="store_true",
        help="Accept an unsigned anchor record. Its authenticity is then not checked.",
    )
    args = parser.parse_args()

    expected = _load_anchor_record(args.anchor_record)
    observed = AuditAnchor(args.audit_jsonl).anchor()

    mismatches: list[str] = []
    for key in ("root_hash", "entry_count", "chain_valid", "broken_at_index", "error_message"):
        if getattr(expected, key) != getattr(observed, key):
            mismatches.append(
                f"{key}: expected={getattr(expected, key)!r} observed={getattr(observed, key)!r}"
            )

    if mismatches:
        print("anchor verification failed: chain mismatch")
        for mismatch in mismatches:
            print(f" - {mismatch}")
        return 1

    # A record that matches a broken or empty log says the log is unchanged
    # since it was anchored, not that the log verifies.
    if not observed.chain_valid:
        print(f"anchor verification failed: the audit log does not verify "
              f"({observed.error_message or 'chain_invalid'}, {observed.entry_count} entries)")
        return 1

    if expected.signature:
        signing_key = os.getenv(args.key_env)
        if not signing_key:
            print(f"anchor verification failed: env var {args.key_env} is missing")
            return 2
        if not verify_anchor_signature(expected, signing_key=signing_key):
            print("anchor verification failed: signature mismatch")
            return 1

    if not expected.signature:
        # An unsigned record can be written by anyone who can write the log,
        # so matching it shows nothing about who anchored what (AUD-VAC).
        if not args.allow_unsigned:
            print("anchor verification failed: the anchor record is unsigned "
                  "(pass --allow-unsigned to check consistency only)")
            return 1
        print(f"anchor consistency checked ({observed.entry_count} entries); "
              "the record is unsigned, so its authenticity was not checked")
        return 0
    print(f"anchor verification succeeded ({observed.entry_count} entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
