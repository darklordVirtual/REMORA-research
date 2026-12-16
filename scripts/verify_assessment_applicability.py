#!/usr/bin/env python3
"""Compare a recorded assessment context with a current context.

Standard-library reference consumer. It does not verify signatures, retrieve
evidence, or establish authorship, derivation, truth, or completeness.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

OUTCOMES = {"supported", "contradicted", "insufficient_evidence", "not_evaluated"}

def read_context(path: Path, kind: str):
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected JSON object")
    if data.get("schema_version") != "provenance-assessment-context-v1" or data.get("kind") != kind:
        raise ValueError(f"{path}: wrong schema version or kind")
    for key in ("record_id", "claim", "evidence", "evaluation_rules", "trust_assumptions", "scope", "validity"):
        if key not in data:
            raise ValueError(f"{path}: missing {key}")
    claim = data["claim"]
    if not isinstance(claim, dict) or not isinstance(claim.get("id"), str) or not isinstance(claim.get("text"), str):
        raise ValueError(f"{path}: claim.id and claim.text must be strings")
    if not isinstance(claim.get("version"), int) or isinstance(claim["version"], bool) or claim["version"] < 1:
        raise ValueError(f"{path}: claim.version must be a positive integer")
    for key in ("evidence", "evaluation_rules", "trust_assumptions", "validity"):
        if not isinstance(data.get(key), dict):
            raise ValueError(f"{path}: {key} must be an object")
    if not isinstance(data.get("scope"), str) or not data["scope"]:
        raise ValueError(f"{path}: scope must be a non-empty string")
    if data["validity"].get("state") not in {"bounded", "not_specified"}:
        raise ValueError(f"{path}: validity.state is unsupported")
    if data["evidence"].get("state") not in {"complete", "partial", "unknown"}:
        raise ValueError(f"{path}: evidence.state is unsupported")
    actual = hashlib.sha256(claim["text"].encode("utf-8")).hexdigest()
    if claim.get("sha256") != actual:
        raise ValueError(f"{path}: claim.sha256 does not match exact UTF-8 claim.text")
    if kind == "assessment" and (data.get("finding") not in OUTCOMES or not isinstance(data.get("assessor"), dict)):
        raise ValueError(f"{path}: assessment requires assessor and a recognized finding")
    return data, raw

def compare(left, right):
    if left is None or right is None:
        return "unknown"
    return "same" if left == right else "changed"

def compare_reference(left, right):
    if not isinstance(left, dict) or not isinstance(right, dict):
        return "unknown"
    if left.get("state") != "pinned" or right.get("state") != "pinned":
        return "unknown"
    keys = ("id", "revision", "sha256")
    if any(not left.get(k) or not right.get(k) for k in keys):
        return "unknown"
    return "same" if all(left[k] == right[k] for k in keys) else "changed"

def evidence_key(value):
    if not isinstance(value, dict) or value.get("state") != "complete":
        return None
    items = value.get("artifacts")
    if not isinstance(items, list):
        return None
    rows = []
    for item in items:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item.get(k) for k in ("id", "uri", "revision", "sha256")):
            return None
        digest = item["sha256"]
        if item.get("revision_status") != "pinned" or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            return None
        rows.append(tuple(item[k] for k in ("id", "uri", "revision", "sha256")))
    return sorted(rows)

def instant(value, name):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"{name} must be ISO 8601") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a timezone")
    return parsed.astimezone(timezone.utc)

def validity(assessed, at):
    window = assessed.get("validity", {})
    if window.get("state") != "bounded":
        return "not_specified"
    start, end = window.get("valid_from"), window.get("valid_until")
    if start and at < instant(start, "valid_from"):
        return "not_yet_valid"
    if end and at > instant(end, "valid_until"):
        return "expired"
    return "valid" if start or end else "not_specified"

def run(assessed, current, as_of, a_bytes, c_bytes):
    at = instant(as_of, "--as-of")
    a_ev, c_ev = evidence_key(assessed["evidence"]), evidence_key(current["evidence"])
    dimensions = {
        "claim": compare((assessed["claim"]["id"], assessed["claim"]["sha256"]),
                         (current["claim"]["id"], current["claim"]["sha256"])),
        "evidence": "unknown" if a_ev is None or c_ev is None else ("same" if a_ev == c_ev else "changed"),
        "evaluation_rules": compare_reference(assessed["evaluation_rules"], current["evaluation_rules"]),
        "trust_assumptions": compare_reference(assessed["trust_assumptions"], current["trust_assumptions"]),
        "scope": compare(assessed["scope"], current["scope"]),
        "validity": validity(assessed, at)
    }
    changed = any(v == "changed" for k, v in dimensions.items() if k != "validity")
    failed_window = dimensions["validity"] in {"expired", "not_yet_valid"}
    if changed or failed_window:
        overall = "stale"
    elif all(dimensions[k] == "same" for k in ("claim", "evidence", "evaluation_rules", "trust_assumptions", "scope")) and dimensions["validity"] == "valid":
        overall = "current"
    else:
        overall = "unknown"
    return {
        "schema_version": "provenance-assessment-applicability-v1",
        "assessed_context_sha256": hashlib.sha256(a_bytes).hexdigest(),
        "current_context_sha256": hashlib.sha256(c_bytes).hexdigest(),
        "as_of": at.isoformat().replace("+00:00", "Z"),
        "dimensions": dimensions,
        "overall": overall,
        "limitations": [
            "Input digests identify bytes; they do not authenticate a signer or timestamp.",
            "Referenced evidence bytes and source signatures are not fetched or verified.",
            "The historical finding is unchanged; this result evaluates applicability only."
        ]
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assessed", type=Path, required=True)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--as-of", required=True, help="ISO 8601 timestamp with timezone, required for replayability")
    args = parser.parse_args()
    try:
        assessed, a_bytes = read_context(args.assessed, "assessment")
        current, c_bytes = read_context(args.current, "current_context")
        result = run(assessed, current, args.as_of, a_bytes, c_bytes)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"verification refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
