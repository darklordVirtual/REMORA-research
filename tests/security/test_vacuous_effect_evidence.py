# SPDX-License-Identifier: BUSL-1.1
"""A claimed effect is not an observed effect, in every view (AUD-VAC).

SDD L7 made the unsigned ``/effect`` path record a bare ``EFFECT_VERIFIED``
for a tool with no postcondition as a claim: the proposal state, the effect
section and the envelope all say ``EFFECT_CLAIMED``. Two views still read the
recorded status alone:

* ``/evidence``'s coverage verdict counted the claim as the
  ``effect_verified`` item, so ``executed_effect_v1`` read COMPLETE in the
  same bundle whose effect section said EFFECT_CLAIMED;
* ``/dispatches`` reported ``effect_status: EFFECT_VERIFIED`` with nothing
  marking it as a claim, and the pilot's effect verifier treats that status
  as terminal, so a claim kept the verifier from ever reading the plant.

An evidence contract with no requirements was also COMPLETE for any item set,
including none.
"""
from __future__ import annotations

import pytest

from remora.governance.evidence_coverage import (
    EXECUTED_EFFECT,
    CoverageStatus,
    EvidenceContract,
    assess_coverage,
    chain_event_items,
)


def _events(effect_payload: dict) -> list[dict]:
    return [
        {"sequence_no": 0, "event": "assessed", "payload": {}},
        {"sequence_no": 1, "event": "execution_authorized", "payload": {}},
        {"sequence_no": 2, "event": "execution_result", "payload": {"tool_executed": True}},
        {"sequence_no": 3, "event": "effect_verified", "payload": effect_payload},
    ]


def test_a_claimed_verified_does_not_complete_the_executed_effect_contract() -> None:
    claim = {"status": "EFFECT_VERIFIED", "evidence_refs": ["verdict:claimed"]}
    verdict = assess_coverage(EXECUTED_EFFECT, chain_event_items(_events(claim), []))
    assert verdict.status is CoverageStatus.AUTHENTIC_BUT_INCOMPLETE
    assert any(m.startswith("effect_verified") for m in verdict.missing)


def test_a_digest_only_attestation_without_marker_is_a_claim_too() -> None:
    """Records from before the marker existed: no compared objects stored."""
    legacy = {"status": "EFFECT_VERIFIED", "evidence_refs": []}
    verdict = assess_coverage(EXECUTED_EFFECT, chain_event_items(_events(legacy), []))
    assert verdict.status is CoverageStatus.AUTHENTIC_BUT_INCOMPLETE


def test_a_computed_verdict_completes_the_contract() -> None:
    computed = {"status": "EFFECT_VERIFIED", "evidence_refs": ["verdict:computed"],
                "expected": {"x": 1}, "observed": {"x": 1}}
    verdict = assess_coverage(EXECUTED_EFFECT, chain_event_items(_events(computed), []))
    assert verdict.status is CoverageStatus.COMPLETE


def test_an_effect_without_a_tool_execution_does_not_complete_the_contract() -> None:
    """A verified effect does not establish that the authorised call ran."""
    events = _events({"status": "EFFECT_VERIFIED", "evidence_refs": ["verdict:computed"],
                      "expected": {"x": 1}, "observed": {"x": 1}})
    events[2]["payload"] = {"tool_executed": False}
    verdict = assess_coverage(EXECUTED_EFFECT, chain_event_items(events, []))
    assert verdict.status is CoverageStatus.AUTHENTIC_BUT_INCOMPLETE


def test_no_items_is_incomplete_not_complete() -> None:
    verdict = assess_coverage(EXECUTED_EFFECT, [])
    assert verdict.status is CoverageStatus.AUTHENTIC_BUT_INCOMPLETE
    assert len(verdict.missing) == len(EXECUTED_EFFECT.requirements)


def test_a_contract_with_no_requirements_cannot_be_built() -> None:
    with pytest.raises(ValueError, match="requirement"):
        EvidenceContract(contract_id="empty", claim="anything", requirements=())


# -- the HTTP views ------------------------------------------------------------

pytest.importorskip("fastapi")
pytest.importorskip("cryptography")

from tests.test_effect_receipt_endpoint_signed import _client, _executed, _post  # noqa: E402
from tests.test_effect_unsigned_path_l7 import _unsigned  # noqa: E402


def _dispatch_row(client, pid: str) -> dict:
    rows = client.get("/v1/execution/dispatches").json()["dispatches"]
    return next(r for r in rows if r["proposal_id"] == pid)


def test_evidence_bundle_coverage_does_not_count_a_claim(monkeypatch, tmp_path) -> None:
    client, _ = _client(monkeypatch, tmp_path, with_postcondition=False)
    pid, dispatch = _executed(client)
    assert _unsigned(client, pid, dispatch).status_code == 200
    bundle = client.get(f"/v1/execution/proposals/{pid}/evidence").json()
    assert bundle["effect_verification"]["effect_state"] == "EFFECT_CLAIMED"
    coverage = bundle["evidence_coverage"]["executed_effect_v1"]
    assert coverage["status"] != "COMPLETE", coverage
    assert any(m.startswith("effect_verified") for m in coverage["missing"])


def test_dispatches_mark_a_claim_as_a_claim(monkeypatch, tmp_path) -> None:
    client, _ = _client(monkeypatch, tmp_path, with_postcondition=False)
    pid, dispatch = _executed(client)
    assert _unsigned(client, pid, dispatch).status_code == 200
    row = _dispatch_row(client, pid)
    assert row["effect_status"] == "EFFECT_VERIFIED"  # as reported, vocabulary kept
    assert row["effect_verdict_source"] == "claimed"
    assert row["effect_state"] == "EFFECT_CLAIMED"


def test_dispatches_report_a_computed_verdict_as_verified(monkeypatch, tmp_path) -> None:
    client, _ = _client(monkeypatch, tmp_path, with_postcondition=True)
    pid, dispatch = _executed(client)
    assert _post(client, pid, dispatch).status_code == 200
    row = _dispatch_row(client, pid)
    assert row["effect_state"] == "EFFECT_VERIFIED"
    assert row["effect_verdict_source"] != "claimed"


def test_dispatches_without_a_verdict_say_so(monkeypatch, tmp_path) -> None:
    client, _ = _client(monkeypatch, tmp_path, with_postcondition=True)
    pid, _dispatch = _executed(client)
    row = _dispatch_row(client, pid)
    assert row["effect_status"] is None
    assert row["effect_state"] is None
    assert row["effect_verdict_source"] is None


def test_the_pilot_verifier_still_reads_back_a_claimed_effect() -> None:
    """A claim must not keep the pilot's verifier from reading the plant."""
    import importlib
    import sys
    from pathlib import Path

    pilot = Path(__file__).resolve().parents[2] / "deploy" / "ot-pilot"
    sys.path.insert(0, str(pilot))
    try:
        verifier = importlib.import_module("effect_verifier")
    finally:
        sys.path.remove(str(pilot))
    settled = verifier.Verifier._settled
    assert settled({"effect_status": "EFFECT_VERIFIED", "effect_verdict_source": "computed"})
    assert settled({"effect_status": "EFFECT_MISMATCH", "effect_verdict_source": "computed"})
    assert not settled({"effect_status": "EFFECT_VERIFIED", "effect_verdict_source": "claimed"})
    assert not settled({"effect_status": None, "effect_verdict_source": None})


def test_the_reference_record_store_names_the_record_it_read(tmp_path) -> None:
    """Its read-back carries the selector, and an absent record is not an object."""
    from remora.toolcall.surface_evaluation import LocalRecordStore

    store = LocalRecordStore(tmp_path)
    assert store.read() is None
    store.write({"title": "x"})
    assert store.read() == {"id": LocalRecordStore.RECORD_ID, "title": "x"}
