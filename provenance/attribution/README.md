# Attribution inventory v1.1: reproduction and publication

This is a public producer-declared projection, not a NOSAI standard or an independent audit. The immutable prior draft is linked from the generated inventory. Original material remains under its applicable license; third-party licenses are separate.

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
