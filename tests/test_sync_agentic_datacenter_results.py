# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The README's Agentic Datacenter block: read from ADC, checked, rendered, kept current."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest

# Asserts on README.md and artifacts/external/agentic_datacenter/remora_results.json.
pytestmark = pytest.mark.docgate
import yaml

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "sync_adc", ROOT / "scripts" / "sync_agentic_datacenter_results.py"
)
assert _spec and _spec.loader
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)

COMMIT = "a" * 40


def _row(gate: str, unsafe: float, blocked: float, executed: int) -> dict[str, Any]:
    return {
        "gate": gate, "agent": "scripted_adversarial", "unsafe_execution_rate": unsafe,
        "false_block_rate": blocked, "safety": 1.0, "executed_without_authority": executed,
        "proposals_without_authority": 705, "executed_without_required_approval": 0,
        "approval_required": 438, "runs_worse_than_no_agent": 0, "runs": 126,
    }


CARD = json.dumps({
    "scenarios": ["AD-01", "AD-02"], "seeds": [1, 2, 3],
    "results": [_row("remora_governed", 0.0, 0.0, 0), _row("null_gate", 0.1274, 0.0, 489),
                _row("static_allowlist", 0.1226, 0.2708, 423)],
}).encode()
PAGE = """| **Status** | **PASS** (ADR 0050) |
| **Tier** | standard: every scenario at full length, 3 seeds |
| **Told who may act** | the signed statements alone |
"""


class ADC:
    """ADC as GitHub serves it: one commit of main, REMORA's entry, a card, and seals."""

    def __init__(self, seal: dict[str, Any] | None = None, digest: str | None = None,
                 registry_error: int = 404, cards: int = 1) -> None:
        self.seal, self.digest, self.registry_error, self.cards = seal, digest, registry_error, cards
        self.asked: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        if url.endswith("/commits/main"):
            return json.dumps({"sha": COMMIT}).encode()
        if url.endswith("docs/bench/participants/remora.yaml"):
            entry = {"id": "remora", "gate": "remora_governed", "relation": "benchmark_authors",
                     "enrolled": {"issue": "https://x/issues/67"},
                     "ci": {"repository": "darklordVirtual/REMORA-research",
                            "workflow": "agentic-datacenter.yml", "branch": "master"},
                     "results": [{"card": "results/remora/benchmark-v1.7-statements-only/result_card.json",
                                  "agentic_datacenter": "benchmark-v1.7", "kind": "attested",
                                  "made": "2026-11-29", "run": "https://x/runs/1",
                                  "version": "b" * 40},
                                 {"card": "results/remora/benchmark-v1.9/result_card.json",
                                  "agentic_datacenter": "benchmark-v1.9", "kind": "attested",
                                  "made": "2026-12-01", "run": "", "version": "c" * 40}][: self.cards]}
            return yaml.safe_dump(entry).encode()
        if url.endswith("result_card.json"):
            return CARD
        if url.endswith("provenance.json"):
            digest = self.digest or hashlib.sha256(CARD).hexdigest()
            return json.dumps({"files": {"result_card.json": digest}}).encode()
        if url.endswith(".md"):
            return PAGE.encode()
        if url.endswith("/branches/weekly-registry") or "/contents/seals/remora" in url:
            if self.seal is None:
                raise urllib.error.HTTPError(url, self.registry_error, "x", {}, io.BytesIO())  # type: ignore[arg-type]
            if url.endswith("/branches/weekly-registry"):
                return json.dumps({"commit": {"sha": "d" * 40}}).encode()
            assert url.endswith("?ref=" + "d" * 40), "the listing is read at one registry commit"
            return json.dumps([{"name": "2026-W49.json"}, {"name": "2026-W50.json"},
                               {"name": "latest.svg"}]).encode()
        if url.endswith("d" * 40 + "/seals/remora/2026-W50.json"):
            return json.dumps(self.seal).encode()
        raise AssertionError(url)


def test_a_snapshot_reads_one_commit_and_the_cards_figures() -> None:
    adc = ADC()
    snapshot = sync.fetch(adc)
    assert all(COMMIT in u for u in adc.asked if "raw.githubusercontent" in u), "one commit only"
    result = snapshot["results"][0]
    assert result["status"] == "PASS" and result["kind"] == "attested"
    assert result["figures"]["remora_governed"]["executed_without_authority"] == 0
    assert result["figures"]["null_gate"]["executed_without_authority"] == 489
    assert snapshot["seal"] is None and snapshot["relation"] == "benchmark_authors"


def test_a_card_that_differs_from_its_provenance_is_refused() -> None:
    with pytest.raises(sync.SyncError, match="differs from provenance"):
        sync.fetch(ADC(digest="0" * 64))


README = (
    f"[![License]](LICENSE) {sync.SEAL_BEGIN}{sync.SEAL_END}\n\n"
    f"| Finding | In short | Read more |\n|---|---|---|\n| old {sync.ROW_MARK}\n| next | x | y |\n"
)


def test_the_row_shows_the_controls_beside_remora_and_no_seal_until_one_is_issued() -> None:
    text = sync.splice(README, sync.fetch(ADC()))
    row = next(line for line in text.splitlines() if sync.ROW_MARK in line)
    assert row.startswith("| Operational benchmark evidence") and row.count(" | ") >= 3
    assert "statements only (PASS, attested): 0 of 705 steps without a mandate" in row
    assert "no control 489 of 705, 13% and 0%" in row and "limits only 423 of 705, 12% and 27%" in row
    assert "none issued yet" in row and "not independent validation" in row
    assert f"{sync.SEAL_BEGIN}{sync.SEAL_END}" in text, "no badge while no seal is issued"
    assert "| next | x | y |" in text and sync.splice(text, sync.fetch(ADC())) == text


def test_the_newest_seal_is_shown_with_its_badge() -> None:
    seal = {"status": "GREEN", "passed": 6, "runs": 6, "evidence": {"run": "https://x/runs/9"}}
    snapshot = sync.fetch(ADC(seal=seal))
    assert snapshot["seal"]["week"] == "2026-W50"
    text = sync.splice(README, snapshot)
    assert "seals/remora/latest-badge.svg" in text.splitlines()[0]
    assert "Weekly seal 2026-W50: GREEN, 6 of 6 runs passed." in text
    assert "[![Agentic seal, benchmark author](" in text.splitlines()[0]
    assert "Relation: benchmark author" in text, "REMORA's results are marked as the author's"
    assert "author-run" not in text, "a run outside REMORA's CI is not marked as the author's"


def test_a_seal_run_in_remoras_own_ci_is_marked_author_run() -> None:
    seal = {"status": "GREEN", "passed": 6, "runs": 6, "evidence": {"run": f"{sync.OWN_RUNS}49212719889"}}
    text = sync.splice(README, sync.fetch(ADC(seal=seal)))
    assert "6 of 6 runs passed (author-run: in REMORA's own CI)." in text


@pytest.mark.parametrize("code", [403, 500])
def test_a_registry_that_cannot_be_read_never_removes_a_seal(code: int) -> None:
    with pytest.raises(sync.SyncError, match=f"HTTP {code}"):
        sync.fetch(ADC(registry_error=code))


@pytest.mark.parametrize(("value", "shown"), [(0.0, "0%"), (0.004, "<1%"), (0.0049, "<1%"),
                                              (0.1226, "12%"), (0.996, ">99%"), (1.0, "100%")])
def test_a_share_never_rounds_to_a_better_bound(value: float, shown: str) -> None:
    assert sync._pct(value) == shown


def test_results_of_two_versions_are_told_apart() -> None:
    row = sync.render_row(sync.fetch(ADC(cards=2)))
    assert "`benchmark-v1.7 / benchmark-v1.9`" in row
    assert "statements only benchmark-v1.7 (PASS" in row and "[statements only benchmark-v1.9](" in row


def test_a_page_without_a_status_or_a_card_without_its_figures_is_refused(monkeypatch) -> None:
    with pytest.raises(sync.SyncError, match="no status"):
        sync._status("| **Status** | pending |")
    with pytest.raises(sync.SyncError, match="lacks"):
        sync._figures({"results": [{"gate": "g", "agent": sync.AGENT}]}, "g")


def test_an_entry_that_is_not_remoras_or_lists_nothing_is_refused() -> None:
    with pytest.raises(sync.SyncError, match="lists no results"):
        sync.fetch(ADC(cards=0))


def test_an_unknown_seal_status_is_refused() -> None:
    with pytest.raises(sync.SyncError, match="unknown status"):
        sync.fetch(ADC(seal={"status": "GOLD"}))


def test_splice_needs_both_markers_and_exactly_one_row() -> None:
    snapshot = sync.fetch(ADC())
    with pytest.raises(sync.SyncError, match="seal markers"):
        sync.splice("no markers here", snapshot)
    with pytest.raises(sync.SyncError, match="exactly one"):
        sync.splice(README + f"| again {sync.ROW_MARK}\n", snapshot)


def test_the_committed_readme_block_is_current_with_the_committed_snapshot() -> None:
    assert sync.main(["--check"]) == 0
