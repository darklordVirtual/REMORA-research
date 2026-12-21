# Attribution inventory: reproduction and publication

This is a public producer-declared projection, not a NOSAI standard or an independent audit. Version 1.2 is the current published review draft ([Zenodo DOI 10.5281/zenodo.25312764](https://doi.org/10.5281/zenodo.25312764); [archived Git revision `cbc32495`](https://github.com/darklordVirtual/REMORA-research/tree/cbc32495874c86334bb1bb8f9754021a8ee6d4b7)). Version 1.1 remains the historical published snapshot (commit `6c9ec726`, [Zenodo DOI 10.5281/zenodo.25253833](https://doi.org/10.5281/zenodo.25253833)). Neither archive is edited.

## What changed in 1.2

An external reviewer (XR-0001, `@eddyflores100-lang`, NOSAI Discussion #14) spot-checked two v1.1 records. One citation was supported. PA-SRC-003 could not be checked, because its source revision was null. The same gap held for 165 of 192 records. Version 1.2 answers the review in three files:

- `external-reviews-v1.json` records each review as the reviewer scoped it, with per-record findings on three separate axes: signature validity, source correspondence and claim support, each one of supported, contradicted, insufficient_evidence or not_evaluated. The producer response sits beside the finding and does not change it. A finding applies to the version reviewed.
- `source-resolution-v1.json` gives every record a revision or a typed `revision_status` with its basis. A revision for a source not recorded at use is marked as an upper or lower bound, never as an observation. Corrections name the exact value they replace; the native registers are unchanged.
- The generator rejects a null revision without a status, a short commit, an unpinned branch or unversioned arXiv locator presented as fixed, a locator commit that disagrees with the record, claim support the producer asserted for itself, and a supported finding without its scope. Controls AT-017 to AT-026 exercise each rule.

Every revision also states when it became known (`evidence_time`): recorded by REMORA in its own records, the inventory's own scope pin, or established later by a producer lookup with its date. A later lookup narrows a source but does not show which revision was consulted when it was used. The build searches REMORA's tree at the native pin and the v1.1 inputs, and rejects a later finding presented as recorded at use (controls AT-027 and AT-028).

The archived v1.2 README was frozen before deposit and still describes publication and attestation as pending. Use the [archived manifest](https://github.com/darklordVirtual/REMORA-research/blob/cbc32495874c86334bb1bb8f9754021a8ee6d4b7/provenance/attribution/manifest-v1.json) for the deposited snapshot, not the manifest on this development branch. Publication and build provenance do not establish independent review of the inventory as a whole; individual findings retain their recorded scopes. Original material remains under its applicable license; third-party licenses are separate.

## Reproduction

Run from a full Git checkout with the existing federation hash-locked Python dependencies:

    python scripts/build_attribution_inventory.py --write
    python scripts/build_attribution_inventory.py --check
    python scripts/run_attribution_controls.py --out /tmp/attribution-controls.json

The native source snapshot is checked byte-for-byte (SHA-256 and Git blob ID). The generator reads the prior-art, research shelf, concept, external-adoption and outbound registers; reviewed supplemental observations hold explicit related-work references, the APS -06 attribution and newer outbound status without rewriting historical observations. Bibliographic entries without an exact source remain unpinned; the list is not exhaustive. The curated input preserves claim-level wording and the source map. Every native input is read from Git at the pinned revision, so later reviewed edits to the registers do not break this dated view; `--check` lists the registers that have moved since the pin. Describing the newer state needs a reviewed new source pin and updated input; do not refresh hashes to conceal a change. Markdown is generated exclusively from the JSON.

The public synthetic control profile emits JSON for MGAV/ADC ingestion. It is a standalone attribution control suite: no private MGAV holdout, adapter enrollment or external framework run is represented. The signature boolean in synthetic receipts models a verified prerequisite; the suite does not verify real cryptographic signatures.

## Release and verification

1. Review the source and semantic checks and require green CI; retain the previous version by immutable commit.
2. Verify the artifact manifest against exact files; a GitHub/Sigstore build-provenance attestation identifies the producing workflow and commit, not the truth or completeness of the inventory.
3. On the trusted branch, find the workflow's signed manifest and verify with `gh attestation verify manifest-v1.json --repo darklordVirtual/REMORA-research`. The transparency-log integrated time is evidence for that attestation; it is not a Bitcoin timestamp or original publication time.
4. Independently run `ots stamp provenance/attribution/manifest-v1.json` on a connected trusted host, preserve the .ots receipt, then `ots upgrade` and `ots verify` against a Bitcoin node after confirmation. Pending calendar receipt is not confirmed Bitcoin evidence. Do not claim a proof until verified.
5. Supply the immutable inventory URL, manifest digest, status and evidence limitations in NOSAI Community PR #15 / Discussion #14. Publish a version-specific Zenodo deposit only with authorized credentials, verified bytes, explicit applicable licenses, and record its returned DOI; existing archive DOIs do not cover this inventory.

The signature policy for Git commits remains unchanged; activating enforcement requires signed commits, the approved signing identity and branch protection. Do not treat an unsigned connector commit or workflow attestation as a signed Git commit. Research-key signing is separate and uses the existing configured research key only.
