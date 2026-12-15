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
