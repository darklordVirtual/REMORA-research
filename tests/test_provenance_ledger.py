# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The provenance ledger: records, registers, manifest and the gates over them.

Asserts on committed records rather than runtime behaviour, so ``docgate``.
The ledger records priority and content; these tests make sure it cannot
quietly record more than that: no classification without a review, no
record outside the register's concept set, no manifest that does not
reproduce from its snapshot, and a signature gate that reports every commit
touching the protected paths.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.docgate

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "provenance"


def _module(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _snapshot() -> str:
    return json.loads((LEDGER / "manifests" / "provenance-manifest-v1.json").read_text(encoding="utf-8"))["snapshot"]


def test_check_uses_explicit_manifest_instead_of_legacy_default() -> None:
    module = _module("build_provenance_manifest")
    # An explicitly selected missing manifest must fail before any Git work.
    missing = LEDGER / "manifests" / "__test_missing_manifest__.json"
    assert not missing.exists()
    assert module.main(["--check", "--out", str(missing)]) == 1


#: The reproduction test reads the snapshot commit's tree, which a shallow CI
#: checkout does not hold. The documentation-governance job checks out full
#: history and runs scripts/build_provenance_manifest.py --check, so the gate
#: is enforced there on every push.
def _has_commit(sha: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=ROOT,
                          capture_output=True, check=False).returncode == 0


needs_history = pytest.mark.skipif(
    not _has_commit(_snapshot()),
    reason="the manifest's snapshot commit is not in this (shallow) clone",
)

#: The older-manifest tests rebuild provenance-manifest-2026-11-04.json from
#: its own snapshot commit, which a shallow clone does not hold either; they
#: failed there instead of skipping. The documentation-governance job has
#: full history and runs them.
_OLDER_MANIFEST = LEDGER / "manifests" / "provenance-manifest-2026-11-04.json"
needs_older_snapshot = pytest.mark.skipif(
    not _has_commit(json.loads(_OLDER_MANIFEST.read_text(encoding="utf-8"))["snapshot"]),
    reason="the 2026-11-04 manifest's snapshot commit is not in this (shallow) clone",
)


@pytest.fixture(scope="module")
def records() -> dict[str, dict[str, Any]]:
    return {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((LEDGER / "concepts").glob("PROV-*.yaml"))}


@pytest.fixture(scope="module")
def manifest() -> dict[str, Any]:
    return json.loads((LEDGER / "manifests" / "provenance-manifest-v1.json").read_text(encoding="utf-8"))


def test_every_register_concept_has_exactly_one_record(records: dict[str, dict[str, Any]]) -> None:
    concepts = {c["id"] for c in yaml.safe_load((ROOT / "docs/assurance/provenance_concepts_v1.yaml").read_text(encoding="utf-8"))["concepts"]}
    assert set(records) == concepts
    for cid, record in records.items():
        assert record["concept_id"] == cid


def test_no_record_claims_more_than_the_ledger_can_show(records: dict[str, dict[str, Any]]) -> None:
    prior = yaml.safe_load((LEDGER / "PRIOR_ART.yaml").read_text(encoding="utf-8"))
    reviewed = {c for r in prior["reviews"] for c in r["concepts"]}
    for cid, record in records.items():
        if cid not in reviewed:
            assert record["classification"] == "UNKNOWN", cid
            assert record["origin"]["status"] == "claimed_original_contribution", cid
            assert record["prior_art"]["reviewed"] is False, cid
        assert record["license"]["spdx"] == "BUSL-1.1"
        assert record["distinguishing_contribution"]


def test_first_recorded_data_is_the_registers(records: dict[str, dict[str, Any]]) -> None:
    register = json.loads((ROOT / "docs/assurance/provenance_register_v1.json").read_text(encoding="utf-8"))
    first = {c["id"]: c["first"][0] for c in register["concepts"]}
    for cid, record in records.items():
        assert record["first_recorded"]["commit"] == first[cid]["commit"], cid
        assert record["evolution"][0]["commit"] == first[cid]["commit"], cid


@needs_history
def test_ledger_validates_and_manifest_reproduces_from_its_snapshot() -> None:
    module = _module("build_provenance_manifest")
    committed = json.loads((LEDGER / "manifests" / "provenance-manifest-v1.json").read_text(encoding="utf-8"))
    problems, records = module.validate(committed["snapshot"])
    assert problems == []
    rebuilt = module.build(committed["snapshot"], records, release=committed.get("release"))
    assert module._stable(rebuilt) == module._stable(committed)
    assert committed["ledger_sha256"] == rebuilt["ledger_sha256"]


def test_manifest_digests_every_record_and_register(manifest: dict[str, Any], records: dict[str, dict[str, Any]]) -> None:
    policy = yaml.safe_load((LEDGER / "POLICY.yaml").read_text(encoding="utf-8"))
    assert set(manifest["concepts"]) == set(records)
    assert set(manifest["registers"]) == set(policy["manifest"]["registers"])
    assert {Path(p).stem for p in manifest["concept_records"]} == set(records)
    for cid, entry in manifest["concepts"].items():
        for section in ("canonical_spec", "implementation", "tests"):
            assert [e["path"] for e in entry[section]] == [e["path"] for e in records[cid][section]], (cid, section)
            for e in entry[section]:
                assert len(e["sha256"]) == 64 and len(e["blob"]) == 40
    assert "manifests/provenance-manifest-v1.json" not in json.dumps(manifest["registers"]), "a manifest never digests itself"


def test_a_self_upgraded_classification_is_refused(tmp_path: Path) -> None:
    module = _module("build_provenance_manifest")
    src = LEDGER / "concepts" / "PROV-13.yaml"
    record = yaml.safe_load(src.read_text(encoding="utf-8"))
    # Strip the real review first: the schema must refuse a classification
    # that has none. Before the 2026-10-04 review round (PA-REV-001 to 017)
    # this happened by default, because every record was UNKNOWN and
    # unreviewed; the committed record now carries a genuine review.
    record["classification"] = "ORIGINAL_CLAIM"
    record["prior_art"]["reviewed"] = False
    record["prior_art"]["records"] = []
    validator = module._validator("concept-record-v1")
    errors = module._errors(validator, record, "PROV-13")
    assert errors, "schema must require a review before a classification"
    record["prior_art"]["reviewed"] = True
    record["prior_art"]["records"] = ["PA-REV-999"]
    assert module._errors(validator, record, "PROV-13") == []
    # The schema is satisfied, so the builder's cross-check must be the one
    # that refuses it: PA-REV-999 is not in PRIOR_ART.yaml. The builder's
    # "classification without a review naming the concept" rule stays armed
    # for future concepts; it cannot fire here because PA-REV-013 names
    # PROV-13 for real.
    original = src.read_text(encoding="utf-8")
    try:
        src.write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
        snapshot = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        problems, _ = module.validate(snapshot)
    finally:
        src.write_text(original, encoding="utf-8")
    assert any("PA-REV-999" in p for p in problems)


def test_external_events_say_what_the_source_says_and_mark_maintainer_overlap() -> None:
    adoption = yaml.safe_load((LEDGER / "EXTERNAL_ADOPTION.yaml").read_text(encoding="utf-8"))
    ids = [e["id"] for e in adoption["events"]]
    assert len(ids) == len(set(ids))
    for event in adoption["events"]:
        assert event["source"]["url"].startswith("https://")
        assert event["relationship"]["claimed_by_external_source"]
        if "darklordVirtual/" in event["project"]:
            assert event["relationship"]["maintainer_overlap"] is True, event["id"]


def test_signature_gate_reports_and_only_fails_when_armed() -> None:
    policy = yaml.safe_load((LEDGER / "POLICY.yaml").read_text(encoding="utf-8"))
    out = subprocess.run([sys.executable, str(ROOT / "scripts/check_provenance_signatures.py"), "--report"],
                         cwd=ROOT, capture_output=True, text=True, check=False)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "[REPORT]" in out.stdout
    if policy["signatures"]["enforced_from"] is None:
        out = subprocess.run([sys.executable, str(ROOT / "scripts/check_provenance_signatures.py")],
                             cwd=ROOT, capture_output=True, text=True, check=False)
        assert out.returncode == 0
        assert "not armed" in out.stdout


@needs_older_snapshot
def test_an_older_manifest_rebuilds_byte_for_byte_whatever_the_working_copy_says() -> None:
    """Every input of a manifest comes from its snapshot's tree: a later change in the
    working copy (here, a concept's classification) cannot change an older manifest."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("manifest", ROOT / "scripts/build_provenance_manifest.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    target = ROOT / "provenance/manifests/provenance-manifest-2026-11-04.json"
    committed = json.loads(target.read_text(encoding="utf-8"))
    concept = sorted((ROOT / "provenance/concepts").glob("*.yaml"))[0]
    original = concept.read_text(encoding="utf-8")
    record = yaml.safe_load(original)
    changed = "NOT_ENOUGH_EVIDENCE" if record["classification"] != "NOT_ENOUGH_EVIDENCE" else "UNKNOWN"
    try:
        concept.write_text(original.replace(f"classification: {record['classification']}",
                                            f"classification: {changed}", 1), encoding="utf-8")
        assert yaml.safe_load(concept.read_text(encoding="utf-8"))["classification"] == changed
        _, records = builder.validate(committed["snapshot"])  # read from the working copy, as main() does
        rebuilt = builder.build(committed["snapshot"], records, release=committed.get("release"))
    finally:
        concept.write_text(original, encoding="utf-8")
    # Identical content, the generation time (generated_at) aside, as --check compares.
    assert builder._stable(rebuilt) == builder._stable(committed)


def test_validation_reads_the_revision_it_is_given_not_the_working_copy() -> None:
    """A record broken in the working copy does not change what a commit is validated as."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("manifest_v", ROOT / "scripts/build_provenance_manifest.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    before = builder.validate(head, from_revision=True)
    concept = sorted((ROOT / "provenance/concepts").glob("*.yaml"))[0]
    original = concept.read_text(encoding="utf-8")
    try:
        concept.write_text(original + "\nnot_in_the_schema: true\n", encoding="utf-8")
        after = builder.validate(head, from_revision=True)
    finally:
        concept.write_text(original, encoding="utf-8")
    assert after == before


@needs_older_snapshot
def test_a_local_ledger_error_is_not_a_difference_in_historical_evidence() -> None:
    """The acceptance test of dot#50: the same historical --check from a working copy
    with a broken record passes as before, and --validate reports the local error as
    the ledger's, never as a difference in the evidence."""
    cmd = [sys.executable, str(ROOT / "scripts/build_provenance_manifest.py")]
    out = ["--out", "provenance/manifests/provenance-manifest-2026-11-04.json"]
    clean = subprocess.run([*cmd, "--check", *out], cwd=ROOT, capture_output=True, text=True)
    concept = sorted((ROOT / "provenance/concepts").glob("*.yaml"))[0]
    original = concept.read_text(encoding="utf-8")
    try:
        concept.write_text(original + "\nnot_in_the_schema: true\n", encoding="utf-8")
        broken = subprocess.run([*cmd, "--check", *out], cwd=ROOT, capture_output=True, text=True)
        ledger = subprocess.run([*cmd, "--validate"], cwd=ROOT, capture_output=True, text=True)
    finally:
        concept.write_text(original, encoding="utf-8")
    assert clean.returncode == 0, clean.stdout
    assert broken.returncode == 0 and broken.stdout == clean.stdout
    assert ledger.returncode == 1 and "[LEDGER]" in ledger.stdout and "[DIFF]" not in ledger.stdout


def _gate():
    import importlib.util

    spec = importlib.util.spec_from_file_location("sig_gate", ROOT / "scripts/check_provenance_signatures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _record(verified: bool, committer: str | None, author: str | None = None, reason: str = "valid") -> dict:
    return {"commit": {"verification": {"verified": verified, "reason": reason}},
            "committer": {"login": committer} if committer else None,
            "author": {"login": author or committer} if (author or committer) else None}


def test_signature_gate_accepts_only_a_verified_commit_by_an_approved_signer() -> None:
    """Verified is not enough: the signer must be approved. GitHub's own merge
    signature counts for an approved author only."""
    gate, approved = _gate(), {"darklordVirtual"}
    assert gate.judge(_record(True, "darklordVirtual"), approved)[0]
    assert gate.judge(_record(True, "web-flow", "darklordVirtual"), approved)[0]
    assert not gate.judge(_record(True, "someone-else"), approved)[0]
    assert not gate.judge(_record(True, "web-flow", "someone-else"), approved)[0]
    assert not gate.judge(_record(False, "darklordVirtual", reason="unsigned"), approved)[0]


def test_signature_gate_reads_the_policy_from_the_base_not_the_change() -> None:
    """With --policy-from, the policy is the base revision's: a change to POLICY.yaml
    in the change itself cannot disarm the gate or approve its own signer."""
    gate = _gate()
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    committed = yaml.safe_load(subprocess.run(["git", "-C", str(ROOT), "show", "HEAD:provenance/POLICY.yaml"],
                                              capture_output=True, text=True, check=True).stdout)
    assert gate.load_policy(head) == committed


def test_an_armed_gate_fails_when_verification_cannot_be_completed(monkeypatch) -> None:
    """No fallback to the local git status while the gate is armed."""
    gate = _gate()
    monkeypatch.setattr(gate, "load_policy", lambda rev: {
        "protected_paths": ["provenance/"],
        "signatures": {"enforced_from": "0" * 40, "approved_signers": ["darklordVirtual"],
                       "accepted_git_status": ["G", "U"]}})
    monkeypatch.setattr(gate, "protected_commits", lambda paths, since: [("a" * 40, "G", "a change")])
    monkeypatch.setattr(gate, "github_record", lambda sha: None)
    assert gate.main([]) == 1


def test_the_signature_gate_runs_from_the_base_and_never_runs_the_pull_request() -> None:
    """A pull request cannot edit or skip the gate that judges it: the workflow is
    pull_request_target, the gate's code is the base's, and the head is data only."""
    workflow = yaml.safe_load((ROOT / ".github/workflows/provenance-signatures.yml").read_text(encoding="utf-8"))
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"pull_request_target"}
    assert workflow["permissions"] == {"contents": "read"}
    steps = workflow["jobs"]["signatures"]["steps"]
    trusted, incoming = steps[0]["with"], steps[1]["with"]
    assert trusted["ref"] == "${{ github.event.pull_request.base.sha }}" and trusted["path"] == "trusted"
    assert incoming["ref"] == "${{ github.event.pull_request.head.sha }}" and incoming["path"] == "incoming"
    assert all(s.get("with", {}).get("persist-credentials", False) is False for s in steps[:2])
    run = steps[-1]["run"]
    assert '--policy-from "$BASE"' in run and "incoming" not in run
    assert steps[-1]["env"]["PROVENANCE_ROOT"].endswith("/incoming")
    assert workflow["jobs"]["signatures"]["defaults"]["run"]["working-directory"] == "trusted"
