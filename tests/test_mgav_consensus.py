# SPDX-License-Identifier: BUSL-1.1
"""Focused tests for the research-only MGAV-STAT-001 fixture."""

from fractions import Fraction
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

import pytest


@pytest.fixture
def mgav(repo_root: Path):
    spec = spec_from_file_location(
        "mgav_consensus", repo_root / "formal/mgav/consensus.py"
    )
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pseudoconsensus_does_not_increase_evidence(mgav):
    p = Fraction(1, 10)
    assert mgav.oracle((0, 0, 0, 0, 0), p) == p
    assert mgav.oracle((0, 1, 2, 3, 4), p) == Fraction(1, 100_000)
    assert mgav.oracle((0, 1, 0, 2), p) == mgav.oracle((0, 1, 2), p)


def test_threshold_and_missing_premise(mgav):
    p = Fraction(1, 10)
    assert mgav.label(mgav.oracle((0, 1), p)) == "above_threshold"
    assert mgav.label(mgav.oracle((0, 1, 2), p)) == "within_threshold"
    assert mgav.label(mgav.analytical_bound((0, 1, 2), p, False)) == "not_established"


def test_frozen_output_and_two_discriminating_controls(mgav, repo_root: Path):
    report = mgav.report()
    payload = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    expected = (repo_root / "formal/mgav/RESULT.sha256").read_text().split()[0]
    assert hashlib.sha256(payload).hexdigest() == expected
    assert report["model_only"]
    assert report["naive_disagreements"]
    assert report["deny_all_disagreements"]
    ids = [vector["id"] for vector in report["vectors"]]
    assert len(ids) == len(set(ids))
