# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""scripts/run_ws1_study_c.py writes a provenance sidecar for every paid step.

The Study C holdout of 2026-10-21 was committed without a .provenance.json,
although it ran after the sidecar protocol, and had to be baselined when it
was registered as CLAIM-022. These tests drive the runner's ``main`` through
pilot, seal and holdout with the recorded fake client from
test_ws1_study_c_paid.py (no request leaves the process) and check each
sidecar against the files the step wrote.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.ws1_composition.study_c import paid
from tests.test_ws1_study_c_paid import FakeMessages

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "run_ws1_study_c", ROOT / "scripts" / "run_ws1_study_c.py")
runner = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(runner)


def _sha_lf(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


@pytest.fixture()
def study(tmp_path, monkeypatch):
    art = tmp_path / "art"
    art.mkdir()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "status": "draft_unauthorised",
        "owner_decisions": {"paid_budget_usd": 200, "models": ["claude-opus-5-5"]}}))
    monkeypatch.setattr(paid, "ART", art)
    monkeypatch.setattr(paid, "SPEND_C", art / "study_c_spend.json")
    monkeypatch.setattr(paid, "MANIFEST_C", manifest)
    monkeypatch.setattr(paid, "HOLDOUT_C", tmp_path / "holdout_tasks.json")
    monkeypatch.setattr(paid, "PILOT_CUSTOMERS", 1)
    original_seal = paid.seal
    monkeypatch.setattr(paid, "seal", lambda *, version: original_seal(
        version=version, max_customers=1))
    client = SimpleNamespace(messages=FakeMessages())
    monkeypatch.setitem(sys.modules, "anthropic",
                        SimpleNamespace(Anthropic=lambda **_: client))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-key")
    return SimpleNamespace(art=art, manifest=manifest, client=client)


def _sidecar(artifact: Path) -> dict:
    sidecar = artifact.with_name(artifact.name.rsplit(".", 1)[0] + ".provenance.json")
    assert sidecar.is_file(), f"no sidecar for {artifact.name}"
    return json.loads(sidecar.read_text(encoding="utf-8"))


def _check_common(prov: dict, artifact: Path, step: str) -> None:
    assert prov["schema"] == "result_provenance_v3"
    assert prov["script"] == "scripts/run_ws1_study_c.py"
    assert prov["step"] == step
    assert prov["artifact"] == artifact.name
    assert prov["artifact_sha256"] == _sha_lf(artifact)
    assert isinstance(prov["pre_run_worktree_clean"], bool)
    assert isinstance(prov["post_run_worktree_clean"], bool)
    assert len(prov["git_commit"]) == 40
    assert prov["model"] == "claude-opus-5-5"
    sidecar_name = artifact.name.rsplit(".", 1)[0] + ".provenance.json"
    assert any(p.endswith(sidecar_name) for p in prov["allowed_generated_outputs"])
    assert any(p.endswith(artifact.name) for p in prov["allowed_generated_outputs"])


def test_pilot_seal_and_holdout_each_write_a_sidecar(study):
    assert runner.main(["--pilot", "1"]) == 0
    pilot = study.art / "study_c_pilot_v1.json"
    prov = _sidecar(pilot)
    _check_common(prov, pilot, "pilot")
    assert prov["pilot_version"] == 1
    assert prov["input_sha256"]["episode_log"] == _sha_lf(study.art / "study_c_pilot_v1.jsonl")
    assert prov["outcome"]["episodes"] > 0

    assert runner.main(["--seal", "1"]) == 0
    locked = _sha_lf(study.manifest)
    snapshot = study.manifest.with_name(f"manifest.{locked}.json")
    prov = _sidecar(snapshot)
    _check_common(prov, snapshot, "seal")
    assert prov["manifest_status_after"] == "locked_never_run"
    assert prov["input_sha256"]["pilot_result"] == _sha_lf(pilot)
    assert "holdout_tasks" in prov["input_sha256"]

    assert runner.main(["--holdout"]) == 0
    holdout = study.art / "study_c_holdout_v1.json"
    prov = _sidecar(holdout)
    _check_common(prov, holdout, "holdout")
    assert prov["resumed"] is False
    assert prov["manifest_status_after"] == "evaluated"
    assert prov["outcome"]["status"] == "evaluated"
    assert prov["random_seeds"] == [20261020]
    sealed = json.loads(study.manifest.read_text())["frozen_sha256"]
    assert prov["frozen_sha256"] == sealed
    assert prov["input_sha256"]["episode_log"] == _sha_lf(
        study.art / "study_c_holdout_v1.jsonl")
    assert prov["input_sha256"]["manifest"] == locked != _sha_lf(study.manifest)
    assert prov["input_manifest"] == snapshot.name
    assert _sha_lf(snapshot) == locked
    _check_common(_sidecar(snapshot), snapshot, "seal")
    assert not runner._sidecar_of(study.manifest).exists()


def test_a_refused_step_writes_no_sidecar(study, capsys):
    body = json.loads(study.manifest.read_text())
    body["owner_decisions"] = {}
    study.manifest.write_text(json.dumps(body))
    assert runner.main(["--pilot", "1"]) == 2
    assert "REFUSING" in capsys.readouterr().err
    assert list(study.art.glob("*.provenance.json")) == []
    assert not (study.manifest.parent / "manifest.provenance.json").exists()


def test_the_fake_mode_writes_nothing(study):
    assert runner.main(["--fake"]) == 0
    assert list(study.art.iterdir()) == []


def test_the_runner_does_not_touch_a_sealed_file():
    # The sidecar is written by the script, so the seal's frozen files are
    # unchanged by this feature.
    assert "scripts/run_ws1_study_c.py" not in paid.FROZEN_C


def test_no_sidecar_is_written_after_the_fact_for_the_2026_10_21_holdout():
    assert not (ROOT / "artifacts" / "ws1" / "study_c_holdout_v1.provenance.json").exists()


def test_an_unknown_step_is_refused():
    with pytest.raises(ValueError):
        runner.step_files("rerun")
