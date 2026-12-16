# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The dated attribution inventory reads its registers at the pinned revision."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _load(name: str):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


INV = _load("build_attribution_inventory")
PIN = json.loads((ROOT / INV.INPUT).read_text(encoding="utf-8"))["scope"]["revision"]

needs_pin = pytest.mark.skipif(
    subprocess.run(["git", "cat-file", "-e", f"{PIN}^{{commit}}"], cwd=ROOT,
                   capture_output=True, check=False).returncode != 0,
    reason="the inventory's pinned source revision is not in this (shallow) clone",
)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def _repo_with_ledger(tmp_path: Path) -> tuple[Path, str, bytes]:
    root = tmp_path / "repo"
    (root / "provenance").mkdir(parents=True)
    _git(root, "init", "-q")
    ledger = root / "provenance" / "EXTERNAL_ADOPTION.yaml"
    pinned = b"events:\n  - id: EXT-0001\n"
    ledger.write_bytes(pinned)
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "pin")
    return root, _git(root, "rev-parse", "HEAD"), pinned


def test_native_inputs_come_from_the_pin_not_the_working_tree(tmp_path: Path) -> None:
    root, pin, pinned = _repo_with_ledger(tmp_path)
    (root / "provenance" / "EXTERNAL_ADOPTION.yaml").write_bytes(pinned + b"  - id: EXT-0002\n")
    expected = {"sha256": INV.digest(pinned), "git_blob": INV.blob(pinned)}
    assert INV.native_bytes(root, "provenance/EXTERNAL_ADOPTION.yaml", pin, expected) == pinned


def test_pinned_bytes_that_do_not_match_the_manifest_still_fail(tmp_path: Path) -> None:
    root, pin, pinned = _repo_with_ledger(tmp_path)
    wrong = {"sha256": INV.digest(b"other"), "git_blob": INV.blob(b"other")}
    with pytest.raises(ValueError, match="native source drift"):
        INV.native_bytes(root, "provenance/EXTERNAL_ADOPTION.yaml", pin, wrong)


def test_live_drift_names_a_register_edited_after_the_pin(tmp_path: Path) -> None:
    root, pin, pinned = _repo_with_ledger(tmp_path)
    path = "provenance/EXTERNAL_ADOPTION.yaml"
    curated = {"source_manifest": {path: {"sha256": INV.digest(pinned)}}}
    (root / "provenance" / "attribution").mkdir()
    (root / INV.INPUT).write_text(json.dumps(curated), encoding="utf-8")
    assert INV.live_drift(root) == []
    (root / path).write_bytes(pinned + b"  - id: EXT-0002\n")
    assert INV.live_drift(root) == [path]


@needs_pin
def test_committed_outputs_reproduce_from_the_pinned_registers() -> None:
    for path, data in INV.outputs().items():
        assert (ROOT / path).read_bytes() == data, path


@needs_pin
def test_synthetic_attribution_controls_all_pass() -> None:
    controls = _load("run_attribution_controls")
    report = controls.run()
    failed = [case["id"] for case in report["cases"] if not case["pass"]]
    assert report["status"] == "PASS", failed


def _record(**source) -> dict:
    return {"id": "T-1", "source": dict({"revision_resolution": {"basis": "test"}}, **source)}


@pytest.mark.parametrize("source", [
    {"revision": None, "revision_status": "pinned_commit"},
    {"revision": "363133a", "revision_status": "pinned_commit"},
    {"revision": "main", "revision_status": "pinned_version", "locator": "https://github.com/o/r"},
    {"revision": "arXiv:2208.02814", "revision_status": "pinned_version", "url": "https://arxiv.org/abs/2208.02814"},
    {"revision": "arXiv:2208.02814v1", "revision_status": "pinned_version", "url": "https://arxiv.org/abs/2208.02814v2"},
    {"revision": "a" * 40, "revision_status": "pinned_commit", "url": "https://github.com/o/r/tree/" + "b" * 40},
    {"revision": "a" * 40, "revision_status": "not_recorded_at_use"},
    {"revision": "arXiv:2208.02814", "revision_status": "dated_retrieval"},
    {"revision": None, "revision_status": "pinned_somehow"},
])
def test_a_source_that_cannot_be_checked_does_not_pass_as_pinned(source: dict) -> None:
    with pytest.raises(ValueError):
        INV.check_source(_record(**source))


def test_a_source_without_a_basis_is_rejected() -> None:
    with pytest.raises(ValueError, match="basis"):
        INV.check_source({"id": "T-1", "source": {"revision": None, "revision_status": "not_applicable", "revision_resolution": {}}})


@pytest.mark.parametrize("source", [
    {"revision": "a" * 40, "revision_status": "pinned_commit", "url": "https://github.com/o/r/tree/" + "a" * 40},
    {"revision": "a" * 40, "revision_status": "not_recorded_at_use", "revision_resolution": {"basis": "t", "bound": "upper"}},
    {"revision": None, "revision_status": "not_recorded_at_use", "locator": "https://github.com/o/r"},
    {"revision": "arXiv:2208.02814", "revision_status": "dated_retrieval", "revision_resolution": {"basis": "t", "use_date": "2026-10-04"}},
    {"revision": None, "revision_status": "bibliographic_citation", "locator": "Hardy (1988)"},
])
def test_a_pinned_or_honestly_typed_source_passes(source: dict) -> None:
    INV.check_source(_record(**source))


def test_a_correction_must_name_the_value_it_replaces() -> None:
    records = [{"id": "RW-1", "title": "Angluin (1982)", "source": {}}]
    with pytest.raises(ValueError, match="does not match"):
        INV.apply_corrections(records, [{"record": "RW-1", "field": "title", "from": "Someone (1982)", "to": "Budd and Angluin (1982)", "basis": "t"}])
    INV.apply_corrections(records, [{"record": "RW-1", "field": "title", "from": "Angluin (1982)", "to": "Budd and Angluin (1982)", "basis": "t"}])
    assert records[0]["title"] == "Budd and Angluin (1982)"
    assert records[0]["corrections"][0]["from"] == "Angluin (1982)"


def test_a_corrected_claim_keeps_the_native_wording() -> None:
    records = [{"id": "PA-1", "claim": "old", "source": {}}]
    INV.apply_corrections(records, [{"record": "PA-1", "field": "claim", "from": "old", "to": "new", "basis": "t"}])
    assert (records[0]["claim"], records[0]["native_claim"]) == ("new", "old")


def test_every_record_needs_a_source_resolution_entry() -> None:
    with pytest.raises(ValueError, match="coverage drift"):
        INV.resolve_sources([{"id": "A", "source": {}}, {"id": "B", "source": {}}],
                            {"A": {"revision": None, "revision_status": "not_applicable", "basis": "t"}})


def test_resolution_may_not_overwrite_a_recorded_revision() -> None:
    with pytest.raises(ValueError, match="disagrees"):
        INV.resolve_sources([{"id": "A", "source": {"revision": "a" * 40}}],
                            {"A": {"revision": "b" * 40, "revision_status": "pinned_commit", "basis": "t"}})


def _review(**over) -> dict:
    xr = {"id": "XR-9", "reviewer": {"github": "r", "maintainer_overlap": False}, "date": "2026-12-15", "venue": "https://x",
          "scope": "spot-check", "reviewed_artifact": {"version": "1.1", "sha256": "p" * 64},
          "producer_response": {"re_review": "requested"},
          "findings": [{"record": "A", "signature_validity": "not_evaluated", "source_correspondence": "supported",
                        "claim_support": "supported", "supported_scope": "citation only", "reason_codes": []}]}
    xr.update(over)
    return {"reviews": [xr]}


def test_a_review_by_an_overlapping_maintainer_is_not_recorded_as_external() -> None:
    with pytest.raises(ValueError, match="maintainer overlap"):
        INV.attach_reviews([{"id": "A", "evidence": []}], _review(reviewer={"github": "me", "maintainer_overlap": True}), "p" * 64, b"x")


def test_a_review_must_be_of_the_previous_inventory() -> None:
    with pytest.raises(ValueError, match="previous inventory"):
        INV.attach_reviews([{"id": "A", "evidence": []}], _review(), "q" * 64, b"x")


def test_a_review_is_recorded_as_scoped_with_reviewer_evidence() -> None:
    records = [{"id": "A", "claim": "c", "evidence": [], "source": {"revision_status": "pinned_version", "revision_resolution": {"basis": "t", "evidence_time": "established_later"}, "revision": "v"}}]
    INV.version_claims(records, {"A": "c"})
    INV.attach_reviews(records, _review(), "p" * 64, b"x")
    assert records[0]["evidence"][0]["observer"] == "reviewer"
    a, resp = INV.assessment(records[0])
    assert (a["claim_support"], a["supported_scope"]) == ("supported", "citation only")
    assert a["reason_codes"] == [] and resp["reason_codes"] == ["revision_established_later"]
    assert a["assessed_claim_sha256"] == records[0]["claim_sha256"] and resp["changed_since_review"] is False
    assert a["applies_to_current_claim"] is True
    records[0]["claim"] = "corrected"
    INV.version_claims(records, {"A": "c"})
    a2, _ = INV.assessment(records[0])
    assert a2["applies_to_current_claim"] is False


def test_a_corrected_claim_gets_a_new_version_and_keeps_the_reviewed_hash() -> None:
    records = [{"id": "A", "claim": "new", "corrections": [{"field": "claim", "from": "old", "to": "new", "basis": "b"}]}]
    INV.version_claims(records, {"A": "old"})
    r = records[0]
    assert r["claim_version"] == 2 and r["supersedes"][0]["claim_sha256"] == r["claim_in_previous_inventory_sha256"] != r["claim_sha256"]


def _src(rev, **res) -> dict:
    return {"id": "T", "source": {"revision": rev, "revision_resolution": dict({"basis": "t"}, **res)}}


def test_a_later_lookup_cannot_pass_as_recorded_at_use() -> None:
    pin = "a" * 40
    later = _src("arXiv:2609.18128v1", evidence_time="recorded_by_remora")
    with pytest.raises(ValueError, match="not found in its records"):
        INV.check_evidence_time([later], pin, found=set())
    INV.check_evidence_time([later], pin, found={"2609.18128v1"})


def test_evidence_time_rules() -> None:
    pin = "a" * 40
    with pytest.raises(ValueError, match="evidence_time"):
        INV.check_evidence_time([_src("x")], pin, set())
    with pytest.raises(ValueError, match="established_on"):
        INV.check_evidence_time([_src("x", evidence_time="established_later")], pin, set())
    with pytest.raises(ValueError, match="scope_pin"):
        INV.check_evidence_time([_src("b" * 40, evidence_time="inventory_scope_pin")], pin, set())
    INV.check_evidence_time([_src(pin, evidence_time="inventory_scope_pin"),
                             _src("x", evidence_time="established_later", established_on="2026-12-16"),
                             _src(None)], pin, set())
