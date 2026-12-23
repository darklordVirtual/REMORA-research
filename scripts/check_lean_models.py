#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Build the Lean model under formal/lean and audit every theorem's axioms.

Three checks, against ``formal/lean/expected.json``:

1. The sources declare exactly the theorems the file lists, and contain no
   ``sorry``, ``native_decide``, ``axiom`` declaration, ``unsafe`` or
   ``implemented_by``.
2. ``lake build`` succeeds with the pinned toolchain. The lakefile turns
   warnings into errors, because Lean reports ``sorry`` as a warning and a
   build that only warns exits 0.
3. ``#print axioms`` for each theorem names exactly the axioms the file
   records for it, all of them in ``allowed_axioms``. A proof that came to
   rest on ``sorryAx`` or on the compiler's trust axioms fails here.

The toolchain is ``--lean DIR`` (the directory holding ``lean`` and ``lake``),
then a copy under ``.cache/lean/``, then ``lean`` on PATH. It must report the
pinned version and commit. With ``--download`` the pinned Linux x86-64 archive
is fetched from the Lean release page, checked against its SHA-256 and
unpacked into ``.cache/lean/`` (about 600 MB; needs ``tar`` and ``zstd``).

Without the pinned toolchain the script prints BLOCKED and exits 2: a proof
that was not checked is never reported as passing (formal SDD FM-AC11).

    python scripts/check_lean_models.py [--lean DIR] [--download] [--root DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEAN_ROOT = ROOT / "formal" / "lean"
CACHE = ROOT / ".cache" / "lean"

_THEOREM = re.compile(r"^theorem\s+([A-Za-z_][A-Za-z0-9_']*)", re.M)
_BLOCK_COMMENT = re.compile(r"/-.*?-/", re.S)
_LINE_COMMENT = re.compile(r"--.*")
_FORBIDDEN = {
    "sorry": re.compile(r"\bsorry\b"),
    "native_decide": re.compile(r"\bnative_decide\b"),
    "axiom declaration": re.compile(r"^\s*(?:private\s+|protected\s+)?axiom\b", re.M),
    "unsafe": re.compile(r"\bunsafe\b"),
    "implemented_by": re.compile(r"\bimplemented_by\b"),
}
_AXIOMS = re.compile(r"^'([^']+(?:'[^' ]*)*)' depends on axioms: \[(.*)\]$", re.M)
_NO_AXIOMS = re.compile(r"^'([^']+(?:'[^' ]*)*)' does not depend on any axioms$", re.M)


def sources(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.lean") if ".lake" not in p.parts)


def code(path: Path) -> str:
    """The file without comments, so a word in a doc comment is not a finding."""
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))


def declared(root: Path) -> dict[str, str]:
    """Theorem name to the module that declares it."""
    out: dict[str, str] = {}
    for path in sources(root):
        module = ".".join(path.relative_to(root).with_suffix("").parts)
        for name in _THEOREM.findall(code(path)):
            out[name] = module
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


def _reports(bindir: Path, spec: dict, cwd: Path) -> str | None:
    """None if this toolchain is the pinned one, else why not."""
    lean, lake = bindir / "lean", bindir / "lake"
    if not lean.is_file() or not lake.is_file():
        return f"no lean and lake in {bindir}"
    try:
        proc = subprocess.run([str(lean), "--version"], cwd=cwd, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"lean --version did not run ({type(exc).__name__})"
    out = proc.stdout.strip()
    if proc.returncode != 0:
        return "lean --version failed"
    if f"version {spec['version']}," not in out or f"commit {spec['commit']}" not in out:
        return f"{lean} is not the pinned toolchain: {out[:120]}"
    return None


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


def toolchain(spec: dict, given: str | None, download: bool, cwd: Path) -> tuple[Path | None, str]:
    """Return (directory holding lean and lake, "") or (None, why not)."""
    if given:
        bindir = Path(given)
        why = _reports(bindir, spec, cwd)
        return (bindir, "") if why is None else (None, why)
    cached = CACHE / spec["version"] / "bin"
    if _reports(cached, spec, cwd) is None:
        return cached, ""
    on_path = shutil.which("lean")
    why = "lean not found"
    if on_path:
        why = _reports(Path(on_path).parent, spec, cwd) or ""
        if not why:
            return Path(on_path).parent, ""
    if not download:
        return None, why + "; pass --download to fetch the pinned toolchain"
    why = _fetch(spec) or _reports(cached, spec, cwd)
    return (cached, "") if why is None else (None, why)


def audit(bindir: Path, root: Path, names: list[str]) -> tuple[dict[str, list[str]], str]:
    """Axioms per theorem, as Lean reports them, and the raw output."""
    lines = ["import Remora"] + [f"#print axioms Remora.{n}" for n in names]
    with tempfile.TemporaryDirectory() as work:
        probe = Path(work) / "Audit.lean"
        probe.write_text("\n".join(lines) + "\n", encoding="utf-8")
        proc = subprocess.run([str(bindir / "lake"), "env", str(bindir / "lean"), str(probe)],
                              cwd=root, capture_output=True, text=True, timeout=1800)
    out = proc.stdout + proc.stderr
    got: dict[str, list[str]] = {}
    for name, axioms in _AXIOMS.findall(out):
        got[name.removeprefix("Remora.")] = [a.strip() for a in axioms.split(",") if a.strip()]
    for name in _NO_AXIOMS.findall(out):
        got[name.removeprefix("Remora.")] = []
    return got, out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lean", help="directory holding the pinned lean and lake")
    ap.add_argument("--download", action="store_true", help="fetch the pinned toolchain if none is found")
    ap.add_argument("--root", default=str(LEAN_ROOT), help="Lake project to check (default: formal/lean)")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    expected = json.loads((root / "expected.json").read_text(encoding="utf-8"))

    findings = static_findings(root, expected)
    if findings:
        for f in findings:
            print(f"[FAIL] {f}")
        return 1

    bindir, why = toolchain(expected["toolchain"], args.lean, args.download, root)
    if bindir is None:
        print(f"BLOCKED: {why}; the Lean model was not checked")
        return 2

    build = subprocess.run([str(bindir / "lake"), "build"], cwd=root, capture_output=True, text=True, timeout=3600)
    if build.returncode != 0:
        print("[FAIL] lake build")
        print((build.stdout + build.stderr)[-3000:])
        return 1

    want = expected["theorems"]
    got, raw = audit(bindir, root, sorted(want))
    failures = []
    for name in sorted(want):
        ok = name in got and sorted(got[name]) == sorted(want[name]["axioms"])
        axioms = ", ".join(got[name]) if got.get(name) else ("none" if name in got else "not reported")
        print(f"[{'OK' if ok else 'FAIL'}] {name}: axioms {axioms}")
        if not ok:
            failures.append(name)
    if failures:
        for name in failures:
            print(f"  {name}: expected {want[name]['axioms']}, got {got.get(name)}")
        print(raw[-1500:])
        return 1
    print(f"[PASS] {len(want)} theorems build with Lean {expected['toolchain']['version']} "
          f"and rest only on {', '.join(expected['allowed_axioms'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
