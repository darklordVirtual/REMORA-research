# Attribution and third-party rights review

Apply the same evidence standard to REMORA and external projects. This is an internal release policy, not an additional condition on upstream licenses.

Before merging imported or adapted material, record the upstream author or project, permanent source revision and paths, and nature of reuse. Record also the applicable license at that revision, required notices, and permission evidence where needed, in THIRD_PARTY_NOTICES.md and the relevant local source record. Preserve original notices and identify modifications. For conceptual inspiration cite the publication or discussion; do not imply authorship, endorsement or joint validation. Credit external negative findings and independent reproductions. Do not infer permission from a citation or a public repository.

Before release inspect the actual wheel, sdist, release archive, Zenodo deposit and any exported paper or draft for applicable notices and citations. Check historical licenses and contributor rights before relicensing. If rights are uncertain, hold the affected material from new distribution pending review; do not silently remove notices or rewrite history.

## Open self-review items (2026-12-15)

- Inspect the Apache-header policy for false positives on legitimately imported material. Never remove an upstream header merely to satisfy CI.
- Upstream revisions and MIT notices for stephenturner/skill-deslop and poteto/noodle are now in THIRD_PARTY_NOTICES.md. Still open: the extent of adaptation in .claude/skills/remora-deslop/SKILL.md and the revision read on 2026-08-26.
- Review historical license transition and contributor permissions.
- Verify actual distribution archives and version-specific citation metadata.
- Review external research credit in papers and IETF submissions.

Existing source records for APS, TRACE, ACTA, CoSAI WS4, Probity and datasets still govern their documented scope. This checklist does not certify completeness or legal compliance. Record evidence and unresolved questions before closing each item.

## Corrections

Welcome specific attribution corrections with source links and affected paths. Preserve the original evidence, acknowledge the contributor, correct affected publications where possible, and document the resolution. Do not require a contributor to prove misconduct to request a correction.

## CoSAI WS4 — reciprocal attribution control (reviewed 2026-12-15)

The currently documented inbound use is the §7.4 C1–C6 mapping in [Evidence Admission v1](../docs/design/evidence-admission-v1.md), not the entire REMORA evidence-sufficiency corpus. Source and license checked at the exact revisions: [clause table](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/blob/84604125869469926968acdf433501f87d1d1665/whitepapers/agent-containment.md#74-evidence-sufficiency-for-absence-claims), [CC BY 4.0 license](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/blob/84604125869469926968acdf433501f87d1d1665/LICENSE.md), [later contributor list](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/blob/3a8e4edb3414e4a7cf128b3314b51fdab7b0a40b/whitepapers/agent-containment.md). Retain the distinct attribution scopes of the two revisions: the earlier per-clause drafting comments and later contributor roles, not inferred sole authorship. The source credits Gilda for §7.4, Pidlisnyi for C1–C4/C6, Skogbrott for C1/C4/C6, Chernysh for C5, Siddique for §7, and Leva as editor; retain the finer comment-level credits in the design document.

For any later WS4-derived material, record the exact source revision, section or comment permalink, contributors and their roles, and affected local paths. Record also whether the material is quoted, paraphrased, adapted, implemented from a specification or merely compared, the applicable license and the changes made. Separate workstream draft status from approved deliverables. Preserve upstream notices and modification notices for reused material; do not put third-party text under REMORA's BUSL. A repository-wide license does not replace inspection of file-specific terms. Verify source citations and notices in the actual distributed documentation, package and paper before release.

The [#189 discussion](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/issues/189) also expressly names prior TRACE work [#260](https://github.com/agentrust-io/trace-spec/issues/260) and [#279](https://github.com/agentrust-io/trace-spec/issues/279), alongside REMORA and contributions from aeoess and Levaj2000. Preserve this context when describing the evidence-absence boundary; do not attribute the general tri-state principle exclusively to REMORA or infer that the earlier REMORA checker derives from the later WS4 clause table. The [#149 thread](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/issues/149) and [PR #219](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/pull/219) provide additional drafting context. No claim of CoSAI endorsement, adoption, complete audit coverage or independent reproduction follows.

Before publication, review all new CoSAI-related source references and the paper's Evidence Admission section against these records, check later C7/IND material separately, and document any omissions or uncertainty. Existing outbound and external-adoption events are separate from this inbound-use review. This is a scoped source verification, not a completed audit of every historical CoSAI interaction.
