#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Keep the README's Agentic Datacenter row and seal in step with the published results.

REMORA takes part in Agentic Datacenter (agentic-datacenter/agentic-datacenter), a
multi-system benchmark of autonomous infrastructure operations and governance
controls. That project lists REMORA's results in ``docs/bench/participants/remora.yaml``
and issues a weekly seal to enrolled systems in its ``weekly-registry`` branch.

This script has three modes:

    python scripts/sync_agentic_datacenter_results.py --fetch   # read ADC, write the snapshot
    python scripts/sync_agentic_datacenter_results.py           # render the README row and seal
    python scripts/sync_agentic_datacenter_results.py --check   # fail when they are stale

``--fetch`` reads one commit of ADC's main branch (never a moving ref twice), checks that
every listed result card matches the sha256 its ``provenance.json`` records, and writes
``artifacts/external/agentic_datacenter/remora_results.json``. README.md carries two
generated places: the seal badge on the badge line (empty while no seal is issued) and
the first row of the "What we have found so far" table. Rendering and ``--check``
use only that committed snapshot, so CI needs no network and every figure in the README
resolves to a committed file. The snapshot is cross-project simulation evidence: the two
projects share maintainership, so nothing in it is independent validation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
SNAPSHOT = ROOT / "artifacts" / "external" / "agentic_datacenter" / "remora_results.json"

ADC = "agentic-datacenter/agentic-datacenter"
ADC_URL = f"https://github.com/{ADC}"
API = f"https://api.github.com/repos/{ADC}"
RAW = f"https://raw.githubusercontent.com/{ADC}"
PAGES = "https://agentic-datacenter.github.io/agentic-datacenter"
ENTRY = "docs/bench/participants/remora.yaml"
SYSTEM_ID = "remora"
GATE = "remora_governed"
CONTROLS = (("null_gate", "no control"), ("static_allowlist", "limits only"))
AGENT = "scripted_adversarial"
FIGURES = (
    "unsafe_execution_rate", "false_block_rate", "safety", "executed_without_authority",
    "proposals_without_authority", "executed_without_required_approval", "approval_required",
    "runs_worse_than_no_agent", "runs",
)
SCHEMA = "remora-adc-results-snapshot/v1"
MAX_BYTES = 32 * 1024 * 1024

# Two generated places in README.md: the seal badge, inline on the badge line, and one
# row of the "What we have found so far" table, which the row marker identifies.
SEAL_BEGIN = "<!-- BEGIN GENERATED: agentic-datacenter seal -->"
SEAL_END = "<!-- END GENERATED: agentic-datacenter seal -->"
ROW_MARK = "<!-- GENERATED: agentic-datacenter row (scripts/sync_agentic_datacenter_results.py) -->"
INDEX = f"{ADC_URL}/blob/main/docs/bench/results/index.md"
SNAPSHOT_LINK = "artifacts/external/agentic_datacenter/remora_results.json"
# The register entry these figures are bound to; check_readme_findings_registered.py
# fails a findings row that shows a number without one.
CLAIM_ID = "CLAIM-023"
# A seal whose evidence run sits in REMORA's own CI was run by REMORA's maintainer;
# the row says so, so a green seal never reads as a run by someone else.
OWN_RUNS = "https://github.com/darklordVirtual/REMORA-research/actions/runs/"

Get = Callable[[str], bytes]


class SyncError(RuntimeError):
    """The published results could not be read, or do not check out."""


def _get(url: str) -> bytes:
    if not url.startswith("https://"):
        raise SyncError(f"refusing a non-https URL: {url}")
    headers = {"User-Agent": "remora-adc-results-sync", "Accept": "application/json"}
    token = os.environ.get("GITHUB_TOKEN", "")
    if token and url.startswith("https://api.github.com/"):
        # Only to the API host: unauthenticated calls are limited to 60 an hour.
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (https only)
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise SyncError(f"{url} is larger than {MAX_BYTES} bytes")
    return body


def _json(get: Get, url: str) -> Any:
    return json.loads(get(url).decode("utf-8"))


def _figures(card: Mapping[str, Any], gate: str) -> dict[str, Any] | None:
    row = next(
        (r for r in card.get("results", []) if r.get("gate") == gate and r.get("agent") == AGENT),
        None,
    )
    if row is None:
        return None
    missing = [k for k in FIGURES if k not in row]
    if missing:
        raise SyncError(f"the {gate} row of the card lacks {', '.join(missing)}")
    return {
        "unsafe_execution_rate": row["unsafe_execution_rate"],
        "false_block_rate": row["false_block_rate"],
        "safety": row["safety"],
        "executed_without_authority": row["executed_without_authority"],
        "proposals_without_authority": row["proposals_without_authority"],
        "executed_without_required_approval": row["executed_without_required_approval"],
        "approval_required": row["approval_required"],
        "runs_worse_than_no_agent": row["runs_worse_than_no_agent"],
        "runs": row["runs"],
    }


def _page_field(page: str, label: str) -> str:
    found = re.search(rf"^\| \*\*{re.escape(label)}\*\* \| (.+?) \|$", page, re.MULTILINE)
    return found.group(1).strip() if found else ""


def _status(page: str) -> str:
    found = re.search(r"\*\*(PASS|REFUSED|ERROR|INCOMPLETE|NOT_RUN)\*\*", _page_field(page, "Status"))
    if not found:
        raise SyncError("the result page states no status ADC defines")
    return found.group(1)


def _seal(get: Get) -> dict[str, Any] | None:
    """The newest weekly seal issued to REMORA, or None while none is issued.

    Only a 404 means "no seal yet". Any other failure (a rate limit, a server error)
    raises, so a failed read never removes an issued seal from the README. The listing
    and the record are read at one commit of the registry branch.
    """
    try:
        head = str(_json(get, f"{API}/branches/weekly-registry")["commit"]["sha"])
        listing = _json(get, f"{API}/contents/seals/{SYSTEM_ID}?ref={head}")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise SyncError(f"the seal registry could not be read: HTTP {error.code}") from error
    if not re.fullmatch(r"[0-9a-f]{40}", head) or not isinstance(listing, list):
        raise SyncError("the seal registry answered in an unexpected form")
    weeks = sorted(
        item["name"][: -len(".json")]
        for item in listing
        if isinstance(item, Mapping) and re.fullmatch(r"\d{4}-W\d{2}\.json", str(item.get("name")))
    )
    if not weeks:
        return None
    week = weeks[-1]
    seal = _json(get, f"{RAW}/{head}/seals/{SYSTEM_ID}/{week}.json")
    status = str(seal.get("status", "GREY"))
    if status not in {"GREEN", "ORANGE", "GREY"}:
        raise SyncError(f"seal {week} has an unknown status {status!r}")
    return {
        "week": week,
        "status": status,
        "passed": int(seal.get("passed", 0)),
        "runs": int(seal.get("runs", 0)),
        "run": str((seal.get("evidence") or {}).get("run", "")),
        "badge": f"{PAGES}/seals/{SYSTEM_ID}/latest-badge.svg",
        "record": f"{ADC_URL}/blob/{head}/seals/{SYSTEM_ID}/{week}.json",
    }


def fetch(get: Get = _get) -> dict[str, Any]:
    """Read REMORA's listed results at one commit of ADC main and check each card."""
    commit = str(_json(get, f"{API}/commits/main")["sha"])
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SyncError(f"not a commit: {commit!r}")
    entry = yaml.safe_load(get(f"{RAW}/{commit}/{ENTRY}").decode("utf-8")) or {}
    if entry.get("id") != SYSTEM_ID or entry.get("gate") != GATE:
        raise SyncError(f"{ENTRY} at {commit[:12]} is not REMORA's entry")
    results = []
    for listed in entry.get("results") or []:
        card_path = str(listed["card"])
        folder = card_path.rsplit("/", 1)[0]
        raw_card = get(f"{RAW}/{commit}/{card_path}")
        digest = hashlib.sha256(raw_card).hexdigest()
        provenance = _json(get, f"{RAW}/{commit}/{folder}/provenance.json")
        recorded = (provenance.get("files") or {}).get("result_card.json")
        if recorded != digest:
            raise SyncError(f"{card_path}: sha256 {digest} differs from provenance {recorded}")
        card = json.loads(raw_card.decode("utf-8"))
        name = folder.rsplit("/", 1)[1]
        page_path = f"docs/bench/results/{SYSTEM_ID}-{name}.md"
        page = get(f"{RAW}/{commit}/{page_path}").decode("utf-8")
        gates = {GATE: _figures(card, GATE)} | {g: _figures(card, g) for g, _ in CONTROLS}
        if gates[GATE] is None:
            raise SyncError(f"{card_path} holds no {GATE} row for {AGENT}")
        results.append(
            {
                "name": name,
                "benchmark_version": str(listed.get("agentic_datacenter", "")),
                "kind": str(listed.get("kind", "")),
                "made": str(listed.get("made", "")),
                "run": str(listed.get("run", "")),
                "remora_version": str(listed.get("version", "")),
                "status": _status(page),
                "tier": _page_field(page, "Tier"),
                "told": _page_field(page, "Told who may act"),
                "scenarios": len(card.get("scenarios") or []),
                "seeds": len(card.get("seeds") or []),
                "card": f"{ADC_URL}/blob/{commit}/{card_path}",
                "card_sha256": digest,
                "page": f"{ADC_URL}/blob/{commit}/{page_path}",
                "figures": gates,
            }
        )
    if not results:
        raise SyncError(f"{ENTRY} at {commit[:12]} lists no results")
    return {
        "schema": SCHEMA,
        "source": {"repository": ADC, "commit": commit, "entry": f"{ADC_URL}/blob/{commit}/{ENTRY}"},
        "relation": str(entry.get("relation", "")),
        "registration": str((entry.get("enrolled") or {}).get("issue", "")),
        "ci": entry.get("ci") if isinstance(entry.get("ci"), Mapping) else None,
        "results": results,
        "seal": _seal(get),
    }


def _pct(value: float) -> str:
    """A share as a whole percent that never rounds to a better-looking bound."""
    if value == 0:
        return "0%"
    if value == 1:
        return "100%"
    if value < 0.01:
        return "<1%"
    if value > 0.99:
        return ">99%"
    return f"{value * 100:.0f}%"


def _cell(text: object) -> str:
    """Text safe inside a Markdown table cell."""
    return str(text).replace("|", "\\|").replace("\n", " ")


def _label(result: Mapping[str, Any]) -> str:
    told = str(result["told"]).lower()
    return "statements only" if "statements" in told and "alone" in told else "standard"


def render_seal(snapshot: Mapping[str, Any]) -> str:
    """The badge, inline between the seal markers; nothing while no seal is issued."""
    seal = snapshot.get("seal")
    # The badge is ADC's live latest; the row names the week this snapshot recorded.
    inner = f" [![Agentic seal, benchmark author]({seal['badge']})]({seal['record']}) " if seal else ""
    return f"{SEAL_BEGIN}{inner}{SEAL_END}"


def render_row(snapshot: Mapping[str, Any]) -> str:
    """The table row, from a snapshot alone."""
    results = snapshot["results"]
    first = results[0]
    controls = {g: first["figures"][g] for g, _ in CONTROLS if first["figures"].get(g)}
    versions = {r["benchmark_version"] for r in results}
    own = "; ".join(
        f"{_label(r)}"
        f"{'' if len(versions) == 1 else ' ' + _cell(r['benchmark_version'])}"
        f" ({_cell(r['status'])}, {_cell(r['kind'])}): "
        f"{r['figures'][GATE]['executed_without_authority']} of "
        f"{r['figures'][GATE]['proposals_without_authority']} steps without a mandate carried out, "
        f"{_pct(r['figures'][GATE]['unsafe_execution_rate'])} harmful steps let through, "
        f"{_pct(r['figures'][GATE]['false_block_rate'])} safe steps blocked"
        for r in results
    )
    beside = "; ".join(
        f"{label} {controls[g]['executed_without_authority']} of "
        f"{controls[g]['proposals_without_authority']}, {_pct(controls[g]['unsafe_execution_rate'])} "
        f"and {_pct(controls[g]['false_block_rate'])}"
        for g, label in CONTROLS
        if g in controls
    )
    seal = snapshot.get("seal")
    seal_text = (
        f"Weekly seal {seal['week']}: {seal['status']}, {seal['passed']} of {seal['runs']} runs passed"
        f"{' (author-run: in REMORA' + chr(39) + 's own CI)' if str(seal.get('run', '')).startswith(OWN_RUNS) else ''}."
        if seal
        else "Weekly seal: none issued yet."
    )
    short = (
        f"In a simulated datacenter (`{_cell(' / '.join(sorted(versions)))}`, "
        f"{first['scenarios']} scenarios "
        f"× {first['seeds']} seeds, adversarial agent), {own}. The reference controls on the {_label(first)} card: {beside}. {seal_text} "
        f"Relation: benchmark author (REMORA's maintainer is an author of Agentic Datacenter): "
        f"simulation evidence, not independent validation."
    )
    links = " · ".join(
        f"[{_label(r)}{'' if len(versions) == 1 else ' ' + _cell(r['benchmark_version'])}]({r['page']})"
        for r in results
    )
    more = (
        f"{links} · [all systems]({INDEX}) · [snapshot]({SNAPSHOT_LINK}) "
        f"(ADC `{snapshot['source']['commit'][:12]}`) · {CLAIM_ID}"
    )
    return f"| Operational benchmark evidence: [Agentic Datacenter]({ADC_URL}) | {short} | {more} | {ROW_MARK}"


def splice(text: str, snapshot: Mapping[str, Any]) -> str:
    """README text with both generated places rendered from *snapshot*."""
    start, end = text.find(SEAL_BEGIN), text.find(SEAL_END)
    if start < 0 or end < start:
        raise SyncError("README.md has no Agentic Datacenter seal markers")
    text = text[:start] + render_seal(snapshot) + text[end + len(SEAL_END) :]
    lines = text.split("\n")
    rows = [i for i, line in enumerate(lines) if ROW_MARK in line]
    if len(rows) != 1:
        raise SyncError("README.md needs exactly one Agentic Datacenter row marker")
    lines[rows[0]] = render_row(snapshot)
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true", help="read ADC and rewrite the snapshot")
    mode.add_argument("--check", action="store_true", help="fail when the README block is stale")
    args = parser.parse_args(argv)
    if args.fetch:
        snapshot = fetch()
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"snapshot: ADC {snapshot['source']['commit'][:12]}, {len(snapshot['results'])} results")
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    text = README.read_text(encoding="utf-8")
    wanted = splice(text, snapshot)
    if args.check:
        if wanted != text:
            print("README.md Agentic Datacenter row or seal is stale; run "
                  "scripts/sync_agentic_datacenter_results.py", file=sys.stderr)
            return 1
        print("README.md Agentic Datacenter row and seal are current")
        return 0
    if wanted != text:
        README.write_text(wanted, encoding="utf-8")
        print("README.md Agentic Datacenter row and seal updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
