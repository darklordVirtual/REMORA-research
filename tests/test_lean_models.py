# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The Lean model under formal/lean builds and its theorems rest on the recorded axioms.

The structural tests run everywhere. The tests that need the pinned Lean
toolchain skip without it, with a reason listed in
docs/assurance/skip_reason_allowlist_v1.yaml, and fail instead when
``REMORA_REQUIRE_LEAN`` is set. ``.github/workflows/lean-proofs.yml`` sets it
after fetching the toolchain, so a proof that was not checked fails that job.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SKIP = "no pinned Lean toolchain ({why}): Lean model NOT checked here"


@pytest.fixture(scope="module")
def checker(repo_root: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_lean_models", repo_root / "scripts/check_lean_models.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def expected(repo_root: Path) -> dict:
    return json.loads((repo_root / "formal/lean/expected.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def lean_bin(checker: ModuleType, expected: dict, repo_root: Path) -> Path:
    """The pinned toolchain's directory, or a skip (a failure under REMORA_REQUIRE_LEAN)."""
    bindir, why = checker.toolchain(expected["toolchain"], None, False, repo_root / "formal/lean")
    if bindir is None:
        if os.environ.get("REMORA_REQUIRE_LEAN"):
            pytest.fail(f"REMORA_REQUIRE_LEAN is set and the Lean model was not checked: {why}")
        pytest.skip(SKIP.format(why=why.split(";")[0]))
    return bindir


def _run(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(repo_root / "scripts/check_lean_models.py"), *args],
                          capture_output=True, text=True, timeout=3600)


def _mutant(repo_root: Path, tmp_path: Path, rel: str, old: str, new: str) -> Path:
    """A copy of the Lake project with one edit in one file."""
    root = tmp_path / "lean"
    shutil.copytree(repo_root / "formal/lean", root, ignore=shutil.ignore_patterns(".lake"))
    text = (root / rel).read_text(encoding="utf-8")
    assert text.count(old) == 1, (rel, old)
    (root / rel).write_text(text.replace(old, new), encoding="utf-8")
    return root


# ── structure: runs without Lean ─────────────────────────────────────────────

def test_the_sources_declare_exactly_the_theorems_that_are_audited(
        checker: ModuleType, expected: dict, repo_root: Path) -> None:
    """A theorem outside expected.json would be built and never have its axioms read."""
    assert checker.static_findings(repo_root / "formal/lean", expected) == []
    assert set(checker.declared(repo_root / "formal/lean")) == set(expected["theorems"])


def test_every_theorem_states_its_scope_and_its_limit(expected: dict) -> None:
    for name, entry in expected["theorems"].items():
        assert entry["scope"].strip() and entry["limit"].strip(), name
        assert set(entry["axioms"]) <= set(expected["allowed_axioms"]), name


def test_the_axiom_allowlist_is_the_one_the_design_names(expected: dict) -> None:
    # Exact on purpose: formal SDD section 9 permits these three and no other. A fourth entry
    # here would let a proof rest on it without any theorem's record changing.
    assert expected["allowed_axioms"] == ["propext", "Classical.choice", "Quot.sound"]


def test_the_toolchain_is_pinned_by_version_commit_and_digest(expected: dict, repo_root: Path) -> None:
    pin = expected["toolchain"]
    assert (repo_root / "formal/lean/lean-toolchain").read_text(encoding="utf-8").strip() \
        == f"leanprover/lean4:v{pin['version']}"
    assert pin["url"] == (f"https://github.com/leanprover/lean4/releases/download/v{pin['version']}/"
                          f"lean-{pin['version']}-linux.tar.zst")
    assert re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]) and re.fullmatch(r"[0-9a-f]{40}", pin["commit"])


def test_the_lake_project_has_no_dependency_and_fails_on_a_warning(repo_root: Path) -> None:
    """Core Lean only, so the trust base is the toolchain. `sorry` is a warning: warnings must fail."""
    lakefile = (repo_root / "formal/lean/lakefile.toml").read_text(encoding="utf-8")
    assert "[[require]]" not in lakefile
    assert re.search(r"^\[leanOptions\]\nwarningAsError = true$", lakefile, re.M)
    manifest = json.loads((repo_root / "formal/lean/lake-manifest.json").read_text(encoding="utf-8"))
    assert manifest["packages"] == []


@pytest.mark.parametrize("line, label", [
    ("theorem t : 1 = 1 := by sorry", "sorry"),
    ("theorem t : 2 + 2 = 4 := by native_decide", "native_decide"),
    ("axiom trust_me : False", "axiom declaration"),
    ("unsafe def f : Nat := 0", "unsafe"),
    ("@[implemented_by g] def f : Nat := 0", "implemented_by"),
])
def test_a_forbidden_construct_is_a_finding_before_anything_is_built(
        checker: ModuleType, expected: dict, repo_root: Path, tmp_path: Path, line: str, label: str) -> None:
    root = _mutant(repo_root, tmp_path, "Remora/Authority/Gap.lean", "end Remora", f"{line}\nend Remora")
    assert any(f.endswith(f": {label}") for f in checker.static_findings(root, expected))


def test_a_word_in_a_comment_is_not_a_finding(checker: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "C.lean"
    path.write_text("/-- no sorry here, and nothing unsafe -/\ndef x : Nat := 0 -- axiom\n", encoding="utf-8")
    assert not any(p.search(checker.code(path)) for p in checker._FORBIDDEN.values())


def test_an_unlisted_theorem_and_a_missing_one_are_both_findings(
        checker: ModuleType, expected: dict, repo_root: Path, tmp_path: Path) -> None:
    root = _mutant(repo_root, tmp_path, "Remora/Authority/Gap.lean",
                   "theorem receiver_outcomes", "theorem receiver_outcomes_renamed")
    found = checker.static_findings(root, expected)
    assert any("receiver_outcomes_renamed is declared" in f for f in found)
    assert any("receiver_outcomes is listed in expected.json and not declared" in f for f in found)


def test_a_missing_toolchain_is_blocked_and_never_a_pass(repo_root: Path, tmp_path: Path) -> None:
    proc = _run(repo_root, "--lean", str(tmp_path))
    assert proc.returncode == 2 and proc.stdout.startswith("BLOCKED:"), proc.stdout
    assert "PASS" not in proc.stdout


def test_another_lean_version_is_not_the_pinned_toolchain(
        checker: ModuleType, expected: dict, tmp_path: Path) -> None:
    for tool in ("lean", "lake"):
        (tmp_path / tool).write_text(
            "#!/bin/sh\necho 'Lean (version 4.35.0, x86_64-unknown-linux-gnu, commit 0000, Release)'\n",
            encoding="utf-8")
        (tmp_path / tool).chmod(0o755)
    bindir, why = checker.toolchain(expected["toolchain"], str(tmp_path), False, tmp_path)
    assert bindir is None and "not the pinned toolchain" in why


# ── proofs: need the pinned toolchain ────────────────────────────────────────

def test_lean_builds_the_model_and_every_theorem_rests_on_its_recorded_axioms(
        lean_bin: Path, repo_root: Path) -> None:
    proc = _run(repo_root, "--lean", str(lean_bin))
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_a_sorry_fails_the_build(lean_bin: Path, repo_root: Path, tmp_path: Path,
                                 checker: ModuleType, expected: dict) -> None:
    """FM-AC02. The static scan would catch this one first, so the build is run directly."""
    root = _mutant(repo_root, tmp_path, "Remora/Authority/Gap.lean",
                   "  refine ⟨_, _, rfl, rfl, ?_⟩\n  decide", "  sorry")
    assert any(f.endswith(": sorry") for f in checker.static_findings(root, expected))
    build = subprocess.run([str(lean_bin / "lake"), "build"], cwd=root, capture_output=True, text=True, timeout=3600)
    assert build.returncode != 0 and "declaration uses `sorry`" in build.stdout + build.stderr


def test_removing_the_revocation_check_from_the_permit_breaks_a_proof(
        lean_bin: Path, repo_root: Path, tmp_path: Path) -> None:
    """FM-AC01: a weakened guard must not leave every theorem standing."""
    root = _mutant(repo_root, tmp_path, "Remora/Authority/Model.lean",
                   "if s.ticketSpent && s.permitted.isNone && !s.revoked",
                   "if s.ticketSpent && s.permitted.isNone")
    proc = _run(repo_root, "--lean", str(lean_bin), "--root", str(root))
    assert proc.returncode == 1 and "[FAIL] lake build" in proc.stdout, proc.stdout
    assert "Invariants.lean" in proc.stdout


def test_a_receiver_that_trusts_the_grant_does_not_get_the_atomic_theorem(
        lean_bin: Path, repo_root: Path, tmp_path: Path) -> None:
    """The theorem is about the atomic receiver: the same statement for the naive one must not build."""
    root = _mutant(repo_root, tmp_path, "Remora/Authority/Invariants.lean",
                   "(h : run .atomic init es = some s') : s'.revokedWrites = 0 := by\n"
                   "  have key := run_induction .atomic",
                   "(h : run .naive init es = some s') : s'.revokedWrites = 0 := by\n"
                   "  have key := run_induction .naive")
    proc = _run(repo_root, "--lean", str(lean_bin), "--root", str(root))
    assert proc.returncode == 1 and "[FAIL] lake build" in proc.stdout, proc.stdout
