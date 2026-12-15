# External replication and reciprocal recount: YORIAI / SAP v3

**Status (reviewed 2026-12-15):** public external replication of historical SAP v3 data; reciprocal recount publicly reported by the external collaborator on 2026-12-11, executable recount evidence not verified in this review. A separate Addendum 2 step 0 checks the BoolQ label transfer. Neither is fresh-data validation. This is not independent certification of REMORA's execution-authority runtime, a field trial, or validation on newly collected data.

## 1. Public external replication (2026-12-07; published on main 2026-12-09)

The SAP v3 collection and original analysis are REMORA's (Stian Skogbrott, Luftfiber AS). YORIAI (Yakumo Co., Ltd.) independently implemented and ran its own measurement on the same historical collection as part of a joint replication. Its analysis plan was fixed before the data was opened for that measurement. The addendum also replays REMORA's own code; that replay is reproducibility evidence, distinct from independent implementation.

- REMORA source revision: [45bcceaa48d3c35cd7c632588a7bfa17baccae5f](https://github.com/darklordVirtual/REMORA-research/tree/45bcceaa48d3c35cd7c632588a7bfa17baccae5f).
- Collection: 1,231 BoolQ and TruthfulQA items, 965 with all three models answering.
- Collection SHA-256: `9c878a1b1401a0bfd33ea257bbf560259dda4407ad199ce40461ef99289d38ad`.
- [YORIAI replication, plan, independent implementation and results](https://github.com/ogasurfproject-jpg/yoriai/tree/main/replications/remora-sap-v3).
- [Addendum 1 and input/output hashes](https://github.com/ogasurfproject-jpg/yoriai/tree/main/replications/remora-sap-v3/addendum-1).
- [Public coordination and publication record](https://github.com/ogasurfproject-jpg/yoriai/issues/5#issuecomment-7540822663).

| Public run on main | Reported result | Published results.json SHA-256 |
|---|---|---|
| [48214823964](https://github.com/ogasurfproject-jpg/yoriai/actions/runs/48214823964) | REMORA_RESULTS_VERIFIED | `f31dc5cfd48622b1767f3f3b63ab83d8a494f4cd0895bb09bbe50fcbde3a7ff7` |
| [48214826667](https://github.com/ogasurfproject-jpg/yoriai/actions/runs/48214826667) | REMORA_ADDENDUM1_VERIFIED | `ad2d8d9eaa03b115edaeaee0711beecd4043ad90f90e869a3146b0383952bcee` |

These run statuses and hashes are recorded by YORIAI in its public issue and replication artifacts; this documentation change does not itself rerun either workflow.

### Findings (including negative results)

- On the 965 complete items, all three models were wrong together on 54 items versus approximately 1.102 expected under the unconditional independent-error reference. This expectation is descriptive, not a significance test. YORIAI reports 1.221 effective voters out of three (its metric).
- Majority accuracy on complete items was 0.908 versus 0.903 for the best single model. Across all 1,231 items, counting missing answers as incorrect, the corrected majority achieved 0.838 versus 0.871 for the best single model and 0.861 for the historical stored majority. The historical tally treated null as a label and broke ties by vote order.
- The historical REMORA analysis was reproduced byte for byte. The proposed correction [REMORA PR #1301](https://github.com/darklordVirtual/REMORA-research/pull/1301) was tested at pinned revision `9850de5bba50cef75717c8b4855ab35d52d2f670`; it was still open when this record was prepared. As checked 2026-12-15, #1301 is merged at `79e2dce1da426bbab6174b5147cec37eae955a04`, which is an ancestor of `dev` at `59cfc3c5f6548baed291ab78531b8091d9f961a6`, not of `master` at `8b4fd712e66341eae5c0aa1a4fc23c36159266ac`. The historical measurement is not retroactively replaced.
- The historical collection did not feed its correlation matrix; its recorded rho_bar was zero throughout. YORIAI's separate implementation agrees with REMORA's correlation computations on the polarity-only reconstruction. The latter is an upper bound on fingerprint agreement, not a recovered historical measurement. The temperature arm remains worse than both confidence signals and its SGR certifies no coverage in the tested sensitivity analysis.

## 2. Reciprocal recount (2026-12-11)

**Evidence status: collaborator-reported in a public primary-source comment; executable recount evidence not verified here.** Following REMORA's validation report on YORIAI's SAP v3 analysis, the external collaborator reported having independently recounted the report using their own code against the file at `45bcceaa`. The maintainer records that agreement was reported for the eight-cell table, feasible-table bounds and count, three ranges, both class tables and both McNemar comparisons. The collaborator also agreed with the methodological objection to choosing the direction of H2 from the observed data. No fresh-data hypothesis test or independent runtime validation is established by this exchange.

The [public follow-up on YORIAI issue #5](https://github.com/ogasurfproject-jpg/yoriai/issues/5#issuecomment-7622746124) was located on 2026-12-15. It confirms the collaborator's reported agreement on the numerical recount and proposes H1 as the single confirmatory hypothesis, with H2 two-sided or exploratory and a pre-specified sparse-cell rule. This is direct evidence of the external report; it does not establish reproducibility of the recount code. Credit Toshikatsu / YORIAI for the independent computational checking and methodological feedback. Record a pinned recount implementation and run artifact when available; do not count the comment as another experiment. Private correspondence is not reproduced.

### Separate Addendum 2 label-transfer check (2026-12-13)

YORIAI reports [step 0](https://github.com/ogasurfproject-jpg/yoriai/blob/79cdf05d864ec5699cf09eef2ea80b779977af71/replications/remora-sap-v3/addendum-2/README.md) at revision `79cdf05d864ec5699cf09eef2ea80b779977af71`, [run 49072620072](https://github.com/ogasurfproject-jpg/yoriai/actions/runs/49072620072). All 1,142 BoolQ items matched the referenced validation split and its labels (919 complete items); the reported step0.json SHA-256 is `7000b69bc1a67d4ece1e696505d83b28d484a3fa1dc7e3b10981090f14b20fe0`. This checks label transfer, not label correctness; the 89 TruthfulQA items are outside this check. Reader adjudication (steps 1 and 2) had not run according to the inspected public README. The earlier inaccessible upstream bucket and use of the pinned Hugging Face copy are documented by YORIAI. This review read the report, not a local execution. Do not conflate step 0 with the reciprocal numerical recount above.

## 3. Assurance boundary

The public replication supports reproducibility of the historical statistical analysis and independently implemented measurement of agreement and errors on the same data. It also identifies limitations and a proposed tally correction. The publicly reported reciprocal recount adds a documented external claim of independent computational agreement; the executable recount evidence has not been verified in this review. Neither establishes independent model errors, unseen-data generalization, causal safety or utility of REMORA's runtime, production readiness, or completion of REM-021. Preserve the original artifacts, distinguish exploratory from confirmatory findings, and preregister a fresh-data protocol before testing H2.

See also [Negative and incomplete results](../../NEGATIVE_RESULTS.md).
