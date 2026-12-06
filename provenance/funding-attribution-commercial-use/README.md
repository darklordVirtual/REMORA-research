# Funding, Attribution & Commercial Use Review

Status: open evidence review; not a finding of misconduct, infringement, inventorship or entitlement to funding.

This register complements [external adoption](../EXTERNAL_ADOPTION.yaml) and [outbound contributions](../OUTBOUND_CONTRIBUTIONS.yaml). It tracks external reuse of REMORA file payloads and reviews attribution, funding and licensing separately. It does not alter existing PROV classifications.

## FACUR-0001 — Probity interoperability distributions

[Machine-readable register](reuse-register.json) records 27 path occurrences across two pinned distributions: eight E7 files (including one Python reference verifier, renamed to `reference_verifier.py.source`), and 19 boundary-reader files. All 27 matched both the original Git blob ID and the text returned by GitHub at the pinned revisions; the 19 boundary entries also match the source-lock Git blob IDs. Four occurrences are LICENSE/NOTICE files; repeated blobs are not distinct works. Independent raw-byte SHA-256 verification remains pending.

Primary evidence: [E7 distribution commit](https://github.com/probityai/agent-evidence-vectors/commit/f182e0bf65c3216712529873e54be48039b57618), [E7 handoff](https://github.com/darklordVirtual/REMORA-research/issues/707#issuecomment-5954893715), [boundary PR](https://github.com/probityai/agent-evidence-vectors/pull/52), and the pinned source lock in the register. The E7 documentation explicitly credits REMORA, retains its licence and NOTICE, and states that the retained producer verifier is not imported or executed. This is evidence of documented collaboration and distribution, not proof of copying into the independent reader.

### Reproduce

Run from the repository root, with internet access:

```sh
python provenance/funding-attribution-commercial-use/verify.py --output /tmp/facur-0001.json
sha256sum /tmp/facur-0001.json
```

The script retrieves raw bytes from full commit pins, recomputes SHA-256 and Git blob SHA-1, compares both payloads, and checks declared hashes. It never runs downstream code or modifies the register. Errors are distinct from mismatches. Archive the output and digest with a dated reviewed commit and independent timestamp if available; this review itself is not independently timestamped. Historical pins are not evidence of current HEAD or package contents. Record releases, wheel hashes, and archive members separately.

### Funding and commercial-use review

| Question | Evidence status |
|---|---|
| Allodial research programme | Public [RFP](https://allodial.org/rfp/) describes fixed-price 12-week engagements, up to USD 50,000 each, implementation and validation deliverables, permissive open-source licensing. |
| Specific award, amount, agreement, contracting party | Not verified from a primary award or agreement; no conclusion about any recipient. |
| Use of REMORA in a funding proposal or funded deliverable | Not established. Obtain a public award announcement, deliverable repository and scope before linking any funding to these files. |
| Commercial use or relicensing | Not established. A package's top-level licence alone does not override a retained file-specific licence. |
| Attribution | Explicit credit in the reviewed downstream E7 documentation. Review references in relevant external publications separately and distinguish direct citation from indirect citation. |

The pinned [REMORA licence](https://github.com/darklordVirtual/REMORA-research/blob/e4fe474f488c3047b346abb01cbfd77ab447ad69/LICENSE) permits non-production copying and redistribution and has an Additional Use Grant for research subject to conditions. Review actual use, applicable version, permissions, and licence notices before asserting any violation. Research funding by itself does not establish commercial deployment or a licence breach.

### Next review steps

1. Run the independent raw-byte verifier against every pin and retain the resulting SHA-256 hashes. Expand to the current repository tree and published distribution archives; enumerate path occurrences and unique blobs separately.
2. Compare downstream implementation files outside explicitly vendored directories. Record exact matches, modified copies, and similarities separately; use diffs and prior history, not similarity alone.
3. Pin publication versions and record direct references, indirect references, and acknowledged contributions. Preserve contrary evidence and chronology.
4. Verify funding and deliverable scope with primary evidence; review licence terms with counsel if actual commercial use is established.
5. Preserve snapshots, corrections, source links, and review dates. Do not infer intent, ownership, misconduct or commercial use from content identity alone.

No private correspondence, application material, or unsupported allegation belongs in this public ledger. New findings require evidence and a review of limitations.
