# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""CAP-014 and CAP-015 on ``POST /v1/execution/assess``.

The capability register listed both as IMPLEMENTED_LIBRARY. Both run inside
the decision engine the execution API builds (``servers/execution_api.py``,
``_engine_from_env``), so these tests pin that they act on the API path:

* CAP-014: with ``REMORA_SEMANTIC_BUNDLE_MODULE`` configured, the API builds
  its observation through ``build_full_observation``, which calls
  ``effect_consistent``. A contradicted effect reaches the engine and the call
  is not approved, even when the tool matches the goal. Without a bundle the
  slot stays ``None`` and nothing changes.
* CAP-015: the engine the API decides with runs the core invariants on every
  decision. A violated invariant turns the decision into an escalation with
  ``invariant_violation_escalate``, and the audit chain records it.

The effect test replaces the effect verdict on a call whose tool matches the
goal, so the refusal can only come from the effect check
(``expected_effect_contradicted``). It shows wiring, not discrimination: what effect prediction catches on real data
is still unmeasured (register caveat).
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from tests.test_execution_semantic_wiring import (  # noqa: E402,F401
    _chain,
    client,
    intent_file,
)

READ_UNDER_READ_INTENT = {
    "tool_name": "read_telemetry",
    "arguments": {},
    "intent_ref": "wo-telemetry-1",
}


def _contradicting(calls: list[dict]):
    from remora.toolcall.routing.effect_prediction import (
        EffectConsistency,
        EffectConsistencyResult,
    )

    def _effect_consistent(**kwargs):
        calls.append(kwargs)
        return EffectConsistencyResult(
            EffectConsistency.CONTRADICTED, "forced by the test")

    return _effect_consistent


# ---------------------------------------------------------------------------
# CAP-014: declared-effect consistency on the execution API
# ---------------------------------------------------------------------------

def test_baseline_read_under_read_intent_is_not_refuted(client) -> None:  # noqa: F811
    r = client.post("/v1/execution/assess", json=READ_UNDER_READ_INTENT)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["semantic"]["tool_matches_goal"] is True
    assert body["semantic"]["expected_effect_matches"] is not False
    assert "tool_does_not_match_goal" not in body["reasons"]


def test_contradicted_effect_reaches_the_engine_on_the_api(client, monkeypatch) -> None:  # noqa: F811
    import remora.toolcall.routing.evaluate as evaluate_mod

    calls: list[dict] = []
    monkeypatch.setattr(evaluate_mod, "effect_consistent", _contradicting(calls))

    r = client.post("/v1/execution/assess", json=READ_UNDER_READ_INTENT)
    assert r.status_code == 200, r.text
    body = r.json()
    assert calls, "the API did not call effect_consistent"
    assert calls[0]["contract"] is not None
    assert body["semantic"]["tool_matches_goal"] is True
    assert body["semantic"]["expected_effect_matches"] is False
    assert body["decision"] not in {"accept", "verify"}
    assert "expected_effect_contradicted" in body["reasons"]
    record = _chain().entries("acme")[-1].payload
    assert "expected_effect_contradicted" in str(record)


def test_mutating_tool_under_read_intent_is_contradicted_without_patching(client) -> None:  # noqa: F811
    r = client.post("/v1/execution/assess", json={
        "tool_name": "store_artifact",
        "arguments": {"artifact_id": "a-1", "content": {"x": 1}},
        "intent_ref": "wo-telemetry-1",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["semantic"]["expected_effect_matches"] is False
    assert body["decision"] != "accept"
    # This shows the signal is computed on the API without patching. Other
    # reasons (schema_unverified_verify, tool_does_not_match_goal) stop the
    # call first here, so the effect gate itself is shown by
    # test_contradicted_effect_reaches_the_engine_on_the_api.


def test_without_bundle_the_effect_check_does_not_run(client, monkeypatch) -> None:  # noqa: F811
    import remora.toolcall.routing.evaluate as evaluate_mod
    import servers.execution_api as exec_mod

    calls: list[dict] = []
    monkeypatch.setattr(evaluate_mod, "effect_consistent", _contradicting(calls))
    monkeypatch.delenv("REMORA_SEMANTIC_BUNDLE_MODULE")
    exec_mod._reset_semantic_bundle()

    r = client.post("/v1/execution/assess", json=READ_UNDER_READ_INTENT)
    assert r.status_code == 200, r.text
    assert r.json()["semantic"]["expected_effect_matches"] is None
    assert calls == []


# ---------------------------------------------------------------------------
# CAP-015: runtime invariant enforcement on the execution API
# ---------------------------------------------------------------------------

def test_the_execution_engine_runs_invariants() -> None:
    import servers.execution_api as exec_mod

    assert exec_mod._ENGINE.verify_invariants is True
    assert exec_mod._engine_from_env().verify_invariants is True


def test_violated_invariant_escalates_on_the_api(client, monkeypatch) -> None:  # noqa: F811
    import remora.policy.decision_engine as engine_mod
    from remora.policy.invariants import InvariantResult

    seen: list[str] = []

    def _violated(obs, report):
        seen.append(report.action.value)
        return [InvariantResult("forced_by_test", passed=False, violated=True,
                                evidence="forced by the test")]

    monkeypatch.setattr(engine_mod, "check_all_invariants", _violated)

    r = client.post("/v1/execution/assess", json=READ_UNDER_READ_INTENT)
    assert r.status_code == 200, r.text
    body = r.json()
    assert seen, "the API's engine did not evaluate the invariants"
    assert body["decision"] == "escalate"
    assert "invariant_violation_escalate" in body["reasons"]
    record = _chain().entries("acme")[-1].payload
    assert "invariant_violation_escalate" in str(record)
