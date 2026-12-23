#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Judge the Lean proofs under formal/lean against the frozen statements.

The verdict is not this script's. It is ``lake comparator``'s, a command of
the pinned Lean toolchain written for judging untrusted proofs. For every
theorem named in ``comparator.json`` it establishes that the proof under
``Remora/`` proves exactly the statement in ``Challenge.lean``, over the same
definitions, with no axiom outside the permitted three, and that the kernel
accepts it. It builds and exports the code inside a ``bwrap`` sandbox and
never loads its ``.olean`` files into its own process. With ``--paranoid`` the
export is also replayed through five further checkers the toolchain bundles.

This script adds what the comparator cannot know, and nothing else:

1. Frozen files. ``expected.json`` pins the SHA-256 of the definitions
   (``Remora/Authority/Model.lean``), the statements (``Challenge.lean``),
   ``comparator.json`` and the Lake files. Both sides of the comparison import
   the same definitions, so a changed definition would be accepted; the pin is
   what makes it a reviewed change.
2. Agreement. ``comparator.json`` names exactly the theorems ``expected.json``
   lists and permits exactly its axioms, and ``Challenge.lean`` states exactly
   those theorems, each with ``sorry`` and with no definition of its own.
3. Layout and hygiene. The project holds only the files this checker
   accounts for: Lake reads a ``lakefile.lean`` in preference to the frozen
   ``lakefile.toml``. The comparator is given a clean copy of those files, so
   no build output from an earlier run, and no trace file, is an input. The
   source text has no construct that runs code at build
   or import time, switches a check off or imports anything but the model. A
   text scan can be written around, so no verdict on a listed theorem rests on
   it. It keeps the model plain and gives an early, readable finding.
4. Toolchain identity. The toolchain must report the pinned version and
   commit; with ``--require-digest`` its whole directory must hash to the
   pinned ``tree_sha256``. ``lake`` is part of that directory, so this is also
   the identity of the comparator.

Without a toolchain that passes, or without ``bwrap`` unless ``--no-sandbox``
is given, the script prints BLOCKED and exits 2: a proof that was not judged
is never reported as passing (formal SDD FM-AC11).

``--out DIR`` writes the proof-run record after a pass into
``DIR/<first 16 hex of the source-set digest>/``.

    python scripts/check_lean_models.py [--lean DIR] [--download]
        [--require-digest] [--no-sandbox] [--root DIR] [--out DIR]
        [--operator TEXT]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEAN_ROOT = ROOT / "formal" / "lean"
CACHE = ROOT / ".cache" / "lean"

NAMESPACE = "Remora"
CHALLENGE = "Challenge.lean"
MODEL = "Remora/Authority/Model.lean"
#: What the design permits (formal SDD section 9). Not read from a file on purpose.
PERMITTED_AXIOMS = ["propext", "Classical.choice", "Quot.sound"]
#: The verdict lines `lake comparator --paranoid` prints, one per checker.
CHECKERS = ["Lean default", "Lean paranoid", "lean4lean", "nanoda", "con-leche", "con-ron"]
FROZEN = (MODEL, CHALLENGE, "comparator.json", "lakefile.toml", "lake-manifest.json")
#: Everything the Lake project may hold at its top level. `.lake` is build output.
PROJECT_FILES = {CHALLENGE, f"{NAMESPACE}.lean", "comparator.json", "expected.json", "lakefile.toml",
                 "lake-manifest.json", "lean-toolchain"}

_THEOREM = re.compile(r"\btheorem\s+([A-Za-z_][A-Za-z0-9_'.]*)")
_IMPORT = re.compile(r"^\s*(?:public\s+|private\s+|meta\s+)*import\s+(?:all\s+)?(\S+)", re.M)
_SORRY = re.compile(r"\bsorry\b")
_FORBIDDEN = {
    "native_decide": re.compile(r"\bnative_decide\b"),
    "axiom declaration": re.compile(r"\baxiom\s+[A-Za-z_]"),
    "unsafe": re.compile(r"\bunsafe\b"),
    "implemented_by": re.compile(r"\bimplemented_by\b"),
    "extern": re.compile(r"\bextern\b"),
    "set_option": re.compile(r"\bset_option\b"),
    "initialize": re.compile(r"\b(?:builtin_)?initialize\b|@\[[^\]]*\binit\b"),
    "run_cmd": re.compile(r"\brun_(?:cmd|elab|meta)\b"),
    "#eval": re.compile(r"#(?:eval|exit|reduce)\b"),
    "macro or elaborator": re.compile(r"\b(?:macro|macro_rules|elab|elab_rules|syntax|declare_syntax_cat|notation)\b"),
}
_DEFINITION = re.compile(r"\b(?:def|abbrev|instance|structure|inductive|class|opaque|axiom)\b")


# ── source text ──────────────────────────────────────────────────────────────

def proof_sources(root: Path) -> list[Path]:
    """The library the comparator judges: its root and everything under Remora/."""
    files = sorted((root / NAMESPACE).rglob("*.lean")) if (root / NAMESPACE).is_dir() else []
    top = root / f"{NAMESPACE}.lean"
    return ([top] if top.is_file() else []) + files


def module_of(path: Path, root: Path) -> str:
    return ".".join(path.relative_to(root).with_suffix("").parts)


def code(path: Path) -> str:
    """The file without comments and string contents.

    Lean block comments nest, so this is a scanner and not a regular
    expression. A word in a comment or a string is not a finding.
    """
    text = path.read_text(encoding="utf-8")
    out: list[str] = []
    i, depth, n = 0, 0, len(text)
    while i < n:
        two = text[i:i + 2]
        if depth:
            if two == "/-":
                depth, i = depth + 1, i + 2
            elif two == "-/":
                depth, i = depth - 1, i + 2
            else:
                if text[i] == "\n":
                    out.append("\n")
                i += 1
        elif two == "/-":
            depth, i = 1, i + 2
        elif two == "--":
            while i < n and text[i] != "\n":
                i += 1
        elif text[i] == '"':
            out.append('""')
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
            i += 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def declared(paths: list[Path], root: Path) -> dict[str, str]:
    """Theorem name to the module whose text declares it, modifiers or not."""
    out: dict[str, str] = {}
    for path in paths:
        for name in _THEOREM.findall(code(path)):
            out[name] = module_of(path, root)
    return out


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def layout_findings(root: Path) -> list[str]:
    """Nothing in the project but the files this checker accounts for.

    Lake reads a `lakefile.lean` in preference to the frozen `lakefile.toml`, so a file
    that is merely present can replace a pinned one.
    """
    found: list[str] = []
    for entry in sorted(root.iterdir()):
        if entry.name == ".lake" or (entry.name == NAMESPACE and entry.is_dir()):
            continue
        if entry.name not in PROJECT_FILES or not entry.is_file():
            found.append(f"{entry.name} is not a file this checker accounts for in the Lake project")
    if (root / NAMESPACE).is_dir():
        for entry in sorted((root / NAMESPACE).rglob("*")):
            if entry.is_symlink() or not (entry.is_dir() or (entry.is_file() and entry.suffix == ".lean")):
                found.append(f"{entry.relative_to(root)} is not a Lean source")
    return found


def frozen_findings(root: Path, expected: dict) -> list[str]:
    found: list[str] = []
    pins = expected["frozen"]
    for rel in sorted(set(FROZEN) - set(pins)):
        found.append(f"{rel} must be frozen and expected.json has no pin for it")
    for rel, digest in sorted(pins.items()):
        path = root / rel
        if not path.is_file():
            found.append(f"frozen file {rel} is missing")
        elif _sha256(path) != digest:
            found.append(f"frozen file {rel} changed: its SHA-256 is not the one expected.json pins")
    return found


def agreement_findings(root: Path, expected: dict) -> list[str]:
    """comparator.json, Challenge.lean, the proofs and expected.json name the same theorems."""
    found: list[str] = []
    want = sorted(expected["theorems"])
    if expected["permitted_axioms"] != PERMITTED_AXIOMS:
        found.append(f"expected.json permits {expected['permitted_axioms']}, the design permits {PERMITTED_AXIOMS}")
    if expected.get("checkers") != CHECKERS:
        found.append("expected.json does not list the six checkers of a paranoid run")
    try:
        config = json.loads((root / "comparator.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [*found, f"comparator.json is unreadable ({type(exc).__name__})"]
    extra = sorted(set(config) - {"challenge_module", "solution_module", "theorem_names",
                                  "definition_names", "permitted_axioms"})
    if extra:
        found.append(f"comparator.json has keys this checker does not account for: {extra}")
    if config.get("challenge_module") != "Challenge" or config.get("solution_module") != NAMESPACE:
        found.append("comparator.json must judge the Remora library against the Challenge module")
    if sorted(config.get("theorem_names", [])) != [f"{NAMESPACE}.{n}" for n in want]:
        found.append("comparator.json names other theorems than expected.json lists")
    if config.get("definition_names", []) != []:
        found.append("comparator.json leaves definitions open; the model's definitions are frozen, not holes")
    if config.get("permitted_axioms") != PERMITTED_AXIOMS:
        found.append(f"comparator.json permits {config.get('permitted_axioms')}, the design permits {PERMITTED_AXIOMS}")

    challenge = root / CHALLENGE
    text = code(challenge) if challenge.is_file() else ""
    stated = sorted(_THEOREM.findall(text))
    if stated != want:
        found.append(f"{CHALLENGE} states {stated}, expected.json lists {want}")
    if len(_SORRY.findall(text)) != len(stated) or len(re.findall(r":=\s*sorry\b", text)) != len(stated):
        found.append(f"{CHALLENGE} must give every theorem `:= sorry` and use sorry nowhere else")
    if _DEFINITION.search(text):
        found.append(f"{CHALLENGE} declares something that is not a theorem; definitions belong in {MODEL}")

    proved = declared(proof_sources(root), root)
    for name in want:
        if name not in proved:
            found.append(f"theorem {name} is listed in expected.json and no proof source declares it")
        elif proved[name] != expected["theorems"][name]["module"]:
            found.append(f"theorem {name}: declared in {proved[name]}, expected in {expected['theorems'][name]['module']}")
    pin = (root / "lean-toolchain").read_text(encoding="utf-8").strip()
    if pin != f"leanprover/lean4:v{expected['toolchain']['version']}":
        found.append(f"lean-toolchain says {pin!r}, expected.json pins {expected['toolchain']['version']}")
    return found


def hygiene_findings(root: Path) -> list[str]:
    found: list[str] = []
    challenge = root / CHALLENGE
    for path in [*proof_sources(root), *([challenge] if challenge.is_file() else [])]:
        text = code(path)
        rel = path.relative_to(root)
        for label, pattern in _FORBIDDEN.items():
            if pattern.search(text):
                found.append(f"{rel}: {label}")
        if path != challenge and _SORRY.search(text):
            found.append(f"{rel}: sorry")
        for module in _IMPORT.findall(text):
            if not module.startswith(f"{NAMESPACE}."):
                found.append(f"{rel}: import of {module}, which is not part of the model")
    return found


def static_findings(root: Path, expected: dict) -> list[str]:
    return (layout_findings(root) + frozen_findings(root, expected)
            + agreement_findings(root, expected) + hygiene_findings(root))


# ── toolchain ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Toolchain:
    bindir: Path
    #: "digest": the directory hashes to the pinned tree_sha256.
    #: "self-reported": only ``lean --version`` says it is the pinned release.
    identity: str
    version_line: str


def tree_digest(home: Path) -> str:
    """One SHA-256 over every file and link under ``home``, in sorted order.

    Covers each file's path, executable bit and content, and each link's
    path and target, so a changed, added, removed or renamed entry changes it.
    """
    outer = hashlib.sha256()
    for path in sorted(home.rglob("*"), key=lambda p: p.relative_to(home).as_posix()):
        rel = path.relative_to(home).as_posix()
        if path.is_symlink():
            outer.update(f"L\0{rel}\0{os.readlink(path)}\n".encode())
        elif path.is_file():
            inner = hashlib.sha256()
            with path.open("rb") as fh:
                while chunk := fh.read(1 << 20):
                    inner.update(chunk)
            bit = "x" if path.stat().st_mode & stat.S_IXUSR else "-"
            outer.update(f"F\0{rel}\0{bit}\0{inner.hexdigest()}\n".encode())
    return outer.hexdigest()


def _reports(bindir: Path, spec: dict) -> tuple[str, str]:
    """(version line, "") if this toolchain reports the pinned release, else ("", why not)."""
    lean, lake = bindir / "lean", bindir / "lake"
    if not lean.is_file() or not lake.is_file():
        return "", f"no lean and lake in {bindir}"
    try:
        # Outside the project on purpose: an elan shim asked inside it would
        # install the project's toolchain, a 600 MB download nobody asked for.
        proc = subprocess.run([str(lean), "--version"], cwd=tempfile.gettempdir(),
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return "", f"lean --version did not run ({type(exc).__name__})"
    out = proc.stdout.strip()
    if proc.returncode != 0:
        return "", "lean --version failed"
    if f"version {spec['version']}," not in out or f"commit {spec['commit']}" not in out:
        return "", f"{lean} is not the pinned toolchain: {out[:120]}"
    return out, ""


def _fetch(spec: dict) -> str | None:
    """Download and unpack the pinned archive; None on success, else why not."""
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        return f"the pinned archive is {spec['platform']}; this is {platform.system()} {platform.machine()}"
    home = CACHE / spec["version"]
    archive = CACHE / spec["url"].rsplit("/", 1)[1]
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with urllib.request.urlopen(spec["url"], timeout=120) as resp, archive.open("wb") as out:  # noqa: S310 - pinned https URL
            while chunk := resp.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
    except OSError as exc:
        return f"cannot fetch the Lean toolchain ({exc})"
    if digest.hexdigest() != spec["sha256"]:
        archive.unlink(missing_ok=True)
        return "the downloaded archive does not match the pinned SHA-256"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    try:
        proc = subprocess.run(["tar", "--zstd", "-xf", str(archive), "-C", str(home), "--strip-components=1"],
                              capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"tar did not run ({type(exc).__name__})"
    finally:
        archive.unlink(missing_ok=True)
    if proc.returncode != 0:
        shutil.rmtree(home, ignore_errors=True)
        return f"cannot unpack the archive (tar and zstd are needed): {proc.stderr.strip()[-200:]}"
    return None


def toolchain(spec: dict, given: str | None, download: bool,
              require_digest: bool = False) -> tuple[Toolchain | None, str]:
    """Return (toolchain, "") or (None, why not)."""
    cached = CACHE / spec["version"] / "bin"
    on_path = shutil.which("lean")
    # abspath, not resolve: an elan shim is a link whose name selects the tool.
    candidates = ([Path(os.path.abspath(given))] if given
                  else [cached] + ([Path(os.path.abspath(on_path)).parent] if on_path else []))
    why = "lean not found"
    found: tuple[Path, str] | None = None
    for bindir in candidates:
        line, why_not = _reports(bindir, spec)
        if line:
            found = (bindir, line)
            break
        why = why_not
    if found is None and not given and download:
        failed = _fetch(spec)
        if failed:
            return None, failed
        line, why = _reports(cached, spec)
        found = (cached, line) if line else None
    if found is None:
        return None, why + ("" if given or download else "; pass --download to fetch the pinned toolchain")
    bindir, line = found
    if not require_digest:
        return Toolchain(bindir, "self-reported", line), ""
    got = tree_digest(bindir.resolve().parent)
    if got != spec["tree_sha256"] and bindir == cached and download:
        # A cached copy that no longer matches is replaced once, not trusted and not kept.
        failed = _fetch(spec)
        if failed:
            return None, failed
        line, why = _reports(cached, spec)
        if not line:
            return None, why
        got = tree_digest(cached.resolve().parent)
    if got != spec["tree_sha256"]:
        return None, (f"{bindir.parent} reports the pinned release but its tree digest is {got[:16]}…, "
                      f"not the pinned {spec['tree_sha256'][:16]}…")
    return Toolchain(bindir, "digest", line), ""


# ── the comparator ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Verdict:
    #: 0 accepted, 1 rejected, 2 could not start (the comparator's own exit codes).
    code: int
    sandbox: str
    output: str


def clean_copy(root: Path, dest: Path) -> None:
    """Copy the files this checker accounts for, and nothing else, into an empty ``dest``.

    No `.lake`: build outputs and their traces are inputs nobody reviewed, and a build that
    finds them up to date would export them instead of the sources. No `lakefile.lean`, and
    no stray file either, whatever the layout check said.
    """
    for name in sorted(PROJECT_FILES):
        if (root / name).is_file():
            shutil.copyfile(root / name, dest / name)
    for path in proof_sources(root):
        if path.parent != root and not path.is_symlink():
            target = dest / path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)


def judge(bindir: Path, root: Path, sandbox: bool) -> Verdict:
    """Run ``lake comparator --paranoid`` on a clean copy of the project. Its exit code is the verdict.

    Its text also carries whatever the judged code printed while it was built. It is shown
    to the reader, and read only where it can take a pass away, never where it could give one.
    """
    cmd = [str(bindir / "lake"), "comparator", "--paranoid"]
    if not sandbox:
        cmd.append("--inadvisably-no-sandbox")
    # Nothing from the caller's Lean or Lake setup: a LEAN_PATH would put other .olean files
    # in front of the toolchain's own.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LEAN_", "LAKE_", "ELAN_"))}
    # The exporter and the checkers start `lean` by name: it must be this toolchain's.
    env["PATH"] = f"{bindir}{os.pathsep}{env.get('PATH', '')}"
    with tempfile.TemporaryDirectory(prefix="remora-lean-") as work:
        clean_copy(root, Path(work))
        try:
            proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=3600, env=env)
        except (OSError, subprocess.SubprocessError) as exc:
            return Verdict(2, "bwrap" if sandbox else "none", f"lake comparator did not run ({type(exc).__name__})")
    return Verdict(proc.returncode, "bwrap" if sandbox else "none", proc.stdout + proc.stderr)


# ── proof-run record ─────────────────────────────────────────────────────────

def source_set(root: Path) -> dict[str, str]:
    """Path (relative to the repository) to SHA-256, for everything the result depends on."""
    files = proof_sources(root) + [root / n for n in
                                   (CHALLENGE, "comparator.json", "expected.json", "lakefile.toml",
                                    "lake-manifest.json", "lean-toolchain")]
    files.append(Path(__file__).resolve())
    out = {}
    for path in files:
        try:
            rel = path.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            rel = path.name
        out[rel] = _sha256(path)
    return dict(sorted(out.items()))


def source_set_digest(digests: dict[str, str]) -> str:
    return hashlib.sha256("".join(f"{p}\0{d}\n" for p, d in sorted(digests.items())).encode()).hexdigest()


def _canonical(obj: object) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _line_of(path: Path, name: str) -> int:
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if re.match(rf"\s*theorem\s+{re.escape(name)}\b", line):
            return number
    return 0


def _git(*args: str) -> str:
    try:
        proc = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def record(root: Path, expected: dict, tc: Toolchain, verdict: Verdict, operator: str) -> dict[str, str]:
    """The files of the proof-run record, name to content. Only the manifest carries run metadata."""
    digests = source_set(root)
    rel_root = root.resolve().relative_to(ROOT).as_posix() if root.resolve().is_relative_to(ROOT) else root.name
    theorems = []
    for name in sorted(expected["theorems"]):
        entry = expected["theorems"][name]
        proof_path = f"{rel_root}/{'/'.join(entry['module'].split('.'))}.lean"
        statement_path = f"{rel_root}/{CHALLENGE}"
        theorems.append({
            "id": name, "status": "MODEL_PROVEN",
            "statement": {"path": statement_path, "line": _line_of(root / CHALLENGE, name),
                          "sha256": digests.get(statement_path, "")},
            "proof": {"path": proof_path, "module": entry["module"],
                      "line": _line_of(root / Path(*entry["module"].split(".")).with_suffix(".lean"), name),
                      "sha256": digests.get(proof_path, "")},
            "scope": entry["scope"], "limit": entry["limit"],
        })
    proof = {
        "schema": "remora-formal-proof-results-v2",
        "review_status": "unreviewed", "producer_run": True, "independent_run": False,
        "status_meaning": ("MODEL_PROVEN: `lake comparator --paranoid` accepted the proof. It proves the statement "
                           "frozen in Challenge.lean over the definitions frozen in Model.lean, rests only on the "
                           "permitted axioms, and each listed checker accepted it. It says nothing about the "
                           "implementation."),
        "judge": {"command": "lake comparator --paranoid", "exit_code": verdict.code, "checkers": expected["checkers"]},
        "permitted_axioms": expected["permitted_axioms"],
        "frozen": expected["frozen"],
        "theorems": theorems,
        "fm01_statements": [{"id": k, **v} for k, v in sorted(expected["fm01_statements"].items())],
    }
    refinement = {
        "schema": "remora-formal-refinement-results-v1",
        "note": "No refinement test binds the model to the runtime (FM-02). Every row is NOT_ESTABLISHED.",
        "theorems": [{"id": name, "runtime_path": expected["theorems"][name]["runtime"], "count": 0,
                      "result": "NOT_ESTABLISHED", "counterexamples": []}
                     for name in sorted(expected["theorems"])],
    }
    scope = {"schema": "remora-formal-scope-boundaries-v1", "nonclaims": expected["nonclaims"]}
    spec = expected["toolchain"]
    revision = _git("rev-parse", "HEAD")
    # --porcelain, not `git diff`: an untracked source is a difference too.
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *digests], cwd=ROOT, capture_output=True, text=True)
    committed = bool(revision) and dirty.returncode == 0 and dirty.stdout.strip() == ""
    tests = ROOT / "tests" / "test_lean_models.py"
    manifest = {
        "schema": "remora-formal-assurance-manifest-v1",
        "source_set_sha256": source_set_digest(digests), "source_digests": digests,
        "git_revision": revision, "sources_match_revision": committed,
        "toolchain": {**{k: spec[k] for k in ("version", "released", "commit", "upstream", "license",
                                                "bundled_licenses", "url", "sha256", "tree_sha256")},
                      "identity": tc.identity, "version_line": tc.version_line,
                      "dependencies": "none (core Lean only; no Mathlib)"},
        "sandbox": verdict.sandbox,
        "commands": ["lake comparator --paranoid" + ("" if verdict.sandbox == "bwrap" else " --inadvisably-no-sandbox")],
        "tests": {"path": "tests/test_lean_models.py", "sha256": _sha256(tests) if tests.is_file() else "",
                  "run": "not recorded here; the lean-proofs workflow runs them"},
        "environment": {"platform": platform.platform(), "python": platform.python_version()},
        "generated_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "operator": operator,
        "review_status": "unreviewed", "producer_run": True, "independent_run": False,
        "not_produced": {"assumption-audit.json": "belongs to FM-03 (sequential assurance); no statistical claim here",
                         "schema and standalone validator": "SDD section 4 asks for both; not built yet"},
    }
    files = {"manifest.json": _canonical(manifest), "proof-results.json": _canonical(proof),
             "refinement-results.json": _canonical(refinement), "scope-boundaries.json": _canonical(scope)}
    files["checksums.sha256"] = "".join(
        f"{hashlib.sha256(files[n].encode()).hexdigest()}  {n}\n" for n in sorted(files))
    return files


# ── entry point ──────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lean", help="directory holding the pinned lean and lake")
    ap.add_argument("--download", action="store_true", help="fetch the pinned toolchain if none is found")
    ap.add_argument("--require-digest", action="store_true",
                    help="BLOCKED unless the toolchain directory hashes to the pinned tree_sha256")
    ap.add_argument("--no-sandbox", action="store_true",
                    help="run the comparator without bwrap; the model's code then runs as you")
    ap.add_argument("--root", default=str(LEAN_ROOT), help="Lake project to check (default: formal/lean)")
    ap.add_argument("--out", help="write the proof-run record under this directory after a pass")
    ap.add_argument("--operator", default="unspecified", help="who ran this, for the manifest")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    expected = json.loads((root / "expected.json").read_text(encoding="utf-8"))

    findings = static_findings(root, expected)
    if findings:
        for f in findings:
            print(f"[FAIL] {f}")
        return 1

    tc, why = toolchain(expected["toolchain"], args.lean, args.download, args.require_digest)
    if tc is None:
        print(f"BLOCKED: {why}; the Lean model was not checked")
        return 2

    verdict = judge(tc.bindir, root, sandbox=not args.no_sandbox)
    if verdict.code == 2:
        tail = verdict.output.strip().splitlines()
        print(f"BLOCKED: lake comparator could not start ({tail[0] if tail else 'no output'}); "
              f"the Lean model was not checked")
        return 2
    if verdict.code != 0:
        print(f"[FAIL] lake comparator rejected the proofs (exit {verdict.code})")
        print(verdict.output[-3000:])
        return 1

    # Exit 0 is the verdict. This only catches a comparator that did not run what this script
    # records it as having run; text from the judged code could add these lines, never remove them.
    silent = [c for c in expected["checkers"] if f"{c} kernel accepts the solution" not in verdict.output]
    if silent:
        print(f"[FAIL] lake comparator exited 0 without a verdict from: {', '.join(silent)}")
        return 1
    for name in sorted(expected["theorems"]):
        print(f"[OK] {name}")
    identity = ("archive SHA-256 and tree digest verified" if tc.identity == "digest"
                else "self-reported version and commit, tree digest NOT verified")
    sandbox = "bwrap" if verdict.sandbox == "bwrap" else "NONE, the model's code ran unsandboxed"
    print(f"[PASS] lake comparator --paranoid accepted {len(expected['theorems'])} theorems against the frozen "
          f"statements: same statements, only {', '.join(expected['permitted_axioms'])}, "
          f"{len(expected['checkers'])} checkers. Sandbox: {sandbox}. Toolchain identity: {identity}.")

    if args.out:
        files = record(root, expected, tc, verdict, args.operator)
        digest = json.loads(files["manifest.json"])["source_set_sha256"]
        target = (Path(args.out) / digest[:16]).resolve()
        target.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (target / name).write_text(content, encoding="utf-8")
        shown = target.relative_to(ROOT) if target.is_relative_to(ROOT) else target
        print(f"[RECORD] {shown}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
