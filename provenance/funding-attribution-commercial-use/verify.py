#!/usr/bin/env python3
# SPDX-License-Identifier: BUSL-1.1
"""Reproduce pinned external file comparisons without executing remote code."""
import argparse
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from urllib.request import urlopen

REGISTER = Path(__file__).with_name("reuse-register.json")
MAX_BYTES = 16 * 1024 * 1024

def fetch(repo, revision, path):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("invalid repository")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("revision must be a full Git SHA")
    if path.startswith("/") or "\\" in path or ".." in PurePosixPath(path).parts:
        raise ValueError("invalid path")
    url = f"https://raw.githubusercontent.com/{repo}/{revision}/{quote(path, safe='/')}"
    with urlopen(url, timeout=30) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("file exceeds size limit")
    return data

def hashes(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()}

def compare(ledger, row):
    result = dict(row)
    try:
        a = fetch(ledger["source_repository"], row["source_revision"], row["source_path"])
        b = fetch(ledger["target_repository"], row["target_revision"], row["target_path"])
        result["source"] = hashes(a)
        result["target"] = hashes(b)
        result["byte_identical"] = a == b
        expected = row["expected_git_blob"]
        declared = row.get("declared_sha256")
        match = a == b and result["source"]["git_blob"] == expected
        if declared:
            match = match and result["source"]["sha256"] == declared
        result["verification"] = "EXACT" if match else "MISMATCH"
    except Exception as exc:
        result["verification"] = "UNAVAILABLE"
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = REGISTER.read_bytes()
    ledger = json.loads(raw)
    rows = [compare(ledger, row) for row in ledger["records"]]
    report = {"observed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "register_sha256": hashlib.sha256(raw).hexdigest(),
              "review_id": ledger["review_id"], "records": rows,
              "counts": {s: sum(r["verification"] == s for r in rows)
                         for s in ("EXACT", "MISMATCH", "UNAVAILABLE")}}
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")
    print(json.dumps(report["counts"], sort_keys=True))
    return int(any(r["verification"] != "EXACT" for r in rows))

if __name__ == "__main__":
    sys.exit(main())
