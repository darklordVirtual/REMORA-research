#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Every external pin and run in the interop index must be in the adoption ledger.

artifacts/interop/index.json records which external verifiers accepted a
frozen pin and which external runs exist. provenance/EXTERNAL_ADOPTION.yaml is
the ledger that credits those parties. The two drifted once: Probity's runs
were in the index for two months while the ledger still said no run existed.
This check makes that drift a CI failure.

A pin matches a ledger event whose source.url equals its ``where``; an
external run matches one whose source.url equals its ``run_ref``. Runs with
operator AUTHOR are producer-operated and are not external adoption, so they
are skipped. The check is offline and asserts nothing about the external
sources themselves.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
INDEX = Path("artifacts/interop/index.json")
LEDGER = Path("provenance/EXTERNAL_ADOPTION.yaml")


def coverage_errors(index: dict, ledger: dict) -> list[str]:
    """Return deterministic errors for index entries absent from the ledger."""
    urls = {event["source"]["url"] for event in ledger.get("events", [])}
    errors: list[str] = []
    for contract in index.get("contracts", []):
        cid = contract.get("id", "?")
        for pin in contract.get("pin_confirmed_to", []):
            where = pin.get("where")
            if not where:
                errors.append(
                    f"{cid}: pin for {pin.get('verifier', '?')} has no 'where'"
                )
            elif where not in urls:
                errors.append(
                    f"{cid}: pin confirmed to {pin.get('verifier', '?')} at {where} "
                    "has no EXTERNAL_ADOPTION event with that source.url"
                )
        for run in contract.get("external_runs", []):
            if run.get("operator") == "AUTHOR":
                continue
            ref = run.get("run_ref")
            if not ref:
                errors.append(f"{cid}: external run has no run_ref")
            elif ref not in urls:
                verifier = run.get("verifier", {}).get("project", "?")
                errors.append(
                    f"{cid}: external run by {verifier} at {ref} "
                    "has no EXTERNAL_ADOPTION event with that source.url"
                )
    return sorted(set(errors))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", action="store_true", help="exit 1 on any gap (default)"
    )
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    index = json.loads((args.root / INDEX).read_text(encoding="utf-8"))
    ledger = yaml.safe_load((args.root / LEDGER).read_text(encoding="utf-8"))
    errors = coverage_errors(index, ledger)
    for error in errors:
        print(f"[FAIL] {error}")
    if errors:
        print("[FAIL] add the missing events to provenance/EXTERNAL_ADOPTION.yaml")
        return 1
    pins = sum(len(c.get("pin_confirmed_to", [])) for c in index.get("contracts", []))
    runs = sum(
        1
        for c in index.get("contracts", [])
        for r in c.get("external_runs", [])
        if r.get("operator") != "AUTHOR"
    )
    print(
        f"[PASS] external adoption coverage: {pins} pins and {runs} external runs recorded in the ledger"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
