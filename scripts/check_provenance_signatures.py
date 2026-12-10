#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Signature gate for the provenance ledger.

Commits that touch a protected path (provenance/POLICY.yaml) after
``signatures.enforced_from`` must be signed, verified, and signed by an approved
signer. Until ``enforced_from`` is set the gate reports what it would enforce and
exits 0; once set, a commit that is not so signed fails the build, and so does a
commit whose verification cannot be completed.

The gate is anchored outside the change it judges: with ``--policy-from REV`` it
reads POLICY.yaml (protected paths, start commit, approved signers) from that
revision, the base of the change, so a change cannot disarm the gate or approve
its own signer. CI also runs this script as it is at the base revision.

Verification source:

1. GitHub's commit verification record, when ``GITHUB_TOKEN`` and
   ``GITHUB_REPOSITORY`` are set: ``verified``, and the committer's login (or, for
   a merge GitHub signed itself, the author's) among ``approved_signers``;
2. ``git log --format=%G?`` otherwise, advisory only: it is never enough while the
   gate is armed.

    python scripts/check_provenance_signatures.py                      # gate
    python scripts/check_provenance_signatures.py --policy-from BASE   # anchored
    python scripts/check_provenance_signatures.py --report             # never fail
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

import yaml

#: The repository; PROVENANCE_ROOT names it when CI runs the base revision's copy of
#: this script from outside the tree.
ROOT = Path(os.environ.get("PROVENANCE_ROOT") or Path(__file__).resolve().parent.parent)
POLICY = ROOT / "provenance" / "POLICY.yaml"
#: The login GitHub signs its own merge commits with.
GITHUB_MERGE = "web-flow"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def load_policy(revision: str | None) -> dict[str, Any]:
    """POLICY.yaml as it is at *revision*, or in the working tree when None."""
    text = _git("show", f"{revision}:provenance/POLICY.yaml") if revision else POLICY.read_text(encoding="utf-8")
    return yaml.safe_load(text)


def protected_commits(paths: list[str], since: str | None) -> list[tuple[str, str, str]]:
    """(sha, git signature status, subject) for every commit touching a protected path."""
    rng = f"{since}..HEAD" if since else "HEAD"
    out = _git("log", "--format=%H%x00%G?%x00%s", rng, "--", *paths)
    rows = []
    for line in out.splitlines():
        sha, status, subject = line.split("\x00", 2)
        rows.append((sha, status, subject))
    return rows


def github_record(sha: str) -> dict[str, Any] | None:
    """GitHub's record of the commit, or None when it cannot be read here."""
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        return None
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/commits/{sha}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed https host
            return json.load(resp)
    except Exception as exc:  # network or auth: say so, never pass silently
        print(f"[WARN] GitHub verification lookup failed for {sha[:12]}: {exc}")
        return None


def judge(record: dict[str, Any], approved: set[str]) -> tuple[bool, str]:
    """Whether GitHub verified the commit and an approved signer made it, and why."""
    verification = record.get("commit", {}).get("verification", {})
    if not verification.get("verified"):
        return False, f"not verified ({verification.get('reason', 'no record')})"
    committer = (record.get("committer") or {}).get("login")
    author = (record.get("author") or {}).get("login")
    if committer in approved:
        return True, f"verified, signed by {committer}"
    if committer == GITHUB_MERGE and author in approved:
        return True, f"verified merge by GitHub for {author}"
    return False, f"verified, but {committer or 'no login'} is not an approved signer"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--report", action="store_true", help="list the commits and their status; never fail")
    parser.add_argument("--policy-from", metavar="REV", help="read POLICY.yaml from this revision (the base)")
    args = parser.parse_args(argv)
    policy = load_policy(args.policy_from)
    paths = policy["protected_paths"]
    signatures = policy["signatures"]
    since = signatures["enforced_from"]
    approved = set(signatures.get("approved_signers") or [])
    accepted = set(signatures["accepted_git_status"])
    rows = protected_commits(paths, since)
    enforcing = since is not None and not args.report
    failures = []
    for sha, status, subject in rows:
        record = github_record(sha)
        if record is not None:
            ok, why = judge(record, approved)
        elif enforcing:
            ok, why = False, "verification could not be completed"
        else:
            ok, why = status in accepted, f"git %G?={status} (advisory)"
        print(f"[{'OK' if ok else 'UNSIGNED'}] {sha[:12]} {why}: {subject[:70]}")
        if not ok:
            failures.append(sha)
    anchor = f" (policy from {args.policy_from[:12]})" if args.policy_from else ""
    if not enforcing:
        print(f"[REPORT] {len(rows)} commit(s) touch protected paths; {len(failures)} not verified{anchor}. "
              f"The gate is {'armed from ' + since[:12] if since else 'not armed (signatures.enforced_from is null)'}.")
        # A green step must not read as "signatures verified". The exit code is
        # unchanged (arming the gate is a signed policy change); the annotation
        # puts what this run did not verify where the run's summary shows it.
        print(f"::warning title=Provenance signature gate is not armed::{len(failures)} of {len(rows)} "
              "commits that touch protected paths are not verified; this step enforces nothing until "
              "signatures.enforced_from is set in provenance/POLICY.yaml")
        return 0
    if failures:
        print(f"[FAIL] {len(failures)} commit(s) after {since[:12]} touch provenance paths without a verified, "
              f"approved signature{anchor}")
        return 1
    print(f"[PASS] every commit after {since[:12]} touching provenance paths is signed by an approved signer "
          f"({len(rows)} checked){anchor}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
