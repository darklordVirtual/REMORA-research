# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The Lean model under formal/lean: what is checked, and that the checks cannot be walked around.

Three groups. The first runs everywhere: the source scan, the rules applied to
what the compiled environment reports (fed with made-up rows here), the
toolchain pin and digest, the FM-01 status, and the committed proof-run record.
The second needs the pinned Lean toolchain and builds real mutants. It skips
without the toolchain, with a reason listed in
docs/assurance/skip_reason_allowlist_v1.yaml, and fails instead when
``REMORA_REQUIRE_LEAN`` is set, which ``.github/workflows/lean-proofs.yml`` does.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

SKIP = "no pinned Lean toolchain ({why}): Lean model NOT checked here"
SORRY_TAIL = "set_option warningAsError false in "


@pytest.fixture(scope="module")
def checker(repo_root: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_lean_models", repo_root / "scripts/check_lean_models.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # the dataclass in it resolves its annotations through sys.modules
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def lean_root(repo_root: Path) -> Path:
    return repo_root / "formal/lean"


@pytest.fixture(scope="module")
def expected(lean_root: Path) -> dict:
    return json.loads((lean_root / "expected.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def lean_bin(checker: ModuleType, expected: dict) -> Path:
    """The pinned toolchain's directory, or a skip (a failure under REMORA_REQUIRE_LEAN)."""
    tc, why = checker.toolchain(expected["toolchain"], None, False)
    if tc is None:
        if os.environ.get("REMORA_REQUIRE_LEAN"):
            pytest.fail(f"REMORA_REQUIRE_LEAN is set and the Lean model was not checked: {why}")
        pytest.skip(SKIP.format(why=why.split(";")[0]))
    return tc.bindir


def _run(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(repo_root / "scripts/check_lean_models.py"), *args],
                          capture_output=True, text=True, timeout=3600)


def _copy(lean_root: Path, tmp_path: Path) -> Path:
    root = tmp_path / "lean"
    shutil.copytree(lean_root, root, ignore=shutil.ignore_patterns(".lake"))
    return root


def _mutant(lean_root: Path, tmp_path: Path, rel: str, old: str, new: str) -> Path:
    """A copy of the Lake project with one edit in one file."""
    root = _copy(lean_root, tmp_path)
    text = (root / rel).read_text(encoding="utf-8")
    assert text.count(old) == 1, (rel, old)
    (root / rel).write_text(text.replace(old, new), encoding="utf-8")
    return root


def _appended(lean_root: Path, tmp_path: Path, declaration: str) -> Path:
    return _mutant(lean_root, tmp_path, "Remora/Authority/Gap.lean", "end Remora", f"{declaration}\n\nend Remora")


def _row(name: str, kind: str = "theorem", *, module: str = "Remora.Authority.Gap",
         axioms: tuple[str, ...] = (), declared: bool = True, unsafe: bool = False) -> dict:
    return {"name": name, "kind": kind, "module": module, "axioms": list(axioms),
            "declared": declared, "unsafe": unsafe}


def _clean_audit(checker: ModuleType, expected: dict, lean_root: Path) -> tuple[list[str], list[dict]]:
    """What the audit reports for a model that matches expected.json, built by hand."""
    modules = [checker.module_of(p, lean_root) for p in checker.sources(lean_root)]
    rows = [_row(f"Remora.{name}", module=e["module"], axioms=tuple(e["axioms"]))
            for name, e in expected["theorems"].items()]
    return modules, rows


# ── source text: runs without Lean ───────────────────────────────────────────

def test_the_source_text_declares_exactly_the_listed_theorems(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    assert checker.static_findings(lean_root, expected) == []
    assert set(checker.declared(lean_root)) == set(expected["theorems"])


@pytest.mark.parametrize("line, label", [
    ("theorem t : 1 = 1 := by sorry", "sorry"),
    ("theorem t : 2 + 2 = 4 := by native_decide", "native_decide"),
    ("axiom trust_me : False", "axiom declaration"),
    ("private axiom trust_me : False", "axiom declaration"),
    ("unsafe def f : Nat := 0", "unsafe"),
    ("@[implemented_by g] def f : Nat := 0", "implemented_by"),
    ('@[extern "c_f"] def f : Nat := 0', "extern"),
    ("set_option warningAsError false in def f : Nat := 0", "warningAsError"),
])
def test_a_forbidden_construct_is_a_finding_before_anything_is_built(
        checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path, line: str, label: str) -> None:
    root = _appended(lean_root, tmp_path, line)
    assert any(f.endswith(f": {label}") for f in checker.static_findings(root, expected))


@pytest.mark.parametrize("declaration", [
    "private theorem hidden : 1 = 1 := rfl",
    "protected theorem hidden : 1 = 1 := rfl",
    "@[simp] theorem hidden : 1 = 1 := rfl",
    "set_option maxHeartbeats 1 in theorem hidden : 1 = 1 := rfl",
])
def test_a_theorem_behind_a_modifier_is_still_seen_by_the_text_scan(
        checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path, declaration: str) -> None:
    """The first checker matched `theorem` at the start of a line only, so these went unlisted."""
    root = _appended(lean_root, tmp_path, declaration)
    assert any("theorem hidden is declared" in f for f in checker.static_findings(root, expected))


def test_comments_and_strings_are_not_code(checker: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "C.lean"
    path.write_text('/- outer /- nested sorry -/ still a comment: unsafe -/\n'
                    'def x : String := "axiom sorry"  -- native_decide\n'
                    '/-- doc: theorem ghost -/\ndef y : Nat := 0\n', encoding="utf-8")
    text = checker.code(path)
    assert not any(p.search(text) for p in checker._FORBIDDEN.values())
    assert checker._THEOREM.findall(text) == []
    assert "def x" in text and "def y" in text


def test_an_unlisted_theorem_and_a_missing_one_are_both_findings(
        checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path) -> None:
    root = _mutant(lean_root, tmp_path, "Remora/Authority/Gap.lean",
                   "theorem receiver_outcomes", "theorem receiver_outcomes_renamed")
    found = checker.static_findings(root, expected)
    assert any("receiver_outcomes_renamed is declared" in f for f in found)
    assert any("receiver_outcomes is listed in expected.json and not declared" in f for f in found)


# ── the rules applied to the compiled environment: runs without Lean ─────────

def test_a_model_that_matches_its_record_has_no_finding(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    modules, rows = _clean_audit(checker, expected, lean_root)
    assert checker.audit_findings(lean_root, expected, modules, rows) == []


@pytest.mark.parametrize("extra, phrase", [
    (dict(name="_private.Remora.Authority.Gap.0.Remora.bogus", axioms=("sorryAx",)), "rests on sorryAx"),
    (dict(name="_private.Remora.Authority.Gap.0.Remora.bogus"), "is in the build and not listed"),
    (dict(name="Remora.hidden", kind="def", axioms=("sorryAx",)), "def Remora.hidden rests on sorryAx"),
    (dict(name="Remora.instFoo", kind="def", axioms=("Lean.ofReduceBool",), declared=False), "rests on Lean.ofReduceBool"),
    (dict(name="Remora.trust", kind="axiom", axioms=("Remora.trust",)), "Remora.trust is an axiom"),
    (dict(name="Remora.u", kind="def", unsafe=True), "def Remora.u is unsafe"),
    (dict(name="Remora.extra"), "theorem Remora.extra is in the build and not listed"),
])
def test_what_a_text_scan_can_miss_the_environment_rules_catch(
        checker: ModuleType, expected: dict, lean_root: Path, extra: dict, phrase: str) -> None:
    """Each row is something the build accepts with exit 0 when written to dodge the text scan."""
    modules, rows = _clean_audit(checker, expected, lean_root)
    found = checker.audit_findings(lean_root, expected, modules, [*rows, _row(**extra)])
    assert any(phrase in f for f in found), found


def test_a_generated_implementation_detail_marked_unsafe_is_not_a_finding(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    """Lean marks `ctorIdx._impl` of every inductive unsafe. No source declaration introduced it."""
    modules, rows = _clean_audit(checker, expected, lean_root)
    rows.append(_row("Remora.Event.ctorIdx._impl", kind="def", unsafe=True, declared=False))
    assert checker.audit_findings(lean_root, expected, modules, rows) == []


def test_a_listed_theorem_that_changed_is_a_finding(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    modules, rows = _clean_audit(checker, expected, lean_root)
    by_name = {r["name"]: r for r in rows}
    by_name["Remora.revocation_gap"]["axioms"] = ["Classical.choice"]       # allowed, but not the recorded set
    by_name["Remora.receiver_outcomes"]["module"] = "Remora.Authority.Model"
    by_name["Remora.largest_sound"]["name"] = "_private.Remora.Authority.Local.0.Remora.largest_sound"
    rows = [r for r in rows if r["name"] != "Remora.run_induction"]
    found = checker.audit_findings(lean_root, expected, modules, rows)
    for phrase in ("theorem revocation_gap: rests on", "theorem receiver_outcomes: built in",
                   "theorem largest_sound is declared as _private", "theorem run_induction is listed in expected.json and not in the build"):
        assert any(phrase in f for f in found), (phrase, found)


def test_a_source_file_outside_the_build_is_a_finding(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    modules, rows = _clean_audit(checker, expected, lean_root)
    found = checker.audit_findings(lean_root, expected, [m for m in modules if m != "Remora.Authority.Gap"], rows)
    assert any("Gap.lean is not part of the build" in f for f in found)


def test_an_audit_that_reported_nothing_is_a_finding(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    assert checker.audit_findings(lean_root, expected, [], []) == ["the audit reported no constant"]


def test_the_audit_probe_is_outside_the_library_it_audits(lean_root: Path) -> None:
    assert "Audit" not in (lean_root / "Remora.lean").read_text(encoding="utf-8")
    probe = (lean_root / "Audit.lean").read_text(encoding="utf-8")
    assert "import Remora" in probe and "collectAxioms" in probe and "findDeclarationRanges?" in probe


# ── pins and record: runs without Lean ───────────────────────────────────────

def test_every_theorem_states_its_scope_its_limit_and_its_runtime_counterpart(
        expected: dict, repo_root: Path) -> None:
    for name, entry in expected["theorems"].items():
        assert entry["scope"].strip() and entry["limit"].strip(), name
        assert set(entry["axioms"]) <= set(expected["allowed_axioms"]), name
        if entry["runtime"] is not None:
            assert (repo_root / entry["runtime"].split("::")[0].split(" ")[0]).is_file(), name


def test_the_axiom_allowlist_is_the_one_the_design_names(expected: dict) -> None:
    # Exact on purpose: formal SDD section 9 permits these three and no other. A fourth entry
    # here would let a proof rest on it without any theorem's record changing.
    assert expected["allowed_axioms"] == ["propext", "Classical.choice", "Quot.sound"]


def test_none_of_the_six_fm01_statements_is_recorded_as_proved(expected: dict, repo_root: Path) -> None:
    """The model has neighbours of FM-T01, FM-T02 and FM-T05, and states none of the six."""
    sdd = (repo_root / "docs/design/formal-mathematical-assurance-v1.md").read_text(encoding="utf-8")
    statements = expected["fm01_statements"]
    assert sorted(statements) == [f"FM-T0{i}" for i in range(1, 7)]
    for ident, entry in statements.items():
        assert f"{ident} `{entry['name']}`" in sdd, ident
        assert entry["status"] == "NOT_EVALUATED" and entry["gap"].strip(), ident
        assert set(entry["nearest"]) <= set(expected["theorems"]), ident
        assert entry["name"] not in expected["theorems"], ident


def test_the_toolchain_is_pinned_by_version_commit_archive_and_tree(expected: dict, lean_root: Path) -> None:
    pin = expected["toolchain"]
    assert (lean_root / "lean-toolchain").read_text(encoding="utf-8").strip() == f"leanprover/lean4:v{pin['version']}"
    assert pin["url"] == (f"{pin['upstream']}/releases/download/v{pin['version']}/"
                          f"lean-{pin['version']}-linux.tar.zst")
    assert pin["upstream"] == "https://github.com/leanprover/lean4" and pin["license"] == "Apache-2.0"
    for key in ("sha256", "tree_sha256"):
        assert re.fullmatch(r"[0-9a-f]{64}", pin[key]), key
    assert re.fullmatch(r"[0-9a-f]{40}", pin["commit"])


def test_the_lake_project_has_no_dependency_and_fails_on_a_warning(lean_root: Path) -> None:
    """Core Lean only, so the trust base is the toolchain. `sorry` is a warning: warnings must fail."""
    lakefile = (lean_root / "lakefile.toml").read_text(encoding="utf-8")
    assert "[[require]]" not in lakefile and "LeanArgs" not in lakefile
    assert re.search(r"^\[leanOptions\]\nwarningAsError = true$", lakefile, re.M)
    assert json.loads((lean_root / "lake-manifest.json").read_text(encoding="utf-8"))["packages"] == []


def test_the_tree_digest_sees_content_mode_name_and_link_target(checker: ModuleType, tmp_path: Path) -> None:
    def build(edit: Callable[[Path], None] | None = None) -> str:
        home = tmp_path / f"t{len(list(tmp_path.iterdir()))}"
        (home / "bin").mkdir(parents=True)
        (home / "bin/lean").write_bytes(b"binary")
        (home / "bin/lean").chmod(0o755)
        (home / "lib").mkdir()
        (home / "lib/Init.olean").write_bytes(b"olean")
        (home / "lib/link").symlink_to("Init.olean")
        if edit:
            edit(home)
        return checker.tree_digest(home)

    base = build()
    assert base == build() and re.fullmatch(r"[0-9a-f]{64}", base)
    changed = {
        "content": build(lambda h: (h / "lib/Init.olean").write_bytes(b"0lean")),
        "mode": build(lambda h: (h / "bin/lean").chmod(0o644)),
        "name": build(lambda h: (h / "lib/Init.olean").rename(h / "lib/Std.olean")),
        "added": build(lambda h: (h / "lib/Extra.olean").write_bytes(b"")),
        "link": build(lambda h: ((h / "lib/link").unlink(), (h / "lib/link").symlink_to("../bin/lean"))),
    }
    assert len({base, *changed.values()}) == 6, changed


def _fake_toolchain(tmp_path: Path, line: str) -> Path:
    bindir = tmp_path / "fake" / "bin"
    bindir.mkdir(parents=True)
    for tool in ("lean", "lake"):
        (bindir / tool).write_text(f"#!/bin/sh\necho '{line}'\n", encoding="utf-8")
        (bindir / tool).chmod(0o755)
    return bindir


def test_a_missing_toolchain_is_blocked_and_never_a_pass(repo_root: Path, tmp_path: Path) -> None:
    proc = _run(repo_root, "--lean", str(tmp_path))
    assert proc.returncode == 2 and proc.stdout.startswith("BLOCKED:"), proc.stdout
    assert "PASS" not in proc.stdout


def test_another_lean_version_is_not_the_pinned_toolchain(
        checker: ModuleType, expected: dict, tmp_path: Path) -> None:
    bindir = _fake_toolchain(tmp_path, "Lean (version 4.35.0, x86_64-unknown-linux-gnu, commit 0000, Release)")
    tc, why = checker.toolchain(expected["toolchain"], str(bindir), False)
    assert tc is None and "not the pinned toolchain" in why


def test_a_toolchain_that_only_says_it_is_the_pinned_one_does_not_pass_the_digest(
        checker: ModuleType, expected: dict, repo_root: Path, tmp_path: Path) -> None:
    """The version line is what the binary prints. Anything can print it."""
    pin = expected["toolchain"]
    bindir = _fake_toolchain(
        tmp_path, f"Lean (version {pin['version']}, x86_64-unknown-linux-gnu, commit {pin['commit']}, Release)")
    tc, why = checker.toolchain(pin, str(bindir), False)
    assert tc is not None and tc.identity == "self-reported" and why == ""
    tc, why = checker.toolchain(pin, str(bindir), False, require_digest=True)
    assert tc is None and "tree digest" in why
    proc = _run(repo_root, "--lean", str(bindir), "--require-digest")
    assert proc.returncode == 2 and proc.stdout.startswith("BLOCKED:") and "PASS" not in proc.stdout, proc.stdout


def _record_dirs(repo_root: Path) -> list[Path]:
    base = repo_root / "artifacts/formal-assurance/v1"
    return sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []


def test_every_committed_proof_run_record_matches_its_checksums(repo_root: Path) -> None:
    records = _record_dirs(repo_root)
    assert records, "no proof-run record under artifacts/formal-assurance/v1"
    for record in records:
        listed = dict(reversed(line.split("  ", 1)) for line in
                      (record / "checksums.sha256").read_text(encoding="utf-8").splitlines())
        assert set(listed) == {p.name for p in record.iterdir()} - {"checksums.sha256"}, record.name
        for name, digest in listed.items():
            assert hashlib.sha256((record / name).read_bytes()).hexdigest() == digest, (record.name, name)


def test_the_record_for_the_current_sources_says_what_was_checked_and_no_more(
        checker: ModuleType, expected: dict, lean_root: Path, repo_root: Path) -> None:
    """Regenerate with: python scripts/check_lean_models.py --download --require-digest
    --out artifacts/formal-assurance/v1"""
    digests = checker.source_set(lean_root)
    record = repo_root / "artifacts/formal-assurance/v1" / checker.source_set_digest(digests)[:16]
    assert record.is_dir(), f"no proof-run record for the current sources ({record.name}); see this test's docstring"
    manifest, proof, refinement, scope = (
        json.loads((record / name).read_text(encoding="utf-8"))
        for name in ("manifest.json", "proof-results.json", "refinement-results.json", "scope-boundaries.json"))

    assert manifest["source_digests"] == digests
    assert manifest["toolchain"]["identity"] == "digest", "a committed record must come from a digest-verified toolchain"
    for key in ("version", "commit", "sha256", "tree_sha256", "license", "upstream"):
        assert manifest["toolchain"][key] == expected["toolchain"][key], key
    for doc in (manifest, proof):
        assert doc["review_status"] == "unreviewed" and doc["producer_run"] is True and doc["independent_run"] is False

    assert [t["id"] for t in proof["theorems"]] == sorted(expected["theorems"])
    for theorem in proof["theorems"]:
        assert theorem["status"] == "MODEL_PROVEN" and theorem["source"]["line"] > 0, theorem["id"]
        assert theorem["axioms"] == sorted(expected["theorems"][theorem["id"]]["axioms"]), theorem["id"]
        source = (repo_root / theorem["source"]["path"]).read_text(encoding="utf-8").splitlines()
        assert source[theorem["source"]["line"] - 1].startswith(f"theorem {theorem['id']}"), theorem["id"]
    assert {s["id"]: s["status"] for s in proof["fm01_statements"]} == {f"FM-T0{i}": "NOT_EVALUATED" for i in range(1, 7)}
    assert {t["result"] for t in refinement["theorems"]} == {"NOT_ESTABLISHED"}
    assert [t["id"] for t in refinement["theorems"]] == sorted(expected["theorems"])
    assert scope["nonclaims"] == expected["nonclaims"] and scope["nonclaims"]


# ── proofs and real mutants: need the pinned toolchain ───────────────────────

def test_lean_builds_the_model_and_the_environment_matches_the_record(lean_bin: Path, repo_root: Path) -> None:
    proc = _run(repo_root, "--lean", str(lean_bin))
    assert proc.returncode == 0 and "[PASS]" in proc.stdout, proc.stdout + proc.stderr


@pytest.mark.parametrize("declaration, phrase", [
    (SORRY_TAIL + "private theorem bogus : (1 : Nat) = 2 := by admit", "bogus rests on sorryAx"),
    (SORRY_TAIL + "def hidden : (1 : Nat) = 2 := by admit", "def Remora.hidden rests on sorryAx"),
    ("axiom trust : (1 : Nat) = 2\ntheorem uses : (1 : Nat) = 2 := trust", "Remora.trust is an axiom"),
    ("theorem nd : 2 + 2 = 4 := by native_decide", "theorem Remora.nd rests on"),
    ("unsafe def u : Nat := 0", "def Remora.u is unsafe"),
])
def test_the_build_accepts_it_and_the_environment_audit_does_not(
        lean_bin: Path, checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path,
        declaration: str, phrase: str) -> None:
    """Review finding of 2026-12-23: the first of these passed the first checker with exit 0.

    The text scan is left out on purpose. `lake build` exits 0 for every one of them,
    which is why the result rests on the environment and not on the build.
    """
    root = _appended(lean_root, tmp_path, declaration)
    build = subprocess.run([str(lean_bin / "lake"), "build"], cwd=root, capture_output=True, text=True, timeout=3600)
    assert build.returncode == 0, build.stdout + build.stderr
    modules, constants, _ = checker.audit(lean_bin, root)
    found = checker.audit_findings(root, expected, modules, constants)
    assert any(phrase in f for f in found), found


def test_a_source_file_the_root_does_not_import_is_reported(
        lean_bin: Path, checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path) -> None:
    root = _copy(lean_root, tmp_path)
    (root / "Remora/Authority/Orphan.lean").write_text(
        "namespace Remora\ntheorem lonely : 1 = 1 := rfl\nend Remora\n", encoding="utf-8")
    subprocess.run([str(lean_bin / "lake"), "build"], cwd=root, capture_output=True, text=True, timeout=3600, check=True)
    modules, constants, _ = checker.audit(lean_bin, root)
    found = checker.audit_findings(root, expected, modules, constants)
    assert any("Orphan.lean is not part of the build" in f for f in found), found


def test_a_plain_sorry_fails_the_build(lean_bin: Path, lean_root: Path, tmp_path: Path) -> None:
    """FM-AC02, for the case nobody tried to hide: warnings are errors."""
    root = _mutant(lean_root, tmp_path, "Remora/Authority/Gap.lean",
                   "  refine ⟨_, _, rfl, rfl, ?_⟩\n  decide", "  sorry")
    build = subprocess.run([str(lean_bin / "lake"), "build"], cwd=root, capture_output=True, text=True, timeout=3600)
    assert build.returncode != 0 and "declaration uses `sorry`" in build.stdout + build.stderr


def test_removing_the_revocation_check_from_the_permit_breaks_a_proof(
        lean_bin: Path, repo_root: Path, lean_root: Path, tmp_path: Path) -> None:
    """A weakened guard must not leave every theorem standing.

    In the spirit of FM-AC01. FM-AC01 itself is about the six FM-01 statements,
    which this model does not state.
    """
    root = _mutant(lean_root, tmp_path, "Remora/Authority/Model.lean",
                   "if s.ticketSpent && s.permitted.isNone && !s.revoked",
                   "if s.ticketSpent && s.permitted.isNone")
    proc = _run(repo_root, "--lean", str(lean_bin), "--root", str(root))
    assert proc.returncode == 1 and "[FAIL] lake build" in proc.stdout, proc.stdout
    assert "Invariants.lean" in proc.stdout


def test_a_receiver_that_trusts_the_grant_does_not_get_the_atomic_theorem(
        lean_bin: Path, repo_root: Path, lean_root: Path, tmp_path: Path) -> None:
    """The theorem is about the atomic receiver: the same statement for the naive one must not build."""
    root = _mutant(lean_root, tmp_path, "Remora/Authority/Invariants.lean",
                   "(h : run .atomic init es = some s') : s'.revokedWrites = 0 := by\n"
                   "  have key := run_induction .atomic",
                   "(h : run .naive init es = some s') : s'.revokedWrites = 0 := by\n"
                   "  have key := run_induction .naive")
    proc = _run(repo_root, "--lean", str(lean_bin), "--root", str(root))
    assert proc.returncode == 1 and "[FAIL] lake build" in proc.stdout, proc.stdout


def test_a_fresh_run_reproduces_the_committed_record(
        lean_bin: Path, checker: ModuleType, lean_root: Path, repo_root: Path, tmp_path: Path) -> None:
    """FM-AC08: everything but the manifest's run metadata is byte-identical."""
    proc = _run(repo_root, "--lean", str(lean_bin), "--out", str(tmp_path / "out"))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    name = checker.source_set_digest(checker.source_set(lean_root))[:16]
    fresh, committed = tmp_path / "out" / name, repo_root / "artifacts/formal-assurance/v1" / name
    for part in ("proof-results.json", "refinement-results.json", "scope-boundaries.json"):
        assert (fresh / part).read_bytes() == (committed / part).read_bytes(), part
