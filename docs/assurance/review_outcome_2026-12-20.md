# Review and outcome of Erlend's evidence package, 2026-12-20

## Purpose and scope

This report separates Erlend Bårli-Olsen's contribution from the follow-up
review and the changes made as a result. It is a technical status report, not
an independent certification or a proof covering the whole REMORA runtime.

The review baseline is `origin/dev` at
`a5022ac2c0a9576cfdd34e1964d8c619708067e4`, the same revision Erlend
examined. The working copy was fast-forwarded from `c0edd8b5` before the
re-checks. The code changes under review are commits `e57240a4` and
`e153b01f`. The report and the validation artefact are separate documentation
commits. All of them were merged into `dev` through pull request #1389
(merge commit `2eb92b6c`).

The validation counts in this report are bound to
[`artifacts/review-outcome-2026-12-20/manifest.json`](../../artifacts/review-outcome-2026-12-20/manifest.json),
which links to the commands, logs and SHA-256 sums.

The user-supplied file `REMORA-Bevispakke-for-Stian.zip` is not committed.

## Part 1: What Erlend contributed

### Contribution

The evidence package contains a main report written in Norwegian, a standalone
Lean model, a Python check script, an SMT2 attachment, logs, a manifest and
SHA-256 sums. Its central question is which authority can be documented at
assessment, admission, dispatch and actual effect.

The report prioritises:

1. a bounded proof of WS1-M4 at `admit` and `permit`, with a counterexample
   after the last check;
2. rules for when an unknown operation may be closed or retried;
3. binding between report, observation and claimed effect;
4. choice of controls under a limited budget;
5. a simulator study with a human, an agent and a local regulator.

### Checked content

| Component | Result of re-check |
|---|---|
| Archive integrity | All 14 files passed the SHA-256 check. |
| Python checks | Reproduced at `a5022ac2`: 324 histories, 40 races, 14 permits, 370 denials, 358 reservations, 288 duplicates and 650 exhausted results. |
| TLA+ | 17 of 17 configurations gave the expected result. The ten violations are expected counterexamples in the model variants, not new runtime defects. |
| Lean | The source file's SHA-256 matches. No `sorry`, `admit`, new `axiom` or `unsafe` was found. The Lean build was not reproduced locally. |
| Z3 | The attachment matches the logged `unsat`, `sat`, `sat`. The solver run was not reproduced locally. |
| Erlend's test logs | 1,583 passing tests are reported, including 92 PostgreSQL cases. The PostgreSQL run was not reproduced locally. |

### Technical assessment

The central limits stated in the contribution are correct and are kept:

- `at_effect: NOT_ESTABLISHED` still describes the moment of effect.
- A result at `admit` or `permit` is not evidence of a physical effect.
- The Lean theorems concern an abstract model. Without a refinement binding
  they do not prove that the Python code satisfies the model.
- An unknown outcome must not be rewritten as FAILED without an authoritative
  observation.
- Report selection must bind operation, report identity and content.
- Proposed new research contributions do not establish originality or new
  capability statuses without their own review and evidence.

### Changes taken from the contribution

Erlend's independent ledger check has been turned into committed regression
tests in [`test_ws1_task_budget.py`](../../tests/test_ws1_task_budget.py):

- all 324 four-step histories, with the SQLite ledger reopened;
- races with duplicate and distinct operation keys;
- rejection of a changed binding, request or cost on an existing key;
- the invariant that `spent` never exceeds the cap.

All 12 tests in the file pass. Ledger behaviour is unchanged.

### Further work from the contribution

| Priority | Work | Limit |
|---|---|---|
| 1 | Carry out RF-16 / FM-01 and FM-02 with a pinned Lean build and an explicit refinement map. | Do not upgrade runtime status until the binding has been tested and reviewed. |
| 2 | Formalise FM-T03 and FM-T04 for report, observation and claimed effect. | Existing tests are not a general proof. |
| 3 | Compare adaptive lookup choices with an exact reference on small cases. | Measure completion rate, cost and unnecessary denials together. |
| 4 | Reproduce Lean and Z3 in a pinned environment, and the PostgreSQL contract in dedicated CI. | Do not update the evidence level until the runs are recorded. |

## Part 2: What the review did

### Confirmed code defect and fix

A worker could select a pending outbox row and then find that another worker
had made the row terminal before `claim()`. This raised an unhandled
`ValueError` in the losing thread. Atomic admission had the same race.

The review introduced:

- `OutboxClaimTerminal` in
  [`outbox.py`](../../remora/enforcement/outbox.py), still a `ValueError`
  subclass, so that a direct re-claim of a terminal row remains forbidden;
- explicit translation to `ClaimLost` in
  [`admission.py`](../../remora/execution/admission.py);
- shared claim handling in [`service.py`](../../remora/execution/service.py),
  which treats the normal race without spending a grant;
- an explicit check for thread exceptions in
  [`test_dispatch_worker.py`](../../tests/test_dispatch_worker.py), so that
  they no longer pass as a mere warning;
- a new regression test for terminal claims in
  [`test_atomic_admission.py`](../../tests/test_atomic_admission.py).

The regression test failed with the original `ValueError` before the fix and
passes after it.

### Documentation discrepancies and corrections

| Discrepancy | Correction |
|---|---|
| The lifecycle documentation said a standalone reconciler was still missing. | [`execution-lifecycle.md`](../execution-lifecycle.md) now describes `run_outbox_reconciler.py`, scheduled runs and the durable-state requirement. |
| The API reference said no producer populated `effect`. | [`07-api-reference.md`](../07-api-reference.md) describes the read-time projection from the tenant chain, outbox and effect verification, and that `/v1/assess` keeps the default values. |
| Four capability bindings and the boundary declaration were affected by the code change. | CAP-018, CAP-023, CAP-030 and CAP-031 were re-audited with no change of status, scope or caveat in [`capability_register_v1.yaml`](capability_register_v1.yaml) and [`remora-boundaries-v1.yaml`](../interop/remora-boundaries-v1.yaml). |

### Assurance and commits

| Commit | Content |
|---|---|
| `e57240a4` | Runtime fixes, regression tests, documentation and updated changelog. |
| `e153b01f` | Rebinding of four capabilities, the boundary summary and code provenance. |

No capability or claim status was upgraded as a result of the review.

## Part 3: Verification and open items

### Passing checks

| Check | Result |
|---|---|
| Combined affected runtime and contract suite | 361 passed, 50 PostgreSQL skips. Previously deferred JWT and OpenTelemetry tests are included after installing the declared extras. |
| Documentation governance | 35 passed. |
| Ruff | Passed. |
| Mypy | 516 source files, no errors. |
| Documentation links | 2,579 checked, no broken internal links. |
| Prose, claims, product truth, provenance, capability and boundary | Passed. |
| `remora doctor` with the `review` profile | All hard requirements passed. |
| CLI smoke test | A real advisory `assess` returned `ACCEPT`. |

### Limits

- A full run gave 15,510 passed and 15 failed. Two failures were caused by a
  missing isolated `cffi` and thirteen by boundary rebinding. All 15 were
  fixed and re-run in the passing, scoped suite above.
- A later attempt at another full run was stopped by the environment with
  signal 143. The last full run is therefore not reported as passing.
- The PostgreSQL contract was not run locally without `REMORA_PG_DSN`.
- Lean and Z3 were not run locally.
- The documentation gate reports only pre-existing advisory warnings: a
  missing register entry for `docs/site-review.md`, 66 documents without a
  review date, and the README above its soft cap.

## Conclusion

Erlend's contribution is technically consistent and gives a sound basis for
further formal work. The checks that could be applied directly are now
committed as regression tests. The review also fixed a concrete claim race
and two documentation discrepancies. Stronger claims still require refinement
work, a PostgreSQL run and reproduction of Lean and Z3.
