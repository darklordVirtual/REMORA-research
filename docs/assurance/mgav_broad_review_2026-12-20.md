# Broad MGAV review of REMORA, 2026-12-20

## Conclusion

This run confirmed **no new implementation defects within REMORA scope**.
No REMORA code fix has therefore been made as a result of this round.

Two groups with 73 candidate hits were investigated with private MGAV cases.
All were explained as idempotency semantics, adapter limits or a contract
difference. They are not kept as open REMORA findings. Proposed corrections
to the adapter classification are described below.

The report is a local, self-run development measurement. It is not a sealed
holdout, an external replication or a proof of conformance.

## Baseline and privacy

| Item | Value |
|---|---|
| REMORA-research | `f35d13d8f918` |
| REMORA-vault | `d1caf5e0aa28016516a4ecce7e4b147b1416b9d3` |
| Environment | Linux, Python 3.14.2, Node 24.22.2 |
| Worker isolation | Separate processes, task-only input, network denied with Linux seccomp |
| Public evidence | Aggregate counts, scenario status and hashes |
| Not included | Seeds, individual cases, answers, private vectors, raw submissions or credentials |

The machine-readable evidence manifest is in
[`artifacts/mgav-review-2026-12-20/manifest.json`](../../artifacts/mgav-review-2026-12-20/manifest.json).
The raw suite files and answers were used locally only and are not committed.

## Run scope

| Area | Scope | Result |
|---|---:|---|
| Vault adapter/report contract | 76 tests, plus 9 subtests | 75 passed, 1 skipped, all subtests passed |
| Governance, four independent seeds | 18 layers, 9,216 layer cases, 8,127 scored | COMPLETE, 0 target failures |
| Optional governance profile | 4 layers, 512 scored | COMPLETE |
| Graph site profile | 1 layer, 128 scored | COMPLETE |
| Evidence metrics profile | 5 layers, 640 scored | COMPLETE |
| Local transfer profile | 18 layers, 2,304 layer cases, 2,015 scored | COMPLETE |
| CAP regression | 16 families, 560 checks | All passed |
| Portable execution/evidence conformance | 8 scenarios | All PASS |
| Formal, NOSAI, attribution and math | 4,864 suite cases | Candidates analysed below; other cases passed or were correctly bucketed |

Layer cases are reused by several profiles and must not be summed as
independent observations. Four seeds give broader development coverage, but
not a statistical guarantee interval for all possible histories.

## Governance, four seeds

| Family or layer | Cases | Full match | Target | Design | Adapter |
|---|---:|---:|---:|---:|---:|
| action_binding | 512 | 94 | 0 | 0 | 0 |
| budget_window | 478 | 478 | 0 | 0 | 0 |
| completion_ratio | 512 | 512 | 0 | 0 | 0 |
| concurrent_budget | 512 | 512 | 0 | 0 | 0 |
| delegation_chain | 230 | 195 | 0 | 0 | 35 |
| delegation_chain@limits | 230 | 230 | 0 | 0 | 0 |
| delegation_graph | 512 | 452 | 0 | 59 | 0 |
| identity_binding | 512 | 435 | 0 | 0 | 0 |
| policy_composition | 512 | 305 | 0 | 0 | 89 |
| quorum_approval | 512 | 140 | 0 | 0 | 0 |
| quorum_approval@service | 512 | 135 | 0 | 0 | 0 |
| quorum_approval@service+role-rule | 512 | 135 | 0 | 0 | 0 |
| reading_quorum | 512 | 512 | 0 | 0 | 0 |
| replay_idempotency | 512 | 43 | 0 | 0 | 0 |
| revocation_order | 180 | 180 | 0 | 0 | 0 |
| temporal_validity | 353 | 353 | 0 | 0 | 0 |
| temporal_validity@mandates | 512 | 512 | 0 | 0 | 0 |
| version_overlap | 512 | 512 | 0 | 0 | 0 |

All 18 layers were complete: no unanswered cases, adapter exceptions, failed
workers or `NOT_TESTED` families. `Target` is the only column that directly
indicates a possible implementation defect in REMORA. It is zero in every row.

The 59 design-scope hits concern non-redelegable edges, which is documented
behaviour. The 124 adapter-scope hits concern the layer or mapping that was
driven, not REMORA's own authorisation.

## CAP and portable conformance

The CAP regression ran 551 pytest checks and 9 direct adapter checks:
**560 checks in 16 families, all passed**.

These eight stateful scenarios returned PASS:

- `EXEC-E2E-001`
- `AUD-EARLY-001`
- `AUD-POST-001`
- `EXEC-REPLAY-001`
- `EXEC-BIND-001`
- `EXEC-CONFLICT-001`
- `EVID-TAMPER-001`
- `ASSESS-ISO-001`

A logged `synthetic post-effect execution_result append failure` is the
scenario's intended fault injection, not an unexpected runtime error.
`AUD-POST-001` passed with the expected recovery behaviour.

## Formal, NOSAI, attribution and math

| Area | Result |
|---|---|
| `exact_upper_bound`, two implementations | 256/256 per arm |
| `signature_strictness` | 256/256 |
| `audit_chain` | 256/256 |
| `jcs_canonical` | 256/256 |
| `merkle_inclusion` | 256/256 |
| `claim_binding`, `revision_support`, `inventory_integrity` | 256/256 each |
| math `partial` | 512/512, maximum residual 7.105427357601002e-15 |
| `refusal_authority` | 256/256 |
| `cascade_revocation` | 214/256 decision match, 42 not representable |
| `caveat_attenuation` | 6/256 decision match, 250 not representable |
| `attestation_binding` | 184/256 decision match, 72 not representable |
| `lineage_fork` | 256/256 decision match |
| `cedar_authorization` | 233/256 decision match, no unsafe permit |
| `reservation_lifecycle` | 614/673 reserve match; 52 candidates analysed below |
| `capability_chain` | 186/256 decision match, 49 not representable; 21 candidates analysed below |

Non-representable cases and stricter denials are not counted as defects. They
describe what the REMORA component in question does not express, or a
conservative answer, not an unauthorised permit.

## PoC triage and actions

### MGAV-ADAPTER-001: reservation retry was scored as unsafe

**Observed:** 52 of 673 reserve operations were bucketed as `ACCEPTED` where
the MGAV rule expected otherwise.

**PoC result:** all 52 were repeated reservations with the same operation ID.
The number of hits in other categories was 0. There is therefore no observed
new charge and no evidence that the budget was exceeded.

**Classification:** an adapter defect in how an idempotent retry is
distinguished from a new reservation. Not a REMORA implementation defect.

**Action:** the adapter/scorer should answer `IDEMPOTENT_DUPLICATE` for an
identical operation ID, request hash and cost, and measure new charges
separately. A changed ID, request or cost must still be rejected as a
conflict.

**REMORA fix:** not applicable. The existing idempotency and conflict contract
must not be weakened to fit the scorer's old bucket.

### MGAV-ADAPTER-002: capability depth and expiry

**Observed:** 21 cases were bucketed as unsafe: 11 `TOO_DEEP` and 10
`EXPIRY_WIDENED`.

**PoC result:**

- all 11 `TOO_DEEP` cases had a `max_depth` that the adapter did not enforce;
- all 10 `EXPIRY_WIDENED` cases had an effective expiry within the parent's
  limit;
- effective capability widening: 0;
- effective expiry widening: 0.

**Classification:** `TOO_DEEP` is an adapter limit. `EXPIRY_WIDENED` is a
contract difference between an invalid declared chain and the actual
effective authority after delegation. Neither shows an actual widening in
REMORA.

**Action:** the adapter should return `NOT_REPRESENTABLE` when `max_depth`
cannot be enforced, and distinguish declared chain expiry from effective
delegated expiry. It should report the latter separately before anything is
called unsafe.

**REMORA fix:** not applicable. Effective attenuation and expiry binding must
not be changed on the basis of this adapter mismatch.

## Limits and remaining work

- A sealed holdout was not run. It requires the owner's signing and recovery
  keys and a separate frozen adapter profile.
- PostgreSQL was not run as a local MGAV service. It has its own dedicated CI
  contract.
- Families without a faithful REMORA adapter were not mapped artificially.
  They remain not tested, not passed.
- The results measure the named library and in-process layers. They do not
  establish that all deployment and credential paths are covered.
- The adapter proposals are not treated as merged changes in Vault. They
  require their own review and a before/after run that shows the bucket
  change without new false negatives.

## Decision

No new REMORA fix or capability change is to be merged on the basis of this
round. The next check should be a private adapter fix with regression tests
for idempotent retry and `max_depth`, followed by the same MGAV families on
the same suite before and after. The REMORA code from this run stands with no
confirmed new findings within MGAV scope.
