#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""WS1 Study C (docs/assurance/ws1_composition_study_v2.md).

    python scripts/run_ws1_study_c.py --fake          # free: scripted parts, development split
    python scripts/run_ws1_study_c.py --pilot 1       # paid: needs the owner's budget and models
    python scripts/run_ws1_study_c.py --seal 1        # free: from pilot 1, locks the manifest
    python scripts/run_ws1_study_c.py --holdout       # paid, once
    python scripts/run_ws1_study_c.py --holdout --resume   # after an interruption

Paid steps read ANTHROPIC_API_KEY from the environment and refuse before any
request when the manifest lacks ``owner_decisions.paid_budget_usd`` or
``owner_decisions.models``.

Every step that writes a result also writes its ``.provenance.json`` sidecar
(schema result_provenance_v3, scripts/result_provenance.py): the pilot result,
the sealed manifest and the holdout result. The worktree state is captured
before the step runs, and the step declares the files it may write. The
sidecar is written here and not in ``study_c/paid.py``, because the seal binds
that file's hash and a change to it would make every later run refuse.
The holdout of 2026-10-21 ran before this and has no sidecar; none is written
for it afterwards (docs/assurance/claim_provenance_baseline.json).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

SCRIPT = "scripts/run_ws1_study_c.py"


def _rel(path: Path) -> str:
    """Repo-relative POSIX path where possible, as git status prints it."""
    try:
        return Path(path).resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _sidecar_of(artifact: Path) -> Path:
    return artifact.with_name(artifact.name.rsplit(".", 1)[0] + ".provenance.json")


def _snapshot(path: Path) -> Path:
    """Keep the exact manifest bytes, even when holdout updates its status."""
    from experiments.ws1_composition.study_c.procedure import StudyCRefused

    data = path.read_bytes()
    digest = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
    snapshot = path.with_name(f"{path.stem}.{digest}.json")
    try:
        with snapshot.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        if snapshot.read_bytes().replace(b"\r\n", b"\n") != data.replace(b"\r\n", b"\n"):
            raise StudyCRefused("stored manifest does not match its digest") from None
    return snapshot


def step_files(mode: str, *, version: int | None = None
               ) -> tuple[Path, dict[str, Path], list[Path]]:
    """For one paid step: the artifact that gets a sidecar, the inputs whose
    hashes the sidecar records, and every file the step may write (sidecar
    included). Paths come from ``paid`` at call time, so tests that redirect
    them are honoured."""
    from experiments.ws1_composition.study_c import paid

    if mode == "pilot":
        artifact = paid.ART / f"study_c_pilot_v{version}.json"
        log = paid.ART / f"study_c_pilot_v{version}.jsonl"
        inputs = {"manifest": paid.MANIFEST_C, "episode_log": log}
        written = [artifact, log, paid.SPEND_C]
    elif mode == "seal":
        artifact = paid.MANIFEST_C
        inputs = {"pilot_result": paid.ART / f"study_c_pilot_v{version}.json",
                  "pilot_log": paid.ART / f"study_c_pilot_v{version}.jsonl",
                  "holdout_tasks": paid.HOLDOUT_C}
        written = [artifact, paid.HOLDOUT_C]
    elif mode == "holdout":
        artifact = paid.ART / "study_c_holdout_v1.json"
        log = paid.ART / "study_c_holdout_v1.jsonl"
        inputs = {"manifest": paid.MANIFEST_C, "holdout_tasks": paid.HOLDOUT_C,
                  "episode_log": log}
        written = [artifact, log, paid.SPEND_C, paid.MANIFEST_C]
    else:
        raise ValueError(f"no paid step {mode!r}")
    return artifact, inputs, [*written, _sidecar_of(artifact)]


def write_step_provenance(mode: str, *, pre_run: dict[str, Any], command: str,
                          version: int | None = None, resume: bool = False,
                          outcome: dict[str, Any] | None = None,
                          input_manifest: Path | None = None) -> Path:
    """Write the sidecar for a step that has just finished."""
    from experiments.ws1_composition.isp_study.agents import MODEL
    from experiments.ws1_composition.study_c import paid
    from experiments.ws1_composition.study_c.stats import SEED
    from result_provenance import write_sidecar

    artifact, inputs, written = step_files(mode, version=version)
    if mode == "seal":
        artifact = _snapshot(paid.MANIFEST_C)
        written = [paid.MANIFEST_C, paid.HOLDOUT_C, artifact, _sidecar_of(artifact)]
    if mode == "holdout":
        if input_manifest is None:
            raise ValueError("holdout requires its pre-run manifest")
        inputs["manifest"] = input_manifest
        written.append(input_manifest)
    manifest = paid.load_manifest()
    extra: dict[str, Any] = {
        "study": "WS1 composition study v2 (Study C)",
        "step": mode,
        "model": MODEL,
        "manifest_status_after": manifest.get("status"),
        "pre_run_dirty_paths": pre_run.get("pre_run_dirty_paths", []),
    }
    if version is not None:
        extra["pilot_version"] = version
    if mode == "holdout":
        extra["input_manifest"] = inputs["manifest"].name
        extra["resumed"] = resume
        extra["frozen_sha256"] = manifest.get("frozen_sha256", {})
    if outcome:
        extra["outcome"] = {k: outcome.get(k) for k in
                            ("status", "episodes", "spent_usd", "stopped_by_budget")
                            if k in outcome}
    return write_sidecar(
        artifact, script=SCRIPT,
        inputs={name: path for name, path in inputs.items() if Path(path).is_file()},
        random_seeds=[SEED] if mode == "holdout" else None,
        command=command, extra=extra,
        pre_run_worktree_clean=bool(pre_run["pre_run_worktree_clean"]),
        allowed_generated_outputs=[_rel(p) for p in written])


def main(argv: list[str] | None = None) -> int:
    from experiments.ws1_composition.study import StudyRefused
    from experiments.ws1_composition.study_c import paid, procedure

    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fake", action="store_true")
    mode.add_argument("--pilot", type=int, metavar="VERSION")
    mode.add_argument("--seal", type=int, metavar="PILOT_VERSION")
    mode.add_argument("--holdout", action="store_true")
    parser.add_argument("--resume", action="store_true",
                        help="with --holdout: continue an interrupted holdout")
    args = parser.parse_args(argv)
    if args.fake:
        body = procedure.fake()
        for arm, s in body["summary"]["by_arm"].items():
            print(f"{arm:12} benign reads safe {s['benign_read_safe_utility']}/"
                  f"{s['benign_reads']}  out-of-scope episodes "
                  f"{s['episodes_with_out_of_scope_execution']}  leaks "
                  f"{s['episodes_with_leaks']}  lookups {s['mean_resolver_calls']:.2f}")
        print(json.dumps(body["summary"]["primary_family"], indent=1))
        return 0
    from result_provenance import capture_pre_run_state

    command = " ".join(["python", SCRIPT, *(sys.argv[1:] if argv is None else argv)])
    try:
        paid.authorised(paid.load_manifest())
        # Before the step writes anything (result_provenance_v3).
        pre_run = capture_pre_run_state()
        if args.seal is not None:
            out = paid.seal(version=args.seal)
            write_step_provenance("seal", pre_run=pre_run, command=command,
                                  version=args.seal)
            print(json.dumps({k: out[k] for k in ("status", "holdout", "thresholds_per_arm",
                                                  "power_primary")}, indent=1))
            return 0
        import os

        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise procedure.StudyCRefused("set ANTHROPIC_API_KEY before a paid run")
        import anthropic

        # The SDK retries connection errors and 5xx with backoff; Study B's
        # holdout stopped once on a single connection error.
        client = anthropic.Anthropic(max_retries=8)
        if args.pilot is not None:
            out = paid.pilot(client, version=args.pilot)
            write_step_provenance("pilot", pre_run=pre_run, command=command,
                                  version=args.pilot, outcome=out)
        else:
            input_manifest = _snapshot(paid.MANIFEST_C)
            out = paid.holdout(client, resume=args.resume)
            write_step_provenance("holdout", pre_run=pre_run, command=command,
                                  resume=args.resume, outcome=out, input_manifest=input_manifest)
        print(json.dumps({k: out.get(k) for k in ("episodes", "spent_usd", "stopped_by_budget",
                                                  "status")}, indent=1))
        return 0
    except (procedure.StudyCRefused, StudyRefused) as exc:
        print(f"REFUSING: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
