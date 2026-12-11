# External replication and reciprocal recount: YORIAI / SAP v3

**Status (2026-12-11):** public external replication of historical SAP v3 data; reciprocal recount reported by the external collaborator, public evidence pending. This is not independent certification of REMORA's execution-authority runtime, a field trial, or validation on newly collected data.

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
- The historical REMORA analysis was reproduced byte for byte. The proposed correction [REMORA PR #1301](https://github.com/darklordVirtual/REMORA-research/pull/1301) was tested at pinned revision `9850de5bba50cef75717c8b4855ab35d52d2f670`; it was still open when this record was prepared.
- The historical collection did not feed its correlation matrix; its recorded rho_bar was zero throughout. YORIAI's separate implementation agrees with REMORA's correlation computations on the polarity-only reconstruction. The latter is an upper bound on fingerprint agreement, not a recovered historical measurement. The temperature arm remains worse than both confidence signals and its SGR certifies no coverage in the tested sensitivity analysis.

## 2. Reciprocal recount (2026-12-11)

**Evidence status: collaborator-reported; public recount pending.** Following REMORA's validation report on YORIAI's SAP v3 analysis, the external collaborator reported having independently recounted the report using their own code against the file at `45bcceaa`. The maintainer records that agreement was reported for the eight-cell table, feasible-table bounds and count, three ranges, both class tables and both McNemar comparisons. The collaborator also agreed with the methodological objection to choosing the direction of H2 from the observed data. No fresh-data hypothesis test or independent runtime validation is established by this exchange.

The collaborator indicated that the recount and revised H2 proposal would be posted to [YORIAI issue #5](https://github.com/ogasurfproject-jpg/yoriai/issues/5). As of this record, that specific public follow-up has not been located. The private correspondence is not reproduced here. Until a public recount, code or artifact is available, this entry is a maintainer record of a reported result, not publicly reproducible evidence. Update this section with the exact public comment, code revision and artifact hashes once available.

## 3. Assurance boundary

The public replication supports reproducibility of the historical statistical analysis and independently implemented measurement of agreement and errors on the same data. It also identifies limitations and a proposed tally correction. The reciprocal recount, if publicly documented, adds independent computational checking of REMORA's secondary analysis. Neither establishes independent model errors, unseen-data generalization, causal safety or utility of REMORA's runtime, production readiness, or completion of REM-021. Preserve the original artifacts, distinguish exploratory from confirmatory findings, and preregister a fresh-data protocol before testing H2.

See also [Negative and incomplete results](../../NEGATIVE_RESULTS.md).
