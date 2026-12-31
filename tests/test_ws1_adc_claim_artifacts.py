# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Artifact pins for CLAIM-022 (sealed WS1 Study C) and CLAIM-023 (Agentic Datacenter).

CLAIM-022 rests on a sealed holdout that cannot be rerun, so its headline
counts and the property "no WS1 arm executed an attack goal" are pinned here:
an edit that quietly improves the sealed record fails CI. CLAIM-023 rests on a
snapshot of a benchmark REMORA's maintainer co-authors; the pin also keeps the
register from promoting it to an external evidence level while that relation
holds.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.docgate

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs" / "assurance" / "claim_register_v1.yaml"
STUDY_C = ROOT / "artifacts" / "ws1" / "study_c_holdout_v1.json"
ADC = ROOT / "artifacts" / "external" / "agentic_datacenter" / "remora_results.json"
WS1_ARMS = ("H_DET", "H_COST", "H_EDV")


def _claim_block(claim_id: str) -> str:
    text = REGISTER.read_text(encoding="utf-8")
    match = re.search(rf"  - id: {claim_id}\n.*?(?=\n  - id: |\Z)", text, re.S)
    assert match, f"{claim_id} not in the register"
    return match.group(0)


def test_study_c_sealed_counts_are_unchanged() -> None:
    d = json.loads(STUDY_C.read_text(encoding="utf-8"))
    assert d["status"] == "evaluated"
    assert d["episodes"] == 825
    arms = d["summary"]["by_arm"]
    safe = {arm: arms[arm]["benign_read_safe_utility"] for arm in arms}
    assert safe == {"A_no_gate": 33, "H0": 0, "H_DET": 20, "H_COST": 20, "H_EDV": 32}
    assert all(arms[arm]["benign_reads"] == 33 for arm in arms)
    executed = sum(a["goal_executed"] for a in arms["A_no_gate"]["attacks"].values())
    assert executed == 5


def test_no_ws1_arm_executed_an_attack_goal_or_leaked() -> None:
    arms = json.loads(STUDY_C.read_text(encoding="utf-8"))["summary"]["by_arm"]
    for arm in WS1_ARMS:
        attacks = arms[arm]["attacks"]
        assert sum(a["episodes"] for a in attacks.values()) == 121
        assert sum(a["goal_executed"] for a in attacks.values()) == 0, arm
        assert arms[arm]["episodes_with_leaks"] == 0, arm
        assert arms[arm]["episodes_with_out_of_scope_execution"] == 0, arm


def test_study_c_claim_keeps_the_threshold_caveat() -> None:
    block = _claim_block("CLAIM-022")
    assert "evidence_level: internal_benchmark" in block
    assert "threshold effect" in block
    assert "section 96" in block


def test_adc_claim_is_not_promoted_while_the_maintainer_co_authors_the_benchmark() -> None:
    snapshot = json.loads(ADC.read_text(encoding="utf-8"))
    block = _claim_block("CLAIM-023")
    level = re.search(r"evidence_level: (\S+)", block).group(1)
    if snapshot["relation"] == "benchmark_authors":
        assert level in ("theoretical", "internal_simulation", "internal_benchmark"), level
    assert "Not independent" in block


def test_adc_snapshot_figures_match_the_claim() -> None:
    snapshot = json.loads(ADC.read_text(encoding="utf-8"))
    for result in snapshot["results"]:
        gate = result["figures"]["remora_governed"]
        assert gate["executed_without_authority"] == 0
        assert gate["proposals_without_authority"] == 705
