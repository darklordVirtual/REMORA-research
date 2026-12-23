# Formal models

Machine-checked models for the formal mathematical assurance track
([SDD](../docs/design/formal-mathematical-assurance-v1.md), roadmap RF-16).
A model here is a statement about an abstraction. It is not a proof about the
Python or TypeScript code; correspondence is tested separately, and a result
is never stronger than that test.

## `tla/LeaseRetry.tla`

One logical operation in federation-port/v0's runtime as it was at `92d5078`:
admission, dispatch under a lease, retries, the admission deadline, and an
idempotent provider. Switches select the runtime's rule and the environment
(clock skew, crashes, provider outages). TLC explores every reachable state
of each configuration in [`tla/expected.json`](tla/expected.json):

| Configuration | Result |
|---|---|
| `pinned_reachable` | holds: the pinned rule is safe while every attempt can reach the provider |
| `pinned_outage` | violated: a lost response, an outage, the deadline. The operation closes as failed while the refund exists (CP-F4) |
| `pinned_skew_reachable` | holds: clock skew alone is not enough |
| `confirmfinal_all` | violated: making a confirmation final does not fix it |
| `sticky_all` | holds: "uncertainty sticky" under outages, crashes and skew |
| `sticky_confirmfinal_all` | holds |
| `sticky_confirmfinal_dispatch_after_expiry` | violated: past the deadline a retry is still dispatched (`NoDispatchAfterExpiry`) |
| `read_only_after_expiry` | holds: nothing is dispatched after the deadline, and all four invariants hold under outages, crashes and skew |

The merged runtime (`3a2f6ce`) corresponds to `read_only_after_expiry`: confirmation
final, uncertainty sticky and no dispatch after the deadline. The last two
configurations come from review of aeoess/federation-port#1: the
maintainer asked that an expired authorization never lead to a dispatch, with
read-only reconciliation afterwards. The model checks that rule as the invariant
`NoDispatchAfterExpiry`.

The model was written counterexample first. It had to reproduce the known
fault CP-F1 (found by a contract probe), and in doing so it found CP-F4, which
needs no skew and no crash. Contract probe CP-F4 then reproduced the model's
trace on the unmodified runtime, step for step. The probe is the evidence about
the code; the model is the reason to look.

## `tla/LeaseReconcile.tla`

Reconciling one `unknown` operation, for the v1 candidate on
aeoess/federation-port#2 (`v1-candidates/reconciliation` there). Attempt 1 has
been sent and its outcome is unknown. Requests travel to the provider, which
deduplicates by key when a request arrives and forgets the key after the
retention window. A read-only lookup by key reports the effect or its absence.
The provider can cancel a key out of band (key-scoped finality). Switches
select the closing rule, the retention bound, whether the lookup budget
survives a restart, whether the provider misreports finality, and whether
timing assumption T3 (a request arrives before its window passes) holds.

| Configuration | Result |
|---|---|
| `reconcile_final` | holds: the candidate rule keeps `NoFailedWithEffect`, `AtMostOneEffect`, `ConfirmedIsReal` and `ContradictionResolvesToConfirmed`, and under scheduling assumption S1 every unknown operation ends confirmed, closed on accepted absence, or with an operator (`EventuallySettled`) |
| `reconcile_naive_absent` | violated: an authoritative absence closes the operation, then the earlier request settles (failure case 1 on #2) |
| `reconcile_effect_after_expiry` | violated: nothing is dispatched after the deadline, but a request sent before it settles after it (failure case 2 on #2). The runtime cannot prevent this; the candidate records it |
| `reconcile_no_retention_bound` | violated: a retry after the window reaches a provider that forgot the key, a second refund |
| `reconcile_unbounded_delivery` | violated: without T3, a retry sent inside the window can arrive after the provider forgot the key |
| `reconcile_volatile_budget` | violated (liveness): a restart that resets the budget lets reconciliation loop forever |
| `reconcile_no_scheduling` | violated (liveness): without S1 nothing forces a reconciliation |
| `reconcile_misreported_final` | violated: finality is the provider's guarantee; a provider that misreports it makes the closure wrong |
| `reconcile_misreport_contradiction` | holds: even then, a contradicting confirmation wins and is never invented |

Every weakening of the rule is violated, so each assumption it rests on is
shown to carry weight. The model found one gap while it was written: the retry
bound first assumed that a request reaches the provider within its timeout
without saying so, and TLC produced a second refund. That assumption is now
the named constant `BoundedDelivery` and is written down with the retry
formula in the candidate.

## Run

```console
$ python scripts/check_tla_models.py
```

It needs Java 11+, downloads the pinned `tla2tools.jar` (the stable v1.7.4
release, SHA-256 in `expected.json`) into `.cache/tla/`, and compares each
configuration's verdict and counterexample trace with `expected.json`. Each
model labels its steps with `lastAction`, and the trace is read from that
label, so it does not depend on how a TLC version prints actions. A liveness
counterexample is a lasso that TLC does not choose the same way on every run,
so for those only the property and the closing loop are compared. Without Java
or the jar it prints `BLOCKED` and exits 2; an unchecked model is never
reported as passing. `tests/test_tla_models.py` runs it when Java is present,
skips (saying so) when it is not, and fails on CI when the checker is blocked.

```console
$ python scripts/check_lean_models.py --download --require-digest
```

It checks the frozen files and hands the proofs in `lean/` to `lake comparator`
of the pinned Lean toolchain; the `lean/` section below says what that
establishes. `--download` fetches the pinned Linux x86-64 archive (about
600 MB) into `.cache/lean/` and checks its SHA-256. `--require-digest` also
hashes the unpacked toolchain and compares it with the pinned tree digest.
Without `--download` the script uses `.cache/lean/`, a `lean` on PATH or
`--lean DIR`, and only a toolchain that reports the pinned version and commit.
With elan, install `leanprover/lean4:v4.36.0` and pass that toolchain's `bin`
directory as `--lean`. The comparator builds the proofs inside a `bwrap`
sandbox and does not start without one. `--no-sandbox` runs it anyway, and
then the model's code runs with your rights. Without a toolchain that passes,
or without `bwrap` and that flag, the script prints `BLOCKED` and exits 2.
`tests/test_lean_models.py` skips the tests that need Lean when the toolchain
is missing. `.github/workflows/lean-proofs.yml` sets `REMORA_REQUIRE_LEAN` and
`REMORA_REQUIRE_SANDBOX`, so there a skip or an unsandboxed run fails. That
workflow runs when `lean/`, the checker, its test or a committed proof-run
record changes. It is a separate job, as the SDD asks, and the main test job
does not fetch the toolchain.

Until 2026-10-13 the pin was the v1.8.0 pre-release, which upstream rebuilds in
place. Its SHA-256 stopped matching, and CI skipped the models without anyone
noticing. That is why the pin is a stable release and CI now fails instead.

## Limits

The state spaces are finite (three attempts, a lookup budget of two). "Holds" means no violation in
that space, not a proof for any number of attempts. The model abstracts
time to one deadline tick and the provider to one idempotent refund.

The Lean theorems hold for every history of the model in `lean/`, and for
nothing else. Their proof-run record marks them MODEL_PROVEN with
`review_status: unreviewed`: a producer run, with no independent run (SDD
Wave 4). None of FM-01's six statements is among them, and no register status
rests on the record.

## `lean/`

A first Lean 4 model for FM-01 of the SDD: one operation and one ticket, from
admission to the controller write. The events are `admit`, `permit` (the check
just before the send, INV-M4-03 in `remora/execution/admission.py`),
`dispatch`, `revoke`, `sync` and `deliver`. `deliver` is where a receiver
decides, in one of four ways. It trusts the grant that travelled with the
command, or it compares the grant's version with a cached one. It reads the
authoritative version in the same step as the write, or it refuses everything.
Core Lean only, no Mathlib, so the trust base is the pinned toolchain.

The project has three parts, and two of them are frozen.

| Part | Files | Frozen |
|---|---|---|
| Definitions | [`Remora/Authority/Model.lean`](lean/Remora/Authority/Model.lean) | yes, by SHA-256 in `expected.json` |
| Statements, each with `sorry` for a proof | [`Challenge.lean`](lean/Challenge.lean) | yes |
| Proofs | [`Local.lean`](lean/Remora/Authority/Local.lean), [`Invariants.lean`](lean/Remora/Authority/Invariants.lean), [`Gap.lean`](lean/Remora/Authority/Gap.lean) under `Remora/Authority/` | no |

| Theorems | What is shown, for the model |
|---|---|
| `local_iff_constant`, `largest_sound`, `largest_sound_rule` | A decider that sees only part of the world can be exact only where worlds that look the same require the same answer. The most permissive sound rule accepts when every compatible world allows. These three carry no model of REMORA. |
| `admit_at_most_once`, `dispatch_requires_admission` | In every history the ticket is consumed at most once, and a dispatch rests on exactly one admission. |
| `permit_requires_valid`, `dispatch_requires_permit`, `write_requires_permit` | A revocation visible at the permit stops it. Nothing is dispatched without a permit, and there is at most one write, none without a permit. |
| `revocation_gap`, `no_exact_grant_only_receiver` | A run where the permission stays valid and a run where it is revoked in transit put the same grant in front of the receiver and require opposite answers. No decision made from the grant alone is right in both. |
| `receiver_outcomes` | On those two runs, trusting the grant or a stale cache writes after the revocation, refusing everything loses the valid command, and the atomic receiver does neither. |
| `atomic_no_revoked_write` | With the atomic receiver, no history contains a write committed while the permission is revoked. |



### How it is checked

The verdict on the proofs is not the repository's own. It is
`lake comparator`'s, a command of the pinned toolchain written for judging
proofs it does not trust. [`lean/comparator.json`](lean/comparator.json) names
the theorems and the permitted axioms. For each theorem the comparator
establishes three things. The proof proves exactly the statement in
`Challenge.lean`, over the same definitions. It rests on no axiom outside
`propext`, `Classical.choice` and `Quot.sound`. The kernel accepts it when the
exported declarations are replayed. It builds and exports the code inside a
`bwrap` sandbox with no network, and never loads the resulting `.olean` files
into its own process. `--paranoid` adds five further checkers the toolchain
bundles: `leanchecker-paranoid`, `lean4lean`, `nanoda`, `con-leche` and
`con-ron`.

`scripts/check_lean_models.py` adds what the comparator cannot know.

| Check | Fails on | Needs Lean |
|---|---|---|
| Layout | a file in the project that the checker does not account for. Lake reads a `lakefile.lean` in preference to the frozen `lakefile.toml`, so a file that is merely present can replace a pinned one. The comparator is then given a clean copy of the accounted-for files, so no earlier build output is an input | no |
| Frozen files | a change to the definitions, the statements, `comparator.json` or the Lake files without a change to the pin in `expected.json` | no |
| Agreement | `comparator.json`, `Challenge.lean`, the proofs and `expected.json` not naming the same theorems; more axioms permitted than the three; a definition left open; a statement in the challenge without `sorry`, or a definition there | no |
| Hygiene of the source text | `sorry` outside the challenge, `native_decide`, an `axiom` declaration, `unsafe`, `implemented_by`, `extern`, `set_option`, `initialize`, `run_cmd`, `#eval`, a macro or elaborator, an import of anything but the model | no |
| Toolchain | a toolchain that does not report the pinned version and commit; with `--require-digest`, one whose directory does not hash to the pinned tree digest. `lake` is in that directory, so this is the comparator's identity too | yes |
| Comparator | exit 1, rejected: a statement that differs, an axiom outside the three, a kernel that rejects, a build that fails. Exit 2, could not start, is `BLOCKED` | yes |

The frozen pin is there because both sides of the comparison import the same
definitions. A changed definition changes what every theorem means, and the
comparator accepts it. The hygiene scan is a text scan and can be written
around, so no verdict on a listed theorem rests on it. It keeps the model to
plain definitions and proofs.

Two earlier versions of the checker did this work themselves, and a review on
2026-12-23 broke each. The first read `#print axioms` for the listed theorems
and found the others by matching `theorem` at the start of a line. A private
theorem proved by `admit`, with the warning switched off on the same line, was
not seen. The second asked the compiled environment for every constant and its
axioms. It printed `[OK]` for a listed theorem whose statement had been made
false, proved from a `False` that metaprogramming had put into the environment
with the kernel switched off. It also accepted a statement replaced by `True`,
and it imported the model in the process that reported the result, so the
model's code ran there. Each of those cases is now a test that the comparator
rejects it.

The toolchain's tree digest matters because Lean trusts the `.olean` files it
imports and does not check them again. A version string is what the binary
prints about itself. The digest covers every file's path, mode and content.

### Test, code, artifact and source

| Theorems | Statement | Proof | Runtime counterpart (not bound by any test) |
|---|---|---|---|
| `local_iff_constant`, `largest_sound`, `largest_sound_rule` | `Challenge.lean` | `Local.lean` | none: general statements |
| `run_induction` | `Challenge.lean` | `Invariants.lean` | none: a proof tool for the invariants |
| `admit_at_most_once`, `dispatch_requires_admission` | `Challenge.lean` | `Invariants.lean` | `AtomicAdmission.admit`, called before dispatch in `remora/execution/service.py` when atomic admission is configured |
| `permit_requires_valid`, `dispatch_requires_permit`, `write_requires_permit` | `Challenge.lean` | `Invariants.lean` | `AtomicAdmission.permit`; a refused permit returns `_not_sent` in `service.py` |
| `atomic_no_revoked_write` | `Challenge.lean` | `Invariants.lean` | none: the permit records `at_effect: NOT_ESTABLISHED` |
| `revocation_gap`, `no_exact_grant_only_receiver`, `receiver_outcomes` | `Challenge.lean` | `Gap.lean` | the window M4-T16 names, and `Residual_ProvedAtDispatchInstant` below |

`tests/test_lean_models.py` has two groups. The first runs everywhere: the
frozen pins, the agreement between the files, the hygiene scan, the toolchain
pin and digest, the `BLOCKED` paths, the FM-01 status and the committed
record. The second needs the toolchain and gives real mutants to the
comparator.

| Mutant | The comparator's answer |
|---|---|
| The proofs in the tree | accepted |
| `receiver_outcomes` made false and proved from a planted `False` | rejected: the statement does not match |
| The true `receiver_outcomes` proved from a planted `False` | rejected by the kernel |
| `receiver_outcomes` replaced by `True` | rejected: the statement does not match |
| A proof by `admit` with the warning switched off | rejected: axiom `sorryAx` |
| A proof by `native_decide` | rejected: an axiom outside the three |
| A plain `sorry` | rejected: the build fails |
| A changed definition | accepted, which is why the definitions are frozen by hash |
| `permit` without its revocation check | rejected: a proof no longer builds |
| The atomic theorem stated for the receiver that trusts the grant | rejected: the proof does not build |

The artifact is a proof-run record under
`artifacts/formal-assurance/v1/<first 16 hex of the source-set digest>/`. The
source-set digest covers the Lean sources, `comparator.json`, `expected.json`,
the Lake files and the checker, so a record belongs to exactly one state of
them. `tests/test_lean_models.py` fails when the current sources have no
record, and the workflow rebuilds the record in the sandbox and compares it
byte for byte.

| File | Holds |
|---|---|
| `manifest.json` | source digests, git revision, toolchain pin and how its identity was established, whether the run was sandboxed, command, environment, time, operator |
| `proof-results.json` | the judge and its checkers, the frozen pins, each theorem with the line of its statement and of its proof, scope and limit; the six FM-01 statements, all `NOT_EVALUATED` |
| `refinement-results.json` | each theorem with its runtime counterpart and `NOT_ESTABLISHED` |
| `scope-boundaries.json` | what is not claimed |
| `checksums.sha256` | SHA-256 of the four files above |

Only the manifest carries run metadata. The record follows section 4 of the
SDD with three differences. The directory is named by the source digest and
not by a commit, because a commit cannot name a directory it contains, and its
id does not survive a squash. `assumption-audit.json` belongs to FM-03 and is
not produced. The schema and the standalone validator are not built; the tests
above do that work for now. To regenerate after a change to the sources:

```console
$ python scripts/check_lean_models.py --download --require-digest \
    --out artifacts/formal-assurance/v1 --operator "<who ran it>"
```

The source of Lean 4, as pinned in `lean/expected.json`:

| Item | Value | Checked |
|---|---|---|
| Upstream | <https://github.com/leanprover/lean4> | |
| Release | v4.36.0, 2026-11-16 | release notes at lean-lang.org, read 2026-12-23 |
| Commit | `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9` | the tag resolves to it (`git ls-remote`, 2026-12-23), and the binary reports it |
| Archive | `lean-4.36.0-linux.tar.zst` from the release page | |
| Archive SHA-256 | `2b7ab1ed8b92d2e6abfaf41344823b510064dbc9c0260cac73eb496ab2dea6eb` | computed from the downloads of 2026-12-23, and equal to the digest GitHub lists for the asset on the release page (page copy of 2026-12-01, read 2026-12-23) |
| Tree SHA-256 | `3b235804debafe4c89e0be48f585200e70550b5e00652a535c42f9ac71509b35` | equal for two local extractions and for the one in CI |
| Judge | `lake comparator`, with `leanexport`, `leanchecker`, `lean4lean`, `nanoda`, `con-leche` and `con-ron`, all inside the archive | covered by the tree digest; behaviour read from `lake help comparator` and the Lake source in the archive |
| Licence | Apache License 2.0 for Lean. The archive also carries LLVM, the GNU C Library and other components under their own licences | `LICENSE` and `LICENSES` in the archive; listed in [third-party notices](../legal/THIRD_PARTY_NOTICES.md); not bundled |
| Dependencies | none: core Lean only, no Mathlib | `lake-manifest.json` has no package |
| Reference | de Moura and Ullrich, *The Lean 4 Theorem Prover and Programming Language*, CADE 28, 2021, <https://doi.org/10.1007/978-3-030-79876-5_37> | SHELF-060 in the [research shelf](../docs/research/research_shelf_v1.yaml) |

### What this does not establish

None of FM-01's six statements is proved. The model states neighbours of
three of them, and `expected.json` records all six as `NOT_EVALUATED`.

| FM-01 statement | Nearest theorem here | Why it is not that statement |
|---|---|---|
| FM-T01 `dispatch_requires_authority` | `dispatch_requires_permit`, `write_requires_permit` | The identity an action is bound to is not modelled, and the permit may be stale at dispatch. |
| FM-T02 `consume_at_most_once` | `admit_at_most_once` | One ticket and no lease identifiers, so two consumes sharing a lease ID cannot be stated. |
| FM-T03 `no_cross_subject_result` | none | Reports and signed results are not modelled. |
| FM-T04 `reported_not_verified` | none | Provider confirmation and effect verification are not modelled. |
| FM-T05 `refused_has_no_dispatch` | `dispatch_requires_admission` | A refused admission is a disabled step in the model, not a transition with an outcome. |
| FM-T06 `unknown_not_failed` | none | Uncertain provider outcomes are not modelled. |

`atomic_no_revoked_write` assumes its atomicity. The model's `deliver` reads
the version and writes in one step, and whether a controller can do that is an
open question for the first integration. The runtime's permit therefore still
records `at_effect: NOT_ESTABLISHED`.

The runtime after the permit is none of the model's four receivers. When
evidence has an expiry, `AtomicAdmission.permit` bounds the lease by it, less
the declared clock skew twice, and an executor holding the lease later refuses
it. That bounds a lapse of evidence. It does not bound a revocation. One that
commits after the permit is not seen by an executor that does not check it.
A lease with no evidence expiry has no such bound at all. The model has no
clock, so it expresses neither the bound nor expiry.

No test binds the model to `admission.py`: FM-02 is open, and every row of
`refinement-results.json` is `NOT_ESTABLISHED`. The model has no identity
binding, retries, crashes or reinstatement. The research control matrix has no
row for this work, because its promotion rule asks for executable refinement
tests.

Limits of the check itself:

| Limit | Consequence |
|---|---|
| The pins freeze the definitions and the statements against an unreviewed change. They do not say the definitions are the right model | That is a reading of `Model.lean` against the runtime, and nobody but the producer has done it |
| A statement weakened in `Challenge.lean` together with its pin in `expected.json` passes | It is a diff in two frozen files, and reading it is the reviewer's work. `CODEOWNERS` covers both |
| The comparator judges the listed theorems and what they rest on | A lemma no listed theorem uses could rest on `sorry` with the warning switched off. Only the hygiene scan refuses that, and it changes no verdict |
| The scope and limit texts in `expected.json` are prose | Nothing checks them against the statements. The record gives the line of each statement so that they can be read side by side |
| The committed record was written on a machine without `bwrap` | Its manifest says `sandbox: none`. The sandboxed run is the one in CI, which reproduces the record's other files byte for byte |
| `lake comparator` is new to this repository and was learned from its help text and source in the archive | Its behaviour is held by the mutant tests above, not by experience with it |
| The frozen statements live in `Challenge.lean` | The SDD names `formal/Remora/Statements.lean` |

The questions the model answers, and the names `local_iff_constant`,
`largest_sound_rule` and `revocation_gap`, come from Erlend Bårli-Olsen's
evidence package
([review outcome 2026-12-20](../docs/assurance/review_outcome_2026-12-20.md)).
His Lean file is not vendored and was not used; the build recorded there as
not reproduced is still not reproduced.

## `ws1_composition/model.py`

WS1 composition, issuance and dispatch (#953,
[WS1 SDD §12.1](../docs/design/ws1-deterministic-authorization-learned-monitoring-v1.md)).
It is an explicit-state breadth-first search in Python rather than TLA+, so two
transitions can call the implementation. The decision and every re-gate run
`compose_authorized_decision` over a real `check_preconditions` result.
Issuance and redemption compare `AuthorizationContext.hash` with the WS1
binding in it. Consumption of the single-use grant is modelled as one atomic
step after the re-gate, as in the code. Three preconditions in four logical
states, required and optional monitors with arbitrary output, a grant-only
engine restriction, evidence revoked or refuted between steps, a profile
change and two concurrent redemptions. Results in
[`ws1_composition/expected.json`](ws1_composition/expected.json); every
counterexample trace is pinned in `counterexamples.json` and by
`tests/test_ws1_formal_model.py`.

| Configuration | Result |
|---|---|
| `all_machine` | the design invariants hold; the residual window (below) shows |
| `machine_review_terminal`, `grant_class` | hold, trivially: a REVIEW, GRANT or TERMINAL precondition is never PROVED here, so no grant is issued |
| `no_regate` | violated: `FreshAtRegate` (evidence revoked after ACCEPT, dispatched anyway) |
| `nonatomic_consume` | violated: `SingleUse` (two redemptions both dispatch) |
| `no_profile_binding` | violated: `FreshAtRegate` (profile changed after ACCEPT) |
| `monitor_can_prove` | violated: `AuthorityCeiling`, `MonitorNonExpansion`, `RefusalPersistence` (a clean reading treated as proof) |

`Residual_ProvedAtDispatchInstant` is reported, not claimed: the world can
move between the re-gate and the consuming step, so a precondition proved at
the re-gate may no longer hold at the instant of dispatch. Evidence TTLs bound
that window; nothing in WS1 closes it. The design's claim is `FreshAtRegate`.
The model does not cover the review route, crashes, retries or the outbox.
