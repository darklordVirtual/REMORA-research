#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Public synthetic attribution controls; MGAV adapter input, not a private MGAV run."""
from __future__ import annotations
import argparse
import copy
import json
from pathlib import Path

import jsonschema
import re
from build_attribution_inventory import ROOT, STEM, SCHEMA, validate, digest, blob, check_evidence_time, recorded_strings, _needle


def binding(payload, expected_revision, expected_digest, receipt):
    """A signature's verification is an external prerequisite, never inferred here."""
    return receipt.get("signature_verified") is True and receipt.get("revision") == expected_revision and receipt.get("sha256") == expected_digest == digest(payload)


def run(root=ROOT):
    inventory=json.loads((root/(STEM+".json")).read_text())
    schema=json.loads((root/SCHEMA).read_text())
    validate(inventory,schema)
    cases=[]
    def check(name, fn):
        try:
            result=bool(fn())
        except Exception as exc:
            cases.append({"id":name,"pass":False,"error":type(exc).__name__})
        else:
            cases.append({"id":name,"pass":result})
    def rejected(mutate):
        data=copy.deepcopy(inventory)
        mutate(data)
        try:
            validate(data,schema)
        except (ValueError,jsonschema.ValidationError):
            return True
        return False
    def first(d): return d["records"][0]
    def accept(d): first(d).update(outcome="relation_supported",review={"state":"accepted","by":"synthetic reviewer","at":"2026-12-15","basis":"synthetic"})
    check("AT-001-pending-is-not-supported",lambda:rejected(lambda d:first(d).update(outcome="relation_supported")))
    check("AT-002-self-declaration-not-independent",lambda:rejected(accept))
    check("AT-003-wrong-source-revision",lambda:rejected(lambda d:first(d)["evidence"][0].update(revision="0"*40)))
    check("AT-004-missing-evidence-scope",lambda:rejected(lambda d:first(d)["evidence"][0].pop("scope")))
    check("AT-005-duplicate-id",lambda:rejected(lambda d:d["records"].append(copy.deepcopy(first(d)))))
    check("AT-006-unresolved-conflict",lambda:rejected(lambda d:first(d).update(material_conflict=True)))
    check("AT-007-false-independent-observer",lambda:rejected(lambda d:first(d)["evidence"][0].update(basis="third_party_recheck")))
    check("AT-008-query-failure-not-supported",lambda:rejected(lambda d:first(d).update(outcome="not_assessed",review={"state":"not_applicable","by":None,"at":None,"basis":"query failed"})))
    check("AT-009-wrong-subject-revision",lambda:rejected(lambda d:first(d)["subject"].update(revision="1"*40)))
    check("AT-010-tampered-counts",lambda:rejected(lambda d:d["counts"].update(prior_art_and_comparison=0)))
    payload=b"synthetic public artifact"
    rev="a"*40
    h=digest(payload)
    valid={"signature_verified":True,"revision":rev,"sha256":h}
    check("AT-011-correct-binding",lambda:binding(payload,rev,h,valid))
    check("AT-012-valid-signature-wrong-revision",lambda:not binding(payload,rev,h,dict(valid,revision="b"*40)))
    check("AT-013-valid-signature-wrong-artifact",lambda:not binding(payload+b"changed",rev,h,valid))
    check("AT-014-unverified-signature",lambda:not binding(payload,rev,h,dict(valid,signature_verified=False)))
    check("AT-015-same-maintainer-not-independent",lambda:rejected(lambda d:next(r for r in d["records"] if r["id"]=="REUSE-ADC")["evidence"][0].update(basis="third_party_recheck",observer="reviewer")))
    check("AT-016-byte-change-detected",lambda:blob(payload)!=blob(payload+b"x"))
    # Source revisions (prompted by XR-0001: a null revision left a claim uncheckable)
    def rec(d, rid): return next(r for r in d["records"] if r["id"]==rid)
    def null_without_status(d):
        s=rec(d,"PA-SRC-003")["source"]; s["revision"]=None; s.pop("revision_status")
    check("AT-017-null-revision-without-status",lambda:rejected(null_without_status))
    def unpinned_as_pinned(d):
        s=rec(d,"PA-SRC-003")["source"]; s["revision_status"]="pinned_version"; s["revision"]="main"
    check("AT-018-unpinned-repository-presented-as-fixed",lambda:rejected(unpinned_as_pinned))
    check("AT-019-short-commit-not-a-pin",lambda:rejected(lambda d:rec(d,"REUSE-02")["source"].update(revision="363133a")))
    check("AT-020-locator-commit-disagrees",lambda:rejected(lambda d:rec(d,"PA-SRC-028")["source"].update(revision="c"*40)))
    def bound_as_observation(d):
        rec(d,"PA-SRC-003")["source"]["revision_resolution"].pop("bound")
    check("AT-021-upper-bound-presented-as-observed",lambda:rejected(bound_as_observation))
    def unversioned_arxiv_pinned(d):
        s=rec(d,"RW-001")["source"]; s.update(revision_status="pinned_version",revision="arXiv:2208.02814")
    check("AT-022-unversioned-arxiv-presented-as-pinned",lambda:rejected(unversioned_arxiv_pinned))
    # Assessment axes: no transitive credit, no producer self-assessment
    check("AT-023-self-asserted-claim-support",lambda:rejected(lambda d:rec(d,"PA-SRC-004")["assessment"].update(claim_support="supported",supported_scope="producer says so")))
    check("AT-024-scope-dropped-from-supported-finding",lambda:rejected(lambda d:rec(d,"EXT-APS-06")["assessment"].update(supported_scope=None)))
    check("AT-025-outcome-outside-vocabulary",lambda:rejected(lambda d:rec(d,"PA-SRC-003")["assessment"].update(source_correspondence="probably")))
    def reviewer_evidence_removed(d):
        r=rec(d,"EXT-APS-06"); r["evidence"]=[e for e in r["evidence"] if e["observer"]!="reviewer"]
    check("AT-026-review-attribution-without-reviewer-evidence",lambda:rejected(reviewer_evidence_removed))
    # A later lookup is not what was observed at use (discussioncomment-20437447)
    def later_as_recorded():
        recs=copy.deepcopy(inventory["records"])
        rec(dict(records=recs),"REUSE-07")["source"]["revision_resolution"]["evidence_time"]="recorded_by_remora"
        rows=[r for r in recs if r["source"]["revision"] and r["source"]["revision_resolution"].get("evidence_time")=="recorded_by_remora"]
        needles=[_needle(r["source"]["revision"],r["source"]["revision_resolution"]) for r in rows]
        prev=re.search(r"/blob/([0-9a-f]{40})/",inventory["previous_inventory_url"]).group(1)
        try:
            check_evidence_time(recs,inventory["scope"]["revision"],recorded_strings(root,inventory["scope"]["revision"],prev,needles))
        except ValueError:
            return True
        return False
    check("AT-027-later-lookup-presented-as-recorded-at-use",later_as_recorded)
    check("AT-029-producer-reason-in-reviewer-assessment",lambda:rejected(lambda d:rec(d,"PA-SRC-003")["assessment"]["reason_codes"].append("source_revision_not_recorded")))
    check("AT-030-corrected-claim-without-new-hash",lambda:rejected(lambda d:rec(d,"PA-SRC-003").update(claim="edited after review")))
    check("AT-031-assessment-of-unknown-claim-version",lambda:rejected(lambda d:rec(d,"PA-SRC-003")["assessment"].update(assessed_claim_sha256="0"*64)))
    check("AT-032-unattributed-reason-codes",lambda:rejected(lambda d:rec(d,"PA-SRC-004")["assessment"]["reason_codes"].append("reference_incomplete")))
    check("AT-033-v1-assessment-presented-as-applying-to-v2",lambda:rejected(lambda d:rec(d,"PA-SRC-003")["assessment"].update(applies_to_current_claim=True)))
    check("AT-034-applicability-flag-missing",lambda:rejected(lambda d:rec(d,"EXT-APS-06")["assessment"].pop("applies_to_current_claim")))
    check("AT-028-later-lookup-without-date",lambda:rejected(lambda d:rec(d,"REUSE-07")["source"]["revision_resolution"].pop("established_on")))
    return {"schema_version":"remora-attribution-control-report-v1","profile":"attribution-assurance-public-v1","fixture_kind":"synthetic; signature verification flag is a modeled prerequisite, not a cryptographic signature test","inventory_sha256":digest((root/(STEM+".json")).read_bytes()),"cases":cases,"passed":sum(c["pass"] for c in cases),"total":len(cases),"status":"PASS" if all(c["pass"] for c in cases) else "FAIL"}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    result=run()
    text=json.dumps(result,indent=2,sort_keys=True)+"\n"
    if args.out: args.out.write_text(text,encoding="utf-8")
    print(text,end="")
    raise SystemExit(0 if result["status"]=="PASS" else 1)
