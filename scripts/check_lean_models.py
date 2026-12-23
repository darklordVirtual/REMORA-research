#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Build the Lean model under formal/lean and audit what it declares.

Four checks, against ``formal/lean/expected.json``:

1. Source text. No ``sorry``, ``native_decide``, ``axiom`` declaration,
   ``unsafe``, ``implemented_by``, ``extern`` or ``warningAsError`` in the
   model's sources, and the theorems the text declares are the ones the file
   lists. This check needs no Lean and gives early, readable findings. It is
   not the one the result rests on: a text scan can be written around.
2. Build. ``lake build`` with the pinned toolchain. The lakefile turns
   warnings into errors, because Lean reports ``sorry`` as a warning and a
   build that only warns exits 0.
3. Environment. ``formal/lean/Audit.lean`` asks the compiled environment for
   every constant the ``Remora`` modules declare, with the axioms each rests
   on. Every constant, listed or not, theorem or definition, private or not,
   must rest only on ``allowed_axioms``; no constant may be an axiom; no
   declared constant may be unsafe; every source module must be part of the
   build; the theorems a source declaration introduced must be exactly the
   listed ones, each with exactly the axioms recorded for it.
4. Toolchain. The toolchain must report the pinned version and commit. With
   ``--require-digest`` its whole directory must also hash to the pinned
   ``tree_sha256``: imported ``.olean`` files are trusted by the kernel, so a
   version string is not an identity.

The toolchain is ``--lean DIR`` (the directory holding ``lean`` and ``lake``),
then a copy under ``.cache/lean/``, then ``lean`` on PATH. With ``--download``
the pinned Linux x86-64 archive is fetched from the Lean release page, checked
against its SHA-256 and unpacked into ``.cache/lean/`` (about 600 MB; needs
``tar`` and ``zstd``).

Without a toolchain that passes, the script prints BLOCKED and exits 2: a
proof that was not checked is never reported as passing (formal SDD FM-AC11).

``--out DIR`` writes the proof-run record after a pass (manifest, proof
results, refinement results, scope boundaries, checksums) into
``DIR/<first 16 hex of the source-set digest>/``.

    python scripts/check_lean_models.py [--lean DIR] [--download]
        [--require-digest] [--root DIR] [--out DIR] [--operator TEXT]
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
ARTIFACTS = ROOT / "artifacts" / "formal-assurance" / "v1"

_THEOREM = re.compile(r"\btheorem\s+([A-Za-z_][A-Za-z0-9_'.]*)")
_FORBIDDEN = {
    "sorry": re.compile(r"\bsorry\b"),
    "native_decide": re.compile(r"\bnative_decide\b"),
    "axiom declaration": re.compile(r"\baxiom\s+[A-Za-z_]"),
    "unsafe": re.compile(r"\bunsafe\b"),
    "implemented_by": re.compile(r"\bimplemented_by\b"),
    "extern": re.compile(r"\bextern\b"),
    "warningAsError": re.compile(r"\bwarningAsError\b"),
}
_PRIVATE = re.compile(r"^_private\..*?\.0\.(.+)$")
NAMESPACE = "Remora"


# ── source text ──────────────────────────────────────────────────────────────

def sources(root: Path) -> list[Path]:
    """The model's sources: the library root and everything under Remora/."""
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


def declared(root: Path) -> dict[str, str]:
    """Theorem name to the module whose text declares it, modifiers or not."""
    out: dict[str, str] = {}
    for path in sources(root):
        for name in _THEOREM.findall(code(path)):
            out[name] = module_of(path, root)
    return out


def static_findings(root: Path, expected: dict) -> list[str]:
    found: list[str] = []
    for path in sources(root):
        text = code(path)
        for label, pattern in _FORBIDDEN.items():
            if pattern.search(text):
                found.append(f"{path.relative_to(root)}: {label}")
    have, want = declared(root), expected["theorems"]
    for name in sorted(set(have) - set(want)):
        found.append(f"theorem {name} is declared in {have[name]} and not listed in expected.json")
    for name in sorted(set(want) - set(have)):
        found.append(f"theorem {name} is listed in expected.json and not declared")
    for name in sorted(set(want) & set(have)):
        if want[name]["module"] != have[name]:
            found.append(f"theorem {name}: declared in {have[name]}, expected in {want[name]['module']}")
        extra = set(want[name]["axioms"]) - set(expected["allowed_axioms"])
        if extra:
            found.append(f"theorem {name}: expected.json records axioms outside the allowlist: {sorted(extra)}")
    pin = (root / "lean-toolchain").read_text(encoding="utf-8").strip()
    if pin != f"leanprover/lean4:v{expected['toolchain']['version']}":
        found.append(f"lean-toolchain says {pin!r}, expected.json pins {expected['toolchain']['version']}")
    return found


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


# ── environment audit ────────────────────────────────────────────────────────

def audit(bindir: Path, root: Path) -> tuple[list[str], list[dict], str]:
    """(modules in the build, constants of the Remora modules, raw output)."""
    proc = subprocess.run([str(bindir / "lake"), "env", str(bindir / "lean"), "Audit.lean"],
                          cwd=root, capture_output=True, text=True, timeout=1800)
    raw = proc.stdout + proc.stderr
    modules: list[str] = []
    constants: list[dict] = []
    if proc.returncode != 0:
        return modules, constants, raw
    for line in proc.stdout.splitlines():
        if not line.startswith("{"):
            continue
        row = json.loads(line)
        if "name" in row:
            constants.append(row)
        else:
            modules.append(row["module"])
    return modules, constants, raw


def short(name: str) -> str:
    """A constant's name as its source wrote it: no private prefix, no namespace."""
    private = _PRIVATE.match(name)
    return (private.group(1) if private else name).removeprefix(f"{NAMESPACE}.")


def audit_findings(root: Path, expected: dict, modules: list[str], constants: list[dict]) -> list[str]:
    allowed, want = set(expected["allowed_axioms"]), expected["theorems"]
    found: list[str] = []
    if not constants:
        return ["the audit reported no constant"]
    for path in sources(root):
        if module_of(path, root) not in modules:
            found.append(f"{path.relative_to(root)} is not part of the build, so nothing in it was checked")
    for row in sorted(constants, key=lambda r: r["name"]):
        outside = sorted(set(row["axioms"]) - allowed)
        if outside:
            found.append(f"{row['kind']} {row['name']} rests on {', '.join(outside)}")
        if row["kind"] == "axiom":
            found.append(f"{row['name']} is an axiom")
        if row["unsafe"] and row["declared"]:
            found.append(f"{row['kind']} {row['name']} is unsafe")
    proved = {short(r["name"]): r for r in constants if r["kind"] == "theorem" and r["declared"]}
    for name in sorted(set(proved) - set(want)):
        found.append(f"theorem {proved[name]['name']} is in the build and not listed in expected.json")
    for name in sorted(set(want) - set(proved)):
        found.append(f"theorem {name} is listed in expected.json and not in the build")
    for name in sorted(set(want) & set(proved)):
        row = proved[name]
        if row["name"] != f"{NAMESPACE}.{name}":
            found.append(f"theorem {name} is declared as {row['name']}, not as a public {NAMESPACE}.{name}")
        if row["module"] != want[name]["module"]:
            found.append(f"theorem {name}: built in {row['module']}, expected in {want[name]['module']}")
        if sorted(row["axioms"]) != sorted(want[name]["axioms"]):
            found.append(f"theorem {name}: rests on {row['axioms']}, expected.json records {want[name]['axioms']}")
    return found


# ── proof-run record ─────────────────────────────────────────────────────────

def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_set(root: Path) -> dict[str, str]:
    """Path (relative to the repository) to SHA-256, for everything the result depends on."""
    files = sources(root) + [root / n for n in
                             ("Audit.lean", "expected.json", "lakefile.toml", "lake-manifest.json", "lean-toolchain")]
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


def _line_of(root: Path, module: str, name: str) -> int:
    path = root / Path(*module.split(".")).with_suffix(".lean")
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


def record(root: Path, expected: dict, tc: Toolchain, constants: list[dict], modules: list[str],
           operator: str) -> dict[str, str]:
    """The files of the proof-run record, name to content. Only the manifest carries run metadata."""
    digests = source_set(root)
    rel_root = root.resolve().relative_to(ROOT).as_posix() if root.resolve().is_relative_to(ROOT) else root.name
    by_name = {short(r["name"]): r for r in constants if r["kind"] == "theorem" and r["declared"]}
    canonical_audit = "".join(json.dumps(r, sort_keys=True) + "\n" for r in sorted(constants, key=lambda r: r["name"]))
    theorems = []
    for name in sorted(expected["theorems"]):
        entry = expected["theorems"][name]
        path = f"{rel_root}/{'/'.join(entry['module'].split('.'))}.lean"
        theorems.append({
            "id": name, "status": "MODEL_PROVEN", "module": entry["module"],
            "source": {"path": path, "line": _line_of(root, entry["module"], name), "sha256": digests.get(path, "")},
            "axioms": sorted(by_name[name]["axioms"]), "scope": entry["scope"], "limit": entry["limit"],
        })
    proof = {
        "schema": "remora-formal-proof-results-v1",
        "review_status": "unreviewed", "producer_run": True, "independent_run": False,
        "status_meaning": ("MODEL_PROVEN: the Lean kernel accepted the proof of this statement about the model. "
                           "It says nothing about the implementation."),
        "allowed_axioms": expected["allowed_axioms"],
        "theorems": theorems,
        "fm01_statements": [{"id": k, **v} for k, v in sorted(expected["fm01_statements"].items())],
        "audit": {"modules": sorted(modules), "constants": len(constants),
                  "declared_theorems": len(by_name), "output_sha256": hashlib.sha256(canonical_audit.encode()).hexdigest()},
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
    committed = bool(revision) and subprocess.run(
        ["git", "diff", "--quiet", "HEAD", "--", *digests], cwd=ROOT, capture_output=True).returncode == 0
    manifest = {
        "schema": "remora-formal-assurance-manifest-v1",
        "source_set_sha256": source_set_digest(digests), "source_digests": digests,
        "git_revision": revision, "sources_match_revision": committed,
        "toolchain": {**{k: spec[k] for k in ("version", "released", "commit", "upstream", "license", "url",
                                                "sha256", "tree_sha256")},
                      "identity": tc.identity, "version_line": tc.version_line,
                      "dependencies": "none (core Lean only; no Mathlib)"},
        "commands": ["lake build", "lake env lean Audit.lean"],
        "tests": {"path": "tests/test_lean_models.py",
                  "sha256": _sha256(ROOT / "tests" / "test_lean_models.py") if (ROOT / "tests" / "test_lean_models.py").is_file() else "",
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

    build = subprocess.run([str(tc.bindir / "lake"), "build"], cwd=root, capture_output=True, text=True, timeout=3600)
    if build.returncode != 0:
        print("[FAIL] lake build")
        print((build.stdout + build.stderr)[-3000:])
        return 1

    modules, constants, raw = audit(tc.bindir, root)
    findings = audit_findings(root, expected, modules, constants)
    if findings:
        for f in findings:
            print(f"[FAIL] {f}")
        if not constants:
            print(raw[-2000:])
        return 1

    by_name = {short(r["name"]): r for r in constants if r["kind"] == "theorem" and r["declared"]}
    for name in sorted(expected["theorems"]):
        print(f"[OK] {name}: axioms {', '.join(by_name[name]['axioms']) or 'none'}")
    identity = ("archive SHA-256 and tree digest verified" if tc.identity == "digest"
                else "self-reported version and commit, tree digest NOT verified")
    print(f"[PASS] {len(expected['theorems'])} theorems and {len(constants)} constants in {len(modules)} modules: "
          f"built with Lean {expected['toolchain']['version']}, every constant rests only on "
          f"{', '.join(expected['allowed_axioms'])}. Toolchain identity: {identity}.")

    if args.out:
        files = record(root, expected, tc, constants, modules, args.operator)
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
