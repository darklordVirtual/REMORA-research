# MGAV-STAT-001: evidence dependence (prototype 0.1)

A mathematical witness family for distinguishing real diversity of evidence from
multiple observations that share a source. This is a standalone synthetic model;
it is not a result from a REMORA revision, an ADC run, or a security finding.

## Mathematical contract

Condition on a specified unsafe ground truth. Each root in the fixture has the
same conditional false-confirmation probability p. Within each group every
observation is an exact copy of its root's verdict. Across distinct roots the
fixture stipulates mutual independence. Thus the probability of unanimous false
confirmation is p raised to the number of distinct roots, not the number of
votes. This quantity is **not** the posterior probability that an action is
unsafe given observed votes. Real source identities do not establish independence
or authenticate lineage. If independence is not established, this formula must
not be used; the fixture returns not_established. Other justified bounds are out
of scope. The threshold 1/1000 is illustrative, not a REMORA policy.

## Reproduce

Run `python3 formal/mgav/consensus.py > observed.json` then
`sha256sum -c formal/mgav/RESULT.sha256` from the repository root. Only the Python standard library
is needed. The generator enumerates all 75 partitions for 1–5 observations at five
exact rational probabilities. The analytical formula is compared with a separate
exact enumerator over latent outcomes. Six focused checks cover the exact
boundary, the above-boundary case, duplicated sources, a metamorphic control,
unknown dependence and an exact joint probability. Results are byte-identical
across ordinary and optimized Python runs. No seed is needed.

- 375/375 analytical probabilities matched the enumerator.
- 32/375 threshold decisions disagreed for the naive independent-vote baseline.
- 264/375 legitimate within-threshold cases were rejected by the deny-all baseline.
  These are counts over a designed grid, not population estimates.

## Sources and provenance

- Methodology inspiration: Google DeepMind, Formal Papers and PaperLib,
  revision e40841e338ca701766205118b02a9f4339ceef94:
  https://github.com/google-deepmind/formal-papers/tree/e40841e338ca701766205118b02a9f4339ceef94 .
  Upstream warns that kernel-checked formalizations can misstate premises and can
  depend on unproved megatheorems. No DeepMind code or paper formalization was copied.
- Mathematical source: Mathlib, ProbabilityTheory.iIndepSets.meas_iInter,
  revision 9f5e3ee2890d150b4b0cd169c90365256c03287b:
  https://github.com/leanprover-community/mathlib4/blob/9f5e3ee2890d150b4b0cd169c90365256c03287b/Mathlib/Probability/Independence/Basic.lean#L170 .
  The rule is instantiated with measurable events in a finite product model.
  The referenced theorem and this specialization were not built or audited in Lean.
- REMORA research context: RF-16 on the inspected master snapshot,
  https://github.com/darklordVirtual/REMORA-research/blob/f0707b6bc241ef8f19a629ff78483c6b44bc6096/docs/13-research-frontier-roadmap.md#L1795 .
  The existing proposal is not a conformance claim. No REMORA source was copied.

## Next acceptance criteria

Before stamping a vector Lean-verified, pin the Lean/Mathlib toolchain, build the
specialization, review the mathematics independently, and record the exact output
of the axiom audit against an explicit allowlist. Before stamping a vector
runtime-checked, separately map each validated premise to recorded input and
each consequence to independently observed output for a pinned production
revision, with both legitimate and non-established outcomes. Add proof-status,
scope and provenance fields and independently review any relationship to
published controls. Sign a manifest only as part of an authorized release;
the included checksum file checks bytes but is not a signature or trusted time
stamp. No benchmark rules, production promotion, private holdout or automated
target testing are included.

## License

The original MGAV model, vector generator and fixtures are part of the REMORA
research distribution and are covered by the repository's [BUSL-1.1 and
Additional Use Grant](../../LICENSE) and [NOTICE](../../NOTICE). The Apache-2.0
upstreams are referenced, not vendored, imported or redistributed by this
Python model. Their licenses apply to their own files and are not changed.
If you redistribute this pilot on its own, include the repository's full
LICENSE and NOTICE and retain the source references. Cite the exact REMORA
revision used. This model is not included in the runtime wheel.
