#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Build and validate the dated NOSAI attribution view. No network or private data."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
PROV = "provenance/"
INPUT = PROV + "attribution/review-input-v1.json"
OBS = PROV + "attribution/observations-v1.json"
SCHEMA = PROV + "attribution/inventory-v1.schema.json"
STEM = PROV + "REMORA-ATTRIBUTION-INVENTORY-v1"
MANIFEST = PROV + "attribution/manifest-v1.json"
REPO = "https://github.com/darklordVirtual/REMORA-research"
OUTCOMES = {
    "pending": "candidate_for_review",
    "accepted": "relation_supported",
    "rejected": "refuted",
    "disputed": "disputed",
    "not_applicable": "not_assessed",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()  # Git object ID, not signature


def render(obj):
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def read_json(root, path):
    return json.loads((root / path).read_text(encoding="utf-8"))


def native_bytes(root, path, pin, expected, snapshot_dir=None):
    """Verify exact native inputs as they were at the pinned revision.

    The inventory is a dated view of the registers at ``pin``. Its inputs are read
    from Git at that revision, not from the working tree, so a later and reviewed
    edit to a register (a new EXTERNAL_ADOPTION event, say) does not make this
    dated view fail. A changed pin is still needed to describe the newer state;
    ``live_drift`` reports which inputs have moved since the pin.
    """
    if snapshot_dir is not None:
        data = (snapshot_dir / path).read_bytes()
    else:
        data = subprocess.check_output(["git", "show", f"{pin}:{path}"], cwd=root)
    if digest(data) != expected["sha256"] or blob(data) != expected["git_blob"]:
        raise ValueError(f"native source drift: {path}; review and re-pin, never silently refresh claims")
    return data


def live_drift(root=ROOT):
    """Inputs whose working-tree bytes differ from the pinned source manifest (advisory)."""
    curated = read_json(root, INPUT)
    moved = []
    for path, expected in curated["source_manifest"].items():
        live = root / path
        if path == PROV + "README.md":
            continue  # historical by design: the live README indexes the generated output
        if not live.exists() or digest(live.read_bytes()) != expected["sha256"]:
            moved.append(path)
    return sorted(moved)


def build(root=ROOT, snapshot_dir=None):
    curated = read_json(root, INPUT)
    observations = read_json(root, OBS)
    pin = curated["scope"]["revision"]
    as_of = curated["as_of"]
    if not re.fullmatch(r"[0-9a-f]{40}", pin):
        raise ValueError("invalid source commit")
    source_manifest = curated["source_manifest"]
    raw = {p: native_bytes(root, p, pin, m, snapshot_dir) for p, m in source_manifest.items()}
    for name, metadata in source_manifest.items():
        if metadata["revision"] != pin or metadata["url"] != f"{REPO}/blob/{pin}/{name}":
            raise ValueError(f"source revision mismatch: {name}")
    def y(path):
        return yaml.safe_load(raw[path])
    prior = y(PROV + "PRIOR_ART.yaml")
    shelf = y("docs/research/research_shelf_v1.yaml")
    external = y(PROV + "EXTERNAL_ADOPTION.yaml")
    outbound = y(PROV + "OUTBOUND_CONTRIBUTIONS.yaml")
    native = {
        "prior_art_and_comparison": {x["id"]: x for x in prior["sources"]},
        "research_shelf": {x["id"]: x for x in shelf["components"]},
        "external_activity": {x["id"]: x for x in external["events"]},
        "remora_concept": {c["concept_id"]: c for p in raw if p.startswith(PROV + "concepts/") and p.endswith(".yaml") for c in [y(p)]},
    }
    if snapshot_dir is not None:
        live_concepts = {p.stem for p in (snapshot_dir / PROV / "concepts").glob("*.yaml")}
    else:
        listing = subprocess.check_output(["git", "ls-tree", "--name-only", pin, PROV + "concepts/"], cwd=root, text=True)
        live_concepts = {Path(name).stem for name in listing.split() if name.endswith(".yaml")}
    if live_concepts != set(native["remora_concept"]):
        raise ValueError("native concept file coverage drift")
    records = copy.deepcopy(curated["records"])
    for cat, values in native.items():
        ids = {r["id"] for r in records if r["category"] == cat}
        if ids != set(values):
            raise ValueError(f"native coverage drift: {cat}")
    for r in records:
        n = native.get(r["category"], {}).get(r["id"])
        if r["category"] == "prior_art_and_comparison":
            r.update(claim=n["covers"], notes=n.get("note"))
        elif r["category"] == "research_shelf":
            r.update(claim=n["remora_status"], adoption=n["adoption"], implementation_paths=n.get("remora_evidence", []), source_verification=n["source"].get("verification"))
        elif r["category"] == "external_activity":
            r.update(claim=n["relationship"]["claimed_by_external_source"], maintainer_overlap=n["relationship"]["maintainer_overlap"], source=n["source"], attribution=n["attribution"])
        elif r["category"] == "remora_concept":
            r.update(classification=n["classification"], claim=n["distinguishing_contribution"], first_recorded=n["first_recorded"])
        if r["id"] == "REUSE-ADC":
            m = observations["byte_matches"][0]
            data = (root / m["local_path"]).read_bytes()
            if digest(data) != m["sha256"] or blob(data) != m["git_blob"]:
                raise ValueError("ADC grant-bound local blob mismatch")
            r["source"]["license_or_terms_as_recorded"] = "MIT (recorded); grant-bound vector equals upstream Git blob pinned at " + m["upstream_revision"]
            r["byte_match"] = m
            r["evidence_paths"].append(OBS)
    status = {x["id"]: x for x in observations["outbound_status"]}
    if set(status) != {x["id"] for x in outbound["records"]}:
        raise ValueError("outbound coverage drift")
    for n in outbound["records"]:
        o = status[n["id"]]
        records.append({"id": n["id"], "category": "outbound_contribution", "title": n["kind"], "claim": n["boundary"]["note"], "relationship": "declared_outbound_submission", "source": {"url": o["url"], "revision": o["merge_commit"], "license_as_recorded": n["declared_target_license"]}, "native_record": n, "latest_observation": o, "evidence_paths": [PROV + "OUTBOUND_CONTRIBUTIONS.yaml", OBS]})
    for n in observations["related_work"]:
        records.append({"id": n["id"], "category": "related_work", "title": n["title"], "claim": n["relationship"], "relationship": "documented_research_reference", "source": {"url": n["url"], "section": n["section"], "revision": None}, "evidence_paths": ["docs/09-related-work.md", OBS]})
    for n in observations["external_attribution"]:
        records.append({"id": n["id"], "category": "external_attribution", "title": n["title"], "claim": n["claim"], "relationship": "external_author_attribution_observed", "source": {"url": n["url"], "revision": "draft-pidlisnyi-aps-06", "published_at": n["published_at"], "sections": n["sections"], "author": n["source_author"]}, "external_observation": n, "evidence_paths": [OBS]})
    for r in records:
        paths = r.pop("evidence_paths")
        pending = r["category"] != "uncertain_relationship"
        r.update(
            claim_id="remora-attribution-v1:" + r["id"],
            claim_evaluated="The described source relationship, not merely the existence of a declaration.",
            declaration_status="recorded_not_independently_verified",
            subject={"repo": REPO, "revision": pin, "paths": r.get("implementation_paths", [])},
            assertion={"by": curated["declared_by"]["github"], "at": as_of, "kind": "AI-assisted producer inventory; maintainer review pending"},
            outcome=OUTCOMES["pending" if pending else "not_applicable"],
            review={"state": "pending" if pending else "not_applicable", "by": None, "at": None, "basis": "No independent relationship adjudication in this inventory."},
            validity={"as_of": as_of, "scope_revision": pin, "independent_timestamp": None},
            scope="Public producer records and bounded observations only; not a finding of exclusive origin, licensing compliance or causal lineage.",
            aggregation={"rule": "material conflict -> disputed; unknown is not pass; no voting or averaging"},
        )
        r.setdefault("not_established", ["independent lineage verification", "priority", "completeness", "license compliance or transfer"])
        if not pending:
            r["reason"] = r.get("reason", "insufficient_evidence")
        r["evidence"] = []
        for i, path in enumerate(paths, 1):
            if path == OBS:
                data = (root / OBS).read_bytes()
                m = {"sha256": digest(data), "git_blob": blob(data), "revision": None, "url": OBS}
            else:
                m = source_manifest[path]
            r["evidence"].append(dict(m, id=f"{r['id']}-E{i}", path=path, as_of=as_of, basis="declared_by_producer", observer="producer_self", carrier="emitted", scope=f"Recorded declaration or bounded observation in {path}; byte integrity is not truth.", ref=m["url"]))
    result = {k:v for k,v in curated.items() if k not in {"records","source_manifest"}}
    result.update(records=records, counts=dict(Counter(r["category"] for r in records)), prior_art_review_count=len(prior["reviews"]), source_manifest=source_manifest)
    validate(result, read_json(root, SCHEMA))
    return result


def validate(inventory, schema):
    jsonschema.Draft202012Validator(schema).validate(inventory)
    records = inventory["records"]
    evidence_ids = [e["id"] for r in records for e in r["evidence"]]
    if len(set(evidence_ids)) != len(evidence_ids):
        raise ValueError("duplicate evidence ID")
    if len({r["id"] for r in records}) != len(records):
        raise ValueError("duplicate record ID")
    if dict(Counter(r["category"] for r in records)) != inventory["counts"]:
        raise ValueError("count mismatch")
    for r in records:
        if r["outcome"] != OUTCOMES[r["review"]["state"]]:
            raise ValueError("outcome/review mismatch")
        if r["outcome"] == "not_assessed" and not r.get("reason"):
            raise ValueError("unknown without reason")
        if r["outcome"] == "relation_supported" and (not r["review"].get("by") or not r["review"].get("at")):
            raise ValueError("accepted relation without reviewer/date")
        if r["outcome"] == "relation_supported" and all(e["observer"] == "producer_self" for e in r["evidence"]):
            raise ValueError("producer-only evidence cannot establish broader relationship")
        if r.get("material_conflict") and r["outcome"] != "disputed":
            raise ValueError("unresolved material conflict")
        for e in r["evidence"]:
            if e["revision"] and e["revision"] != inventory["scope"]["revision"]:
                raise ValueError("evidence revision mismatch")
            if e["observer"] == "producer_self" and e["basis"] == "third_party_recheck":
                raise ValueError("self-report misrepresented as independent")
        if r["validity"]["scope_revision"] != inventory["scope"]["revision"] or r["subject"]["revision"] != inventory["scope"]["revision"]:
            raise ValueError("subject or validity revision mismatch")
        if r.get("byte_match", {}).get("maintainer_overlap") and any(e["basis"] == "third_party_recheck" for e in r["evidence"]):
            raise ValueError("same-maintainer match presented as independent")
    return inventory


def cell(x):
    return str(x or "").replace("|", "&#124;").replace("\n", " ").replace("<", "&lt;").replace(">", "&gt;")


def markdown(inv, json_data):
    lines = ["# REMORA attribution inventory v1.1", "",
        "**Self-declared public review draft.** Generated from the native registers and reviewed declaration inputs; not a ratified NOSAI standard, independent certification or legal conclusion.", "",
        f"Native source snapshot: [{inv['scope']['revision']}]({REPO}/commit/{inv['scope']['revision']}). As of {inv['as_of']}. Private Vault data excluded.",
        f"Previous public draft: [immutable version]({inv['previous_inventory_url']}); SHA-256 {inv['previous_inventory_sha256']}.",
        f"Machine-readable JSON: [inventory](REMORA-ATTRIBUTION-INVENTORY-v1.json), SHA-256 `{digest(json_data)}`.",
        "AEM draft credit: Xinghua Zhao (UIBC). APS inventory credit: Tymofii Pidlisnyi; NOSAI Discussion #14 and Community PR #15 are proposals, not decisions.", "",
        "## Coverage", "", "| Category | Records |", "|---|---:|"]
    lines += [f"| {cell(k)} | {v} |" for k,v in sorted(inv["counts"].items())]
    lines += ["", f"Total: {len(inv['records'])}; overlapping records are not unique contributions. Prior-art reviews: {inv['prior_art_review_count']}. The source snapshot code register covers 4,093 files, of which 98 have explicit concept links; this is integrity coverage, not attribution coverage.", "",
        "**Evidence semantics:** producer declarations are candidates pending relationship review; unknown is not a pass. Evidence integrity, relation assessment, license and time are separate. An external author's credit is not independent verification of implementation. A signature or timestamp cannot prove claim truth.", ""]
    for cat in sorted(inv["counts"]):
        lines += [f"## {cat.replace('_',' ').title()}", "", "| Record | Relation / declaration | Outcome | Source |", "|---|---|---|---|"]
        for r in inv["records"]:
            if r["category"] != cat:
                continue
            e = r["evidence"][0]
            src = r["source"]
            url = src.get("url") or src.get("locator")
            source_link = f"[source]({url})" if isinstance(url,str) and url.startswith("https://") else "source in JSON"
            lines.append(f"| {cell(r['id']+' — '+r['title'])} | {cell(r['claim'])} | {r['outcome']} | {source_link}; [record]({e['url'] if e['revision'] else 'attribution/observations-v1.json'}) |")
        lines.append("")
    lines += ["## Verification and publication", "", "Run `python scripts/build_attribution_inventory.py --check`. The generator checks pinned native bytes and semantic constraints, and compares regenerated outputs byte-for-byte. Review and re-pin changed native inputs rather than silently upgrading claims.", "See [manifest](attribution/manifest-v1.json), [schema](attribution/inventory-v1.schema.json), and [publication procedure](attribution/README.md). A new attestation or external timestamp is valid only when actually verified; existing archives do not timestamp this inventory.", ""]
    return "\n".join(lines).encode()


def outputs(root=ROOT, snapshot_dir=None):
    inv = build(root, snapshot_dir)
    j = render(inv).encode()
    md = markdown(inv, j)
    content = {STEM+".json":j, STEM+".md":md}
    manifest = {"schema_version":"remora-attribution-manifest-v1","version":inv["version"],"source_revision":inv["scope"]["revision"],"previous_inventory_sha256":inv["previous_inventory_sha256"],"files":{p:{"sha256":digest(b),"size":len(b)} for p,b in sorted(content.items())},"establishes":"digest binding only; no claim of signer, time, independent review or priority"}
    for path in (INPUT, OBS, SCHEMA, "scripts/build_attribution_inventory.py", "scripts/run_attribution_controls.py", PROV+"attribution/README.md", ".github/workflows/attribution-assurance.yml"):
        b=(root/path).read_bytes()
        manifest["files"][path]={"sha256":digest(b),"size":len(b)}
    content[MANIFEST]=render(manifest).encode()
    return content


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check",action="store_true")
    mode.add_argument("--write",action="store_true")
    args=parser.parse_args()
    for path,b in outputs().items():
        dst=ROOT/path
        if args.write:
            dst.write_bytes(b)
        elif not dst.exists() or dst.read_bytes()!=b:
            raise SystemExit(f"stale generated artifact: {path}")
    print("PASS: attribution inventory, evidence semantics and generated outputs")
    moved = live_drift()
    if moved:
        print("NOTE: registers changed since the pinned revision; this dated view does not cover: " + ", ".join(moved))


if __name__=="__main__":
    main()
