# Provenance Assessment Context Profile v1

**Status:** REMORA proposal for independent review. It is not a NOSAI standard or an endorsement by any participant.  
**Purpose:** preserve a historical finding and let a separate consumer determine whether it applies to a current claim and context.

## Why

A claim hash identifies exact claim text. It does not bind the evidence considered, evaluation rules, trust assumptions, scope, or validity period. An assessment can remain an authentic historical record while being stale or unassessable for a present decision.

This profile complements REMORA's result claim register and attribution inventory. It does not replace either register, source licenses, signatures, or timestamp proofs.

## Record model

Keep two immutable JSON records for each comparison:

1. **Assessment context:** the exact claim and the evidence, rules, trust assumptions, scope, assessor, finding, and validity window recorded when the assessment was made.
2. **Current context:** the same fields for the claim as it is being considered now. It does not rewrite the old assessment.

Use the schemas under `schemas/provenance/`. Use UTF-8 JSON. `claim.sha256` is SHA-256 over the exact UTF-8 bytes of `claim.text`, without trimming or Unicode normalization; the reference consumer recomputes it. Preserve both input files and record their SHA-256 values for replay.

Evidence items should identify a stable locator, revision, and SHA-256 when known. Use `partial` or `unknown` if completeness or the exact material used cannot be established. A revision bound or discovered later must not be described as the revision observed at use. Pin evaluation rules and trust profiles by immutable revision and digest; otherwise mark them `partial` or `not_recorded`. Record scope and an explicit validity window; use `not_specified` when none was recorded.

Independence is declared metadata, not proof of independence. The reference result identifies input bytes and evaluation time. It does not authenticate the assessor, verify signatures, retrieve evidence, prove reuse, or establish truth or completeness.

## Applicability rule

The consumer reports six dimensions: claim, evidence, evaluation rules, trust assumptions, scope, and validity.

- A dimension is `same` only when both sides have sufficient, comparable, pinned values and they match.
- A dimension is `changed` when both sides are pinned and differ. A claim-hash mismatch is `changed`.
- A dimension is `unknown` when either side is incomplete, unpinned, or absent. Missing data never counts as a match.
- Validity is `valid` only within a recorded window. Expired or not-yet-valid means stale. An unspecified window does not establish continuing validity.
- Overall is `stale` if a dimension changed or validity fails; `current` only when all six dimensions match and validity is valid; otherwise `unknown`.

Keep the historical finding separate from applicability. A stale assessment remains a record of what the assessor concluded at that time. Issue a new assessment linked to the earlier one; do not overwrite it.

## Worked example

The files under `examples/provenance/assessment-context-v1/` encode PA-SRC-003 from NOSAI Discussion #14. The old finding is bound to the exact claim hash and published v1.1 inventory. The original source evidence was incomplete; its method, trust assumptions, and validity window were not recorded. The corrected claim has a different hash. Expected result: **stale for claim identity, unknown for the unpinned dimensions**. This preserves the original finding and does not claim that the review was wrong.

```sh
python scripts/verify_assessment_applicability.py \
  --assessed examples/provenance/assessment-context-v1/assessed.json \
  --current examples/provenance/assessment-context-v1/current.json \
  --as-of 2026-12-16T08:00:00Z
```

`expected.json` records the expected semantic result. The CLI requires an explicit timezone-bearing `--as-of` so a run is replayable; it also emits SHA-256 digests of the exact input files.

## Mapping to existing REMORA records

| REMORA material | Profile field |
|---|---|
| `claim_register_v1.yaml`: `id`, `statement` | `claim.id`, exact `claim.text`, `claim.sha256` |
| Claim artifact paths and artifact manifest | `evidence.artifacts` |
| Evidence level, reproduction instructions, caveats | `evaluation_rules`, `scope`, `notes` |
| Attribution inventory `assessment` and `external_reviews` | `assessor`, `finding`, historical context |
| v1.2 draft `claim_version` / `claim_sha256` | claim-version binding; this profile adds remaining applicability dimensions |

A Git commit, content hash, signature, transparency-log entry, and timestamp establish different things. A hash establishes byte identity when bytes are available; a signature establishes a statement-key relationship; a timestamp can show that bytes existed by a time. None alone establishes derivation, authorship of all components, truth, completeness, or present applicability.

## Candidate shared conformance cases

| Condition | Expected outcome |
|---|---|
| Claim text changes while its ID is reused | Claim `changed`; overall `stale` |
| Evidence set changes | Evidence `changed`; overall `stale` |
| Rules or trust-profile revision changes | That dimension `changed`; overall `stale` |
| Assessment is outside its validity window | `expired` or `not_yet_valid`; overall `stale` |
| Any required dimension is unrecorded | That dimension `unknown`; overall `unknown` unless another dimension already makes it stale |
| All dimensions match and assessment is in its validity window | Overall `current` |

These are proposed shared regression cases, not evidence of another implementation passing them. NOSAI contributors can revise the vocabulary and fields before adopting a common profile.
