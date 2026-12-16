# Research DNA

Research DNA is an evidence profile over existing provenance records, not a claim of ownership or a hidden executable watermark.

## Evidence profile

For each release preserve the full Git commit, existing code-register digest, concept manifest digest, structural fingerprint snapshot digest, applicable license and third-party source records. Link existing PROV identifiers rather than creating duplicate claims. Record the method version and coverage. Exclude third-party material from claims of original authorship; preserve its notices.

Sign the canonical manifest with the release signing infrastructure and independently timestamp its digest. Record verification results separately from signature presence. Publish only public evidence; keep private reference vectors and their salts in the authorized Vault. A commitment to private evidence does not establish its contents until independently opened and checked.

## Behavioral evidence

Link existing public conformance suites by revision and digest. Private MGAV reference sets may support later controlled comparisons; shared behavior alone does not establish derivation. Do not introduce artificial defects, covert telemetry, hidden execution paths or changes to governance decisions for watermarking.

## Commercial distributions

If commercial distribution is authorized, use a disclosed, signed distribution manifest with an opaque distribution identifier outside executable logic. Keep customer mappings access-controlled. Do not embed customer personal data or tracking callbacks. This is optional and requires a separate release review.

## Review

Use the same evidence standards for REMORA and external projects. Distinguish exact identity, structural similarity, behavioral overlap, documented reuse, permission and attribution. Never infer infringement or authorship from a match alone.

Implementation status: this profile defines requirements; release signing, independent timestamps, private commitments and automated verification must be demonstrated before claiming operational coverage. See legal/PROVENANCE_SENTINEL.md and legal/ATTRIBUTION_REVIEW.md.
