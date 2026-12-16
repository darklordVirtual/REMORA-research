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
from build_attribution_inventory import ROOT, STEM, SCHEMA, validate, digest, blob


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
