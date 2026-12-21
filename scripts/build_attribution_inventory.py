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
import sys
from datetime import datetime, timezone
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
RESOLUTION = PROV + "attribution/source-resolution-v1.json"
REVIEWS = PROV + "attribution/external-reviews-v1.json"
REPO = "https://github.com/darklordVirtual/REMORA-research"
SHA40 = re.compile(r"^[0-9a-f]{40}$")
# Statuses that may leave source.revision null. Every other status names a revision.
NULL_OK = {"bibliographic_citation", "not_recorded_at_use", "mutable_discussion", "not_applicable", "not_verifiable"}
REVISION_STATUSES = NULL_OK | {"pinned_commit", "pinned_version", "immutable_identifier", "dated_retrieval"}
SOURCE_FIELDS = {"url", "section", "license_or_terms_as_recorded"}
RECORD_PATHSPECS = ("*.md", "*.yaml", "*.yml", "*.cff", "*.tex", "*.bib", "data/*/manifest.json",
                    "integrations/*/upstream-lock.json", "artifacts/interop/*.json")
EVIDENCE_TIMES = {"recorded_by_remora", "inventory_scope_pin", "established_later"}
FOUR_OUTCOMES = {"supported", "contradicted", "insufficient_evidence", "not_evaluated"}
STATUS_REASON = {
    "not_recorded_at_use": "source_revision_not_recorded",
    "mutable_discussion": "source_mutable",
    "not_verifiable": "source_existence_unverified",
    "dated_retrieval": "source_version_by_date_only",
}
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


def artifact_status(root, path, pin, expected_sha256):
    """Classify one declared artifact at the pinned revision.

    'verified' and 'mismatch' compare SHA-256 over the bytes in the pinned tree.
    'untracked': the pinned tree does not contain the path and the checked-out ignore
    rules exclude it, so it is local build output that nobody can check from the
    repository. 'missing': not in the pinned tree and not ignored. 'pin_unavailable':
    the pinned commit itself is not in this clone (a shallow or partial checkout),
    so nothing about the path can be said; fetch the history and run again.
    Only 'verified' passes; 'untracked' and 'pin_unavailable' mean cannot check,
    not wrong, and are kept apart from 'mismatch' and 'missing'."""
    have_pin = subprocess.run(["git", "cat-file", "-e", f"{pin}^{{commit}}"], cwd=root,
                              capture_output=True, check=False)
    if have_pin.returncode != 0:
        return "pin_unavailable"
    got = subprocess.run(["git", "cat-file", "blob", f"{pin}:{path}"], cwd=root, capture_output=True, check=False)
    if got.returncode == 0:
        return "verified" if digest(got.stdout) == expected_sha256 else "mismatch"
    ignored = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=root, capture_output=True, check=False)
    return "untracked" if ignored.returncode == 0 else "missing"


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
        got = subprocess.run(["git", "show", f"{pin}:{path}"], cwd=root, capture_output=True, check=False)
        if got.returncode:
            raise ValueError(f"native source {artifact_status(root, path, pin, expected['sha256'])} at {pin}: {path}; "
                             "an input the pinned tree does not contain cannot be verified")
        data = got.stdout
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


def _locator(source):
    return " ".join(str(source.get(k) or "") for k in ("url", "locator"))


def check_source(record):
    """A source names its revision, or says in a typed status why it cannot.

    An unpinned mutable locator (a branch, an unversioned arXiv ID, a web page)
    never passes as pinned, and a revision in the locator must agree with the
    recorded one. Raises ValueError; returns None.
    """
    rid, src = record["id"], record["source"]
    status, rev = src.get("revision_status"), src.get("revision")
    if status not in REVISION_STATUSES:
        raise ValueError(f"{rid}: source revision_status missing or unknown")
    if not (src.get("revision_resolution") or {}).get("basis"):
        raise ValueError(f"{rid}: source revision without basis")
    if rev is None and status not in NULL_OK:
        raise ValueError(f"{rid}: {status} requires a revision")
    if status == "pinned_commit" and not (isinstance(rev, str) and SHA40.match(rev)):
        raise ValueError(f"{rid}: pinned_commit requires a full 40-character commit")
    res = src["revision_resolution"]
    if status == "dated_retrieval" and not res.get("use_date"):
        raise ValueError(f"{rid}: dated_retrieval requires use_date")
    if status == "not_recorded_at_use" and rev is not None and res.get("bound") not in {"upper", "lower"}:
        raise ValueError(f"{rid}: a revision for a source not recorded at use must be marked as a bound")
    loc = _locator(src)
    in_url = set(re.findall(r"/(?:blob|tree|commit)/([0-9a-f]{40})(?:/|$|\b)", loc))
    if in_url and status == "pinned_commit" and rev not in in_url:
        raise ValueError(f"{rid}: locator commit disagrees with recorded revision")
    m = re.search(r"arxiv\.org/abs/(\d{4}\.\d{4,5})(v\d+)?", loc)
    if m and m.group(2) and rev != f"arXiv:{m.group(1)}{m.group(2)}":
        raise ValueError(f"{rid}: arXiv version in locator disagrees with recorded revision")
    if m and not m.group(2) and status in {"pinned_version", "immutable_identifier"} and not str(rev).startswith(f"arXiv:{m.group(1)}v"):
        raise ValueError(f"{rid}: unversioned arXiv locator presented as pinned")
    mutable_github = re.search(r"github\.com/[^/\s]+/[^/\s)]+(?:/(?:blob|tree)/(?![0-9a-f]{40})[^/\s]+)?/?(?:[\s)#]|$)", loc + " ")
    if mutable_github and not in_url and status in {"immutable_identifier", "pinned_version", "bibliographic_citation"}:
        raise ValueError(f"{rid}: mutable repository locator presented as fixed")


def _needle(rev, res):
    if res.get("recorded_as"):
        return res["recorded_as"]
    return rev.split(":", 1)[1] if rev.split(":", 1)[0] in {"arXiv", "doi", "isbn", "acl"} else rev


def commit_exists(root, revision):
    return subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}"],
                          cwd=root, capture_output=True, check=False).returncode == 0


def revision_time_status(root, revision, not_after_epoch):
    """Whether a cited revision existed when a statement about it was made.

    Returns 'unknown_revision' when root holds no such commit, 'revision_after_statement'
    when the commit's committer time is later than not_after_epoch, otherwise 'ok'. A
    committer time is a claim made inside the repository, not independent evidence: this
    catches order errors, it does not date anything."""
    if not commit_exists(root, revision):
        return "unknown_revision"
    t = int(subprocess.check_output(["git", "show", "-s", "--format=%ct", revision], cwd=root, text=True).strip())
    return "revision_after_statement" if t > not_after_epoch else "ok"


def check_revision_order(root, records, as_of):
    """Every REMORA revision the inventory cites must exist and predate the assertion day (UTC)."""
    end = int(datetime.strptime(as_of, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()) + 86399
    seen = {}
    for r in records:
        revs = [r["subject"]["revision"]] + [e["revision"] for e in r["evidence"] if e.get("revision") and e["url"].startswith(REPO)]
        for rev in revs:
            if rev not in seen:
                seen[rev] = revision_time_status(root, rev, end)
            if seen[rev] != "ok":
                raise ValueError(f"{r['id']}: cited revision {rev}: {seen[rev]} (asserted {as_of})")


def recorded_strings(root, pin, previous, needles, snapshot_dir=None):
    """Which needles REMORA itself had written down: in its tree at the native
    pin, or in the v1.1 attribution inputs at the previous inventory revision.
    Generated inventory files are excluded so the inventory cannot vouch for itself."""
    needles = sorted(set(n for n in needles if n))
    if not needles:
        return set()
    found = set()
    if snapshot_dir is not None:
        for f in snapshot_dir.rglob("*"):
            if f.is_file() and "REMORA-ATTRIBUTION-INVENTORY" not in f.name:
                text = f.read_text(encoding="utf-8", errors="ignore")
                found |= {n for n in needles if n in text}
        return found
    for rev in (pin, previous):
        if not commit_exists(root, rev):
            raise ValueError(f"unknown revision {rev}: git grep would report it as an absence")
    pattern = "\n".join(needles) + "\n"
    # Text records only: registers, docs, manifests and lock files. Result and
    # dataset payloads are large and never carry source revisions.
    out = subprocess.run(["git", "grep", "-h", "-o", "-F", "-f", "-", pin, "--", *RECORD_PATHSPECS,
                          ":!" + STEM + ".json", ":!" + STEM + ".md", ":!" + PROV + "attribution/"],
                         cwd=root, input=pattern, capture_output=True, text=True).stdout
    found |= {line.split(":", 1)[1] if line.startswith(pin + ":") else line for line in out.splitlines()}
    for path in (INPUT, OBS):
        text = subprocess.run(["git", "show", f"{previous}:{path}"], cwd=root, capture_output=True, text=True).stdout
        found |= {n for n in needles if n in text}
    return found


def check_evidence_time(records, pin, found):
    """A revision says when it became known. A later lookup is never presented
    as something REMORA recorded when it used the source (XR-0001 thread,
    discussioncomment-20437447: a correction cannot establish what was observed
    at the time)."""
    for r in records:
        src = r["source"]
        rev, res = src.get("revision"), src.get("revision_resolution") or {}
        if rev is None:
            continue
        et = res.get("evidence_time")
        if et not in EVIDENCE_TIMES:
            raise ValueError(f"{r['id']}: revision without evidence_time")
        if et == "inventory_scope_pin" and rev != pin:
            raise ValueError(f"{r['id']}: inventory_scope_pin must equal the native source revision")
        if et == "established_later" and not res.get("established_on"):
            raise ValueError(f"{r['id']}: established_later requires established_on")
        if et == "recorded_by_remora" and _needle(rev, res) not in found:
            raise ValueError(f"{r['id']}: revision presented as recorded by REMORA but not found in its records")


def apply_corrections(records, corrections):
    by_id = {r["id"]: r for r in records}
    for c in corrections:
        r = by_id.get(c["record"])
        if r is None:
            raise ValueError(f"correction for unknown record {c['record']}")
        if c["field"].startswith("source."):
            holder, key = r["source"], c["field"][len("source."):]
        else:
            holder, key = (r["source"], c["field"]) if c["field"] in SOURCE_FIELDS else (r, c["field"])
        if holder.get(key) != c["from"]:
            raise ValueError(f"{c['record']}: correction 'from' does not match the recorded {c['field']}")
        holder[key] = c["to"]
        r.setdefault("corrections", []).append({k: c[k] for k in ("field", "from", "to", "basis") } | ({"prompted_by": c["prompted_by"]} if c.get("prompted_by") else {}))
        if c["field"] == "claim":
            r.setdefault("native_claim", c["from"])


def resolve_sources(records, sources):
    ids = {r["id"] for r in records}
    if set(sources) != ids:
        raise ValueError("source resolution coverage drift: " + ", ".join(sorted(set(sources) ^ ids)))
    for r in records:
        entry = dict(sources[r["id"]])
        src = r["source"] = dict(r.get("source") or {})
        recorded = src.get("revision") or src.get("commit")
        if recorded and recorded != entry["revision"]:
            raise ValueError(f"{r['id']}: resolution disagrees with the revision recorded in the source")
        if not recorded and entry["revision"]:
            r["source_revision_added_since_previous"] = True
        src["revision"] = entry.pop("revision")
        src["revision_status"] = entry.pop("revision_status")
        src["revision_resolution"] = entry
        check_source(r)


def attach_reviews(records, reviews, previous_sha256, review_bytes):
    by_id = {r["id"]: r for r in records}
    for xr in reviews["reviews"]:
        if xr["reviewer"].get("maintainer_overlap") is not False:
            raise ValueError(f"{xr['id']}: a review needs a reviewer with no maintainer overlap")
        if xr["reviewed_artifact"]["sha256"] != previous_sha256:
            raise ValueError(f"{xr['id']}: reviewed artifact is not the previous inventory")
        for f in xr["findings"]:
            r = by_id.get(f["record"])
            if r is None:
                raise ValueError(f"{xr['id']}: finding for unknown record {f['record']}")
            axes = {k: f[k] for k in ("signature_validity", "source_correspondence", "claim_support")}
            if not set(axes.values()) <= FOUR_OUTCOMES:
                raise ValueError(f"{xr['id']}: finding outside the four-outcome vocabulary")
            if f["claim_support"] != "insufficient_evidence" and f.get("treated_as_contradiction"):
                raise ValueError(f"{xr['id']}: contradiction flag on a non-insufficient finding")
            if r.get("claim_in_previous_inventory_sha256") is None:
                raise ValueError(f"{xr['id']}: reviewed record not in the previous inventory")
            r.setdefault("external_reviews", []).append({"reviewed_claim_sha256": r["claim_in_previous_inventory_sha256"],
                "review": xr["id"], "reviewer": xr["reviewer"]["github"], "date": xr["date"], "venue": xr["venue"],
                "reviewed_version": xr["reviewed_artifact"]["version"], "scope": xr["scope"], **axes,
                "supported_scope": f.get("supported_scope"), "not_established": f.get("not_established", []),
                "reason_codes": f.get("reason_codes", []),
                "re_review": xr["producer_response"]["re_review"]})
            r["evidence"].append({"id": f"{r['id']}-XR{xr['id'][3:]}", "path": REVIEWS, "url": xr["venue"], "ref": xr["venue"],
                "revision": None, "as_of": xr["date"], "basis": "third_party_recheck", "observer": "reviewer",
                "carrier": "referenced", "scope": f"{xr['scope']}, on inventory v{xr['reviewed_artifact']['version']}; recorded as the reviewer scoped it",
                "sha256": digest(review_bytes), "git_blob": blob(review_bytes)})


def _sha(text):
    return digest(str(text).encode("utf-8"))


CLAIM_BINDING_FIELDS = ("claim_id", "claim", "source")


def record_digest(record, exclude=()):
    """SHA-256 over the RFC 8785 bytes of record without the members named in exclude.

    claim_sha256 hashes the claim text only, so it identifies a wording and does not bind
    the source revision. A digest over the canonical record binds every remaining member."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from remora.interop import jcs
    return digest(jcs.canonicalise({k: v for k, v in record.items() if k not in exclude}))


def claim_binding_sha256(record):
    """Digest of the claim, its identifier and its source (revision included)."""
    return record_digest({k: record[k] for k in CLAIM_BINDING_FIELDS if k in record})


def _review_applies(record, reviewed_claim_sha256):
    """A review applies to the current claim only if both the wording and the source are
    unchanged since the reviewed version. Reviews are of the previous inventory, so a source
    revision added since then is a change the reviewer did not see."""
    return reviewed_claim_sha256 == record["claim_sha256"] and not record.get("source_revision_added_since_previous")


def assessment(record):
    """The reviewer's finding, unchanged. Producer reasons go to producer_response,
    never into an assessment credited to someone else (Xinghua, comment 20438253)."""
    src = record["source"]
    mine = []
    if STATUS_REASON.get(src["revision_status"]):
        mine.append(STATUS_REASON[src["revision_status"]])
    res = src["revision_resolution"]
    if res.get("reference_complete") is False:
        mine.append("reference_incomplete")
    if res.get("partial"):
        mine.append("source_pin_partial")
    if res.get("evidence_time") == "established_later":
        mine.append("revision_established_later")
    a = {"signature_validity": "not_evaluated", "source_correspondence": "not_evaluated", "claim_support": "not_evaluated",
         "assessed_by": None, "reason_codes": [], "note": "No independent assessment of this record."}
    xr = record.get("external_reviews") or []
    if xr:
        last = xr[-1]
        a = {k: last[k] for k in ("signature_validity", "source_correspondence", "claim_support", "supported_scope", "not_established")}
        a.update(assessed_by=f"{last['reviewer']} ({last['review']}, on v{last['reviewed_version']})", reason_codes=list(last["reason_codes"]),
                 assessed_claim_sha256=last["reviewed_claim_sha256"],
                 applies_to_current_claim=_review_applies(record, last["reviewed_claim_sha256"]),
                 note="The reviewer's finding as recorded; producer reasons and later changes are in producer_response.")
    resp = {"by": "producer", "reason_codes": sorted(set(mine)),
            "note": "Producer-declared limits of this record; not part of any external finding."}
    if xr:
        resp["changed_since_review"] = record["claim_sha256"] != xr[-1]["reviewed_claim_sha256"] or bool(record.get("source_revision_added_since_previous"))
    return a, resp


def version_claims(records, previous_claims):
    for r in records:
        r["claim_sha256"] = _sha(r["claim"])
        r["claim_binding_sha256"] = claim_binding_sha256(r)
        history = []
        for c in r.get("corrections", []):
            if c["field"] == "claim":
                history.append({"claim_sha256": _sha(c["from"]), "claim": c["from"], "superseded_because": c["basis"]})
        r["claim_version"] = 1 + len(history)
        if history:
            r["supersedes"] = history
        prev = previous_claims.get(r["id"])
        r["claim_in_previous_inventory_sha256"] = _sha(prev) if prev is not None else None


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
    resolution = read_json(root, RESOLUTION)
    apply_corrections(records, resolution["corrections"])
    resolve_sources(records, resolution["sources"])
    previous = re.search(r"/blob/([0-9a-f]{40})/", curated["previous_inventory_url"]).group(1)
    needles = [_needle(r["source"]["revision"], r["source"]["revision_resolution"]) for r in records
               if r["source"]["revision"] and r["source"]["revision_resolution"].get("evidence_time") == "recorded_by_remora"]
    check_evidence_time(records, pin, recorded_strings(root, pin, previous, needles, snapshot_dir))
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
    if snapshot_dir is None:
        check_revision_order(root, records, as_of)
    prev_inv = json.loads(subprocess.check_output(["git", "show", f"{previous}:{STEM}.json"], cwd=root)) if snapshot_dir is None else {"records": []}
    version_claims(records, {r["id"]: r["claim"] for r in prev_inv["records"]})
    attach_reviews(records, read_json(root, REVIEWS), curated["previous_inventory_sha256"], (root / REVIEWS).read_bytes())
    for r in records:
        r["assessment"], r["producer_response"] = assessment(r)
    result = {k:v for k,v in curated.items() if k not in {"records","source_manifest"}}
    result.update(records=records, counts=dict(Counter(r["category"] for r in records)), prior_art_review_count=len(prior["reviews"]), source_manifest=source_manifest,
                  prior_art_review_basis=dict(Counter(rv["reviewer"] for rv in prior["reviews"])),
                  revision_status_counts=dict(Counter(r["source"]["revision_status"] for r in records)),
                  evidence_time_counts=dict(Counter(r["source"]["revision_resolution"].get("evidence_time", "no_revision") for r in records)),
                  corrections_count=len(resolution["corrections"]),
                  external_reviews=[{"id": x["id"], "reviewer": x["reviewer"]["github"], "date": x["date"], "venue": x["venue"], "reviewed_version": x["reviewed_artifact"]["version"], "scope": x["scope"], "records": [f["record"] for f in x["findings"]], "re_review": x["producer_response"]["re_review"]} for x in read_json(root, REVIEWS)["reviews"]])
    if any("pending" not in k for k in result["prior_art_review_basis"]):
        raise ValueError("prior-art review basis changed; update the disclosure wording before regenerating")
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
        check_source(r)
        res = r["source"]["revision_resolution"]
        if r["source"]["revision"] is not None:
            if res.get("evidence_time") not in EVIDENCE_TIMES:
                raise ValueError(f"{r['id']}: revision without evidence_time")
            if res["evidence_time"] == "established_later" and not res.get("established_on"):
                raise ValueError(f"{r['id']}: established_later requires established_on")
            if res["evidence_time"] == "inventory_scope_pin" and r["source"]["revision"] != inventory["scope"]["revision"]:
                raise ValueError(f"{r['id']}: inventory_scope_pin must equal the native source revision")
        a = r["assessment"]
        if not {a["signature_validity"], a["source_correspondence"], a["claim_support"]} <= FOUR_OUTCOMES:
            raise ValueError(f"{r['id']}: assessment outside the four-outcome vocabulary")
        reviewers = [e for e in r["evidence"] if e["observer"] == "reviewer"]
        if a["assessed_by"] is None and a["claim_support"] != "not_evaluated":
            raise ValueError(f"{r['id']}: claim support asserted without a reviewer")
        if r.get("claim_binding_sha256") != claim_binding_sha256(r):
            raise ValueError(f"{r['id']}: claim binding hash does not match the claim and its source")
        if r["claim_sha256"] != _sha(r["claim"]) or r["claim_version"] != 1 + len(r.get("supersedes", [])):
            raise ValueError(f"{r['id']}: claim hash or version does not match the claim")
        xr = r.get("external_reviews") or []
        if a["assessed_by"] is not None:
            if not xr or sorted(a["reason_codes"]) != sorted(xr[-1]["reason_codes"]):
                raise ValueError(f"{r['id']}: assessment carries reasons the reviewer did not give")
            if a.get("assessed_claim_sha256") not in {r["claim_sha256"], *(h["claim_sha256"] for h in r.get("supersedes", []))}:
                raise ValueError(f"{r['id']}: assessed claim is not in this record's claim history")
            if a.get("applies_to_current_claim") is not _review_applies(r, a["assessed_claim_sha256"]):
                raise ValueError(f"{r['id']}: applies_to_current_claim disagrees with the claim hashes and source")
        elif a["reason_codes"]:
            raise ValueError(f"{r['id']}: reason codes without an assessor belong in producer_response")
        if a["claim_support"] == "supported" and not a.get("supported_scope"):
            raise ValueError(f"{r['id']}: supported claim without the scope the reviewer supported")
        if a["assessed_by"] is not None and not reviewers:
            raise ValueError(f"{r['id']}: assessment attributed to a reviewer without reviewer evidence")
        if r["validity"]["scope_revision"] != inventory["scope"]["revision"] or r["subject"]["revision"] != inventory["scope"]["revision"]:
            raise ValueError("subject or validity revision mismatch")
        if r.get("byte_match", {}).get("maintainer_overlap") and any(e["basis"] == "third_party_recheck" for e in r["evidence"]):
            raise ValueError("same-maintainer match presented as independent")
    return inventory


def cell(x):
    return str(x or "").replace("|", "&#124;").replace("\n", " ").replace("<", "&lt;").replace(">", "&gt;")


def markdown(inv, json_data):
    v = inv["version"]
    lines = [f"# REMORA attribution inventory v{v}", "",
        f"**{inv['status'][0].upper() + inv['status'][1:]}.** Generated from the native registers and reviewed declaration inputs; not a ratified NOSAI standard, independent certification or legal conclusion.", "",
        f"Native source snapshot: [{inv['scope']['revision']}]({REPO}/commit/{inv['scope']['revision']}). As of {inv['as_of']}. Private Vault data excluded.",
        f"Previous public draft: [immutable version]({inv['previous_inventory_url']}); SHA-256 {inv['previous_inventory_sha256']}.",
        f"Machine-readable JSON: [inventory](REMORA-ATTRIBUTION-INVENTORY-v1.json), SHA-256 `{digest(json_data)}`.",
        "AEM draft credit: Xinghua Zhao (UIBC). APS inventory credit: Tymofii Pidlisnyi; NOSAI Discussion #14 and Community PR #15 are proposals, not decisions.", ""]
    if inv.get("changes"):
        lines += [f"## Changes in v{v}", ""] + [f"- {cell(c)}" for c in inv["changes"]] + [""]
    lines += ["## External reviews", "",
        "Recorded as each reviewer scoped the review. A finding applies to the version reviewed; changes made in response do not alter it.", "",
        "| Review | Reviewer | Date | Reviewed | Scope | Records | Re-review |", "|---|---|---|---|---|---|---|"]
    lines += [f"| [{x['id']}]({x['venue']}) | @{cell(x['reviewer'])} | {x['date']} | v{x['reviewed_version']} | {cell(x['scope'])} | {', '.join(x['records'])} | {cell(x['re_review'])} |" for x in inv["external_reviews"]]
    lines += ["", "| Record | Signature validity | Source correspondence | Claim support | Reason codes | Supported scope |", "|---|---|---|---|---|---|"]
    for r in inv["records"]:
        for x in r.get("external_reviews", []):
            lines.append(f"| {r['id']} | {x['signature_validity']} | {x['source_correspondence']} | {x['claim_support']} | {cell(', '.join(x['reason_codes']) or '-')} | {cell(x['supported_scope'])} |")
    lines += ["", "## Corrections", "",
        f"{inv['corrections_count']} corrections, each with the recorded value it replaces; the native registers are unchanged and the original wording stays in the JSON.", "",
        "| Record | Field | Was | Now | Basis |", "|---|---|---|---|---|"]
    for r in inv["records"]:
        for c in r.get("corrections", []):
            if c["field"] in {"claim", "title"}:
                lines.append(f"| {r['id']} | {c['field']} | {cell(c['from'])} | {cell(c['to'])} | {cell(c['basis'])} |")
    rest = sum(1 for r in inv["records"] for c in r.get("corrections", []) if c["field"] not in {"claim", "title"})
    lines += ["", f"A further {rest} corrections add missing identifiers or section numbers; they are listed per record in the JSON.", "",
        "## Source revisions", "",
        "Every source carries a revision or a typed reason why it has none. A revision for a source not recorded at use is a bound, never an observation. An unpinned mutable locator fails the build.", "",
        "| Revision status | Records |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in sorted(inv["revision_status_counts"].items())]
    lines += ["", "When each revision became known. A revision found by a later lookup narrows the source; it does not show which revision was consulted when the source was used, and the build rejects presenting it as recorded at use.", "",
        "| Evidence time | Records |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in sorted(inv["evidence_time_counts"].items())]
    lines += ["", "## Coverage", "", "| Category | Records |", "|---|---:|"]
    lines += [f"| {cell(k)} | {n} |" for k,n in sorted(inv["counts"].items())]
    lines += ["", f"Total: {len(inv['records'])}; overlapping records are not unique contributions. Prior-art reviews: {inv['prior_art_review_count']}. All are AI-assisted and directed by the maintainer, and none has had its human review yet. The concept classifications rest on them. Reviewer basis: {'; '.join(f'{n} by {k.split(chr(44), 1)[0]}' for k, n in sorted(inv['prior_art_review_basis'].items()))}. The source snapshot code register covers 4,093 files, of which 98 have explicit concept links; this is integrity coverage, not attribution coverage.", "",
        "**Evidence semantics:** producer declarations are candidates pending relationship review; unknown is not a pass. Signature validity, source correspondence and claim support are reported separately (supported, contradicted, insufficient_evidence, not_evaluated); the producer evaluates none of them for itself. An external author's credit is not independent verification of implementation. A signature or timestamp cannot prove claim truth.", ""]
    for cat in sorted(inv["counts"]):
        lines += [f"## {cat.replace('_',' ').title()}", "", "| Record | Relation / declaration | Outcome | Claim support | Revision | Source |", "|---|---|---|---|---|---|"]
        for r in inv["records"]:
            if r["category"] != cat:
                continue
            e = r["evidence"][0]
            src = r["source"]
            url = src.get("url") or src.get("locator")
            source_link = f"[source]({url})" if isinstance(url,str) and url.startswith("https://") else "source in JSON"
            rev = src["revision"] or "-"
            rev = rev[:12] if SHA40.match(rev) else rev
            lines.append(f"| {cell(r['id']+' — '+r['title'])} | {cell(r['claim'])} | {r['outcome']} | {r['assessment']['claim_support'] + (' (scoped: ' + cell(r['assessment']['supported_scope']) + ')' if r['assessment']['claim_support'] == 'supported' else '')} | {src['revision_status']}: `{cell(rev)}`{' (later)' if src['revision_resolution'].get('evidence_time') == 'established_later' else ''} | {source_link}; [record]({e['url'] if e['revision'] else 'attribution/observations-v1.json'}) |")
        lines.append("")
    lines += ["## Verification and publication", "", "Run `python scripts/build_attribution_inventory.py --check`. The generator checks pinned native bytes, source revisions and semantic constraints, and compares regenerated outputs byte-for-byte. Review and re-pin changed native inputs rather than silently upgrading claims.",
        "See [manifest](attribution/manifest-v1.json), [schema](attribution/inventory-v1.schema.json), [source resolution](attribution/source-resolution-v1.json), [external reviews](attribution/external-reviews-v1.json) and [publication procedure](attribution/README.md). A new attestation or external timestamp is valid only when actually verified; existing archives do not timestamp this inventory.", ""]
    return "\n".join(lines).encode()


def outputs(root=ROOT, snapshot_dir=None):
    inv = build(root, snapshot_dir)
    j = render(inv).encode()
    md = markdown(inv, j)
    content = {STEM+".json":j, STEM+".md":md}
    manifest = {"schema_version":"remora-attribution-manifest-v1","version":inv["version"],"source_revision":inv["scope"]["revision"],"previous_inventory_sha256":inv["previous_inventory_sha256"],"files":{p:{"sha256":digest(b),"size":len(b)} for p,b in sorted(content.items())},"establishes":"digest binding only; no claim of signer, time, independent review or priority"}
    for path in (INPUT, OBS, RESOLUTION, REVIEWS, SCHEMA, "scripts/build_attribution_inventory.py", "scripts/run_attribution_controls.py", PROV+"attribution/README.md", ".github/workflows/attribution-assurance.yml"):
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
