# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The dated attribution inventory reads its registers at the pinned revision."""
from __future__ import annotations

import importlib.util
import json
import os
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


def test_claim_binding_hash_covers_the_source_revision_and_the_text_hash_does_not() -> None:
    a = {"id": "A", "claim_id": "remora-attribution-v1:A", "claim": "c", "source": {"url": "u", "revision": "a" * 40}}
    b = dict(a, source={"url": "u", "revision": "b" * 40})
    INV.version_claims([a, b], {})
    assert a["claim_sha256"] == b["claim_sha256"]
    assert a["claim_binding_sha256"] != b["claim_binding_sha256"]
    assert a["claim_binding_sha256"] == INV.record_digest({k: a[k] for k in ("claim_id", "claim", "source")})


def test_record_digest_is_rfc_8785_over_the_remaining_members() -> None:
    rec = {"b": 1, "a": "caf\u00e9", "\U0001F600": True, "\uFF21": None, "h": "x"}
    want = '{"a":"caf\u00e9","b":1,"\U0001F600":true,"\uFF21":null}'
    import hashlib
    assert INV.record_digest(rec, exclude=("h",)) == hashlib.sha256(want.encode()).hexdigest()


def test_a_review_does_not_apply_once_a_source_revision_was_added_since_the_reviewed_version() -> None:
    records = [{"id": "A", "claim": "c", "evidence": [], "source": {"revision_status": "pinned_version", "revision_resolution": {"basis": "t", "evidence_time": "established_later"}, "revision": "v"}}]
    INV.version_claims(records, {"A": "c"})
    INV.attach_reviews(records, _review(), "p" * 64, b"x")
    assert INV.assessment(records[0])[0]["applies_to_current_claim"] is True
    records[0]["source_revision_added_since_previous"] = True
    a, resp = INV.assessment(records[0])
    assert a["applies_to_current_claim"] is False and resp["changed_since_review"] is True


def _repo_with_dated_commits(tmp_path: Path, epochs: list[int]) -> tuple[Path, list[str]]:
    root = tmp_path / "dated"
    root.mkdir()
    _git(root, "init", "-q")
    revs = []
    for i, t in enumerate(epochs):
        (root / "f.md").write_text(f"v{i}\n")
        _git(root, "add", "-A")
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", str(i)], cwd=root, check=True,
                       env={**os.environ, "GIT_COMMITTER_DATE": f"@{t} +0000", "GIT_AUTHOR_DATE": f"@{t} +0000"})
        revs.append(_git(root, "rev-parse", "HEAD"))
    return root, revs


def test_a_statement_made_before_the_cited_revision_existed_is_detected(tmp_path: Path) -> None:
    root, (r0, r1) = _repo_with_dated_commits(tmp_path, [1_760_000_000, 1_770_000_000])
    assert INV.revision_time_status(root, r0, 1_765_000_000) == "ok"
    assert INV.revision_time_status(root, r1, 1_765_000_000) == "revision_after_statement"
    assert INV.revision_time_status(root, r1, 1_770_000_000) == "ok"
    assert INV.revision_time_status(root, "f" * 40, 1_800_000_000) == "unknown_revision"


def test_an_unknown_pin_is_refused_instead_of_read_as_an_absence(tmp_path: Path) -> None:
    root, (r0,) = _repo_with_dated_commits(tmp_path, [1_760_000_000])
    assert INV.recorded_strings(root, r0, r0, ["v0"]) == {"v0"}
    with pytest.raises(ValueError, match="unknown revision"):
        INV.recorded_strings(root, "e" * 40, r0, ["v0"])


def test_revision_order_rejects_a_cited_revision_after_the_assertion_day(tmp_path: Path) -> None:
    root, (r0,) = _repo_with_dated_commits(tmp_path, [1_767_225_600])  # 2026-01-01T00:00:00Z
    rec = {"id": "A", "subject": {"revision": r0}, "evidence": []}
    INV.check_revision_order(root, [rec], "2026-01-01")
    with pytest.raises(ValueError, match="revision_after_statement"):
        INV.check_revision_order(root, [rec], "2025-12-31")


def test_artifact_status_keeps_cannot_check_apart_from_wrong(tmp_path: Path) -> None:
    root, pin, pinned = _repo_with_ledger(tmp_path)
    (root / ".gitignore").write_text("build/\n")
    (root / "build").mkdir()
    (root / "build" / "paper.pdf").write_bytes(b"local")
    import hashlib
    good = hashlib.sha256(pinned).hexdigest()
    assert INV.artifact_status(root, "provenance/EXTERNAL_ADOPTION.yaml", pin, good) == "verified"
    assert INV.artifact_status(root, "provenance/EXTERNAL_ADOPTION.yaml", pin, "0" * 64) == "mismatch"
    assert INV.artifact_status(root, "build/paper.pdf", pin, hashlib.sha256(b"local").hexdigest()) == "untracked"
    assert INV.artifact_status(root, "docs/absent.md", pin, good) == "missing"


def test_an_input_absent_from_the_pin_still_stops_the_build_with_its_status(tmp_path: Path) -> None:
    root, pin, _ = _repo_with_ledger(tmp_path)
    (root / ".gitignore").write_text("build/\n")
    with pytest.raises(ValueError, match="native source untracked"):
        INV.native_bytes(root, "build/paper.pdf", pin, {"sha256": "0" * 64, "git_blob": "0" * 40})
    with pytest.raises(ValueError, match="native source missing"):
        INV.native_bytes(root, "docs/absent.md", pin, {"sha256": "0" * 64, "git_blob": "0" * 40})


def test_a_pin_this_clone_does_not_hold_is_not_reported_missing(tmp_path: Path) -> None:
    root, pin, _ = _repo_with_ledger(tmp_path)
    absent = "0123456789abcdef0123456789abcdef01234567"
    assert INV.artifact_status(root, "provenance/EXTERNAL_ADOPTION.yaml", absent, "0" * 64) == "pin_unavailable"
    with pytest.raises(ValueError, match="native source pin_unavailable"):
        INV.native_bytes(root, "provenance/EXTERNAL_ADOPTION.yaml", absent, {"sha256": "0" * 64, "git_blob": "0" * 40})
