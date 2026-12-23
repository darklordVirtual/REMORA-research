# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The Lean model under formal/lean: what is judged, and that the judgement cannot be walked around.

The verdict on the proofs is ``lake comparator``'s, a command of the pinned Lean
toolchain. ``scripts/check_lean_models.py`` adds the frozen pins, the agreement
between the files that name the theorems, a hygiene scan, and the toolchain's
identity. The first group of tests covers those and runs everywhere. The second
builds real mutants and gives them to the comparator; it needs the pinned
toolchain, skips without it with a reason listed in
docs/assurance/skip_reason_allowlist_v1.yaml, and fails instead when
``REMORA_REQUIRE_LEAN`` is set, which ``.github/workflows/lean-proofs.yml`` does.
That workflow also sets ``REMORA_REQUIRE_SANDBOX``: there the comparator must run
in ``bwrap``. Without ``bwrap`` and without that variable the mutants are judged
unsandboxed, which is what a developer's machine does.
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
GAP = "Remora/Authority/Gap.lean"
INVARIANTS = "Remora/Authority/Invariants.lean"
MODEL = "Remora/Authority/Model.lean"
#: A proof of False put into the environment with the kernel switched off. Review of 2026-12-23.
PLANTED_FALSE = (
    "open Lean Elab Command in\n"
    "set_option debug.skipKernelTC true in\n"
    "run_cmd liftCoreM <| addDecl <| .thmDecl { name := `Remora.fabricated, levelParams := [], "
    "type := mkConst ``False, value := mkConst ``True.intro }\n\n")
OUTCOMES_STATEMENT = "outcome .atomic runA = some (1, 0) ∧ outcome .atomic runB = some (0, 0) := by\n  decide"


@pytest.fixture(scope="module")
def checker(repo_root: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_lean_models", repo_root / "scripts/check_lean_models.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # the dataclasses in it resolve their annotations through sys.modules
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


@pytest.fixture(scope="module")
def sandbox() -> bool:
    """Whether the comparator runs in bwrap here. Required under REMORA_REQUIRE_SANDBOX."""
    have = shutil.which(os.environ.get("COMPARATOR_BWRAP", "bwrap")) is not None
    if not have and os.environ.get("REMORA_REQUIRE_SANDBOX"):
        pytest.fail("REMORA_REQUIRE_SANDBOX is set and bwrap is not on PATH")
    return have


def _run(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(repo_root / "scripts/check_lean_models.py"), *args],
                          capture_output=True, text=True, timeout=3600)


def _copy(lean_root: Path, tmp_path: Path) -> Path:
    root = tmp_path / "lean"
    shutil.copytree(lean_root, root, ignore=shutil.ignore_patterns(".lake"))
    return root


def _edit(root: Path, rel: str, old: str, new: str) -> None:
    text = (root / rel).read_text(encoding="utf-8")
    assert text.count(old) == 1, (rel, old)
    (root / rel).write_text(text.replace(old, new), encoding="utf-8")


def _mutant(lean_root: Path, tmp_path: Path, rel: str, old: str, new: str) -> Path:
    """A copy of the Lake project with one edit in one file."""
    root = _copy(lean_root, tmp_path)
    _edit(root, rel, old, new)
    return root


def _appended(lean_root: Path, tmp_path: Path, declaration: str, rel: str = GAP) -> Path:
    return _mutant(lean_root, tmp_path, rel, "end Remora", f"{declaration}\n\nend Remora")


def _repin(root: Path) -> None:
    """Make expected.json's pins match the mutant, as an author approving their own change would."""
    path = root / "expected.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["frozen"] = {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in doc["frozen"]}
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ── layout and frozen files: runs without Lean ───────────────────────────────

@pytest.mark.parametrize("name, content", [
    # Lake reads this in preference to the frozen lakefile.toml. Third review, 2026-12-23.
    ("lakefile.lean", "import Lake\nopen Lake DSL\npackage «remora-formal»\n"),
    ("Extra.lean", "theorem extra : True := trivial\n"),
    ("Remora/Authority/notes.txt", "not a Lean source\n"),
])
def test_a_file_the_checker_does_not_account_for_is_a_finding(
        checker: ModuleType, lean_root: Path, tmp_path: Path, name: str, content: str) -> None:
    root = _copy(lean_root, tmp_path)
    (root / name).write_text(content, encoding="utf-8")
    assert len(checker.layout_findings(root)) == 1 and name in checker.layout_findings(root)[0]
    assert checker.layout_findings(lean_root) == []


def test_the_judge_is_given_the_accounted_for_files_and_no_build_output(
        checker: ModuleType, lean_root: Path, tmp_path: Path) -> None:
    """A `.lake` that came with the tree would be exported instead of the sources if its traces matched."""
    root = _copy(lean_root, tmp_path)
    (root / ".lake/build/lib/lean").mkdir(parents=True)
    (root / ".lake/build/lib/lean/Challenge.olean").write_bytes(b"not what the source says")
    (root / "lakefile.lean").write_text("import Lake\n", encoding="utf-8")
    (root / "Remora/Authority/notes.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "clean"
    dest.mkdir()
    checker.clean_copy(root, dest)
    copied = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
    tracked = sorted(p.relative_to(lean_root).as_posix() for p in lean_root.rglob("*")
                     if p.is_file() and ".lake" not in p.parts)
    assert copied == tracked
    for name in copied:
        assert (dest / name).read_bytes() == (lean_root / name).read_bytes(), name


def test_a_second_proof_module_is_not_a_layout_finding(checker: ModuleType, lean_root: Path, tmp_path: Path) -> None:
    """The proofs are not frozen. A new proof module is judged like the others."""
    root = _copy(lean_root, tmp_path)
    (root / "Remora/Authority/More.lean").write_text("import Remora.Authority.Model\n", encoding="utf-8")
    assert checker.layout_findings(root) == []



def test_the_tree_has_no_static_finding(checker: ModuleType, expected: dict, lean_root: Path) -> None:
    assert checker.static_findings(lean_root, expected) == []


def test_the_definitions_the_statements_and_the_judges_configuration_are_frozen(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    assert set(expected["frozen"]) == set(checker.FROZEN)
    assert {"Remora/Authority/Model.lean", "Challenge.lean", "comparator.json", "lakefile.toml"} <= set(checker.FROZEN)
    for rel, digest in expected["frozen"].items():
        assert hashlib.sha256((lean_root / rel).read_bytes()).hexdigest() == digest, rel


@pytest.mark.parametrize("rel, old, new", [
    # the atomic receiver made to refuse everything: its theorem would then hold for a reason that says nothing
    (MODEL, "  | .atomic => e == s.epoch", "  | .atomic => false"),
    # a statement weakened where it is written
    ("Challenge.lean", "(h : run .atomic init es = some s') : s'.revokedWrites = 0 := sorry",
     "(h : run .atomic init es = some s') : True := sorry"),
    # a theorem taken off the judge's list
    ("comparator.json", '    "Remora.atomic_no_revoked_write",\n', ""),
    # warnings no longer errors for the proofs
    ("lakefile.toml", "leanOptions = { warningAsError = true }\n", ""),
])
def test_a_change_to_a_frozen_file_is_a_finding(
        checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path, rel: str, old: str, new: str) -> None:
    root = _mutant(lean_root, tmp_path, rel, old, new)
    assert f"frozen file {rel} changed: its SHA-256 is not the one expected.json pins" in checker.frozen_findings(
        root, expected)


def test_a_frozen_file_without_a_pin_and_a_missing_one_are_findings(
        checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path) -> None:
    unpinned = {**expected, "frozen": {k: v for k, v in expected["frozen"].items() if k != "Challenge.lean"}}
    assert "Challenge.lean must be frozen and expected.json has no pin for it" in checker.frozen_findings(
        lean_root, unpinned)
    root = _copy(lean_root, tmp_path)
    (root / "Challenge.lean").unlink()
    assert "frozen file Challenge.lean is missing" in checker.frozen_findings(root, expected)


# ── agreement between the files that name the theorems: runs without Lean ────

def test_the_judge_the_statements_the_proofs_and_the_record_name_the_same_theorems(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    assert checker.agreement_findings(lean_root, expected) == []
    config = json.loads((lean_root / "comparator.json").read_text(encoding="utf-8"))
    names = sorted(expected["theorems"])
    assert sorted(config["theorem_names"]) == [f"Remora.{n}" for n in names]
    assert sorted(checker._THEOREM.findall(checker.code(lean_root / "Challenge.lean"))) == names
    assert set(names) <= set(checker.declared(checker.proof_sources(lean_root), lean_root))


def test_the_axioms_permitted_are_the_three_the_design_names_everywhere(
        checker: ModuleType, expected: dict, lean_root: Path) -> None:
    # Exact on purpose: formal SDD section 9 permits these three and no other, and the checker
    # holds them as a constant so that no file can widen them alone.
    three = ["propext", "Classical.choice", "Quot.sound"]
    config = json.loads((lean_root / "comparator.json").read_text(encoding="utf-8"))
    assert checker.PERMITTED_AXIOMS == expected["permitted_axioms"] == config["permitted_axioms"] == three


def _config_mutant(lean_root: Path, tmp_path: Path, change: Callable[[dict], None]) -> Path:
    root = _copy(lean_root, tmp_path)
    path = root / "comparator.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    change(config)
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("change, phrase", [
    (lambda c: c["permitted_axioms"].append("sorryAx"), "comparator.json permits"),
    (lambda c: c["theorem_names"].remove("Remora.atomic_no_revoked_write"), "names other theorems"),
    (lambda c: c.update(definition_names=["Remora.step"]), "leaves definitions open"),
    (lambda c: c.update(solution_module="Challenge"), "must judge the Remora library against the Challenge module"),
    (lambda c: c.update(external_kernels={"mine": ["true"]}), "keys this checker does not account for"),
])
def test_a_judges_configuration_that_would_ask_less_is_a_finding(
        checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path,
        change: Callable[[dict], None], phrase: str) -> None:
    """Each would also trip the frozen pin. This is the check that says what is wrong with it."""
    root = _config_mutant(lean_root, tmp_path, change)
    assert any(phrase in f for f in checker.agreement_findings(root, expected)), checker.agreement_findings(root, expected)


@pytest.mark.parametrize("old, new, phrase", [
    ("s'.revokedWrites = 0 := sorry", "s'.revokedWrites = 0 := by\n  simp", "must give every theorem `:= sorry`"),
    ("end Remora", "theorem extra : True := sorry\n\nend Remora", "Challenge.lean states"),
    ("end Remora", "def step2 : Nat := 0\n\nend Remora", "declares something that is not a theorem"),
])
def test_the_challenge_holds_the_listed_statements_and_nothing_else(
        checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path, old: str, new: str, phrase: str) -> None:
    root = _mutant(lean_root, tmp_path, "Challenge.lean", old, new)
    assert any(phrase in f for f in checker.agreement_findings(root, expected))


def test_a_listed_theorem_with_no_proof_source_is_a_finding(
        checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path) -> None:
    root = _mutant(lean_root, tmp_path, GAP, "theorem receiver_outcomes", "theorem receiver_outcomes_renamed")
    assert "theorem receiver_outcomes is listed in expected.json and no proof source declares it" in (
        checker.agreement_findings(root, expected))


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


def test_every_theorem_states_its_scope_its_limit_and_its_runtime_counterpart(
        expected: dict, repo_root: Path) -> None:
    for name, entry in expected["theorems"].items():
        assert entry["scope"].strip() and entry["limit"].strip(), name
        if entry["runtime"] is not None:
            assert (repo_root / entry["runtime"].split("::")[0].split(" ")[0]).is_file(), name


# ── hygiene of the source text: runs without Lean ────────────────────────────

@pytest.mark.parametrize("line, label", [
    ("theorem t : 1 = 1 := by sorry", "sorry"),
    ("theorem t : 2 + 2 = 4 := by native_decide", "native_decide"),
    ("axiom trust_me : False", "axiom declaration"),
    ("unsafe def f : Nat := 0", "unsafe"),
    ("@[implemented_by g] def f : Nat := 0", "implemented_by"),
    ('@[extern "c_f"] def f : Nat := 0', "extern"),
    ("set_option debug.skipKernelTC true in def f : Nat := 0", "set_option"),
    ('initialize IO.println "ran at import"', "initialize"),
    ("@[init] def f : IO Unit := pure ()", "initialize"),
    ("run_cmd pure ()", "run_cmd"),
    ("#eval 1", "#eval"),
    ('macro "x" : term => `(1)', "macro or elaborator"),
])
def test_a_construct_that_runs_code_or_switches_a_check_off_is_a_finding(
        checker: ModuleType, lean_root: Path, tmp_path: Path, line: str, label: str) -> None:
    root = _appended(lean_root, tmp_path, line)
    assert f"{GAP}: {label}" in checker.hygiene_findings(root)


@pytest.mark.parametrize("statement", ["import Lean", "import Std.Data.HashMap", "public import Lean.Elab.Command"])
def test_a_proof_source_imports_the_model_and_nothing_else(
        checker: ModuleType, lean_root: Path, tmp_path: Path, statement: str) -> None:
    root = _mutant(lean_root, tmp_path, GAP, "import Remora.Authority.Model", f"{statement}\nimport Remora.Authority.Model")
    assert any("which is not part of the model" in f for f in checker.hygiene_findings(root))


def test_sorry_is_allowed_in_the_challenge_and_only_there(
        checker: ModuleType, lean_root: Path) -> None:
    assert checker.hygiene_findings(lean_root) == []
    assert "sorry" in checker.code(lean_root / "Challenge.lean")
    for path in checker.proof_sources(lean_root):
        assert not re.search(r"\bsorry\b", checker.code(path)), path.name


def test_comments_and_strings_are_not_code(checker: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "C.lean"
    path.write_text('/- outer /- nested sorry -/ still a comment: unsafe -/\n'
                    'def x : String := "axiom sorry set_option"  -- native_decide\n'
                    '/-- doc: theorem ghost, initialize -/\ndef y : Nat := 0\n', encoding="utf-8")
    text = checker.code(path)
    assert not any(p.search(text) for p in checker._FORBIDDEN.values())
    assert checker._THEOREM.findall(text) == [] and not checker._SORRY.search(text)
    assert "def x" in text and "def y" in text


# ── toolchain and sandbox: runs without Lean ─────────────────────────────────

def test_the_toolchain_is_pinned_by_version_commit_archive_and_tree(expected: dict, lean_root: Path) -> None:
    pin = expected["toolchain"]
    assert (lean_root / "lean-toolchain").read_text(encoding="utf-8").strip() == f"leanprover/lean4:v{pin['version']}"
    assert pin["url"] == (f"{pin['upstream']}/releases/download/v{pin['version']}/"
                          f"lean-{pin['version']}-linux.tar.zst")
    assert pin["upstream"] == "https://github.com/leanprover/lean4" and pin["license"] == "Apache-2.0"
    assert "LICENSES" in pin["bundled_licenses"]
    for key in ("sha256", "tree_sha256"):
        assert re.fullmatch(r"[0-9a-f]{64}", pin[key]), key
    assert re.fullmatch(r"[0-9a-f]{40}", pin["commit"])


def test_the_proofs_fail_on_a_warning_and_the_project_has_no_dependency(lean_root: Path) -> None:
    """Core Lean only, so the trust base is the toolchain. `sorry` is a warning: for the proofs it must fail."""
    lakefile = (lean_root / "lakefile.toml").read_text(encoding="utf-8")
    assert '[[lean_lib]]\nname = "Remora"\nleanOptions = { warningAsError = true }\n' in lakefile
    assert "[[require]]" not in lakefile and "LeanArgs" not in lakefile and lakefile.count("[[lean_lib]]") == 2
    assert json.loads((lean_root / "lake-manifest.json").read_text(encoding="utf-8"))["packages"] == []


def test_the_tree_digest_sees_content_mode_name_and_link_target(checker: ModuleType, tmp_path: Path) -> None:
    def build(edit: Callable[[Path], object] | None = None) -> str:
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


def _fake_toolchain(tmp_path: Path, line: str, lake_exit: int = 0, lake_says: str = "") -> Path:
    bindir = tmp_path / "fake" / "bin"
    bindir.mkdir(parents=True)
    (bindir / "lean").write_text(f"#!/bin/sh\necho '{line}'\n", encoding="utf-8")
    (bindir / "lake").write_text(f"#!/bin/sh\nprintf '%s\\n' '{lake_says}'\nexit {lake_exit}\n", encoding="utf-8")
    for tool in ("lean", "lake"):
        (bindir / tool).chmod(0o755)
    return bindir


def _pinned_line(expected: dict) -> str:
    pin = expected["toolchain"]
    return f"Lean (version {pin['version']}, x86_64-unknown-linux-gnu, commit {pin['commit']}, Release)"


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
    bindir = _fake_toolchain(tmp_path, _pinned_line(expected))
    tc, why = checker.toolchain(expected["toolchain"], str(bindir), False)
    assert tc is not None and tc.identity == "self-reported" and why == ""
    tc, why = checker.toolchain(expected["toolchain"], str(bindir), False, require_digest=True)
    assert tc is None and "tree digest" in why
    proc = _run(repo_root, "--lean", str(bindir), "--require-digest")
    assert proc.returncode == 2 and proc.stdout.startswith("BLOCKED:") and "PASS" not in proc.stdout, proc.stdout


@pytest.mark.parametrize("lake_exit, lake_says, code, starts", [
    (2, "error: `lake comparator` needs `bwrap`", 2, "BLOCKED:"),          # could not start
    (1, "error: Challenge and solution theorem statement do not match", 1, "[FAIL]"),
    (0, "Your solution is okay!", 1, "[FAIL] lake comparator exited 0 without a verdict from"),
])
def test_the_scripts_exit_follows_the_comparators_and_a_judge_that_could_not_start_is_blocked(
        expected: dict, repo_root: Path, tmp_path: Path, lake_exit: int, lake_says: str, code: int, starts: str) -> None:
    """A stand-in `lake`: no Lean needed to hold how its three exit codes are read."""
    bindir = _fake_toolchain(tmp_path, _pinned_line(expected), lake_exit, lake_says)
    proc = _run(repo_root, "--lean", str(bindir), "--no-sandbox")
    assert proc.returncode == code and proc.stdout.startswith(starts) and "[PASS]" not in proc.stdout, proc.stdout


# ── the committed proof-run record: runs without Lean ────────────────────────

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


def test_the_record_for_the_current_sources_says_what_was_judged_and_no_more(
        checker: ModuleType, expected: dict, lean_root: Path, repo_root: Path) -> None:
    """Regenerate with: python scripts/check_lean_models.py --download --require-digest
    --out artifacts/formal-assurance/v1 (add --no-sandbox where bwrap is missing)."""
    digests = checker.source_set(lean_root)
    record = repo_root / "artifacts/formal-assurance/v1" / checker.source_set_digest(digests)[:16]
    assert record.is_dir(), f"no proof-run record for the current sources ({record.name}); see this test's docstring"
    manifest, proof, refinement, scope = (
        json.loads((record / name).read_text(encoding="utf-8"))
        for name in ("manifest.json", "proof-results.json", "refinement-results.json", "scope-boundaries.json"))

    assert manifest["source_digests"] == digests
    assert manifest["toolchain"]["identity"] == "digest", "a committed record must come from a digest-verified toolchain"
    assert manifest["sandbox"] in ("bwrap", "none")
    for key in ("version", "commit", "sha256", "tree_sha256", "license", "upstream"):
        assert manifest["toolchain"][key] == expected["toolchain"][key], key
    for doc in (manifest, proof):
        assert doc["review_status"] == "unreviewed" and doc["producer_run"] is True and doc["independent_run"] is False

    assert proof["judge"] == {"command": "lake comparator --paranoid", "exit_code": 0, "checkers": expected["checkers"]}
    assert proof["frozen"] == expected["frozen"] and proof["permitted_axioms"] == expected["permitted_axioms"]
    assert [t["id"] for t in proof["theorems"]] == sorted(expected["theorems"])
    for theorem in proof["theorems"]:
        assert theorem["status"] == "MODEL_PROVEN", theorem["id"]
        for part in ("statement", "proof"):
            lines = (repo_root / theorem[part]["path"]).read_text(encoding="utf-8").splitlines()
            assert lines[theorem[part]["line"] - 1].startswith(f"theorem {theorem['id']}"), (theorem["id"], part)
    assert {s["id"]: s["status"] for s in proof["fm01_statements"]} == {f"FM-T0{i}": "NOT_EVALUATED" for i in range(1, 7)}
    assert {t["result"] for t in refinement["theorems"]} == {"NOT_ESTABLISHED"}
    assert [t["id"] for t in refinement["theorems"]] == sorted(expected["theorems"])
    assert scope["nonclaims"] == expected["nonclaims"] and scope["nonclaims"]


# ── the judge on real mutants: needs the pinned toolchain ────────────────────

def _judge(checker: ModuleType, lean_bin: Path, root: Path, sandbox: bool) -> tuple[int, str]:
    verdict = checker.judge(lean_bin, root, sandbox)
    return verdict.code, verdict.output


def test_the_comparator_accepts_the_proofs_in_the_tree(
        lean_bin: Path, sandbox: bool, repo_root: Path) -> None:
    proc = _run(repo_root, "--lean", str(lean_bin), *([] if sandbox else ["--no-sandbox"]))
    assert proc.returncode == 0 and "[PASS]" in proc.stdout, proc.stdout + proc.stderr
    assert ("Sandbox: bwrap" in proc.stdout) == sandbox


def _plant(root: Path) -> None:
    _edit(root, GAP, "import Remora.Authority.Model", "import Lean\nimport Remora.Authority.Model")
    _edit(root, GAP, "namespace Remora\n", "namespace Remora\n\n" + PLANTED_FALSE)


def test_a_false_statement_proved_from_a_planted_false_is_rejected(
        lean_bin: Path, sandbox: bool, checker: ModuleType, lean_root: Path, tmp_path: Path) -> None:
    """Review finding of 2026-12-23: the second checker printed [OK] and [PASS] for this.

    `receiver_outcomes` is made to say that trusting the grant writes nothing in run B. The
    hygiene scan is left out on purpose: the comparator has to refuse it alone.
    """
    root = _copy(lean_root, tmp_path)
    _plant(root)
    text = (root / GAP).read_text(encoding="utf-8")
    start, end = text.index("theorem receiver_outcomes"), text.index("end Remora")
    (root / GAP).write_text(text[:start] + "theorem receiver_outcomes :\n    outcome .naive runB = some (0, 0) := "
                            "False.elim fabricated\n\n" + text[end:], encoding="utf-8")
    code, output = _judge(checker, lean_bin, root, sandbox)
    assert code == 1 and "theorem statement do not match: 'Remora.receiver_outcomes'" in output, output[-800:]


def test_the_true_statement_proved_from_a_planted_false_is_rejected_by_the_kernel(
        lean_bin: Path, sandbox: bool, checker: ModuleType, lean_root: Path, tmp_path: Path) -> None:
    """Same statement as the challenge, so only the replay through the kernel can refuse it."""
    root = _copy(lean_root, tmp_path)
    _plant(root)
    _edit(root, GAP, OUTCOMES_STATEMENT, OUTCOMES_STATEMENT.replace(":= by\n  decide", ":=\n  False.elim fabricated"))
    code, output = _judge(checker, lean_bin, root, sandbox)
    assert code == 1 and "kernel rejected the solution" in output, output[-800:]


def test_a_weakened_statement_is_rejected(
        lean_bin: Path, sandbox: bool, checker: ModuleType, lean_root: Path, tmp_path: Path) -> None:
    """Review finding of 2026-12-23: `receiver_outcomes : True := trivial` passed the second checker."""
    root = _copy(lean_root, tmp_path)
    text = (root / GAP).read_text(encoding="utf-8")
    start, end = text.index("theorem receiver_outcomes"), text.index("end Remora")
    (root / GAP).write_text(text[:start] + "theorem receiver_outcomes : True := trivial\n\n" + text[end:], encoding="utf-8")
    code, output = _judge(checker, lean_bin, root, sandbox)
    assert code == 1 and "theorem statement do not match: 'Remora.receiver_outcomes'" in output, output[-800:]


OUTCOMES_DOC = "/-- (writes, writes committed while revoked)"


@pytest.mark.parametrize("prefix, tactic, axiom", [
    # the warning switched off on the theorem itself, so the build accepts the admit
    ("set_option warningAsError false in\n", "admit", "sorryAx"),
    ("", "native_decide", "Remora.receiver_outcomes._native.native_decide.ax_1_1"),
])
def test_a_listed_theorem_resting_on_another_axiom_is_rejected(
        lean_bin: Path, sandbox: bool, checker: ModuleType, lean_root: Path, tmp_path: Path,
        prefix: str, tactic: str, axiom: str) -> None:
    """The build exits 0 for both. The comparator names the axiom."""
    root = _copy(lean_root, tmp_path)
    _edit(root, GAP, OUTCOMES_DOC, prefix + OUTCOMES_DOC)
    _edit(root, GAP, OUTCOMES_STATEMENT, OUTCOMES_STATEMENT.replace("decide", tactic))
    code, output = _judge(checker, lean_bin, root, sandbox)
    assert code == 1 and f"Illegal axiom detected: '{axiom}'" in output, output[-800:]
    assert "Build completed successfully" in output.split("Building Remora")[1], output[-800:]


def test_a_plain_sorry_fails_the_build_of_the_proofs(
        lean_bin: Path, sandbox: bool, checker: ModuleType, lean_root: Path, tmp_path: Path) -> None:
    """FM-AC02, for the case nobody tried to hide: warnings are errors for the proofs."""
    root = _mutant(lean_root, tmp_path, GAP, "  refine ⟨_, _, rfl, rfl, ?_⟩\n  decide", "  sorry")
    code, output = _judge(checker, lean_bin, root, sandbox)
    assert code == 1 and re.search(r"error: Remora/Authority/Gap\.lean:\d+:\d+: declaration uses `sorry`", output), output[-800:]


def test_the_comparator_alone_accepts_a_changed_definition_and_the_pin_refuses_it(
        lean_bin: Path, sandbox: bool, checker: ModuleType, expected: dict, lean_root: Path, tmp_path: Path) -> None:
    """Why the model is frozen by hash: both sides of the comparison import the same definitions."""
    root = _mutant(lean_root, tmp_path, MODEL, "  | .blockAll => false", "  | .blockAll => false && true")
    code, output = _judge(checker, lean_bin, root, sandbox)
    assert code == 0, output[-800:]
    assert f"frozen file {MODEL} changed: its SHA-256 is not the one expected.json pins" in checker.frozen_findings(
        root, expected)


def test_removing_the_revocation_check_from_the_permit_breaks_a_proof(
        lean_bin: Path, sandbox: bool, checker: ModuleType, lean_root: Path, tmp_path: Path) -> None:
    """A weakened guard must not leave every theorem standing, even with the pin moved along.

    In the spirit of FM-AC01. FM-AC01 itself is about the six FM-01 statements,
    which this model does not state.
    """
    root = _mutant(lean_root, tmp_path, MODEL,
                   "if s.ticketSpent && s.permitted.isNone && !s.revoked",
                   "if s.ticketSpent && s.permitted.isNone")
    _repin(root)
    code, output = _judge(checker, lean_bin, root, sandbox)
    assert code == 1 and re.search(r"error: Remora/Authority/Invariants\.lean:\d+", output), output[-800:]


def test_a_receiver_that_trusts_the_grant_does_not_get_the_atomic_theorem(
        lean_bin: Path, sandbox: bool, checker: ModuleType, lean_root: Path, tmp_path: Path) -> None:
    """Statement and proof both changed to the naive receiver, pins moved along: the proof does not build."""
    root = _copy(lean_root, tmp_path)
    _edit(root, "Challenge.lean", "(h : run .atomic init es = some s') : s'.revokedWrites = 0 := sorry",
          "(h : run .naive init es = some s') : s'.revokedWrites = 0 := sorry")
    _edit(root, INVARIANTS,
          "(h : run .atomic init es = some s') : s'.revokedWrites = 0 := by\n  have key := run_induction .atomic",
          "(h : run .naive init es = some s') : s'.revokedWrites = 0 := by\n  have key := run_induction .naive")
    _repin(root)
    code, output = _judge(checker, lean_bin, root, sandbox)
    assert code == 1 and re.search(r"error: Remora/Authority/Invariants\.lean:\d+", output), output[-800:]


def test_a_fresh_run_reproduces_the_committed_record(
        lean_bin: Path, sandbox: bool, checker: ModuleType, lean_root: Path, repo_root: Path, tmp_path: Path) -> None:
    """FM-AC08: everything but the manifest's run metadata is byte-identical."""
    proc = _run(repo_root, "--lean", str(lean_bin), "--out", str(tmp_path / "out"),
                *([] if sandbox else ["--no-sandbox"]))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    name = checker.source_set_digest(checker.source_set(lean_root))[:16]
    fresh, committed = tmp_path / "out" / name, repo_root / "artifacts/formal-assurance/v1" / name
    for part in ("proof-results.json", "refinement-results.json", "scope-boundaries.json"):
        assert (fresh / part).read_bytes() == (committed / part).read_bytes(), part
