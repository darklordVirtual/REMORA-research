# Vacuous verification review (AUD-VAC, 2026-11-29)

**Status:** findings 1 to 8 fixed on `sec/audit-vacuous-verification`.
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
  verifies against an empty observed object. That is the declared meaning of
  `absent` (a deletion), so it is recorded here as a trust assumption on the
  reader's projection, not a defect.
- Chain anchors (`remora/governance/chain_anchor.py`) report a missing anchor
  as `anchor_absent` for a non-empty chain.

## Not fixed, documented

| Where | Observation | Why left |
|---|---|---|
| `AuditHashChain`, `RemoraAuditChain`, `ChainedEventLog`, `DegradationRecorder`, `ReviewQueue` `verify` | `[]` and a tail-truncated chain verify | integrity checks by design; no production caller reads them as completeness |
| `checkpoint.verify_checkpoint_chain` | a list that drops the first checkpoint, or starts with an unknown predecessor, verifies | only `scripts/generate_audit_checkpoints.py` calls it; completeness needs the first checkpoint from elsewhere |
| `scripts/generate_audit_checkpoints.py` | an empty input writes 0 checkpoints and exits 0 | not a verifier; queued |
| `EnforcementGate.verify_ledger` | deleting rows and the watermark together reads `intact` | no production caller |
| `chain_anchor` | a missing anchor with an empty chain, and removal of the anchor file's newest line, are not detected | the anchor is only as complete as its own store |
| `merkle.verify_signed_root` and `verify_anchor_signature` | accept a signature made with an empty key | callers refuse an empty key first |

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
`records_checked`; none of the changed surfaces is on its path, and its
pin is not moved by this change.

## Possible Open Evidence Lab fixtures

Each of these is a self-contained input with an expected verdict:

1. Empty Worker export: `EMPTY`, never `VERIFIED`.
2. Store path that does not exist: input error, file not created.
3. Tail-truncated chain with an expected head: `INCOMPLETE`.
4. Signed chain checked without a key: `VERIFIED` with signatures not checked.
5. Chain with a claimed `EFFECT_VERIFIED`: coverage not `COMPLETE`.
6. Evidence contract with no requirement: refused.
