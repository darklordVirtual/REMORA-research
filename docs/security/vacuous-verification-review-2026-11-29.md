# Vacuous verification review (AUD-VAC, 2026-11-29)

**Status:** findings 1 to 20 fixed on `sec/audit-vacuous-verification`.
Base: dev `12eca26a`. Author-run review, no external replication.
**Canonical for:** where a REMORA verifier could report success without
having examined enough valid evidence, what changed, and what each
verification result does and does not establish.

## Baseline

| Item | Value |
|---|---|
| Development branch | `dev` at `12eca26ad7753ebd1a585cab511c064c3f7871c4` (#1252) |
| Release branch | `master` at `53b1f45fd4ad44a3eeae43d033e00bba06e1f532` (#1200), 133 commits behind dev |
| Package version | `0.12.0` (`pyproject.toml`) |
| Agentic-Datacenter pin | `REMORA_PIN`: tag `dcsim-pin-2026-11-29`, commit `12eca26a`, the baseline above |
| AACP | A to G assessment of the OT pilot: `artifacts/ot-pilot/aacp-a-g-2026-11-06/`; audit-integrity controls X-01, X-02, X-04 fixed per `docs/design/aacp-audit-integrity-remediation-sdd-v1.md` |
| Trigger | the pattern in agent-evidence-vectors issue 352: a failed or empty read reported as a clean check |

## Four properties kept apart

| Property | Question | Established by |
|---|---|---|
| Integrity | Do the supplied records link and hash correctly? | the chain verifiers |
| Authenticity | Did a key holder write them? | signature checks, only when the verifier holds the key |
| Coverage | Does the evidence include every kind a claim needs? | `remora/governance/evidence_coverage.py` contracts |
| Completeness | Are these all the records that exist? | only an expectation held outside the trail: an anchor, a signed checkpoint or a published count |
| Observed effect | Did the intended change happen in the target? | a computed verdict from a bound verifier; never the executor's own result, never a reported status |

A cryptographically valid prefix establishes integrity of the prefix. It
says nothing about records after it unless a head or count from elsewhere is
compared.

## Evidence chain, step by step

Each step establishes only itself. Verified in code at the baseline:

1. **Proposal and decision.** `/v1/execution/assess` records `assessed` in
   the tenant chain with the policy identity. It establishes that a decision
   was taken, not that anything ran.
2. **Authorization and lease.** `approve` and `execute` record
   `execution_authorized` when the grant is consumed. A lease is single-use
   (nonce ledger) and revocable; consuming it is not execution.
3. **Execution attempted and observed.** `execution_result` records
   `tool_executed` and `state_unknown`. `tool_executed: true` means the
   dispatcher invoked the tool and it returned. It does not establish the
   effect.
4. **Effect.** `effect_verified` records a verdict. Only a verdict REMORA
   computed from an observation against a signed postcondition is an
   observed effect; an unsigned reported `EFFECT_VERIFIED` is a claim
   (`EFFECT_CLAIMED`, SDD L7).
5. **Audit verification.** `/v1/execution/audit/verify` recomputes the
   tenant chain and reports `records_checked`, `empty`, `integrity_scope`
   (local or anchored) and signature status.
6. **Export.** `/evidence` hashes its sections (tamper-evident, not
   tamper-proof) and carries `evidence_coverage`. `/invocation-evidence` is
   signed for offline verification with public keys.

## Findings

Severity is for a reader who relies on the result as evidence.

| # | Where | Observed at baseline | Severity | Fix |
|---|---|---|---|---|
| 1 | `servers/execution_api.py` `_evidence_coverage` via `chain_event_items` | an unsigned claimed `EFFECT_VERIFIED` satisfied `effect_verified`: `executed_effect_v1` read `COMPLETE` in the same bundle whose effect section said `EFFECT_CLAIMED` | Medium | a claimed verdict becomes an `effect_claimed` item and never satisfies an effect requirement |
| 2 | `GET /v1/execution/dispatches` and `deploy/ot-pilot/effect_verifier.py` | a claim listed as `effect_status: EFFECT_VERIFIED` with nothing marking it; the pilot verifier treats that status as terminal and never read the plant back for it | Medium | rows add `effect_state` and `effect_verdict_source`; the verifier does not count a claim as settled |
| 3 | `scripts/verify_envelope_chain.py` | exit 0, `chain_valid: true` for a Worker export with no rows, a store with no records for the tenant (a mistyped `--tenant`), and a `--store-db` path that did not exist, where the store created an empty database and then verified it | Medium | `EMPTY` exits 3; a missing or non-SQLite store exits 2 and is not created; `verification_status`, `head_hash`, `signature_status` and `completeness` reported |
| 4 | OT-pilot evidence bundles (`deploy/ot-pilot/run_ot_battery.py`) | every committed run records `tenant_chain_valid: true` with `tenant_chain_records_checked: 0`; the pilot pack README called this "both chains valid" | Medium (claim) | empty chain is `EMPTY`, validity `null`; README corrected; fault injection requires a non-empty execution chain |
| 5 | `GET /v1/audit/chain/verify` | `fully_recomputed: true` with zero records recomputed, including when every envelope was missing; no `empty` field | Low | `fully_recomputed` needs at least one recomputed record; `empty` added (as on the execution route) |
| 6 | `remora/audit/anchor.py` and `scripts/verify_audit_anchor.py` | an empty or blank log anchored as `chain_valid: true`; the CLI reported success whenever the record matched the log, also for a broken log | Low | empty log is `chain_valid: false`, `empty_chain`; the CLI fails a log that does not verify and says when the record is unsigned |
| 7 | `scripts/ots_seal.py verify` | a manifest listing no file exited 0, and without a proof file it still printed "the proof commits to the manifest" | Low | no files is a failure; the success line says when no proof was checked |
| 8 | `EvidenceContract` | a contract with no requirement was `COMPLETE` for any item set, including none | Low | refused at construction |

Reproduction at the baseline (dev `12eca26a`), from the repository root:

```bash
echo '[]' > /tmp/e.json
python scripts/verify_envelope_chain.py --worker-export /tmp/e.json --json; echo $?  # 0, chain_valid true
python scripts/verify_envelope_chain.py --store-db /tmp/none.db --json; echo $?      # 0, and /tmp/none.db now exists
```

Findings 1 and 2: `tests/security/test_vacuous_effect_evidence.py`
reproduces them through the HTTP routes (the tests were red at the baseline
and are green after the fix). Every other finding has a failing-first test in
`tests/security/test_vacuous_verification.py`, `tests/test_ot_battery_evidence.py`
or `tests/test_ots_seal.py`.

## Regression matrix

`tests/security/test_vacuous_verification.py` covers the offline verifier.
Records verified is `records_checked`; "Established" names the strongest
property the result supports.

| Case | Expected and observed (after) | Records | Established |
|---|---|---|---|
| Empty ledger (`[]`, `{"rows": []}`, empty JSONL, empty tenant) | `EMPTY`, exit 3, `chain_valid: false` | 0 | nothing |
| Missing ledger, store or export | exit 2, nothing created | none | nothing |
| Malformed ledger (bad JSON, rows not objects, file not SQLite) | exit 2 | none | nothing |
| Legitimately empty session (`--allow-empty --expect-count 0`) | exit 0, `EMPTY`, completeness `MATCHED` | 0 | that the trail matched an expected count of zero |
| Valid single-record chain | `VERIFIED`, completeness `NOT_CHECKED` | 1 | integrity |
| Valid complete chain with expected count and head | `VERIFIED`, `MATCHED` | 4 | integrity and completeness against the supplied expectation |
| Truncated tail, no expectation | `VERIFIED`, `NOT_CHECKED` | 3 | integrity of the prefix only |
| Truncated tail with `--expect-count` or `--expect-head` | `INCOMPLETE`, exit 1 | 3 | integrity; completeness refuted |
| Removed intermediate record | `BROKEN`, exit 1 | 3 | nothing |
| Rows reordered in transport | `VERIFIED` (sequence is inside the hash) | 3 | integrity |
| Sequence numbers swapped | `BROKEN` | 3 | nothing |
| Duplicate record | `BROKEN` | 4 | nothing |
| Broken signature, key held | `BROKEN`, signatures `CHECKED` | 2 | nothing |
| Unknown signer (other key) | `BROKEN` | 2 | nothing |
| Signed chain, no key held | `VERIFIED`, signatures `NOT_CHECKED_NO_KEY` | 2 | integrity, not authenticity |

`tests/security/test_vacuous_effect_evidence.py` covers execution and effect
evidence:

| Case | Observed (after) | Established |
|---|---|---|
| Missing effect observation (no `effect_verified`) | `executed_effect_v1` `AUTHENTIC_BUT_INCOMPLETE`, missing listed | authority and execution, not effect |
| Claimed `EFFECT_VERIFIED`, marker or legacy digest-only | `AUTHENTIC_BUT_INCOMPLETE` | that a claim was recorded |
| Computed `EFFECT_VERIFIED` | `COMPLETE` | effect observed by a bound verifier, same deployment unless the vantage says otherwise |
| Effect verified, `tool_executed: false` (contradiction) | `AUTHENTIC_BUT_INCOMPLETE` | not execution |
| No items at all | `AUTHENTIC_BUT_INCOMPLETE`, every requirement missing | nothing |
| `/dispatches` with a claim, a computed verdict and none | `effect_state` `EFFECT_CLAIMED`, `EFFECT_VERIFIED`, `null` | as stated |

## Checked and not changed

- `GET /v1/execution/audit/verify` already reported `empty` and
  `integrity_scope`, and the SDK's `AuditVerification.empty` carries it.
- `verify_envelope_file` already refused an empty JSONL.
- Effect receipts (`verify_receipt`, `verify_signed_receipt`), the
  invocation-evidence export and its offline verifier refuse empty
  allowlists, unknown keys, other tenants and missing fields; existing tests
  pin each (`tests/test_effect_receipt_lineage.py`,
  `tests/test_effect_receipt_signing.py`, `tests/test_invocation_evidence_export.py`).
- `verify_declared_delta` returns `UNSUPPORTED` for an empty postcondition and
  `UNOBSERVABLE` for no observation. A contract of only `absent` rules
  verifies against an observed object without those fields, which is what
  `absent` declares (a deletion). Since finding 20 that object must still
  carry the selector, so an empty object no longer verifies.

## Second round: the library verifiers

These were first recorded as left alone and are now fixed as well. Tests:
`tests/security/test_vacuous_verification_chains.py`, plus updated
expectations in `tests/security/test_audit_chain_anchor.py`,
`tests/security/test_aacp_x04_jsonl_reload.py` and the D1 ledger tests.

| # | Where | Observed at baseline | Fix |
|---|---|---|---|
| 9 | `AuditHashChain.verify`, `JSONLAudit.verify` | `[]` verified; a chain missing its first entries verified at the chain level | empty fails unless `allow_empty`; genesis required; `expected_head` |
| 10 | `RemoraAuditChain.verify` | `[]` verified; a signature on a chain loaded without its key, or a forged one on an unkeyed chain, passed | `empty_chain`; `signature_unverifiable`; `expected_head` |
| 11 | `ChainedEventLog.verify`, `DegradationRecorder.verify_chain`, `ReviewQueue.verify_chain` | `[]` and a cut tail verified | `empty_chain` unless `allow_empty`; `expected_head` |
| 12 | `checkpoint.verify_checkpoint_chain` | `[]`, a list without its first checkpoint, and an unknown first predecessor verified | `empty_chain`; `unanchored_start_at:0` unless `first_prev_root`; `expected_last_root` |
| 13 | `scripts/generate_audit_checkpoints.py`, `verify_envelope_hash_chain` | an empty log wrote 0 checkpoints and exited 0; `verify_envelope_hash_chain([])` was `True` | refused; `False` |
| 14 | `EnforcementGate.verify_ledger` | rows and watermark deleted together read `intact` | the mark row is created with the ledger, so a deleted mark is `watermark_missing`; `expected_high_water_mark`; `empty` |
| 15 | `chain_anchor.ChainAnchor` | a deleted anchor file, or one cut back to an older head, was not seen | the file is created at construction and the highest head seen is kept, so removal or rollback raises `ChainAnchorInvalid` within the process |
| 16 | `merkle.verify_signed_root`, `verify_root_record`, `verify_anchor_signature` | a signature under the empty key verified | the empty key verifies nothing |
| 17 | `ProvenanceDAG.verify_integrity` | node ids bound only hash, parents and time, so an edited outcome kept its id; `[]` verified | every field is hashed and recomputed; empty fails unless `allow_empty` |
| 18 | `verify_exported_chain` | `[]` returned `(True, [])` | `(False, ["empty_chain"])` |
| 19 | `scripts/verify_audit_anchor.py` | an unsigned anchor record reported success | refused unless `--allow-unsigned`, which reports consistency only |
| 20 | `verify_declared_delta` | an observation without the selector field verified, so any object with the expected values counted as the target | `EFFECT_UNOBSERVABLE`, `postcondition_target_unidentified` |

Finding 20 changes what callers must send: the observed object has to carry
the target's identity. Agentic-Datacenter's binding observes `{"value": …}`
for a selector `{"tag": …}`, so its pin update carries the tag with the read.

## What code cannot close

| Where | Limit | What closes it |
|---|---|---|
| Any chain checked without `expected_head` (or count) | a cut tail is consistent with itself | an expectation held outside the store; the verifiers now accept one |
| `chain_anchor` across a restart | a deleted or cut anchor file is read as `anchor_absent` or an older head | append-only placement of the anchor file (WORM, `chattr +a`, another host), as the module already requires |
| `verify_ledger` | a mark rewritten in place to match deleted rows | `expected_high_water_mark` from outside the store |

## Remaining trust assumptions

- Completeness of any trail needs an expectation from outside it; REMORA
  checks one when given and cannot judge its source.
- Signatures are HMAC on the tenant chain: a verifier holding the key can
  also forge. Without the key, signatures are not checked, and results say so.
- An effect verdict is as good as the reader's projection of the target and
  the verifier's vantage (`same_deployment` unless `independent`).
- `/evidence` is tamper-evident only against a party that cannot rewrite
  both bundle and manifest.

## Claims

Still supported: tamper evidence of the tenant chain over the records
present, and effect verdicts computed from signed postconditions. Leases
stay single-use and revocable, since the lease, nonce and token paths were
not touched. Policy-floor precedence holds, since no decision path changed.

Narrower wording required, and changed in this branch: "both chains valid"
for the OT-pilot runs (the envelope chain was empty in every run). The
committed manifests are unchanged. Agentic-Datacenter reads the execution
route through `RemoraClient.verify_audit_chain` and records `valid` and
`records_checked`, which this change leaves as they were. Its effect
recording is on the path of finding 20, so its pin moves together with a
binding change that sends the observed tag.

## Possible Open Evidence Lab fixtures

Each of these is a self-contained input with an expected verdict:

1. Empty Worker export: `EMPTY`, never `VERIFIED`.
2. Store path that does not exist: input error, file not created.
3. Tail-truncated chain with an expected head: `INCOMPLETE`.
4. Signed chain checked without a key: `VERIFIED` with signatures not checked.
5. Chain with a claimed `EFFECT_VERIFIED`: coverage not `COMPLETE`.
6. Evidence contract with no requirement: refused.
7. Observation with the expected values but without the selector: `EFFECT_UNOBSERVABLE`.
8. Checkpoint list without its first checkpoint: `unanchored_start_at:0`.
