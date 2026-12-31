# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""External pins and runs in the interop index must be credited in the ledger."""

from __future__ import annotations

import copy
import importlib.util
import json

import pytest
import yaml


def _load(repo_root):
    path = repo_root / "scripts/check_external_adoption_coverage.py"
    spec = importlib.util.spec_from_file_location("external_adoption_coverage", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    index = json.loads((repo_root / module.INDEX).read_text(encoding="utf-8"))
    ledger = yaml.safe_load((repo_root / module.LEDGER).read_text(encoding="utf-8"))
    return module, index, ledger


@pytest.mark.docgate
def test_committed_index_is_fully_credited(repo_root):
    module, index, ledger = _load(repo_root)
    assert module.coverage_errors(index, ledger) == []
    assert module.main(["--root", str(repo_root)]) == 0


@pytest.mark.docgate
def test_uncredited_external_run_fails(repo_root):
    module, index, ledger = _load(repo_root)
    index = copy.deepcopy(index)
    index["contracts"][0].setdefault("external_runs", []).append(
        {
            "operator": "EXTERNAL",
            "run_ref": "https://example.org/run/1",
            "verifier": {"project": "X"},
        }
    )
    errors = module.coverage_errors(index, ledger)
    assert any("https://example.org/run/1" in e and "external run" in e for e in errors)


@pytest.mark.docgate
def test_uncredited_pin_fails(repo_root):
    module, index, ledger = _load(repo_root)
    index = copy.deepcopy(index)
    index["contracts"][0].setdefault("pin_confirmed_to", []).append(
        {
            "verifier": "Y",
            "where": "https://example.org/pin/1",
            "confirmed_at": "2026-01-01",
        }
    )
    assert any(
        "https://example.org/pin/1" in e for e in module.coverage_errors(index, ledger)
    )


@pytest.mark.docgate
def test_author_operated_runs_are_not_external_adoption(repo_root):
    module, index, ledger = _load(repo_root)
    index = copy.deepcopy(index)
    index["contracts"][0].setdefault("external_runs", []).append(
        {"operator": "AUTHOR", "run_ref": "https://example.org/author-run"}
    )
    assert module.coverage_errors(index, ledger) == []


@pytest.mark.docgate
def test_removing_a_ledger_event_is_detected(repo_root):
    module, index, ledger = _load(repo_root)
    ledger = copy.deepcopy(ledger)
    ledger["events"] = [e for e in ledger["events"] if e["id"] != "EXT-0013"]
    assert any("external run" in e for e in module.coverage_errors(index, ledger))
