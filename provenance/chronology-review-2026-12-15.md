# Provenance chronology review — 2026-12-15

Status: AI-assisted evidence review; maintainer review and deterministic regeneration pending. This is an additive review, not a replacement for the historical concept records. All 20 records resolve to 17 distinct commits in the repository; the GitHub commit metadata identifies darklordVirtual as author. This does not establish independently verified authorship or first public disclosure.

## Recorded milestones and unresolved scope

Source: [provenance register](../docs/assurance/provenance_register_v1.json). Dates below refer to recorded authored timestamps, not independently trusted clocks. Alternate identifiers are candidates, not proof of the full invariant.

| Concept | Existing anchor | Additional recorded evidence | Scope / follow-up |
|---|---|---|---|
| PROV-03 | 2026-08-19, 3e5dc19c | 2026-08-05, c66e2963, exact-call | Inspect the earlier source and distinguish terminology from implementation; preserve current anchor. |
| PROV-15 | 2026-08-27, da47b8c6 | 2026-08-24, 69134428, REMORA_EXECUTION_DOMAIN_ROLE | Role identifier is a precursor, not necessarily the enforced custody split. |
| PROV-17 | 2026-07-20, 26888d62, dispatcher/lease | 2026-07-03, ccf77613, canonical call hash; 2026-08-27, da47b8c6, custody guard; 2026-09-01, 52ef4af8, published conformance suite (per existing record) | Distinguish component history, integrated invariant, published test suite and externally reported reproduction. Do not attribute the whole mature chain to July solely from a dispatcher marker. |
| PROV-19 | 2026-10-19 22:07:15 +02:00, e6c56e11, Ws1Gate | 2026-10-19 21:32:08 +02:00, 78ec0ae6, compose_authorized_decision; 2026-10-20, be8b122c, grounding_facts | Separate composition primitive from verified grounding and deployment integration. |
| PROV-20 | 2026-11-03 19:26:56 +01:00, 8686fc1e, design document | 2026-11-03 20:15:15 +01:00, dee87d1a, DischargeContract and compose_with_monitor_discharge | Separate specification, prototype, tests and deployment. No production claim. |

The primary anchors were fetched; alternate evidence in this table is from the repository's existing register, not a new full-history search. A full semantic history review of all twenty records remains required. Future chronology should use separate fields for first terminology, specification, implementation, complete invariant, successful test, public disclosure, independent reproduction and external time anchoring, each with source, revision, evidence type and status; absent evidence remains unknown. Do not rewrite historical manifests.

## External attribution

EXT-0011 and EXT-0012 record the version-specific APS Internet-Draft -06, published 2026-12-11, inspected 2026-12-15. Section 9.1 and Appendix D attribute the decision-to-effect contribution and four re-expressed cases to REMORA, and Section 11.4.4 attributes the token-exchange invariant to Skogbrott. This is citation, not IETF endorsement, nor an additional independent reproduction. The second event has no reviewed PROV mapping. Credit Siddique and other contributors as stated in the source.

## Open verification work

- PROV-18 through PROV-20 remain UNKNOWN; conduct documented literature and patent reviews before changing classifications. PROV-17's PACE review on dev is AI-assisted with human review pending; CXI remains to be compared.
- Verify the November OpenTimestamps proof independently; dev README reports block 974488 and upgrade 2026-12-14. Do not backdate or claim December snapshot anchoring.
- Signature enforcement remains unset in POLICY.yaml. Enable only after the required signed commit and branch protection are confirmed; do not weaken the gate or fabricate a signer.
- Review candidate new concepts from AACP, ADC and MGAV separately; no proprietary material or unreviewed originality claims are added here.
- Before merge, regenerate code-register and provenance manifest using the repository's documented procedures, then run schema and deterministic CI checks. Preserve existing historical manifests. A new external timestamp/signature must correspond to the exact new manifest bytes.
