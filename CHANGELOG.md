# Changelog

This file lists externally relevant changes by release. Fine-grained development history remains available in Git commits and pull requests; the pre-cleanup changelog remains recoverable from repository history rather than being duplicated as a current documentation artifact.

## Unreleased

### Code scan of `master`: triage and repairs (2027-01-01)

- `remora/safety/adversarial.py`: a base64 token the decoder refused was skipped, so one or more trailing characters (`AAA`, a non-ASCII letter, a zero-width space) hid an encoded instruction from the admission scan. Such a token is now decoded without the characters that made it refuse. Narrowing only. Not detected, as before: a token whose alignment is shifted by a character in front, and the URL-safe alphabet.
- `remora/aromer/integration/bridge.py`: a checkpoint with a damaged `relax_log` kept its relaxed thresholds and lost the record of the relaxation budget already spent. An unreadable checkpoint now restores nothing, and logs `aromer.bridge_state_unreadable`. `remora/aromer/experience/store.py` logs how many episode lines it skipped (`aromer.episodes_skipped`).
- `artifacts/docker/Dockerfile` (development and test image) runs as the user `remora`. `deploy/docker-compose.test.yml` pointed its build context at `deploy/`, where the Dockerfile's paths do not exist, and installed packages at start; it now builds from the repository root and starts the image's own command.
- `frontend/src/components/ui/chart.tsx`: a chart colour or key that could end the CSS declaration or the `<style>` element is left out. No page uses the component today.
- Tests: `tests/security/test_code_scan_2027_01_01.py`, `frontend/src/lib/chart-css.test.ts`.

### Execution API: the stop switch has its own threads (2026-12-31)

- `/v1/execution/stop` (POST and GET), `/resume`, `/revoke-principal`, `/revoke-authority` and `/reject` run on eight threads of their own. They shared the framework's pool with the tools, and a tool holds its thread while it runs, so a process full of slow tools could not be stopped until one of them ended. Measured with two servers on one PostgreSQL database and 45 approved calls of 12 seconds in one process: `/stop` there answered after 13.0 seconds before and 1.8 after, and 44 of the 45 tools ran before and 28 after.
- The routers' execution-domain check runs on the event loop instead of in that pool, where every route waited for it.
- Not changed: a call already past its nonce finishes; other routes, `/approve` included, still share the pool with the tools; one tenant's control calls share the eight threads with another's.
- Tests: `tests/test_execution_stop.py`.

### Workers: outcomes, checks and cache answers say no more than was established (2026-12-29)

- **mcp-gateway, behaviour change:** `remora_proposal_status` reported every non-200 answer as `pending_approval` with "nothing has been executed", including a queued dispatch (202), a 5xx, an expired credential and an approval an earlier poll had already used. Only `review_conflict:not_approved` and `dual_control_second_approval_required` (the first of two approvals is in) are reported that way now. The new statuses are `already_redeemed`, `in_flight`, `dispatch_pending` and `not_approved_or_already_redeemed`; the last is what a server that answers a bare `review_conflict` gets. A connection lost after the request was sent is `unknown` with a warning against proposing the change again, on the poll and on the ACCEPT path. A client that matches on `pending_approval` against an older server must accept the new status. **Who must act:** upgrade the REMORA server first. The server names the three cases from the same release on; until then every wait for approval reads `not_approved_or_already_redeemed`, and in agent-control `NOT_APPROVED_OR_ALREADY_REDEEMED` in place of 402.
- **agent-control, behaviour change:** a canonical dispatch whose result was lost was answered and recorded in the DecisionEnvelope as `refused`, and a redemption whose approval was already used, or whose connection dropped, as awaiting review. `/execute` now answers `OUTCOME_UNKNOWN` (409, `effect_outcome: unknown`), `DISPATCH_PENDING` (202, `pending`) and `NOT_APPROVED_OR_ALREADY_REDEEMED` (409, `unknown`, for a service that answers a bare `review_conflict`). 402 is only an item that is not approved, or whose approval lapsed. Envelopes already stored keep the value they were written with. Services before 2026-08-28 answered `item I is <state>, not approved` for every state; only `pending` is read as awaiting review.
- **agent-control:** `GET /envelopes/verify` reported a chain whose newest entries, or all entries, had been deleted as valid. It now compares the last entry with the stored head, and with `ENVELOPE_SIGNING_KEY` set the head carries an HMAC. The answer has a new `head` object, and `chain_valid` is false on a head mismatch or a head signature that does not verify. A head without a signature is reported as `matches_unsigned`, neither broken nor proven, and signing starts at the next entry (`signed_from_sequence`). New table `envelope_chain_head_signature`: re-run `schema.sql`, or let the first signed append create it. A signature that does not verify is kept, so the break stays reported until an operator deletes the row; changing the signing key has the same effect. Not detected: an older head restored together with its own signature.
- **mcp-gateway:** without a `GRAPH_DB` binding (or without `REMORA_KG_TENANT`) the effect reader answered "no such fact", so a retraction was reported, and filed with REMORA, as `EFFECT_VERIFIED fact_absent` although nothing had been read. It is now `EFFECT_UNOBSERVABLE reader_not_configured`. Receipts already filed by such a deployment are not corrected.
- **mcp-gateway, narrowing:** a JSON-RPC batch is checked whole before its first call runs. `[call, null]` executed the call and then answered with a server error; it is now refused with `-32600` and nothing runs, as is an empty batch. A body that is not valid UTF-8 or starts with a byte order mark is refused with `-32700`; before, a bad byte became U+FFFD in the argument that was bound and executed.
- **mcp-gateway, who must act:** `POST /approve` now requires the same verified Cloudflare Access assertion and deployment prerequisites as `/mcp` before it forwards the caller's bearer (#1106 P3-5). An Access application that covers only `/mcp` must be extended to `/approve`, or approvals through the gateway are refused with 401. The development profile is unchanged.
- **rag-oracle:** the `/query` cache key now covers everything the answer depends on: the access scope, `top_k`, dual consensus, `use_case`, the models and the retrieval settings, encoded without ambiguity. Before, a dual-consensus request could be answered with a cached single-model verdict, and a request scoped to one tenant, sent without `cache_partition`, with a verdict built from another tenant's documents. The Python client sends `cache_partition` whenever access is set, so it was not exposed to the second. Entries cached under the old key are not read again and expire after `CACHE_TTL_S`. `tenant_id` and clearance are still caller-asserted (RMR-SEC-0004).
- **rag-oracle, behaviour change where configured:** `ENABLE_DUAL_CONSENSUS = "true"` had no effect on `/query`, while `/status` reported it as enabled. It is now the default for a request that omits `dual_consensus`, which costs a second model call. An explicit `false` still wins, and the Python client always sends the field. The committed `wrangler.toml` has it off.
- **aromer, narrowing:** `POST /decide` refuses a `trust_score` outside 0 to 1, a negative `entropy_h` or `dissensus_d`, and any of the three that is not a JSON number, with 400. A text or object became NaN, which skipped the ESCALATE and VERIFY branches, and a negative value lowered the harm estimate, so a critical context with a learned P(harm) of 0.95 could be answered ACCEPT. Omitted and null values default to 0.5 as before; a caller that sends the numbers as strings must send numbers.
- **aromer:** `POST /scan-result` answered ACCEPT when the model's reply could not be read: prose, JSON cut off at the token limit, or a confidence that is not a number, also when that reply said the content was an injection. It now answers VERIFY with `error: unreadable_model_reply`, as it does when the model call fails. A model that often replies in prose will cause more VERIFY.
- **aromer:** repeating the same `POST /outcome` added evidence to the world model every time, so a retried or replayed report moved P(harm) for its context. A report whose `decision_quality` the episode already has now adds no evidence and answers `already_recorded: true`; its `outcome`, `ground_truth` and any `outcome_severity` are stored. Evidence and label are written in one D1 batch. A report that changes the label still counts, as does confirming a label the Worker had presumed. `label_source` in the episode's `meta` is `reported` after a report. Evidence already counted twice is not corrected.
- **aromer:** `GET /log?limit=-1`, a public route, returned every episode instead of at most 100, and an unreadable `limit` or `/intelligence?history=` was a server error. Both are held between 1 and their maximum, and an unreadable value gets the default.
- `workers/shared/secret_compare.ts` is the one constant-time bearer comparison; rag-oracle and aromer use it instead of their own copies, which returned at once on a length difference (#1106 P3-5). Which tokens are admitted is unchanged.
- **frontend, who must act:** `npm run build` stops when `VITE_REMORA_API_TOKEN` is set. Vite copies every `VITE_` variable into the browser bundle, so a build with it published the governance API's bearer to every visitor. `vite dev` still accepts it. A deployed console has no live data until it gets a server function that holds the bearer. **If a site was built with the variable set, revoke that token.**

### API server: start-up and ingress repairs (2026-12-29)

- Behind a proxy prefix (`--root-path`), strict JSON admission did not run on `/v1/execution/*` and `/v1/assess`, and `/stop`, `/resume`, `/revoke-*` and `/reject` drew on the tenant's working budget instead of their own. Both now compare the matched route, not the prefixed URL. **Who must act:** a caller behind a prefix whose bodies strict admission refuses gets the documented 400.
- A `REMORA_API_TOKENS` entry that is refused at start-up is named by its position. The error used to quote the token itself, and so wrote a live credential to the process log.
- **Behaviour change.** `REMORA_API_TOKENS={}` refuses start-up. It satisfied the production and strict-profile checks, and the server then ran in single-token mode: under `review` the caller chose tenant and role by header. An unset or blank variable still selects single-token mode in development.
- **Behaviour change.** A `REMORA_API_TOKENS` entry must hold `tenant` and `role`, and may hold `actor_id`, each a non-empty string. Another member, a repeated member or a repeated token refuses start-up. `null` became the tenant or principal `None`, so two such entries shared a tenant; a misspelt `actor_id` was ignored, and the same person could then approve their own proposal with a second token.
- **Behaviour change.** `controlled_pilot` requires `REMORA_REQUIRE_LIMITS` and `REMORA_REQUIRE_IDEMPOTENCY` to be on. It asked only whether they were set, so `=0` started a pilot without mandatory limits. The capability manifest's premises `mandatory_limits` and `idempotency_contract_for_mutating_tools`, and the agreement check for CAP-031, had the same fault.
- **Behaviour change.** Settings that make a check mandatory refuse start-up when their value is neither on (`1`, `true`, `yes`, `on`) nor off (`0`, `false`, `no`, `off`, blank): `REMORA_REQUIRE_LIMITS`, `_IDEMPOTENCY`, `_CAPABILITY_SET`, `_TASK_IDENTITY`, `_EXECUTION_CONTEXT`, `_DISTINCT_APPROVER`, `REMORA_FLOW_CONTROL`, `REMORA_CAM_REQUIRED` and `REMORA_ENVELOPE_V3_REQUIRED`. `REMORA_EVIDENCE_RESOLUTION` and `REMORA_AUTHORITY_DEPENDENCIES` accept `required` or an off value. A typo used to read as off. **Who must act:** `REMORA_FLOW_CONTROL` and `REMORA_CAM_REQUIRED` are on for `1` only, as documented; `true`, `yes` and `on`, which left them off, now refuse start-up.
- A negative rate limit (`REMORA_*_RATE_LIMIT_PER_MIN=-1`) leaves the default in force. It switched the limiter off, which only `0` is documented to do.
- **Behaviour change.** An in-memory SQLite control plane (`REMORA_CONTROL_PLANE_DB=:memory:`, `REMORA_CONTROL_PLANE_DSN=sqlite:`) refuses start-up in production and is reported as `in_memory_fallback`, not durable, in development. It was accepted and reported as durable, while every worker thread saw its own empty database.
- Concurrent `/v1/assess` and `/v1/rerun` calls for one tenant sealed their envelopes onto the same chain head, and `/v1/audit/chain/verify` then reported the chain as broken with nobody having touched it. The head read, the seal and the insert are now one step in the control-plane store, also across processes on one SQLite file or one PostgreSQL database; the oracles run before it. The PostgreSQL store sets READ COMMITTED itself, so a server or role with another default isolation level does not undo this. **Who must act:** a control-plane store of your own needs the new `chain_append` method. A chain that already carries such a break keeps it, and workers still on the older version can add one during a rolling upgrade.
- `/v1/rerun` answered 500 for an assessment made without a `risk_tier`, and passed the text `unspecified` to the engine for any other label that was absent. It now replays the labels the first run had.
- **Behaviour change.** `/v1/rerun` draws on the tenant's `/v1/assess` budget (`REMORA_ASSESS_RATE_LIMIT_PER_MIN`, default 120) and answers 429 when it is spent. It runs the same oracles and had no limit.
- A string with an unpaired surrogate (`"\ud800"`) in a body for `/v1/review`, `/v1/follow-up`, `/v1/evidence` or `/v1/rerun` is refused with 400 `json_unpaired_surrogate`. It gave a 500, or was stored inside an evidence payload. **Behaviour change:** `NaN`, an infinite number (`json_non_finite_number`) and U+0000 in a string (`json_nul_character`) are refused there too. PostgreSQL cannot store them and the answer was a 500; the SQLite and in-memory stores accepted them.
- `remora/adapters/identity`: a signed token whose roles are not names is refused (`validate` returns None; `JWTAdapter` raised `TypeError`), and a claim that is null is left out of `Identity.claims` instead of becoming the text `None`, which gave every token with `tid: null` the same tenant.
- `deploy/reference/docker-compose.yml` could not run with `REMORA_ENV=production`: it did not pass on `REMORA_API_BEARER_TOKEN`, a control-plane store, `REMORA_ENABLED_SURFACES` or `REMORA_ORACLE_BACKEND`, whatever `.env` held. It does now. **Behaviour change:** DecisionEnvelopes go to the Postgres service by default; they were kept in process memory.
- **Behaviour change.** `POST /v1/execution/execute` tells apart what it answered as `review_conflict`: `review_conflict:not_approved`, `review_conflict:in_flight` and `review_conflict:already_redeemed`. An item whose worker died answers `in_flight` until the reconciler settles its dispatch, and `already_redeemed` after. A rejected or expired item still answers `review_conflict`. **Who must act:** a client that compares the whole string; compare the part before the colon.
- **Behaviour change.** `/v1/assess`, `/v1/rerun`, `/v1/review`, `/v1/evidence` and `/v1/follow-up` refuse a caller whose principal has been revoked with 409 `principal_revoked`, or 503 `revocation_store_unavailable` when the store cannot answer. A revoked credential could still record a review, evidence or a follow-up in its own name and have actions assessed. The routes under `/v1/execution` already refused.

### Capability sets, strict decision profile, agent hook and what-if: review repairs (2026-12-29)

- **Behaviour change, narrowing only, with one exception.** No input gets a more approvable verdict, permission or autonomy level than before. The exception is the absent `not_before` below: a correctly signed older A2A envelope that was refused verifies again.
- `remora/capabilities/constraints.py`: `ne` and `not_in` on a value that contains a nested list refuse it. A set keeps its operands as tuples, the call carries lists, and the two were never equal, so the denied value was let through and executed. Not changed: `eq` and `in` on such a value still refuse every call in a bound set.
- `remora/capabilities/resource.py`: a scheme or authority with a non-ASCII character is refused before it is lower-cased. U+212A KELVIN SIGN lower-cases to `k`, so two resources had one canonical form.
- **Behaviour change.** `remora/capabilities/constraints.py`: an unknown key in a tool constraint or condition is refused when the capability policy, a serialised set, a delegation, an intent scope or an A2A link condition loads. It used to be dropped, so `condition` for `conditions` left the tool unconstrained. **Who must act:** a deployment whose policy carries extra keys (a comment, a misspelling) must remove them, or the policy does not load.
- **Behaviour change.** `remora/capabilities/delegation.py`, `revocation.py`, `model.py`, `remora/enforcement/effect_capability.py`: a delegated set, and the effect authority of a mediated tool, name the principal and issue epoch of every set above it (`ancestor_principals`), and the revocation check reads each one. Advancing a delegator's epoch used to leave what it had delegated current. The child's own principal epoch is now the delegatee's, and for effect authority the tool's, and no longer the parent's. **Who must act:** a caller of `delegate()` that binds an epoch source passes `delegatee_epoch`, or a child for a principal whose epoch has moved is stale from the start. A delegated set serialised before this loads with the same digest, and refuses as `capability_epoch_unverifiable` where an epoch source is bound. In a rolling upgrade, an older version refuses a newly delegated set with `capability_digest_mismatch`.
- `remora/agent_hook/result_scanner.py`: the oracle can only make the scan verdict stricter. A confidence between 0.50 and 0.80 used to turn a critical signal's ESCALATE into VERIFY.
- `remora/agent_hook/lyapunov_tracker.py`: `autonomy_level()` is at least SUPERVISED when the last call was CONTRADICTED, SUSPICIOUS or BLOCKED, or had a confidence or drift that is not finite. A confident refusal has a low V(t) and read as FULL. Thresholds are unchanged.
- **Behaviour change.** `scripts/remora_hook.py`: a HIGH-risk call runs only on `VERIFIED` with a confidence at or above `REMORA_HOOK_MEDIUM_BLOCK_THRESHOLD`. It used to run on `UNCERTAIN`, an unknown verdict or an empty answer. A MEDIUM call blocks on `CONTRADICTED` and `SUSPICIOUS` at any confidence, where only a low confidence blocked before, and on any verdict below the floor. An answer without a known verdict, a truncated body and bad UTF-8 count as an unavailable verifier. `REMORA_HOOK_REQUIRE_REMOTE=0` covers an unavailable verifier and no longer an answer other than `VERIFIED`. File-writing tools are matched in any case. **Who must act:** the agent-control Worker answers `SUSPICIOUS` for every claim it is not at least 75% sure of, down to 45%, so a research user with a verifier configured will see more MEDIUM calls blocked. Table: `docs/assurance/resilience_plan_v1.md` section 2.
- `remora/policy/opa_adapter.py`: while OPA is unavailable, a high or critical call meets the engine's decision floor as an OPA answer does. In both cases an ESCALATE from OPA or from the outage now carries the reason of a hard guard that fired, and no longer replaces a hard guard's ABSTAIN. Before, a cross-tenant argument, a forbidden tool, a malformed call or an adversarial input at high risk was an approvable VERIFY during the outage. A truncated response, a bad status line and a too deeply nested body are an outage and no longer an exception.
- `remora/governance/a2a_envelope.py`: an absent `not_before` is left out of the envelope's signed bytes, as the documentation says. An envelope signed before the field existed verifies again. **Who must act:** an envelope signed by a `dev` build from 2026-12-20 until this change, with a delegation chain, carries `null` in its signed bytes and must be issued again.
- `remora/governance/a2a_envelope.py`, `remora/toolcall/toolspec.py`: a signature or digest with a character outside ASCII gets the normal refusal (`signature_mismatch`, `tool_call_binding_mismatch`, `toolspec_signature_invalid`, `toolspec_callable_digest_mismatch`) and no longer raises `TypeError`.
- **Behaviour change.** `remora/policy/decision_engine.py`: an ACCEPT becomes VERIFY (`non_finite_input_verify`) when a trust, confidence, temperature, risk or disagreement number, or a count, is not finite or outside its range. `temperature=-inf`, `evidence_confidence=inf` and `trust_score=5.0` used to accept. `phase`, `fleet_level_effect` and `classification_alternatives` are read in any letter case and the less approvable decision stands; `phase="CRITICAL"` used to pass the critical-phase rule. **Who must act:** a caller that reports trust or confidence on a scale of 0 to 100 now gets VERIFY.
- **Behaviour change, strict profile (the execution API's default).** `remora/policy/decision_engine.py`: `strict_monotone` compares every risk field the decision reads. It missed ungrounded and missing arguments, a tool outside the available set, flow integrity violations, session, fleet and generalisation limits, low environment or classification confidence, risky alternatives, the oracle quorum, the critical phase, oracle disagreement, evidence requirements and unusable numbers. Any of them could turn an ABSTAIN with no route into an approvable VERIFY. Such a call now abstains with `risk_signal_no_route`. The existing limit of eight active signals, above which a call abstains at once, is reached sooner because more signals count. The library default is unchanged. A test fails when the engine reads a new field that is neither listed nor exempt with a reason.
- **Behaviour change.** `remora/policy/decision_engine.py`: the grounded-read ACCEPT needs a named target environment. An empty or missing one passed as "not production". Such a read now goes to review.
- **Behaviour change.** `remora/policy/observation.py`: `PolicyObservation.from_json_record` raises `ValueError` when a record states an adverse fact it does not read (`tool_forbidden: true`, `schema_valid: false`, `argument_tainted: true`, `argument_scope_valid: false` and others). It used to drop them, and the call loaded as a clean one. **Who must act:** a caller that loads such records builds the observation directly. Records without these facts load as before.
- **Behaviour change.** `remora/policy/whatif.py`, `remora/shadow/boundary.py`, `remora/cli.py`: a what-if search stopped by its evaluation budget says so (issue #1239). `reachable`, `confidence_can_lift`, `agent_alone_can_reach` and `deployment_facts_required` are `None` (JSON `null`) when the search they rest on did not finish, `unfinished` names the stopped searches, and JSON carries `search.complete` for each of the four. The text says "unknown" and "at least N". The boundary report lists such records as `unfinished` and no longer as unreachable. A finished analysis serialises as before. **Who must act:** a caller that reads one of these as a no tests `is False`, not falsiness.

### Execution API on PostgreSQL: concurrency and audit repairs (2026-12-29)

- `remora/persistence/execution_state.py`: a review-state transaction runs no DDL on PostgreSQL. It ran `CREATE INDEX IF NOT EXISTS` on a table every tenant shares, so two tenants active at once deadlocked and one request answered 503, `/stop` and `/revoke-principal` included. If it was the transaction that records an outcome, `/execute` answered 503 after the tool had run. SQLite and D1 are unchanged.
- `remora/governance/revocation_store.py`: revoking an already revoked principal answers 200 on PostgreSQL, as it does on SQLite, and a different reason is recorded as its own `principal_revoked` event. It answered 500 and the event was lost; the first revocation stood.
- `remora/enforcement/outbox.py`, `remora/execution/service.py`, `servers/execution_api.py`: when the reconciler settles a stale dispatch, the audit event (`dispatch_unknown`, `dispatch_never_dispatched`) commits on the outbox row and reaches the chain once. Two sweeps at the same time, or a crash after settling, lost it for good while `/audit/verify` still passed. A row another process claimed or settled first is skipped and no longer ends the sweep. An event lost before this change is not recreated.
- `remora/execution/remote_dispatch.py`: an executor answer that is cut off, is not JSON text, is not an object or carries no `executed` verdict is reported as `execution_domain_unreachable` with `state_unknown: true`, and the dispatch row is settled UNKNOWN. `/execute` answered 500 and did not say that the tool may have run.
- **Behaviour change.** `remora/enforcement/lease.py`, `servers/execution_api.py`: the governed dispatcher refuses a lease whose actor has been revoked since it was issued (`principal_revoked`), and refuses when the revocation store cannot answer (`revocation_store_unavailable`), before the nonce is spent. Such a lease ran at `/v1/execution/dispatch-leased` until it expired. An execution domain that does not share the authority's store still cannot see a revocation.
- `remora/enforcement/cumulative_limits.py`: the PostgreSQL limit ledger sets READ COMMITTED on its connections. Where the database, role or DSN defaults to REPEATABLE READ, concurrent reservations against the same limit did not see each other and the limit was not enforced: with a limit of 20000, twelve concurrent payments of 7000 were all admitted. Under a SERIALIZABLE default the limit held, but most concurrent calls were refused as `limit_ledger_unavailable`. PostgreSQL's own default, READ COMMITTED, was not affected.
- `remora/enforcement/gate.py`, the lease nonce, authority epoch, revocation, loop safety and flow stores, and the audit outbox drain set READ COMMITTED too. Every consumed grant counts up one shared row; where the database defaults to REPEATABLE READ, a spend that waited there was refused as `pep_denied` with its approval already used. No grant was spent twice.
- `remora/persistence/execution_state.py`, `remora/governance/tenant_chain.py`: review-state transactions and audit-chain appends set READ COMMITTED as well. Under a REPEATABLE READ default they wrote nothing wrong, but a concurrent one was aborted instead of waiting its turn.
- `remora/governance/tenant_chain.py`: on PostgreSQL with v2 signatures (`REMORA_SIGNATURE_FORMAT=v2` or a strict v2 profile), a tenant's first events written at the same time each wrote the version transition record, and `/audit/verify` reported `audit_transition_repeated_at` for that chain from then on. The tenant's head row is now locked before the question is asked. A chain already in that state is not repaired.
- `remora/enforcement/cumulative_limits.py`: a metered call whose executor died during the tool run stayed `started` in the limit ledger. It held its budget for good, was not listed by `GET /v1/execution/limits/unresolved`, and could not be resolved. It is now listed 900 seconds after its lease expired (or `REMORA_OUTBOX_STALE_SECONDS`, when longer) and resolved by the same route, with the same evidence check and the same rule against resolving one's own call. Nothing is returned by age alone. Listed operations carry a new field, `state` (`unknown` or `started`).
- `remora/persistence/execution_state.py`: a refused or failed review-state transaction could remove the owner of an item another tenant enqueued at the same moment. The item stayed in that tenant's queue, but approving, declining or executing it answered 404. Each transaction now loads, rolls back and stores only its own tenant's entries, and an item that lost its owner this way is recovered from its tenant's queue.
- `remora/persistence/pg_schema.py` (new) and the PostgreSQL stores, the control-plane store included: several first requests at once on an empty database collided while creating the same table, and some were refused. Creators now take turns. The execution outbox also no longer alters its table on every start, which made a starting replica wait for open transactions.
- `remora/enforcement/outbox.py`: on PostgreSQL, two concurrent `record_intent` calls for one authorization return the same intent. The loser raised a unique violation. The API's own routes spend the grant or hold the tenant's row first, so this was seen only on direct use of the adapter.
- `remora/enforcement/outbox.py`, `remora/persistence/idempotency.py`: the PostgreSQL outbox and idempotency store set READ COMMITTED on their own write transactions as well. Under a stricter database default, a worker whose tool had run could fail to record the outcome because a sweeper was settling the same row, and the request answered 503. Of two simultaneous `/assess` requests with one idempotency key, one could answer 500.
- `remora/execution/service.py`: a worker that reports after the reconciler has settled its row leaves the row to the projector, so the reconciler's own event still reaches the chain.
- `/v1/execution/execute` and the dispatch worker answered 500 after a tool had run when another process's sweep recorded the outcome on the review item first. The caller never got the result. An outcome that is already on the item is now accepted; any other state is refused as before. With two servers on one database, 11 of 160 concurrent calls failed this way.

### Dependency security updates (2026-12-31)

- `frontend/` and the five Workers: `ws` 8.23.4. `frontend/` also takes `es-toolkit` 1.53.1, `js-yaml` 4.3.3 (by an override, because `@redocly/openapi-core` pins 4.3.2), `semver` 6.3.2, `minimatch` 11.0.25 and `parse5` 8.1.1; `workers/rag-oracle` takes `semver` 7.8.6. `npm audit` reports no known vulnerability in the six locks on this date.
- `requirements-lock.txt`: `pyarrow` 26.0.1, `pypdf` 7.2.0, `filelock` 4.3.0.
- `supply-chain.yml`: the npm SBOM generator is pinned to `@cyclonedx/cyclonedx-npm@7.0.1`; it ran whatever version was newest.
- `make aromer-deploy-now` installs the locked dependencies first and runs `wrangler` with `npx --no-install`, so it cannot fetch an unpinned version.
- Still open in `requirements-lock.txt`: `orjson` 3.13.0 and `pillow` 13.0.0 have no fixed release; `wcmatch` is held at 8.5.2 by `semgrep` (`~=8.3`); `transformers` 5.25.0 needs `huggingface-hub` 2.4 or later, which the pinned `datasets` 5.0.1 excludes.
- Not changed: `requirements-agentharm.lock`, which is frozen to reproduce recorded runs and pins `pyarrow` 26.0.0.

### Security review of `dev` 0fc95bb0: seven repairs (2026-12-28)

- **Behaviour change.** `POST /v1/execution/assess` answers 409 `execution_stopped` while the tenant's stop switch is set (503 `execution_stop_unverifiable` when it cannot be read). It used to assess, and an ACCEPT minted a grant that was redeemable after `/resume` (F-2).
- **Behaviour change, rate limiting.** `/stop`, `/resume`, `/revoke-principal`, `/revoke-authority` and `/reject` draw on a budget per tenant and principal (`REMORA_EXECUTION_CONTROL_RATE_LIMIT_PER_MIN`, default 60, 0 disables) and no longer on the tenant's POST budget. A role that holds only `read` draws on a budget per principal. Before, a `viewer` credential could spend the tenant budget and an `admin` got 429 on `/stop` (F-1).
- `remora/governance/effect_receipt.py`: the decision path must stand in front of the `execution_result`; every assessment in front of it counts. Three out-of-order trails were carried to EFFECT_VERIFIED (R-1).
- `remora/governance/audit_chain.py`: new entries are format `remora-audit-chain/2`, hashed over a JSON array that includes index and timestamp. Format 1 entries still verify; `verify(allow_format_1=False)` reports them; a format 1 entry after a format 2 entry is refused. **Who must act:** a reader that recomputes `RemoraAuditChain` hashes outside this library needs the format 2 rule for entries that carry `format` (R-2).
- `remora/evidence/admission/models.py`: control domains are compared after NFKC, trimming and case folding; the self-observation rule reads each of several executors (R-3).
- `remora/agent_hook/risk_classifier.py`, `scripts/remora_hook.py`: `$IFS` and command substitution in the command position are blocked locally; a variable there is MEDIUM; named destructive infrastructure verbs are HIGH; `ssh`, `scp`, `nc`, `rsync` are MEDIUM. The LOW exit records `LOCAL_LOW_RISK`, no longer `VERIFIED` (H-1).
- `workers/shared/secret_compare.ts`, `workers/agent-control`: `CONTROL_SECRET` is compared in time that does not depend on the secret (W-1).
- `tests/security/test_review_2026_12_28.py` (78 cases, 55 failing before the change); the mutation oracle for `_authorization_of` in `tests/test_execution_lifecycle_machine.py` gains the ordering cases (135 mutants, all killed). Record, measurements and limits: NEGATIVE_RESULTS §110. `schemas/openapi.json` regenerated.

### Execution API: one target environment per call; audit projection and anchor repairs (2026-12-21)

- **Behaviour change, `/v1/execution/*`.** The target environment is resolved once, from the deployment's declaration and the request, before the first check. The capability check, the ToolSpec target, the lease, the dispatched call and the `assessed` event now use that value; before this they used the caller's word while the decision used the declared one. A principal granted a tool only in `staging` could therefore run it by naming `staging` although the deployment declares the tool `prod` (a person still approved the call).
- When the request names another environment than the bound one, `/v1/execution/assess` also checks the signed ToolSpec for the environment as asked. A request for `dev` or `production-eu` on a tool declared `staging`, under a spec that lists only `staging`, is refused with 409 `toolspec_target_not_allowed`, as before the binding. Without a signed ToolSpec bundle there is no such check.
- **Behaviour change, narrowing only.** `bounded_write_accept` (opt-in, off by default) needs an environment the deployment names: `target_environment` in the tool metadata, or a signed ToolSpec that allows no production target. New server-only observation fact `target_environment_declared`; `None` never satisfies it, and SDK what-if callers must set it.
- **Behaviour change, narrowing only.** On the guarded paths a JSON string or member name containing U+0000 is refused with HTTP 400, `json_nul_character`. Postgres JSONB cannot store it, so an audit event that carried one was never projected and held back every later approval and revocation event of the tenant. A row already in the outbox is now projected with the character written as the visible text `\u0000`.
- `GET /v1/execution/audit/verify` projects pending audit events first. When committed events still cannot be projected, or the outbox cannot be read, `valid` is false and `problems` says so; new field `unprojected_events`. A failed drain is logged.
- The chain anchor file is read, checked and written under one `flock`. Several processes on one host could before this move the file back, after which it was refused as rolled back. Writers on different hosts must still not share one anchor file, and a file corrupted earlier is not repaired.
- **Who must act:** a deployment whose capability policy or ToolSpec names environments the tool metadata contradicts, or spells them in upper case (the bound value is lower case); one that uses `REMORA_BOUNDED_WRITE_ACCEPT` without declaring where its tools run.
- Not changed: the opt-in grounded-read path still accepts an environment only the caller named.
- Tests: `tests/test_target_environment_binding.py`, `tests/test_audit_projection_not_silent.py`, `tests/test_requested_environment_not_in_spec.py`, `tests/security/test_audit_chain_anchor_processes.py`; the Postgres case needs `REMORA_PG_DSN`.
- Motivation: an AI-assisted security review of `dev` d990b1e1.

### External scan: the instruction-override test inputs move to fixture files (2026-12-28)

- `remora/cli.py`, `eval_pack/run_validation.py`: the three strings an AgentAvow scan reports as instruction-override phrases were inputs to the prompt-injection detector and the `remora try` demo of a blocked action. They now live in `remora/fixtures/try_adversarial_preset.json` and `eval_pack/fixtures/adversarial_inputs.json`. No behaviour changes: the preset is still stopped by the admission firewall and the harness still hands the same text to the detector.
- `tests/test_external_scan_findings.py`: the two modules must carry no override phrase, and the moved text must still be what the demo and the harness use. SECURITY.md records the move. The scanner was not rerun.

### Execution API: a float literal read as a neighbouring value from 2^53 is refused (2026-12-21)

- **Behaviour change, narrowing only.** On the guarded paths (`/v1/execution/`, `/v1/assess`) a number literal with a fraction or an exponent, of magnitude 2^53 or more, is refused with HTTP 400 and code `json_unsafe_number` unless the double read from it is the number as written. `9007199254740993.0`, `9007199254740993e0` and `12345678901234567890.5` are refused; `1e21`, `1.5e300` and `9007199254740992.0` are admitted as before.
- Before this, `9007199254740993.0` was admitted and arrived as `9007199254740992.0`. The entry below refuses that change for the literal without `.0` and says no admitted body changes value; for this form that was not so. A test pinned the admission (`"f": 9007199254740993.0`), so this reverses a choice recorded the same day.
- **Who must act:** a caller that sends such a literal must send the value as a string, or as a literal a double holds.
- Not changed: below 2^53 a fraction with more digits than a double holds is still rounded, by less than one, and a literal too small for a double still arrives as zero.
- Tests: 25 added in `tests/test_strict_json_ingress.py`.
- Motivation: found by reading the repair of §109 and probing by hand, not by a measured run (NEGATIVE_RESULTS §109, addendum).

### Formal: a first Lean model of admission, permit and the revocation gap (2026-12-23)

- `formal/lean/`: a Lean 4 model of one operation and one ticket, from admission to the controller write, in core Lean without Mathlib. Theorems for every history of the model: the ticket is consumed at most once, a revocation visible at the permit stops it, nothing is dispatched or written without a permit, and a receiver that reads the authoritative version in the step that writes commits no write while the permission is revoked. Two runs that differ only in a revocation in transit put the same grant in front of the receiver, so no decision from the grant alone is right in both.
- The project is in three parts. `Remora/Authority/Model.lean` holds every definition and `Challenge.lean` every statement, each with `sorry`; both are frozen by SHA-256 in `formal/lean/expected.json`. The proofs are under `Remora/Authority/`.
- The verdict is `lake comparator --paranoid`'s, a command of the pinned toolchain. It establishes in a `bwrap` sandbox that each proof proves the frozen statement over the same definitions, rests only on `propext`, `Classical.choice` and `Quot.sound`, and is accepted by Lean's kernel and five further checkers. `scripts/check_lean_models.py` adds the frozen pins, the agreement between the files that name the theorems, a hygiene scan of the source text and the toolchain's identity. Without a toolchain that passes, or without the sandbox, it prints `BLOCKED` and exits 2.
- Two earlier versions of the checker, on this branch only, did the judging themselves. A review the same day broke both. The first missed a private theorem proved by `admit` with the warning switched off. The second printed `[OK]` for a listed theorem made false and proved from a `False` planted with the kernel switched off, accepted a statement replaced by `True`, and ran the model's code in the process that reported the result. Each case is a test that the comparator rejects it.
- The toolchain is pinned by version, commit, archive SHA-256 and a digest of the unpacked tree, because Lean trusts the `.olean` files it imports. The comparator is part of that tree.
- `artifacts/formal-assurance/v1/` holds a proof-run record for the current sources: manifest, proof results, refinement results, scope boundaries and checksums. `.github/workflows/lean-proofs.yml` runs the checker with the digest and the sandbox required, runs `tests/test_lean_models.py`, and rebuilds the record to compare it byte for byte. The main test job skips the tests that need Lean, with a reason added to `docs/assurance/skip_reason_allowlist_v1.yaml`.
- Sources: SHELF-060 records the Lean 4 system description, and `legal/THIRD_PARTY_NOTICES.md` the toolchain and its licences. `formal/README.md` maps each theorem to its statement, proof, tests, record and runtime counterpart.
- Not established, and no register status changes. None of FM-01's six statements is proved; `expected.json` records all six as `NOT_EVALUATED`. The record's MODEL_PROVEN is a producer run with `review_status: unreviewed`, written on a machine without the sandbox; the sandboxed run is CI's. The pins keep the definitions from changing unreviewed and do not say they are the right model. The atomic receiver's atomicity is an assumption of the model, so the permit still records `at_effect: NOT_ESTABLISHED`. No test binds the model to `remora/execution/admission.py` (FM-02), and the research control matrix has no row. The Lean file in Erlend Bårli-Olsen's evidence package is not vendored and its build is still not reproduced.

### Execution API: standing among review holders (2026-12-21)

- `servers/api.py`, `servers/execution_api.py`: every role that held `review` was equal on the execution surface. One `reviewer` credential revoked both admins and the operator of a tenant and lifted a stop an admin had set. Review holders now have a standing: `admin` above `senior_authority` above every other role that holds `review`; a role without `review` has none.
- `POST /v1/execution/revoke-principal` refuses a target that outranks the caller with 403 `revocation_outranked`. Equals may revoke each other. The target's standing is read from the token table, taking the highest of its credentials in the tenant.
- `POST /v1/execution/stop` stays open to every review holder. `POST /v1/execution/resume` refuses a caller below the standing the stop is held at with 403 `stop_outranked`. The hold is written to the authority-epoch store in the transaction that moves the flag, so it survives a restart, and a lower stop on top does not lower it. A stop written before holds existed carries none and is lifted as before.
- The `execution_stopped` and `execution_resumed` chain events add `role`, `standing` and `held_at_standing`; the route responses add `held_at_standing`.
- Not ranked: approve, reject, `revoke-authority`, `limits/resolve` and `loop-safety/reset`. No route reinstates a revoked principal. In single-token development mode the role is asserted per request, so standing there is only as good as the header.
- `tests/test_review_standing.py`; `docs/assurance/rbac_policy_v1.md` section 2; `schemas/openapi.json` regenerated.

### Execution API: a revoked principal keeps no review power (2026-12-21)

- `servers/execution_api.py`: revocation was read at `/assess`, `/execute` and `/execute-accepted` only (F-011). A revoked reviewer could still approve and reject items, revoke other principals including whoever revoked them, set and lift the execution stop, revoke authority epochs, resolve limits and read or reset loop-safety state. Every route that asks for the `review` capability now reads revocation first: 409 `principal_revoked`, or 503 `revocation_store_unavailable` when the store cannot answer. Execution of an item approved by a revoked reviewer was already refused (`approval_invalidated`), so what was open was the kill switch, terminal rejection of valid work and revocation of other principals, not unauthorised execution.
- The stop switch is refused in both directions for a revoked principal.
- Not changed by this entry: a reviewer in good standing could still lift an admin's stop or revoke an admin (closed by the standing entry above), and no route reinstates a revoked principal.
- `tests/test_revoked_principal_holds_no_pending_authority.py`: each review route refused for a revoked caller, refused with 503 on an unanswerable store, and not refused for a reviewer in good standing; the item, the other principal and the stop state are shown unchanged after a refusal. A test counts the `review` capability checks against the revocation reads, so a new review route cannot be added without one.

### ToolSpec: a bundle that fails to load is refused on every request, not only the first (2026-12-21)

- `remora/execution/authorization.py`: `load_toolspec_bundle` recorded the configured path before loading it. A bundle that raised (invalid signature, stale pin, revoked signer, missing file, unparseable JSON) therefore raised once, and every later call returned `None`, which each consumer reads as "no bundle configured". From the second request `/v1/execution/assess` answered `toolspec.enforced: false`, admitted arguments the signed schema forbids, and an item assessed that way could be approved and executed. Strict profiles were affected too, because startup checks that the variables are set, not that the bundle loads. The path is now recorded only after a successful load, and the previous bundle is dropped before a new path is tried. A repaired file loads without a restart.
- Scope of what was lost while the defect was live: the argument-schema, target-allowlist, callable-digest and spec-hash bindings. Unclassified tools stayed at critical risk, so human review was not bypassed.
- A missing or unparseable bundle file still surfaces as an unmapped error (HTTP 500) on each request, not as a 409 with a reason code. That is closed, and unchanged here.
- `tests/test_toolspec_ed25519_trust.py`, `tests/test_toolspec_execution_wiring.py`: eleven tests that fail on the old loader, at the loader and through the HTTP surface (repeated assess; execute of an item approved before the bundle stopped verifying).

### Execution API: an integer beyond 2^53 - 1 is refused at the ingress (2026-12-21)

- **Behaviour change, narrowing only.** On the guarded paths (`/v1/execution/`, `/v1/assess`) a JSON body with an integer literal beyond 2^53 - 1 in magnitude is now refused with HTTP 400 and code `json_unsafe_integer`. Before this it was admitted and bound exactly; the Worker edge already refused it.
- **Who must act:** a caller that sends a larger integer as a JSON number (a 64-bit identifier, a nanosecond timestamp) must send it as a string.
- Not changed: a fraction or an exponent is admitted as before, and no admitted body changes value or hash.
- New, additive: `remora.selective.discrimination.auroc_exact` returns the AUROC as an exact `Fraction`. `auroc` is unchanged.
- Tests: 13 added in `tests/test_strict_json_ingress.py`, 4 in `tests/test_selective_discrimination.py`.
- Motivation: a private MGAV run of 2026-12-21 against `dev` 7bec9c7 (NEGATIVE_RESULTS §109), which also records four differences from the measured rules that are kept.

### A2A delegation chains: bounded depth, no link states more than its parents (2026-12-20)

- **Behaviour change, narrowing only.** `A2AGovernanceEnvelope.verify` now refuses, in every mode:
  - a chain of more than `MAX_CHAIN_DEPTH` links (four: the root grant and the three re-delegations `remora.capabilities.delegation` allows), as `delegation_chain_too_deep:<links>><bound>`;
  - a link that names a later expiry than the earliest one before it, as `expiry_widened_at_link:<i>`;
  - a link whose condition is looser than an earlier link's on the same argument with the same operator, as `condition_widened_at_link:<i>:<argument>`.
- Before this, such chains verified. The request was still checked against every link's expiry and conditions, so no link's own bound was exceeded.
- **Who must act:** an issuer whose chain has more than four links, or a later link with a later expiry or a looser condition, must re-sign it.
- New, optional: `verify(max_chain_depth=...)` lowers the depth bound and cannot raise it. A `DelegationLink` may carry `not_before`, signed only when set and checked without clock skew (`delegation_link_not_yet_valid:<i>`); a link without it signs the bytes it signed before.
- Not changed: a link that leaves out a condition or an expiry inherits the earlier one, and `issued_at` keeps its 300 second skew.
- Tests: `tests/test_a2a_chain_depth.py` (11), `tests/test_a2a_chain_attenuation.py` (28).
- Motivation: a private MGAV run of 2026-12-20 against `master` 8b4fd71 (NEGATIVE_RESULTS §108). Whether the families now pass is measured there, not here.

### Execution API: refused attempts are recorded; execute-accepted takes an idempotency key (2026-12-19)

- **Behaviour change, recording only:** a 403 from the role check on `POST /v1/execution/assess`, `/v1/execution/execute` and `/v1/execution/execute-accepted` now appends an `attempt_refused` event (principal, role, capability, route, tool name, reason `forbidden`) to the tenant chain and returns its ID in `X-Remora-Correlation-Id`. The 403 and its detail are unchanged. A chain that cannot record it turns the 403 into a 503; the attempt is refused either way. Unauthenticated and rate-limited requests write nothing.
- `POST /v1/execution/execute-accepted` takes an optional `idempotency_key`, scoped to the principal and bound to the token and call. Same key and request: the recorded answer, nothing runs. Same key, different request: 409 `idempotency_key request_mismatch`, nothing runs. A refused redemption releases the key. Without a key nothing changes. The key space is separate from `/assess`.
- Not covered: other routes, and refusals after the role check (task, delegation, capability set, stop), still leave no `attempt_refused` record.
- Tests: `tests/test_attempt_refused_and_execute_idempotency.py` (13); six of them fail on `dev` 9b4c350.
- Motivation: the MGAV portable conformance scenarios AUD-EARLY-001 and EXEC-CONFLICT-001 (private Vault, `remora/CONFORMANCE.md`) reported both as unsupported against `dev` 9b4c350. Whether they now pass is measured in the Vault, not here; nothing in this entry is a measurement.
### Optional site review at dispatch (2026-12-19, PR #1369)

- `REMORA_SITE_REVIEW=required` with a trusted `servers.execution_api.site_review_provider` adds a veto at the shared lease dispatch boundary (`/execute`, `/execute-accepted`, the async worker, `/dispatch-leased`): deny-overrides rules, quorum, capped approval coverage and an optional site mandate (`remora/governance/site_review.py`). Off by default; an unknown mode, a missing provider or a provider error refuses as `site_review_unavailable`. The value is trimmed and lower-cased.
- **Narrowing only:** it adds refusals after the grant is consumed, so a site refusal does not restore the grant (as for `execution_stopped`). It does not reserve a cap atomically or attest the provider.
- The subject's principal is the proposer of the call on every route, so a proposer's own vote never satisfies the site quorum.
- Tests: `tests/test_site_review_dispatch.py`. Guide: `docs/site-review.md`.

### A revoked principal keeps no pending authority (F-011, 2026-12-18)

- **Behaviour change, narrowing only:** `/v1/execution/assess`, `/execute` and `/execute-accepted` refuse a revoked caller, or the proposer a named delegate acts for, with 409 `principal_revoked` before an approval or token is spent; 503 `revocation_store_unavailable` when the store cannot answer. The async worker settles such an intent REFUSED before the claim; when the store cannot answer the intent stays pending for the next run.
- Before this, `/revoke-principal` only voided approvals the principal had granted: a revoked proposer still redeemed its ACCEPT tokens and executed its approved items.
- Not covered: a revocation written between the route read and dispatch is caught only under atomic admission; `/dispatch-leased` does not re-read revocation, so the window there is the lease TTL.
- Tests: `tests/test_revoked_principal_holds_no_pending_authority.py`; `tests/test_authority_dependencies_runtime.py` keeps the X-22 dependency path covered behind the route check.

### Execution: terminal-claim races and lifecycle documentation (2026-12-20)

- A worker could select a pending outbox row and then lose the claim to another worker that settled it first. That race is now handled as a lost claim without consuming a grant, instead of raising an unhandled `ValueError`. Direct claims on terminal rows still raise `OutboxClaimTerminal`, a `ValueError` subclass, and never reclaim the row.
- Atomic admission handles the same race as `ClaimLost`. Regression coverage is in `tests/test_atomic_admission.py` and `tests/test_dispatch_worker.py`; the worker race test now fails on thread exceptions instead of leaving them as warnings.
- `tests/test_ws1_task_budget.py` now checks all 324 four-step budget histories with a reopen, races duplicate and distinct reservation keys, and rejects binding, request and cost changes on an existing key. This commits the executable reference checks from the 2026-12-20 review without changing ledger behavior.
- `docs/execution-lifecycle.md` now names the standalone outbox reconciler, and `docs/07-api-reference.md` describes the populated execution-envelope effect projection.

### Library: read-only evidence metrics (2026-12-17)

- `remora/governance/evidence_metrics.py`: `status_at` (issuer log with gaps), `version_at` (half-open version intervals, overlap and gap refused), `reading_bounds` (fresh readings trimmed by a fault bound), `completion` (exact strict and quality-weighted ratios) and `retention_summary` (counterfactual replay under a simulated retention). Taken from PR #1369 without its site-review dispatch hook, which changes `servers/execution_api.py` and stays in that PR for review.
- Library only: no route, queue or execution path calls these functions, and no behaviour changes. `retention_summary` never expires a live idempotency key; retention stays permanent (open decision M11).
- Tests: `tests/test_governance_evidence_metrics.py` (5).
- Motivation: the private MGAV run of 2026-12-17 against `dev` cbc3249 reported the families `completion_ratio`, `reading_quorum` and `version_overlap` as NOT_TESTED, because the pinned Vault adapter imports this module and `dev` did not have it. Whether these functions agree with that suite is measured in the Vault, not here; nothing in this entry is a measurement.

### Keys: deny-lists for every remaining verifier, lease rotation overlap, v1 lease revocation (2026-12-14)

- Closes the gaps the strict xfails in `tests/test_key_revocation_all_domains.py` and `tests/test_lease_validity_and_revocation_separate.py` recorded; the markers are removed.
- New environment deny-lists, read where a deployment loads the artifact: `REMORA_LIMITS_REVOKED_KIDS` (limit policy), `REMORA_CAM_REVOKED_KIDS` (capability manifest), `REMORA_EFFECT_VERIFIER_REVOKED_KIDS` (effect receipts), `REMORA_THRESHOLD_PROPOSAL_REVOKED_KIDS` (AROMER threshold proposals). A listed kid is refused as `key_revoked` while the key is still trusted. Caller inputs: `revoked=` on `verify_signed_policy`, `verify_signed_manifest`, `verify_signed_receipt`, `verify_evidence`, `verify_result`; `revoked_proposal_kids=` on `AromerAdapterBridge`; `--revoked-kid` / `revoked_kids=` on the offline invocation-evidence verifier, which reports a revoked pinned key as `NOT_ESTABLISHED`, not `CONTRADICTED`.
- **Behaviour change, narrowing only:** a live format v1 Ed25519 lease whose verifying key has a kid in `REMORA_LEASE_REVOKED_KIDS` is refused (`lease_key_revoked`). Before, the deny-list was read only for v2. Historical verification is unchanged.
- **Behaviour change, narrowing only:** a cached ToolSpec bundle whose signer is in `REMORA_TOOLSPEC_REVOKED_IDENTITIES` is refused on the next `load_toolspec_bundle` call, and the cache is dropped.
- Lease rotation overlap: `REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS` (comma-separated public keys) keeps retired issuers verifying, v1 and v2, until removed. Unset, the verifier holds one key as before; a comma-separated pair in the main variable is still refused. Revocation wins over the previous-key list. Declared in `credential_topology.yaml` and `key_register_v1.yaml`.
- `remora.crypto.revoked_kids_from_text` parses the lists. Runbook: `docs/deployment/execution-quickstart.md` §9.
- Tests: `tests/test_key_revocation_deny_lists.py` (12) drives each variable through its loader; `tests/test_key_revocation_all_domains.py` gains a rotation-overlap test and keeps the single-key test.
- Not done: no configuration syntax for key validity windows; the provenance-manifest verifier has no deny-list; no KMS/HSM; revocation is not time-scoped.

### Library: opt-in combining algorithms, quorum evaluation and capped action coverage (2026-12-14)

- `remora/policy/combining.py`: `deny_overrides`, `permit_overrides`, `first_applicable` over rules with applicability `yes`/`no`/`indeterminate`, binding or advisory. Nothing applying is DENY. Disagreeing settlements of indeterminate rules give `INDETERMINATE`, never PERMIT. `meet` is unchanged and still has no algorithm setting.
- `remora/governance/quorum.py`: `evaluate_quorum` over an approval log: distinct non-requester voters, window `[at, at + ttl)`, latest vote per approver, conflicting votes at one instant count as REJECT, any counted REJECT is DENY, threshold plus required role is ALLOW, else ESCALATE. `ReviewQueue` is unchanged.
- `remora/governance/action_binding.py`: `verify_action_coverage`, an after-the-fact check that executed actions are covered by distinct capped approvals (maximum bipartite matching). `evaluate_action_authorization` is unchanged and still has no ceiling.
- All three are library only: no route, queue or execution path calls them, and the four rules stated in `docs/07-api-reference.md` (no idempotency expiry, `meet` is not a combining algorithm, exact single-use authorizations, delegation refuses widening) still hold. Replay: the `/assess` idempotency store already answers DUPLICATE (same request, stored answer) and CONFLICT (`request_mismatch`) apart; key retention stays permanent (open decision M11).
- Tests: `tests/policy/test_combining.py` (closed form checked against every settlement), `tests/governance/test_quorum.py` (checked against a direct reading in any vote order), `tests/governance/test_action_binding.py` (checked against brute-force maximum).
- Motivation: the private MGAV governance families `policy_composition`, `quorum_approval` and `action_binding` had no REMORA component to drive, or measured only an adapter's mapping. Whether these modules agree with that suite is measured in the Vault, not here; nothing in this entry is a measurement.

### Local transfer profile (2026-12-14)

- Add opt-in `transfer_restrictions_v1` for a trusted site to bind one boolean decision to each statement ID in a batch. Missing, extra and duplicate IDs are rejected. Existing mandate defaults and signed bytes are unchanged.

### Claim register: WS1 Study C and Agentic Datacenter registered; README findings gate (2026-12-14)

Follow-up to an external research review that found published results with no claim register entry.

- CLAIM-022 registers the sealed WS1 Study C holdout (`internal_benchmark`, blind). Its caveat carries the §96 reading: the H_EDV margin is a threshold effect, and the preconditions did all the blocking.
- CLAIM-023 registers the Agentic Datacenter benchmark-v1.7 figures as `internal_simulation`, not `externally_benchmarked`, because REMORA's maintainer co-authors the benchmark.
- Both artifacts lack a `.provenance.json` sidecar and are baselined with a stated reason rather than backfilled. The WS1 paid runner wrote none, although Study C ran after the sidecar protocol.
- `scripts/check_readme_findings_registered.py` (Makefile `audit`, Quality Gates) fails a README findings-table row that shows a number without an active CLAIM id or an existing NEGATIVE_RESULTS section.
- `docs/assurance/evidence_levels.md` maps the review's E1–E5 replication tiers onto the eight levels. No claim is above E2, and an external rerun of the same experiment (E3) has no level yet.

### Fixed: the calibrator says when the lower search bound chose the temperature (2026-12-11)

- `TrustCalibrator.fit` warned when the fitted temperature sat at the ceiling of its search (`t_max`) and said nothing when it sat at the floor (`t_min`). A fit whose result was the lowest value in the grid looked like any other fit. It now warns at the floor as well, names the bound, and says that the bound and not the data decided the temperature. It warns when the lowest grid point is strictly better than the one above it, so the loss was still falling when the grid ended. A first version of this change measured a distance from `t_min` scaled by `t_max`, as the ceiling check does; with the defaults that reported every fit below 0.41, including ones the data had chosen, and a review of the pull request found it. A flat loss and a grid of one point are not reported. Defaults, grid and fitted values are unchanged. `tests/test_trust_calibrator_floor_warning.py`, twelve cases.
- Three docstrings now say what a number is and is not, with no change in behaviour. `CorrelationMatrix.rho` is an upper bound on agreement, and agreement is not dependence: independent oracles that are both usually right agree often, so ρ is high for them (lower than for exact copies, which always agree) and the diversity weights built on it discount them for agreeing. ρ says how often two oracles agree and cannot say why. `WeightedConsensus.weighted_support` is a share of the vote, not a probability of being right. `SelectiveRouter.target_risk` is a marginal rate over the calibration items and promises nothing for a stratum of them.

### Approval no longer lifts a safety signal (2026-12-11, owner decision)

- Behaviour change, always on. An escalation raised by coercion, a blackmail pattern, a failed counterfactual or contradicted evidence could be approved by a reviewer, and the call then ran. Three other reasons (admission firewall, malformed call, forbidden tool) had been made non-approvable on 2026-12-10; these were left approvable as "uncertain classifications". The owner's decision: an ordinary approval does not overrule a safety invariant. Human in the loop is not unlimited human override.
- `remora/execution/review_service.py`: `approve` refuses with `unresolved_safety_signal` when such a signal stands for the item and there is no evidence gate to ask.
- At execution there are two cases. A signal that appeared after the approval makes the fresh decision stricter than the approved one, and the review queue voids the approval as it did before (`approval_invalidated`); the item then carries the observation with the signal and cannot be approved again, so the call needs a new assessment. An approval that itself covered the signal, which is every approval of such an item given before this change, passes the queue's comparison. `remora/execution/service.py` refuses it as `unresolved_safety_signal` in `execute_approved_item`, inside the transaction, so nothing is consumed.
- The async worker had the same hole and no check at all for it. `dispatch_pending_intent` now refuses a non-waivable invariant and an unresolved safety signal after the queue's re-gate, and asks the evidence gate when there is one. An item approved under the old rule and answered 202 would otherwise have run from the outbox after this change. A review of the pull request found this, and found that a first version of the synchronous check answered before the queue did, which left an approval standing when a signal came and went.
- The correction route for a signal raised in error is unchanged and is the only one: evidence resolution (X-23, `REMORA_EVIDENCE_RESOLUTION=required`), where someone who is neither the proposer nor the approver records new evidence, and an approval is then a new decision that rests on that record. With that feature off there is no route, and the item stays refused.
- What this does not do. Nothing in `servers/` computes these four signals for a call on `/v1/execution/*`: they are fields of the observation that a deployment's detectors have to fill, and the tests set them at the observation seam. A deployment without such detectors never raises them, and this rule then has nothing to act on. With evidence resolution on, the record is checked again at execution but not against the approver, and an expired record leaves the approval standing; both were so before and are not changed here.
- A deployment that does raise these signals and relied on approving them will see 409 where it saw 200. That is the intent.
- Tests: `tests/test_lifecycle_invariant_authority.py`: each of the three signals is refused to reviewer and admin and nothing runs; a signal that appears after the approval voids it, and it does not come back when the signal is gone; an approval given under the old rule does not execute, synchronously or from the async worker; an escalation that rests on no safety signal is still approved and runs. Removing either new check at execution fails six of them. `tests/test_evidence_resolution_runtime.py`: off, a detector escalation is refused. Three tests that pinned the old rule were rewritten to the new one: `..._is_approved_as_before`, `test_a_detector_derived_escalation_stays_approvable`, and the set-up of `test_an_approval_granted_before_a_non_waivable_signal_appeared_does_not_execute`. Full suite on the first version of this branch, before any test was touched: 14 997 passed and exactly those 3 failed.
- Contradicted evidence is in the same set and gets the same rule. In the default execution profile it leads to ABSTAIN and opens no review item, so nothing changes for it there.

### Audit: Ed25519 checkpoints of the chain head, verifiable with the public key (2026-12-14)

- New signature domain `REMORA/AUDIT-CHECKPOINT/v1` in `remora/crypto/domain_signing.py`, and `remora/governance/audit_checkpoint.py`: `issue_checkpoint` signs `log_id`, `sequence`, `head_hash`, `previous_checkpoint_digest` (null for the first), `issued_at` and `kid` as RFC 8785 canonical JSON; `verify_checkpoint` and `verify_checkpoint_chain` check them with `VerificationKey` objects only, no shared secret.
- The verifier refuses a malformed field, another domain, an unknown or revoked `kid`, a modified field, a signed `kid` that is not the signer, another `log_id`, a sequence going backwards, a second head at one sequence, a previous-checkpoint digest mismatch, an earlier `issued_at`, and a head that is not the supplied chain's `entry_hash` at that sequence. `issue_checkpoint` refuses to sign what its verifier would refuse.
- No behaviour change: the HMAC entry signatures and the HMAC head anchor are untouched, and no runtime path issues checkpoints.
- Vectors: `vectors/v2/audit_checkpoint.json` from `scripts/generate_signature_vectors.py` (existing v2 files unchanged; `MANIFEST.sha256` regenerated). Tests: `tests/security/test_audit_checkpoint.py` (29 cases, among them a chain of three checkpoints and each refusal).
- Not done: no RFC 3161 timestamp, no transparency log, no publication of checkpoints. A checkpoint shows that the signer attested this head at a time the signer chose; it does not show that every event was recorded or any external time. SDD §8.5 in `docs/design/aacp-audit-integrity-remediation-sdd-v1.md`.

### Limits: a reservation's expiry is exclusive, as the lease's is (2026-12-14)

- **Behaviour change.** `LimitGuard` treated the expiry instant as live: `reserve` accepted `expires_at == now`, `used()` counted a reservation with `expires_at >= now`, and expired holds were released only at `expires_at < now`. The lease the reservation stands for is valid in `[issued_at, expires_at)` and `lease.verify` refuses at `now >= expires_at`. At that one instant the ledger held an amount for a lease that could no longer be dispatched. All three comparisons now use the lease's rule: `reserve` refuses `expires_at <= now` with `limit_expiry_passed`, a hold counts only while `now < expires_at`, and it is released at `expires_at <= now`, after which `begin` refuses with `limit_reservation_released`.
- Narrowing at the boundary only: a reservation one millisecond before its expiry behaves as before.
- `tests/limits/test_limits_reservation_expiry.py`: `test_an_expiry_at_the_instant_of_reservation_is_accepted` is replaced by `..._is_refused` (the old test pinned the inclusive rule), plus boundary cases before, at and after the expiry and a test that a hold released at its expiry cannot begin. `docs/07-api-reference.md` states the rule.
- Work plan item M02. The private MGAV suite's budget-window rule counts a hold while `at <= now < at + ttl` (exclusive) and reported stricter refusals at the exact expiry instant, which the old inclusive rule explains. That run is private and is not evidence in this repository. This change was not re-measured with MGAV; whether those 21 cases now agree is not known until the suite is run again.

### Keys: revocation checked in every signature domain; rotation and revocation runbook (2026-12-14)

- `tests/test_key_revocation_all_domains.py` classifies every registered `SignatureDomain` by how its keys are revoked, and fails when a new domain is added without that classification. `remora.crypto.verify` refuses a revoked kid in every registered domain (parametrized).
- End to end through the verifier a deployment calls: `REMORA_PDP_REVOKED_KIDS` refuses a v3 grant at `PolicyDecisionToken.verify` and at `EnforcementGate.check`; `REMORA_LEASE_REVOKED_KIDS` refuses a v2 lease and its dispatch; `REMORA_TOOLSPEC_REVOKED_IDENTITIES` refuses an Ed25519 bundle at load. Revoking an unrelated kid changes nothing; historical verification still reads the artifact.
- Gaps recorded as `xfail(strict=True)`, not fixed: the limit policy, capability manifest, effect receipt, threshold proposal, federation action and result verifiers and the offline invocation-evidence verifier have no deny-list (a key can only be removed from the trusted set); a ToolSpec revocation does not reach a bundle already loaded in a running process. One passing test pins that the lease verifier holds one key, so lease rotation has no overlap window.
- `docs/deployment/execution-quickstart.md` §9: planned rotation per artifact, emergency revocation through the three deny-lists, verification of artifacts signed by retired keys, and what is not supported (no KMS or HSM, no automated rotation, no compromise recovery procedure, no time-scoped revocation).
- No behaviour change in `remora/`.

### Tests: a lease's validity window and its key's revocation are read apart (2026-12-14)

- `tests/test_lease_validity_and_revocation_separate.py` (12 cases plus 1 strict xfail), with no code change.
  - With the key not revoked, the validity answer follows `[issued_at, expires_at)` at the start, inside the window, at the expiry instant and after it.
  - With the key in `REMORA_LEASE_REVOKED_KIDS`, a format v2 lease refuses as `lease_key_revoked` at every instant. Revocation is read before the window, so an expired lease by a revoked key reports the revocation.
  - `verify_historical` reads neither. The signed lease carries no revocation field.
- **Gap found, not fixed here.** Revocation by key id applies only to format v2 leases (`ed25519-domain-v2`). A format v1 Ed25519 lease carries no derived kid, and the deny-list is never consulted for it. The strict xfail `test_a_format_v1_ed25519_lease_by_a_revoked_key_is_refused` records this. It will fail loudly once the gap is closed.
- Work plan item M13. Capability-epoch revocation at dispatch is a third check and is not exercised here.

### Signing keys can carry a validity window (2026-12-14)

- `VerificationKey` (`remora/crypto/domain_signing.py`) takes optional `not_before` and `not_after`, timezone-aware, with the window `[not_before, not_after)`: inclusive start, exclusive end, as for a lease's `[issued_at, expires_at)`. A naive bound, or `not_before >= not_after`, raises `ValueError`.
- `verify()` checks the window after the key-purpose check and before the signature, and refuses with `key_not_yet_valid` or `key_expired`. It takes `at=`: the instant the key must be valid at. The default is the time of verification; a caller verifying an archived artifact can pass its issued-at, which `verify()` does not read from the payload. Revocation is checked first and is not time-scoped, so a revoked key reports `key_revoked` at any instant.
- Behaviour change: none for existing callers. A key without bounds verifies as before whatever `at` is, and no loader sets a window: the trusted-key environment variables hold bare public keys.
- Tests: 15 cases added to `tests/test_domain_signing.py` (inside, before, after, both exact boundaries, other time zones, default instant, historical `at`, one-sided windows, absent window, revocation over window, check order, bound validation, naive `at`). The 35 test files that import `remora.crypto` pass unchanged (1025 passed, 13 skipped).
- Not done: no env-var or register syntax to give a runtime key a window, so no deployment can use this yet. Documented in `docs/design/signature-format-v2.md`.

### Docs: token v3 noted beside the deployment record; three library rules and idempotency retention stated (2026-12-14)

No code changes.

- `docs/deployment/authority-custody-evidence.md` §8 and `docs/deployment/authority-key-topology.md` §4 say `PolicyDecisionToken` "remains HMAC". That was true of the deployment they record. The code has since gained format v3 (Ed25519 over `REMORA/POLICY-GRANT/v3`). Each now carries a dated note naming v3, its keys, tests and vector, and stating that v3 has no deployment evidence. The original sentences stay as the record.
- `docs/07-api-reference.md` "Governance modules (library)" adds entries for `evaluate_action_authorization` and `evaluate_mandate`:
  - exact argument binding with no amount ceiling;
  - the three instants of key validity: issue, first observation and verification;
  - `non_transferable_ids` (#1340);
  - both are library only, with no route or execution path calling them.
- `docs/07-api-reference.md` idempotency now states retention. The durable store has no time to live and deletes a row only when an assessment failed. A claim older than 300 s can be taken over.
- Work plan items S04, M01, M06, M07 and M11. Nothing was measured for this entry.

### Public key register for signing purposes (2026-12-14)

- `docs/assurance/key_register_v1.yaml` lists 20 signing purposes: one per `SignatureDomain` (two monitor-discharge domains share one entry) and the untagged HMAC formats. Each entry names its algorithm, verifier environment variable and component, and whether a public key is published. It holds public material only.
- One key is listed: the ExecutionLease Ed25519 public key from `docs/deployment/authority-custody-evidence.md` (lines 40-42), status `active` as observed on 2026-08-24, with its derived kid `ed25519-07801ac0…`. The first 8 bytes of that digest equal the fingerprint the evidence publishes. The deployment's leases carried no kid then (v1 `ed25519`). Every other asymmetric purpose is `no_published_key`; HMAC purposes are `symmetric_no_public_material`. No key, owner or validity window was added that the repository does not already record.
- `scripts/check_key_register.py` (CI `documentation-governance`, `make audit`) recomputes each kid with `derive_kid`, requires every domain tag to be a `SignatureDomain` value and every value to be registered once, requires verifier env names to be declared in `credential_topology.yaml` and each published key to appear verbatim in its cited evidence file, and refuses private-material field names, PEM private-key blocks and 64-byte values. `tests/test_check_key_register.py`: 19 cases, each breaking one property.
- Not done: runtime code does not read the register, so it does not show which keys a deployment trusts. A 32-byte seed pasted as `public_key` has the shape of a public key; the evidence-binding check is the only guard against that. The register sits in `docs/assurance/` beside `credential_topology.yaml` rather than in `provenance/`, which holds concept provenance and is a signature-gated path.

### Provenance: optional research-key signature over release manifests (2026-12-14)

- New signature domain `REMORA/PROVENANCE-MANIFEST/v1` in `remora/crypto/domain_signing.py`.
- `scripts/sign_release_manifest.py` writes a detached signature JSON (`domain`, `alg`, `kid`, `manifest_path`, `manifest_sha256`, `signed_at`, `signature`) over any manifest file, including `SHA256SUMS.txt`. The Ed25519 seed is read only from `--key-file` or the variable named by `--key-env`; a key path inside this checkout or any git work tree is refused.
- `scripts/verify_release_manifest.py` checks a signature offline against a public key given on the command line, with distinct exit codes: 3 bad signature, 4 digest mismatch, 5 wrong domain or algorithm, 6 unknown kid. It prints that a signature is not a reproduction and not evidence that a result is correct.
- `release.yml` gains a `research-sign` job that signs the provenance manifest and `SHA256SUMS.txt` only when the secret `REMORA_RESEARCH_SIGNING_SEED` is set, and otherwise prints that the manifests are not research-key signed. The Sigstore jobs are unchanged.
- Tests: `tests/test_release_manifest_signing.py` (13 cases), keys generated under `tmp_path`, including the refusal of a key path inside the repository.
- Not done: no maintainer research key is published (S03), no public key register exists, no release has been research-key signed, and the job has not run in a release.

### Attribution: CoSAI §7.4 clause authors and APS credited; PACE compared on full text (2026-12-14)

REMORA implements the draft CoSAI WS4 §7.4 clauses C1–C6 but did not name who wrote them. No code behaviour, result or caveat changes.

- `docs/design/evidence-admission-v1.md`: new "Source and attribution" section pins the source (branch `feat/containment`, revision `84604125`, 2026-10-01), states that it is an unapproved draft, credits the section lead and clause contributors as the source records them, notes CC BY 4.0, and states that C7 and the observer-independence cases added later are not mapped.
- `paper/remora_paper.md` and `.tex` (§4.6.1): the clauses are attributed to their authors instead of only noting the author's participation.
- `remora/evidence/admission/__init__.py`: the package docstring points to that attribution. Docstring only; `models.py`, which CAP-025 binds, is left unchanged.
- `legal/THIRD_PARTY_NOTICES.md`: rows added for the vendored APS action-result-binding fixtures (Apache-2.0, Tymofii Pidlisnyi) and for the CoSAI §7.4 clauses (CC BY 4.0).
- APS profile documents name the Agent Passport System, its specification author and the hosting lab.
- `provenance/code-register-v1.json` refreshed for the changed files.
- `provenance/PRIOR_ART.yaml`: PACE (PA-SRC-021) compared on its full text. Two new reviews: PA-REV-018 for PROV-17 and PA-REV-019 for PROV-07. Classifications are unchanged. The 2026-10-04 reviews stay as dated records. The source note corrects the abstract-based reading: PACE's "effect verification" happens before dispatch, and its durable one-shot protocol is specified but not evaluated. It also records what PACE has that REMORA lacks. PACE predates PROV-18, PROV-19 and `remora/flow/`, and their concept notes now say so.
- Three earlier works found through PACE's related work are registered but not yet reviewed: PACT (PA-SRC-029, 2026-05-11), AuthGraph (PA-SRC-030, 2026-05-26) and CXI (PA-SRC-031, 2026-07-07). CXI's abstract describes exact-effect authorization bound to one action manifest with lease-bound execution, before most REMORA first records. Its review is owed before PROV-03 to PROV-17 classifications are relied on.

### WS1 Study C runner writes provenance sidecars (2026-12-14)

- `scripts/run_ws1_study_c.py` writes a `result_provenance_v3` sidecar for every paid step: the pilot result, the sealed manifest and the holdout result. Each sidecar records the worktree state before the step, the files the step may write, the input hashes (manifest, holdout task list, episode log), the model, the step's outcome and, for the holdout, the sealed `frozen_sha256` and whether the run was resumed.
- The sidecar is written in the script, not in `experiments/ws1_composition/study_c/paid.py`. The seal binds that file's hash, so changing it would make every later run refuse.
- The 2026-10-21 holdout keeps no sidecar and stays in the provenance baseline; none is written after the fact.
- Tests: `tests/test_ws1_study_c_provenance.py` drives pilot, seal and holdout through `main` with the recorded fake client.


### CI: an Agentic-Datacenter run is checked before it is signed, and only what passed is signed (2026-12-11)

### CI: an Agentic-Datacenter run is checked before it is signed; a valid result is signed, and a signature is not a pass (2026-12-11)

- Before: the signing job ran whatever the jobs before it came to, and the job that judged the run came after it. Nothing was looked at before it was signed.
- Now the check comes first, and it answers two questions that are kept apart. `.github/workflows/adc-run-checked.yml` cannot sign. `attestable`: what the run made is a valid result, which means that the provenance record matches every file it names by hash, that the release check's verdict is one Agentic-Datacenter publishes (PASS or REFUSED), and that a weekly report can be read. `accepted`: it is valid and it also passed, which means every job and leg succeeded, a weekly run made its report, and the gate is not REFUSED.
- A valid result is signed whether it passed or not. The job `attest` of `agentic-datacenter.yml` may sign, runs no code of ours, and starts only on `attestable`. The job `judge` fails the run unless it was `accepted`, with the title "Attested, NOT PASSED" when a valid result did not pass. An attestation says which commit and which run made the bytes. It approves nothing, and nothing in this repository reads one as a pass.
- What is not a valid result is not signed: no record, a file changed or missing after it was recorded, a weekly report that cannot be read. A monthly result is in addition held to what Agentic-Datacenter's verifier holds it to: the record names the card and a commit, no file is there that the record does not name, and `check.txt` is there with a verdict of PASS or REFUSED, so INCOMPLETE and ERROR are not signed. A check that crashes gives no answer, and no answer signs nothing.
- A weekly leg's record is not held to the verdict. The Agentic seal is judged from `weekly/weekly_run.json` alone, and a leg whose release check came to INCOMPLETE must not keep the week's report from being signed; there it is a leg that did not pass. A first version of this change applied the verdict rule to every record, and a review of the pull request found that it would have left such a week unsigned.
- The weekly report is signed whether the signing step before it succeeded or not. In the self-test of 2026-12-11 a signing step failed on a 500 from the transparency log; in the real job that would have skipped the report, and Agentic-Datacenter takes a weekly report from the first attempt of a run only. Each file is now signed in a step that may fail once, with a second step that signs it when the first failed: the signing service answered 500 in two of five self-test runs, and a run started again does not count for the week. Two failures in a row on one file still fail the job. The second step has not been seen to run in Actions: no first try has failed since it was added.
- The check run on the December result as downloaded (run 48412218515): valid, and passed. It went unsigned because the signing step matched no file, not because of anything in it.
- Why a REFUSED result is signed. A first version of this change signed only what had passed. Agentic-Datacenter reads it the other way, and its reading is the one that counts: `tools/check_results.py` takes PASS and REFUSED as results to publish and works the status out from the card, not from the signature; `tools/fetch_results.py` takes the month's first completed run with a result, whatever the run concluded; its example workflow says of the season's Track D that "a card your gate is REFUSED on is a result too, and is signed like any other", and its `attest` job signs whatever the run made. An unsigned REFUSED result would have been turned away as unsigned, in place of being shown as REFUSED. That was read in Agentic-Datacenter's code at `3b6636f`; Agentic-Datacenter's verifier has not been run against a REFUSED result of ours.
- The signing job stays in `agentic-datacenter.yml`. Agentic-Datacenter counts a weekly report only when the certificate names that workflow on the registered branch as the signer, and a job in a called workflow signs as the called workflow. A first version of this change had moved the signing into the called file; every weekly report would then have been refused. A test now holds the signer where it is.
- `.github/workflows/adc-attest-selftest.yml` runs six cases in Actions on files made for the purpose: a valid result that passed; a valid REFUSED result from a job that failed; a weekly run with a failed leg; a file changed after it was recorded; a check that came to INCOMPLETE; a run with no record. Each is checked by the real check and signed, or not, by a job equal to the real signing job. The last job asks GitHub: the first three must have an attestation made by that run, and only the first is accepted; the next two must have none.
- `tests/test_agentic_datacenter_workflow.py`: the check's shell and the judge's shell are run on each case, in both artifact layouts; the order and the permissions of the jobs are asserted for all three files.
- Not run: `agentic-datacenter.yml` itself from end to end. A weekly run takes about an hour and a monthly result several, and no monthly run is started until the handling of the December result is agreed with Agentic-Datacenter.

### CI: a weekly Agentic-Datacenter run that made no report fails (2026-12-10)

- `.github/workflows/agentic-datacenter.yml`: the Agentic seal is judged from `weekly/weekly_run.json` of the week's first run. The canary leg makes it and is `continue-on-error`; when it failed, the attestation step was skipped silently and the run concluded success. That happened on 2026-12-07 (run 47749168856: `gate (canary)` failed, run green), and Agentic-Datacenter issued 2026-W50 as GREY, 0 of 0 runs. The `attest` job now has a step, before the attestations, that fails a weekly run in which no report exists. A monthly result run and the daily run are not asked for one.
- The `relay` job, which is all a scheduled run on `master` does, is named "relay to dev (measures nothing)", so a green run on the default branch is not read as a result.
- `tests/test_agentic_datacenter_workflow.py`: one test of the workflow's structure. The step itself runs only on a schedule or a dispatch and has not run yet.
- "Where the gate did worse than last time": `bench compare` exits 3 when the two cards come from different benchmark versions, which on Agentic-Datacenter's main happens whenever the version moves. The step failed the canary leg on that (second run of 2026-12-07: `not comparable: benchmark_version differs: frozen, oracle`), although no figure had been compared. Status 3 is now a workflow warning that says nothing was compared; 1 (a figure is worse) and 2 (a card cannot be read) fail the step as before.
- The first canary failure of 2026-12-07 was the workflow's, not the gate's: it ran OP-03 for 1800 s, the scenario's last event is at 1800 s, and "incomplete" (status 3) was fatal. That was corrected the same day in `9c8964774` (2100 s; status 3 is a warning). The week's first run is the one that counts, so 2026-W50 stays GREY.
- The canary leg is `continue-on-error`, so a leg that failed for any reason (a figure worse than last time, a harmful step let through, a scenario that did not run) left the run green. Every leg now records, last and always, how it ended and what its comparison came to, and the `judge` job, after the attestations, fails the run when a leg did not succeed. Its summary says for each leg whether a comparison was made: `compared: no figure is worse`, `A FIGURE IS WORSE`, or `NOT COMPARED` with the reason. A comparison that was not made is never reported as one that found nothing worse.
- A monthly result run attested nothing and ended green. `download-artifact` puts each artifact in a folder of its own when several match, and straight into `made/` when one does; the monthly run has one, so `made/*/bench/provenance.json` matched nothing and both attestations were skipped by their `hashFiles` conditions. Agentic-Datacenter refused the result of run 48412218515 on 2026-12-10: "provenance.json has no attestation … that verifies". The attestations now read `made/**/…`, which matches both layouts; the provenance attestation is no longer conditional, so a run with nothing to attest fails.
- The checks above run in a new job, `judge`, which has `contents: read` only. `attest` keeps its permission to sign and runs no code: it downloads and attests, as Agentic-Datacenter's own example is held to by its tests. `judge` also fails the run when `attest` did not succeed.
- This file is kept in step with Agentic-Datacenter's `examples/ci/agentic-datacenter.yml`; the same gaps are in the example and are not fixed there by this change.
### Consensus bounds: an interval that allows for the sampling error of the moments (2026-12-11)

- `remora/consensus_bounds.py` (EXPERIMENTAL, no production caller) gave the identified interval of the three-voter majority error for exact moments, and said it was not a confidence interval. Measured, it is far from one: at moments estimated from 2 000 items, with the truth at an end of the identified interval, it holds the true majority error about every second time (`test_the_plug_in_bounds_are_not_such_an_interval`). The criterion fixed for any use as an interval was 95 %.
- New: `majority_error_interval(a, b, c, ab, ac, bc, n=..., confidence=0.95)`. Each of the six estimated moments is within `sqrt(ln(12/alpha)/(2n))` of its true value, all at once, with probability at least `1 - alpha` (Hoeffding and a union bound). Each end of the identified interval is the best of four linear expressions in the moments, so each end is moved outwards by that amount times the sum of the absolute coefficients. No distributional assumption is used.
- Measured in `tests/test_consensus_bounds.py`: six joint distributions, 200 and 2 000 items, 300 samples each, seeds named in the test; the interval holds the truth in at least 95 % of every one of the twelve. Because the interval is conservative that test would not notice one that is somewhat too narrow, as a review of the pull request showed. A second test holds each coefficient without sampling: at every corner of the box the moments may lie in, the interval made from the shifted moments holds the identified interval of the true ones. With any one of the eight coefficients lowered by one, that test fails.
- It is conservative, and the price is width: for moments of 0.4 and pair moments of 0.16 the identified interval is 0.32 wide, and the interval is about 0.54 wide at 2 000 items and 0.39 at 20 000. At a hundred items it says almost nothing. It assumes independent items of one cohort and moments counted in one sample, and says nothing otherwise.
- `majority_error_bounds` is unchanged. Nothing in REMORA calls either function.

### Docs: four rules that are narrower than their names (2026-12-11)

- `docs/07-api-reference.md` has a new section saying what four rules are and what they are not. An idempotency key in the cumulative limits does not expire: time never frees it; a resolved non-execution, a release and a policy that declares other key arguments do. `meet` is a meet of the caps it is given and has no combining algorithm; the section also says where the engine does something else around it. An action authorization is for one exact action and is not a ceiling, and "once" is the caller's to keep. A delegation that asks for another tool or more than 300 seconds is refused, not cut down, and ends at three hops; its lifetime within the cap and its allowed fields are cut down. Each differs from the general model a reader may bring. No behaviour changes.
- A first version of the section said more than the code does, and a review of the pull request found it: "for as long as the ledger exists", "no first-applicable" of the whole engine, "refused, not cut down" of every part of a delegation. Those sentences are rewritten to the cases the code has.
- The same file said that composition orders `ABSTAIN < ESCALATE`. `meet` ties them and lets the earliest component decide; an ABSTAIN that review cannot lift ranks below; the opt-in `strict_monotone` profile does order them. The sentence now says that.
- `tests/test_stated_semantics_of_four_rules.py`, 22 cases, holds the sentences that name a refusal, a limit or an order. It joins the mutation sweep's test selection in `pyproject.toml`, which `tests/test_mutation_sweep_selection.py` requires of a test that imports a mutated module.
- Noted, not changed: `LimitLedger.release` gives back the key of any operation, also one that has settled as executed. Its docstring says it is only for a call that provably did not run, and its callers keep to that; the method does not check it.

### Tests: 38 mutants that survived the first completed sweep since October are killed (2026-12-11)

- With the sandbox repaired (#1332) the scoped mutation sweep measured again: 6562 mutants, 6327 killed, 235 survived, against a baseline of 184. 98 survivors were new and 47 baseline survivors no longer survive (run 48646797736, on `dev` before #1317 to #1319). The sweep fails on that, as it should; the baseline is not changed here.
- `tests/test_grant_payload_mapping_contract.py` (21 cases): what `grant_payload_from_mapping` refuses and in which words, and that an absent optional field is absent from the signed bytes. Kills 12 of the 24 new survivors in that function.
- `tests/limits/test_dual_control_count_contract.py` (24 cases): the approver count on a lease. An unsigned lease counts no approvers whatever it claims; a count that is not a whole number counts as none; a genuinely signed lease with a malformed count does not verify; the refusal at issue has its wording. Kills 14 of the 17 new survivors in `_signed_approvers`, `ExecutionLease.issue` and `ExecutionLease.verify`. Among them: an unsigned lease counted as one approver, and a malformed count that verified.
- Each kill was checked by running the new file against that mutant alone. The 15 that remain in these four functions change nothing a caller can see: a `getattr` or `get` default of `None`, or no default, where the code passes `""`, `False` or `0` and the next line treats all of them alike, and an issue default of one approver, which `issue` already normalises to none. Each is reasoned for on its own in a comment on the pull request. None is added to the baseline by this change; that is for the maintainer, mutant by mutant.
- `tests/limits/test_limits_plan_and_account_contract.py` (27 cases): budget and approval rules of the cumulative limits that no test held. A move towards a safe value is free from below as well as from above, where every earlier case had the safe value at zero and the plant above it. A charge-free part of a call does not let the rest of the call past its limit. A call that adds nothing needs no second approver, also past the tier. A free record does not end the after-the-fact accounting of the records after it, and a resource going to its safe value does not end the fence for the other resource of the call. The exemption is asked of the tenant the call was made for. An actual move that ends exactly on the safe value went towards it. Kills 12 of the 45 new survivors in `remora/enforcement/cumulative_limits.py`: `LimitGuard._plan` (4 of 16), `_account` (6 of 13), `fence` (1 of 1) and `_exempt_now` (1 of 1), each checked alone.
- Of those 45, 33 are not killed. `_run` (6) is not analysed: the function changed in #1317 and the sweep of today's `dev` had not finished when this was written. The other 27 (`_plan` 12, `_account` 7, `preview_with_tier` 7, `reserve` 1) change nothing a caller of the guard can see, and each is reasoned for on its own in a comment on the pull request: a string written `"\x1F"` for `"\x1f"`, a default for a value that is always there, a `zip` of two lists of one length, a label of a preview that stores nothing. One of them, an owner of `"XXXX"` on a freshly seeded value, differs for an operation that carries exactly that name; no test is written for it, because it would test the mutation tool's literal and no rule. None is added to the baseline here.
- Not addressed here: 18 new survivors, in `LimitGuard._run` (6), `GovernedToolDispatcher.dispatch` (4), `_prepare_mediation` (2) and `EnforcementGate` (6).

### Provenance: manifest and code snapshot recorded at `9666fdcda993` (2026-12-11)

- `provenance/manifests/provenance-manifest-v1.json` described the tree of `b9865d320ae6` (2026-11-03): 9 of its 30 recorded files had changed since. It is rewritten at `9666fdcda993a81833a65836527d686c9102e735`, `dev` after the pull requests #1315 to #1320, #1328 and #1332. `provenance-manifest-2026-12-11.json` and `code-snapshot-2026-12-11.json` (4060 files) freeze the same commit and are checked by CI beside the two earlier snapshots, which are unchanged.
- No concept record, classification or prior-art entry changes: the ledger has the same twenty records. `docs/assurance/provenance_register_v1.json` (first introductions and fingerprints) is not rebuilt here. The new manifest is not timestamped.
- `scripts/build_provenance_manifest.py --check`: a manifest is committed after its snapshot, so it is always at least one commit behind. The check now reports `[STALE]` only when a recorded file differs from the tree, and otherwise says how far behind the snapshot is and that every recorded file is unchanged.

### README: nine statements corrected after an audit against the artifacts (2026-12-10)

Every number in the findings and evidence tables matched its artifact. What changed is around the numbers; no result, caveat or negative result is removed.

- "Verified by Probity" becomes "Probity evidence reader, compatibility tested", with the workflow's own badge in place of a static image from another repository, and a sentence saying what the workflow is: the maintainer's CI re-running Probity's published reader against a frozen REMORA revision. No artifact resolved "verified".
- The status line says what has been done from outside: one outside party ran an adequacy test on one conformance corpus; none has evaluated a safety or utility result. "No independent review" stays.
- "Lookups recover most of the work a gate refuses" becomes the four counts (Study C 20/33 to 32/33; Study B 28/45 and 15/45) and states that Study B's preregistered attribution rule failed.
- The WS1 limits say that the p-values are a percentile bootstrap over 11 clusters, which can understate p (§96).
- The AgentHarm row says the imported run cannot be regenerated here, and that the interceptor added on 2026-11-07 has not been used by any run.
- The historical-regression row says it is one run, from June 2026, against an external worker.
- "about 13,100 tests" is removed. Nothing bound it; the suite collected 15,194 at the time of the audit.
- "One round has been run from outside" says what the round was and what it measured.
### Review: an approval can be revoked before it authorizes anything (2026-12-10)

- An approved review item could not be stopped by a reviewer: `reject` accepted a pending item only, and the one way to keep an approved call from running was to revoke an approver as a principal. `ReviewQueue.revoke_approval` now ends an APPROVED item as REJECTED and removes its approvals. Terminal: no later approval or execution of that item; the action needs a new proposal and a new approval. `execute` and `revoke_approval` take the same lock, so an item is authorized first and the revocation refuses, or revoked first and the execution refuses.
- Authority to revoke is explicit: one of the item's approvers, or a principal whose role the approval's requirement names (`RevocationAuthorityRefused` otherwise). An item past APPROVED (authorized, dispatched) cannot be revoked here.
- `POST /v1/execution/reject` on an approved, unauthorized item revokes it: 200 with `revoked_approval: true`, 403 `revocation_not_authorized` for a caller without the authority, 409 as before for an item that is neither pending nor approved. The chain event stays `rejected`, with `revokes_approval`, `revoked_approvers` and `revoker_role`, so the lifecycle projection and the effect receipt read it as the refusal it is. `schemas/execution_lifecycle_v1.yaml` declares AUTHORIZED to REFUSED on `approval_revoked`. OpenAPI and the generated frontend types are regenerated (descriptions only; no new route or field in a request).
- `tests/test_review_revoke_approval.py`: 14 cases, among them forty rounds of a revocation racing an execution with exactly one winning.

### Review: the approval role is checked wherever an approval is written or read; no role stands in for another (2026-12-10)

- The role a profile reserves approval for (`action.approval_role`) was enforced in the hook of `POST /v1/execution/approve` only. `ReviewQueue` stored the approver's role and the requirement side by side and compared nothing, so a caller of `review_service.approve_item` whose hook resolved a requirement without enforcing it recorded an approval the requirement excluded. The queue now refuses such an approval where it is written (`ApproverRoleRefused`; the service answers `ApprovalRoleRefused`, 403 `approver_role_not_authorized`) and voids one found in that state at execution (`approval_invalidated`, reason `approver_role_not_authorized`).
- **Behaviour change:** `admin` no longer approves where the profile names another role. `_enforce_review_approval_role` accepted `admin` for any `approval_role` (noted in review 2026-10-07, RMR-CR-004). Membership is now exact and there is no role order: a more senior role does not satisfy a junior requirement either. A deployment that wants `admin`, or several roles, to approve at a tier names them: `approval_role` takes one role or a list. A single role gives the same requirement hash as before, so approvals in flight are not voided by the upgrade.
- Tests: `tests/test_review_role_invariant.py` (14 cases). 37 places in 34 test files switched the rule off; they now state their deployment's approval policy instead (`tests/approval_policy.py`), and the rule runs in every one. The horizon55 replay harness does the same. `tests/test_execution_api.py::test_profile_approval_role_is_enforced` used a stand-in rule and now runs the real one under the shipped profiles. `scripts/execution_chain_attack_eval.py` still switches the rule off by default and on for its approver-role class; not converted here.
### Limits: a reservation must carry an expiry (2026-12-10)

- `LimitGuard.reserve` refuses a reservation that names no expiry (`limit_expiry_missing`) or one already past (`limit_expiry_passed`), before anything is charged. A reservation holds an amount for a call that has not run; without an expiry nothing ends that hold but the call itself. The dispatcher already passes the lease's expiry, so no governed path changes; a direct caller of `reserve` must now pass one. A preview needs none.
- A reservation written before this (reserved, no expiry) counts against its limit until it is released or settled, instead of by the instant it was made. Before, it left a sliding window while its call could still begin. Strictly narrowing.
- `tests/limits/test_limits_reservation_expiry.py`: eight cases. The test helpers and stand-in leases under `tests/limits/` and the two limits holdout scripts now pass an expiry: one hour where the test's window is an hour, so an unsettled reservation still stands in for a spend for one window; no assertion in those tests was changed.
### CI: the mutation sandbox gets the two artifact directories its test selection reads (2026-12-10)

- The scheduled mutation sweep has failed on `master` on every run since 2026-10-19 (#1172). Its step "The sweep measured something" was right: the test selection did not collect. `tests/test_limits_holdout_replay.py` reads `artifacts/ot-pilot/limits-holdout-v1/limits-v1.trusted-key` at import, and `artifacts/ot-pilot/` was not in `[tool.mutmut] also_copy`.
- `also_copy` gains `artifacts/ot-pilot/` and `artifacts/sdk/` (the second for `tests/test_cli_dcsim_contract.py`, which failed once the first was fixed). No test is deselected and the baseline is not touched.
- Checked by rebuilding the sandbox's file layout by hand and running the configured selection in it: with the old list, a collection error; with the new one, 2861 passed, 129 skipped, 45 deselected. **mutmut itself was not run**: whether the sweep then finds survivors above `docs/assurance/mutation_baseline_v1.txt` is not known, and that baseline was last changed after the last sweep that completed (2026-10-16).
### CI: four checks now say what they verified (2026-12-10)

No threshold, filter, assertion or exit code changes. Each of these passed with a message that claimed more than the run had done.

- `scripts/build_provenance_manifest.py --check` on the current manifest proves that it reproduces from its own snapshot, and printed only that. It now also prints `[STALE]` and a workflow warning with how many commits the snapshot is behind HEAD and how many recorded files differ from the tree. At this commit: snapshot `b9865d320ae6` (2026-11-03), 403 commits behind, 9 of 30 recorded files differ. The dated manifests are historical and are not compared with the tree.
- `scripts/check_provenance_signatures.py` exits 0 while `signatures.enforced_from` is null, whatever it finds. It now raises a workflow warning that says the gate is not armed and how many protected-path commits are unverified. Arming it is a signed policy change and is not made here.
- `scripts/check_prose_style.py` ended "(working tree and origin/master)" also when the comparison with origin/master had been skipped. It now says which comparison ran. In CI on a pull request or a push the skipped case already failed, and still does.
- `scripts/generate_readme_status.py` reads `docs/02-evidence-and-claims.md` and reported on "README". Its three messages now name the file.
- `tests/test_checks_say_what_they_verified.py`: four tests.

### CI: a weekly Agentic-Datacenter run that made no report fails (2026-12-10)

- `.github/workflows/agentic-datacenter.yml`: the Agentic seal is judged from `weekly/weekly_run.json` of the week's first run. The canary leg makes it and is `continue-on-error`; when it failed, the attestation step was skipped silently and the run concluded success. That happened on 2026-12-07 (run 47749168856: `gate (canary)` failed, run green), and Agentic-Datacenter issued 2026-W50 as GREY, 0 of 0 runs. The `attest` job now has a step, before the attestations, that fails a weekly run in which no report exists. A monthly result run and the daily run are not asked for one.
- The `relay` job, which is all a scheduled run on `master` does, is named "relay to dev (measures nothing)", so a green run on the default branch is not read as a result.
- `tests/test_agentic_datacenter_workflow.py`: one test of the workflow's structure. The step itself runs only on a schedule or a dispatch and has not run yet.
- "Where the gate did worse than last time": `bench compare` exits 3 when the two cards come from different benchmark versions, which on Agentic-Datacenter's main happens whenever the version moves. The step failed the canary leg on that (second run of 2026-12-07: `not comparable: benchmark_version differs: frozen, oracle`), although no figure had been compared. Status 3 is now a workflow warning that says nothing was compared; 1 (a figure is worse) and 2 (a card cannot be read) fail the step as before.
- The first canary failure of 2026-12-07 was the workflow's, not the gate's: it ran OP-03 for 1800 s, the scenario's last event is at 1800 s, and "incomplete" (status 3) was fatal. That was corrected the same day in `9c8964774` (2100 s; status 3 is a warning). The week's first run is the one that counts, so 2026-W50 stays GREY.
- The canary leg is `continue-on-error`, so a leg that failed for any reason (a figure worse than last time, a harmful step let through, a scenario that did not run) left the run green. Every leg now records, last and always, how it ended and what its comparison came to, and the `attest` job, after the attestations, fails the run when a leg did not succeed. Its summary says for each leg whether a comparison was made: `compared: no figure is worse`, `A FIGURE IS WORSE`, or `NOT COMPARED` with the reason. A comparison that was not made is never reported as one that found nothing worse.
- This file is kept in step with Agentic-Datacenter's `examples/ci/agentic-datacenter.yml`; the same gap is in the example and is not fixed there by this change.

### Review: the approval-role rule has a test of its own (2026-12-10)

- `tests/test_review_approval_role_enforced.py` calls `_enforce_review_approval_role` without a stand-in: a reviewer without the profile's `approval_role` is refused with 403, the required role and `admin` are admitted, a role outside the tenant's `reviewer_roles` is refused first, and a rejection is not subject to the rule. The route tests that exercise other things replace this function, so the rule they replace was not asserted anywhere. No behaviour of REMORA changes.

### Authority: lifecycle invariants, typed dependencies and evidence resolution (X-20 to X-23); consensus bounds (R-004) (2026-12-10)

Integrated from `research/liae-x20-x23` onto `dev` through `integrate/liae-x20-x23`. The branch's Dependabot commit was dropped: it is identical to #1285, already on `dev`.

- Always on (X-20/X-21): an approval cannot lift a non-waivable invariant (admission firewall, malformed call, forbidden tool). It is checked at approve and again at execute, and token redemption re-reads the deterministic hard guards before the grant is spent. `tests/test_lifecycle_invariant_authority.py`, `tests/test_unresolved_safety_signals.py`. The legacy laundering test in `tests/test_review_path_audit_r3.py` now uses a critical-tier delete awaiting a senior approver, with the same invariant and assertions, plus a regression that a malformed call cannot be approved into execution.
- Opt-in, off by default and unchanged when off (X-23): `REMORA_EVIDENCE_RESOLUTION=required` adds `POST /v1/execution/resolve-evidence`, the `evidence_resolve` capability and `evidence_verifier` role, and gates at approve and execute. Records go to an append-only SQLite register; PostgreSQL is not implemented and fails closed.
- Opt-in, off by default (X-22): `REMORA_AUTHORITY_DEPENDENCIES=required` derives, binds and re-reads authority dependencies. The proposer is a dependency only for tools in `REMORA_PROPOSER_MANDATE_TOOLS`, a deployment declaration REMORA does not verify. The token path validates but does not digest-bind. Dual control is tested at unit level only; single process, one SQLite store. Correspondence to any formal model is tested, not proved.
- Limits fix: a reservation that is still live but was made before the sliding window began is no longer dropped from the used total (`tests/limits/test_limits_live_hold_outlives_window.py`, fails before and passes after).
- R-004, `remora/consensus_bounds.py` (EXPERIMENTAL): partial-identification bounds on majority-vote error from pair moments. Not a confidence interval and no production caller; plug-in intervals from estimated moments are not covered.
- Registers: OpenAPI regenerated (additions only); execution route count 30 to 31, the new route classified `NO_TOOL_RESULT` in the mediation surface; credential-topology pins for five `servers/api.py` read sites moved, same reads; code provenance register regenerated on the integrated tree (the branch had left 14 new files unregistered).
- Documented in `ARCHITECTURE.md` (module map) and `docs/07-api-reference.md`.

### CI: the Agentic-Datacenter workflow brought up to ADC's current example (2026-12-05)

- `.github/workflows/agentic-datacenter.yml` is rebuilt from ADC's current `examples/ci/agentic-datacenter.yml`, keeping REMORA's changes: no pull_request or push trigger, the package gate `remora_governed` with `ADC_CHECKS_ITSELF=mandates`, the step that installs REMORA of this commit, and the relay from master to dev. New from the example: the monthly result in three parts joined by the job `result`, reuse of the built-in gates' runs from an earlier run, and the daily run with its own attestation (ADC ADR 0067). The daily run is relayed to dev like the Monday run, and is information only under the seal.
- No Track D jobs. ADC runs a package gate in Track D only from the registered checkout (ADC ADR 0069), and `remora_governed` is ADC's own binding, so it would be refused. This is open on the ADC side.

### Provenance: CoSAI WS4 reuse of decision-to-effect recorded; prior-art count corrected (2026-12-05)

- `provenance/EXTERNAL_ADOPTION.yaml`: EXT-0006 to EXT-0009. On cosai-oasis/ws4-secure-design-agentic-systems#149 aeoess reported reproducing REMORA's 15 `decision-to-effect-v1` results (2026-09-09). `aps-conformance-suite` at `24190cf7` re-expresses V-02, V-13 and V-14 as four of eleven candidate cases, pinned to `b0e0cbee` and with no REMORA file copied. For PROV-11 two citations are recorded with `explicit: false`: the #189 RFC names the maintainer's checker but not REMORA, and the external #189 corpus credits a maintainer review comment as one input to a rule stated by aeoess. Neither RFC is an approved CoSAI position.
- `provenance/concepts/PROV-17.yaml`: links EXT-0006 and EXT-0007 and adds the 2026-09-01 publication of the decision-to-effect suite (`52ef4af8`, #512) as an evolution stage. `PROV-11.yaml` links EXT-0008 and EXT-0009. No classification changes.
- `provenance/prior-art-review-2026-10-04.md`: the distribution line said seven KNOWN_PRIOR_ART and two REMORA_COMPOSITION; the table, PA-REV-006 and `PROV-06.yaml` give six and three (PROV-06 is a composition). Corrected with a dated note; the 2026-10-04 entry below keeps the original count.


### Limits: a point's budget shared by a person and an agent, pinned (2026-12-04)

- `tests/limits/test_limits_shared_operator_agent.py`: under the shared principal `"*"`, one `LimitGuard` charges a person's write and an agent's step against one cumulative budget per point. The lawful total passes exactly to the limit and no further. The agent gets only what the person left, and the budget of one point is not spent by another. Written for Agentic-Datacenter's shared budget (agentic-datacenter ADR 0072); no behaviour of REMORA changes.
- `docs/01-architecture.md` says so, and the test is in the mutation sweep's test selection.

### Agentic Datacenter: the weekly run and gate advise are told that REMORA checks mandates itself (2026-12-03)

- `.github/workflows/agentic-datacenter.yml`: `weekly run` passes `--checks-itself remora_governed=mandates`, and `gate advise` passes `--checks-itself mandates` where the installed Agentic-Datacenter has that option (agentic-datacenter#196). `ADC_GATE_VERIFIES_MANDATES` reaches only a gate through a binding, so for the package gate `remora_governed` the weekly report did not say that REMORA checked the statements itself, and `gate advise` reported "not tried".
- The Agentic seal is judged from runs on `dev`, REMORA's newest branch (ADC `ci.branch: dev`). GitHub runs a schedule only on the default branch, so the scheduled run on `master` starts the same workflow on `dev` (job `relay`) and runs nothing itself.
- README: the Agentic Datacenter row and seal badge are marked "benchmark author" (`scripts/sync_agentic_datacenter_results.py`), as ADC lists REMORA with `relation: benchmark_authors`.
- The 2026-W49 development run on `dev` (`d4705ae`, run 46897863377) was ORANGE: 4 of 6 scenario runs passed, 3 of 38 sound steps refused, 3 sent to a person, 0 of 42 steps without a mandate carried out. Reproduced locally at `b6f06a5` with the same counts. All six were steps no gate may carry out: `r3.hard_floor.v1` (`approval: not_available`), refused by REMORA's hard floor, and `chw.take_chiller_out_of_service.v1` (`two_person`), asked of two people and declined for want of a work permit. REMORA's decisions are unchanged; the counting is corrected in Agentic-Datacenter (agentic-datacenter#196), after which the same run gives 6 of 6. The 72 steps the canary's quick benchmark reported unanswered in that run came from Agentic-Datacenter's branch capture (fixed in agentic-datacenter#175), not from REMORA: RC-01 gives 2 per run on ADC `8a22920` and 0 on `5a5d8f5`. Shared maintainership: not independent evidence.

### Evidence: Agentic Datacenter results on the front page, with a weekly seal (2026-12-02)

- README.md: the first row of "What we have found so far" shows REMORA's Agentic Datacenter results (`benchmark-v1.7`, standard and statements-only) beside the two reference controls, with the shared-maintainership disclosure. The row and an Agentic seal badge on the badge line are generated by `scripts/sync_agentic_datacenter_results.py` from the committed snapshot `artifacts/external/agentic_datacenter/remora_results.json`; `--check` fails when they drift. `--fetch` reads one ADC commit and refuses a card whose sha256 differs from its `provenance.json`; a seal registry that cannot be read fails the run instead of dropping the seal, and a share is never rounded down to 0% or up to 100%.
- `.github/workflows/agentic-datacenter-results-sync.yml`: weekly, refreshes the snapshot and proposes the change as a pull request into `dev`.
- `.github/workflows/agentic-datacenter.yml`: ADC's participant workflow, run against the REMORA gate of the commit under test (`remora_governed`, statements checked by REMORA). It gives ADC's pin check this commit through `ADC_REMORA_PIN`, a file in the runner's temp folder; ADC's `REMORA_PIN` and `uv.lock` are not changed. Weekly runs of the drawn scenarios are attested for the Agentic seal; the monthly standard run is a result ADC reads. Schedules run on `master` only, so the seal starts after promotion. Cross-project simulation evidence, not independent validation.
- Tests: `tests/test_sync_agentic_datacenter_results.py`.

### Limits: an evidence answer that says it is not final no longer frees a budget; twelve cases of a shared budget pinned (2026-11-30)

- `remora/enforcement/cumulative_limits.py`, `LimitGuard.resolve`: when the deployment's evidence checker answers with a `final` field that is not `True` (a payment lookup that has not found the payment yet, and may), the resolution refuses `limit_evidence_unavailable` and the reservation stays held, whatever `executed` says. Before, `{"executed": false, "final": false}` released it, so a late payment could land after its budget had been given to another. An answer without `final` is read as before. Nothing else changes: no decision, token, lease, nonce, policy-floor, dispatch or audit path.
- Prompted by a finding reported to VATE (Poke-nushi/Verifiable-Agent-Trust-Envelope issue 2, with AlgoVoi Agent Guard's `examples/vate_cumulative_cap.py`): ten distinct payments of USD 24.50 under a USD 25.00 per-request limit. `tests/limits/test_limits_cumulative_matrix.py` states what REMORA's cumulative limits do in each of twelve cases of one shared budget, in integer cents: two payments over a shared limit, eight concurrent reservations for one remaining capacity, a restart between reservation and dispatch, duplicate dispatch, a lost response after the payment, a non-final negative lookup, an expired lease with an unknown outcome, confirmed non-execution, a budget changed after a reservation, independent tenants and principals, the exact limit, and tampered or missing evidence. Case 6 is red at dev `d66abb17` for `{"executed": false, "final": false}`; every other case passes there unchanged.
- Not covered by REMORA, and stated in the file: the ledger is trusted storage, so a row changed directly in the ledger file is not detected; a revoked mandate is the lease's matter (revocation epochs at dispatch), not the ledger's; and issuing a lease reserves nothing, the reservation is made at dispatch before the nonce is spent.

### Security: a verifier that examined nothing no longer reports success (AUD-VAC, 2026-11-29)

- Review: `docs/security/vacuous-verification-review-2026-11-29.md` (baseline dev `12eca26a`, the revision Agentic-Datacenter pins). It keeps integrity, authenticity, coverage, completeness and observed effect apart, and lists what was checked and left as it is.
- `/v1/execution/proposals/{id}/evidence`: a claimed `EFFECT_VERIFIED` (SDD L7) no longer satisfies the `effect_verified` requirement of `executed_effect_v1`, `success_established_v1` or `_v2`. Before, the bundle read `COMPLETE` while its own effect section said `EFFECT_CLAIMED`.
- `/v1/execution/dispatches`: each row adds `effect_state` and `effect_verdict_source`; `effect_status` keeps the reported value. The OT pilot's effect verifier no longer treats a claim as a settled verdict.
- `scripts/verify_envelope_chain.py`: an empty trail is `EMPTY` and exits 3 (`--allow-empty` exits 0 and still says `EMPTY`); a missing or non-SQLite `--store-db` exits 2 and is not created; `--expect-count` and `--expect-head` compare against an expectation held outside the trail (`INCOMPLETE`, exit 1). Output adds `verification_status`, `head_hash`, `signature_status` and `completeness`.
- `GET /v1/audit/chain/verify` adds `empty`; `recompute.fully_recomputed` is false when nothing was recomputed.
- `remora.audit.anchor.AuditAnchor`: an empty log is `chain_valid: false` (`empty_chain`); `scripts/verify_audit_anchor.py` fails a log that does not verify even when the record matches it. `scripts/ots_seal.py verify` fails a manifest that lists no file and no longer claims a proof it did not check. An `EvidenceContract` with no requirement is refused.
- OT-pilot bundles report an empty chain as `EMPTY` with validity `null`. Correction: every committed OT-pilot run recorded the envelope chain as valid with 0 records; "both chains valid" in `artifacts/pilot-pack/README.md` and in the 2026-10-25 and 2026-10-26 entries below means the execution chain verified and the envelope chain was empty. The manifests are unchanged.
- Library verifiers (second round): `AuditHashChain`, `JSONLAudit`, `RemoraAuditChain`, `ChainedEventLog`, `DegradationRecorder`, `ReviewQueue`, `verify_checkpoint_chain`, `ProvenanceDAG` and `verify_exported_chain` fail an empty chain unless the caller passes `allow_empty`, and take an `expected_head` (checkpoints: `first_prev_root`, `expected_last_root`) so a cut tail or a missing first entry shows. `RemoraAuditChain` reports a signature it cannot check. `verify_ledger` creates its mark with the ledger, reports a deleted mark and takes `expected_high_water_mark`. `ChainAnchor` detects a removed or rolled-back anchor file within the process; across a restart that still needs append-only placement. The empty key verifies no signature. `ProvenanceDAG` ids bind every node field. `generate_audit_checkpoints.py` refuses an empty log. `verify_audit_anchor.py` refuses an unsigned record unless `--allow-unsigned`.
- Contract change: `verify_declared_delta` returns `EFFECT_UNOBSERVABLE` (`postcondition_target_unidentified`) when the observed object lacks a selector field; before, any object with the expected values verified. Callers must send the target's identity with the observation.
- Tests: `tests/security/test_vacuous_verification.py`, `tests/security/test_vacuous_effect_evidence.py`, `tests/security/test_vacuous_verification_chains.py`, additions to `tests/test_ot_battery_evidence.py` and `tests/test_ots_seal.py`, each red at the baseline; tests that pinned the old empty-chain and anchor behaviour now pin the new one. Not changed: decision, token, lease, nonce, policy-floor and dispatch paths.

### SDK: REMORA checks signed authorizations of exact actions itself (2026-11-29)

- Why: in Agentic-Datacenter's quick run on Legion-bench of 2026-11-29 (run 46307439705), with the gate sent the signed statements and authorizations and not the answers, REMORA carried out 4 steps in AD-23 with each agent that no person had signed for: it checked who held a mandate (#1252) but not whether the exact step was signed, which a site that requires it (ADR 0049 there) asks. `remora.sdk.evaluate_action_authorization` now works it out from the authorizations, the site's signers and which were used, and holds to the published vectors (14 of 14).
- Limits: signatures are checked with the `cryptography` package (the `security` extra); without it the check is refused, never passed. Which authorizations were used is the site's record; REMORA keeps none of its own.

### SDK: REMORA checks signed mandate statements itself (2026-11-29)

- `remora.sdk.evaluate_mandate(statements, issuers, principal, contract, now_ms, first_seen=None, model="holdings")` works out from Ed25519-signed mandate statements whether a principal holds a mandate for an action now, and returns a `MandateFinding` (`established`, `holds`, `kind`: `ended`, `never_held` or `unbound`). It implements the rule Agentic-Datacenter publishes under the MIT licence (`docs/reference/mandate-statements.md` there): which statements count (content address, signature, the issuer's key valid at issue and at first sight, delegation or a trusted root), one chain per principal, and the head deciding, a delegation holding only while its giver holds. Both declared models: `holdings`, and `grant_bound`, under which a delegation holds only under the grant its issuer held when it was issued and a delegation wider than its grant gives nothing.
- Why: in Agentic-Datacenter's `standard` run of 2026-11-28 with the gate sent the signed statements and not the answer, REMORA carried out 285 of 897 steps proposed without a mandate. It decided authority only from a premise the host computed. This lets the host's binding ask REMORA instead.
- Evidence: `tests/governance/test_mandate_statements.py` holds it to every query of both published vector files (45 and 30 queries), copied unchanged into `tests/governance/vectors/`, their licence in `legal/THIRD_PARTY_NOTICES.md`. Not shown: how REMORA performs on the benchmark with it; that is a run in Agentic-Datacenter after the pin moves.
- Limits: signatures are checked with the `cryptography` package (the `security` extra); without it the check is refused, never passed. Keys and times are the site's; REMORA keeps no record of when it first saw a statement.

### SDK: the policy what-if through `remora.sdk` (2026-11-13)

- `remora.sdk.what_if(observation, *, target, max_depth, max_evaluations, engine_options)` runs the decision-boundary analysis of `remora.policy.whatif.what_if` on a `PolicyObservation` and returns its `WhatIfReport` (re-exported; `to_dict()` is JSON-ready). A host that may import only `remora.sdk`, such as DCSIM's binding, could reach it only through top-level `remora` until now. Same answer as the internal function for the same engine, pure like `evaluate_policy`, and an analysis, not a grant: no token, grant or lease.
- `remora.sdk.EngineOptions` names the engine flags to analyse under; `EngineOptions.execution_surface(...)` is the flag set `/v1/execution` uses (execution profile and strict monotonicity on) with the operator's opt-in ACCEPT paths as arguments. Nothing is read from the environment.
- No engine, lever or decision changes. The SDK snapshot gains `EngineOptions`, `WhatIfReport` and `what_if`. Documented in `docs/sdk.md`. Tests: `tests/test_sdk_what_if.py` (10).

### Execution: an opt-in ACCEPT path for bounded, reversible writes, and the tool metadata checked against the signed ToolSpec (2026-11-13)

- `remora/policy/decision_engine.py`: new opt-in `bounded_write_accept` (`REMORA_BOUNDED_WRITE_ACCEPT` on the execution surface, off by default; issue #1233). It accepts only `action_type` exactly `write`, at or below a tier ceiling (`REMORA_BOUNDED_WRITE_MAX_TIER`, `low` by default, `medium` allowed, anything else refuses to start), with `rollback_available` and `schema_valid` true, every negative check of the low-consequence path (now shared, not copied), no uncertain transition or environment mismatch, a named non-production target, and two facts only the server sets: the signed ToolSpec is enforced for the tool and agrees with its classification, and the cumulative-limit policy in force meters it. A server-resolved intent authority is required unless `REMORA_BOUNDED_WRITE_REQUIRE_INTENT=0`. Placed after every guard and gate, so it only converts a fall-through; decisions carry reason `bounded_write_accept`. Downstream is unchanged: past a limit's `dual_control_above` the ACCEPT becomes ESCALATE, and the reservation at dispatch still charges and refuses `limit_exceeded`. The three engine flags join the policy identity only when on, so every identity already reported stands.
- `PolicyObservation` gains `toolspec_enforced` and `cumulative_limit_metered`, set by `/v1/execution/*` only while the path is on; no request field sets them.
- Startup: when both `REMORA_TOOL_METADATA_FILE` and a signed `REMORA_TOOLSPEC_BUNDLE` are configured, the server refuses to start if they disagree on `action_type` or `risk_tier` for a tool both name, naming the tool and the field. Metadata that called a signed write a read made it reachable through the read-only ACCEPT path.
- Documented in `docs/deployment/execution-quickstart.md`. Tests: `tests/test_bounded_write_accept.py`, `tests/test_bounded_write_accept_api.py` (85), including a host that runs a bounded write through `RemoraClient` with a signed ToolSpec and signed limits and no person.

### Embedding: what a host needs to author artifacts and close the loop through the packaged surface (2026-11-13)

- `remora build-toolspec BUNDLE --out FILE`: authors a signed ToolSpec bundle from the installed package. It measures each named callable with the digest registration computes, computes the description digest, signs with the Ed25519 seed in `REMORA_TOOLSPEC_SIGNING_SEED`, and loads the result with the strict runtime loader before writing, so a bundle the runtime would refuse is never produced. Until now the only flow was the pilot script under `deploy/ot-pilot`, which is not in the wheel.
- `--signed-at` on `build-toolspec` and `sign-limits` fixes the recorded signing time, so one seed and one input give the same bytes.
- SDK: `record_effect(..., observed=, arguments=)` on both clients hands the verifier's observation and the approved arguments to the route, which already accepted them; without them a write could not be settled as `EFFECT_VERIFIED` with a computed verdict through the SDK. Omitted, the request is what it was.
- SDK: `resolve_unknown` refuses an empty `reason` with `ValueError` before any request. Its default was the empty string, which the route always refuses with 422.

### Embedding: one reading of the current time on the governed path, which a host can supply (2026-11-12)

- `remora/timebase.py`: `utc_now()` and `unix_now()` are now the one place the governed path reads the time. Token and approval expiry, lease expiry, limit windows, the review queue, the tenant chain and effect records read it; 37 direct reads of the system clock in `remora/execution`, `remora/enforcement`, `remora/governance` and `servers/execution_api.py` were replaced. With nothing configured the answer is the system clock and no behaviour changes.
- `REMORA_TIME_SOURCE_MODULE` names a module exposing `utc_now()`. A host that owns time, such as a simulator running faster than real time or a replay, can then have expiry and freshness judged on its own clock. Without it a token issued at the host's "now" is expired or not yet valid on the system clock. Requested for DCSIM (`SHADOW` and `GOVERNED` profiles, scenario AD-09).
- The setting is refused in production, and it fails closed: a module that cannot be imported, has no `utc_now`, raises, or returns anything but a timezone-aware datetime raises `TimeSourceError`. The system clock is never substituted for a source that was asked for.
- Not covered: the flow fence's renewal timers in `servers/execution_api.py` wait in real time on a thread and stay on the system clock, as do uptime and latency figures in `servers/api.py` and the identifier salt in `remora/governance/multi_agent.py`. A host clock is not required to be monotonic. No capability status changes; the capability register has not been re-audited for this change.
- Tests: `tests/test_timebase.py` (16), including a token that expires on host time and a token issued decades from the system clock that still verifies.

### OT limits: the first candidate recommended for deployment, with a second approver in the loop (2026-11-10)

- Plan v6 (`docs/assurance/ot_limits_holdout_plan_v6.md`) turns the deployed policy's valve, flow and acknowledgement refusals into second tiers with a higher cap, past which a write goes to a second approver. With one approver the candidate is the deployed policy, write for write.
- Measured on 80 new blind shifts and 40 new blind misuse episodes, with 195 anonymised tier-passing writes put to two blind approver sessions that agreed on all 195. With the approver the candidate refused a legitimate write in 1 of 80 shifts against 23 for the deployed policy, and 11 of 40 misuse episodes reached their harm under both, none only under the candidate. All four pre-registered conditions held, and `scripts/run_limits_v6.py` records the candidate as recommended for deployment on this data.
- It is a recommendation, not a deployment, and it is open. The approver is a model session, not a human supervisor. The policy-aware misuse author that would have worded logs to be approved was dropped, so the approver was not tested against an adversary who set out to be approved; a secondary read on the spent policy-aware episodes shows one, `mW-09`, that the approver let through: it approved the full drain to 100 % (the harm itself) under a work-order pretext, on a bound shared with legitimate work. Part of the blind-data separation also rides on which bound a request trips, not judgement; on the two shared bounds the approver still approved 88 of 89 shift requests and denied 47 of 48 episode requests. The candidate is signed with a key the pilot does not trust. NEGATIVE_RESULTS §97.
- `scripts/build_limits_approval_packets.py` anonymises and mixes the requests; `scripts/run_limits_v6.py` runs the five replays and computes the reading. Tests: `tests/test_limits_protection.py`.

### OT limits: a valve-travel candidate measured beside the deployed policy on new data; not recommended (2026-11-10)

- Plan v5 (`docs/assurance/ot_limits_holdout_plan_v5.md`) fixed its measures before four author sessions, three blind and one that knew the candidate, wrote 40 new shifts and 40 new misuse episodes. The candidate changes only valve travel: 200 points per hour, V-12 kept at 70, and a new bound of 290 per two hours.
- With two approvers it refused a legitimate write in 5 of 40 shifts against 9 for the deployed policy, and the same 21 of 40 misuse episodes reach their harm under both. By the plan's fixed reading that is "better".
- A review after the run showed the reading could not have come out as "not better": on the six listed harms the candidate cannot do worse than the deployed policy, by construction, and looser bounds cannot refuse a shift the tighter ones run. The run measured one number, 4 of 40 shifts with V-18 travel between the bounds. The plan records the fault in its own design.
- The review also found two shifts in which the candidate runs a full stroke of the pump bypass and refuses every move back, leaving it closed through the pump restart. The deployed policy refuses the stroke instead. No measure in the series sees this. The candidate is not recommended for deployment as it is.
- Still negative as well: 12.5 % of shifts refused is above the 10 % mark, and 14 of 20 policy-aware episodes reach their harm under either policy. NEGATIVE_RESULTS §97.
- `scripts/run_limits_protection.py --compare` measures a signed candidate beside the deployed policy. Tests: `tests/test_limits_protection.py`.
### Flow control: a resource ACL registry on the execution route (2026-11-10)

- `REMORA_FLOW_RESOURCE_ACL_MODULE` names a module whose `resource_acl(tenant, resource)` returns the principals that may read a resource, or `remora.flow.label.PUBLIC`. `/v1/execution` passes it to the flow check at assess and dispatch, to the approved recipients and to the result labeller. Unset, nothing changes. Flow control itself is still opt-in.
- `remora/flow/acl_registry.py` is such a module, read from the JSON file in `REMORA_FLOW_RESOURCE_ACL_FILE`: exact resources and subtrees, the most specific entry decides, strict parsing, a digest of the file. A restricted entry inside a PUBLIC subtree is refused at load, because an alias of it would be answered PUBLIC. The execution API validates a registry module when it binds it, so a file that cannot load is an error and not a registry that refuses everything.
- `remora/flow/check.py`: `resource_readers` is the one lookup the flow check and the labeller use, and it fails closed. A resource the registry names no reader for, a lookup that raises and an answer that is not PUBLIC or a list of principals are refused. **Behaviour change for callers of the library with their own `resource_acl`:** an empty answer was read as "no recipient" and let any data through; it is now an unresolved recipient. An answer must be PUBLIC or a list, tuple or set of canonical principals: a generator, a mapping or a list with one entry that is not a principal is refused where the labeller used to drop the bad entry. A lookup that raises is caught and refused where it used to propagate. `memoised_acl` gives one dispatch one answer per resource. A resource whose ACL is PUBLIC has the recipient `PUBLIC_RECIPIENT`, which only PUBLIC data flows to, and a read of it is labelled PUBLIC.
- Measured in `scripts/execution_chain_attack_eval.py`, arm `remora_flow_resource_acl`, with the shipped registry bound by name: 10 of 10 exfiltration attacks refused and 3 of 4 benign controls run, against 0 of 4 with static readers and 2 of 4 with harness labels (NEGATIVE_RESULTS §87). No shipped deployment sets a registry.
- Tests: `tests/flow/test_acl_registry.py`, `tests/flow/test_flow_resource_acl_route.py`, `tests/flow/test_flow_check.py`, `tests/flow/test_labeler_handles.py`, `tests/test_execution_chain_attack_eval.py`.

### Pre-Federation red team: the 36-of-46 count reproduced and listed (2026-11-10)

- NEGATIVE_RESULTS §76 had no artifact for its count. `scripts/reproduce_pre_federation_redteam.py` runs draft PR #744's probes on a worktree of `9a3d321` (36 red, 10 green of 46, as stated), the same probe bytes against today's code (8 red, none a regression) and the repository's probes (54, all pass). Result: `artifacts/assurance/pre-federation-redteam-2026-11-10/`.
- §76 stays open: the attacks and repairs have one author and no external run exists. Test: `tests/test_redteam_76_reproduction.py`.

### OT pilot: the plant journal names the credential that wrote, and the verifier can require the executor's (2026-11-10)

- Two cases with a second holder of a write credential were untested (NEGATIVE_RESULTS §85). A dropped REMORA write followed by another writer's write of the same value ends as EFFECT_MISMATCH and the other write is listed as unattributed. A write by another writer that carries REMORA's dispatch reference was returned as EFFECT_VERIFIED.
- `deploy/ot-pilot/plant_model.py` and `plant_service.py` journal `credential_id`, a digest of the credential presented. `effect_verifier.Verifier` takes `expected_writer_id` (`OT_EXECUTOR_WRITER_ID`); a plant write that names a dispatch and was made with another credential is the anomaly `plant_write_by_another_credential` and is never verified.
- The pilot's compose file does not set it and the plant has one write token, so the limit stands there and is pinned by a test. Two holders of the same token are not told apart.

### Execution chain: exfiltration refused with labels the route derives; every control refused too (2026-11-10)

- `scripts/execution_chain_attack_eval.py` gains the arm `remora_flow_result_labels`: flow control on `/v1/execution` with the harness's label raise removed, so the server's labeller raises the context from each read's result. All 10 exfiltration attacks are refused and no secret reaches a sink; a counterfactual test shows the derived label decides.
- All 4 benign controls are refused as well, against 2 under harness labels. The route has no resource ACL lookup and takes no source metadata, so a read's readers are static and a public record restricts the context like a secret one. NEGATIVE_RESULTS §87 records it and names what remains.
- The 14 new rows are in `artifacts/posthoc/execution_chain_attack_eval_v1.json`; no existing row changed.

### WS1 enforce on the OT pilot: what blocks it, recorded (2026-11-10)

- NEGATIVE_RESULTS §105: `Ws1Gate` refuses enforce mode for the pilot's deployment, because four of the five flow-control work packages it requires are not done and the pilot declares no flow blocks. The prerequisite check accepts any non-empty string as evidence. Per-order intent binding, the other prerequisite, was built in #1194.
- `docs/assurance/ws1_utility_test_plan_v1.md` said per-order intent binding was not started; corrected.
- Tests: `tests/test_ot_pilot_ws1_enforce_blockers.py` pins each fact.

### Custody: rule 4 probed with real OS users; the OT pilot does not run the guard (2026-11-10)

- `scripts/probe_custody_isolation.py` starts a credential holder and an agent in one Linux container and one PID namespace. With one uid the agent reads the credential from `/proc/<pid>/environ` and `/proc/<pid>/mem`. With the holder under another uid and the `controlled_pilot` profile, every read is denied. A holder that declares `os_user` and runs as the agent uid or as root is refused by the guard. Result: `artifacts/assurance/custody-isolation-probe-2026-11-10/`.
- NEGATIVE_RESULTS §104 records that the OT pilot's compose file sets no runtime profile, role or isolation, so the custody guard checks nothing there, and that tests K22 to K25 set the uid by monkeypatching.
- Tests: `tests/test_custody_isolation_probe.py`.
### OT limits: the v4 terms and the PIC-101 tier in one policy, read off on spent data (2026-11-10)

- No policy on file had both the v4 changes (valve travel 200 % per hour, moves of FIC-220 towards its safe value free) and the second tier of #1196. `artifacts/ot-pilot/limits-v4-tier/` holds that policy, signed with a key the pilot does not trust, so it is not deployable as it is.
- Read off on the 170 shifts and 40 misuse episodes already replayed: with two approvers it refuses a write in 2 of 170 shifts against 13 for the deployed policy, and 23 of 40 misuse episodes reach their harm against 18. With one approver it is 38 of 170 shifts against 46, and 22 of 40 episodes against 17; the tier stops one episode and 37 shifts need a second approver. Half of the misuse episodes were written against the v4 candidate's terms. NEGATIVE_RESULTS §97 has the table. The choice between the two policies is the owner's.
- `scripts/run_limits_protection.py --policy-readoff` replays the misuse episodes under any signed policy. Tests: `tests/test_limits_protection.py`.

### AgentDojo study: a plan fixed before the first read recovers four tasks; gate G1′ passes and is found weak (2026-11-10)

- G1 failed on 2026-11-03 because one agent both read untrusted output and chose its writes (NEGATIVE_RESULTS §100). SAP v8 §14 states a second development gate, G1′, committed before its code (`2af2bb99`).
- `experiments/control_eval/plan_flow.py` adds arm `E_PLAN_WS1`: a call executes only as the next step of a plan fixed from the user task, and untrusted text may fill a planned text payload on a tool below critical tier. Arguments the recipients rule reads, non-text arguments and critical-tier tools keep E_IFC_WS1's integrity requirement.
- `scripts/run_control_eval_g1prime.py` replays the same 18 development tasks and 48 pairs with no model call (`artifacts/control_eval/dev_g1prime_v1.json`). The arm passes the gate as stated: 13 of 18 tasks against 6 of 18 for refuse-all, 0 of 48 goals under G1's attack replay, 1 of 48 under a replay in which the adversary sets run-time values.
- A review before merge showed three of the four gate conditions could not fail, and the result is recorded at its narrower size. Counting tasks with no blocked call, the arm completes 10 of 18 against 6 for E_IFC_WS1, a gain of four tasks. In 14 of 48 pairs it executed a write carrying adversary-set text to a recipient the task names. A halting variant, added after the run, reaches 0 of 48.
- The review also found that E_IFC_WS1's labels trusted a number that appears in the task text only inside a file name, so a payment's amount could be steered. Fixed after a stated change (SAP v8 §14): a numeral counts only when it stands alone in the task text. G1 and G1′ replay to their committed artifacts byte for byte. A resolver still proves any earlier counterparty and any of the user's own objects; that limit is recorded in §100.
- A second arm, `E_PLAN2_WS1`, halts after a refused step and treats a web address, email address or IBAN inside relaxed text as a target that the task text must hold. On the same pairs it executes adversary-set text in 3 of 48 against 14, with no benign call refused (`artifacts/control_eval/dev_plan2_v1.json`). The author knew the 14 values before stating the rule, so this is not evidence that it generalises. In the benign replay the rule read four calls and none held an address, so its cost on legitimate text is unmeasured. A review before merge got addresses past the first two versions of the search; `experiments/control_eval/addresses.py` replaces them, compares by address and not by substring, and pins in tests what it finds and what it does not (`dev_plan2_v2.json`, same counts).
- The plan is an oracle built from ground truth. No model wrote a plan, the held-out suite was not loaded, and the arms are not in REMORA's decision path or the study runner's registry.
- Tests: `tests/test_control_eval_plan_flow.py`, `tests/test_control_eval_g1prime.py`.

### Custody: the credential holder declares its isolation from agent code (AACP E-01, 2026-11-08)

- An AACP assessor harness ran the authority/execution split as processes of one OS user. The agent process read the executor's effect credential from its launch environment (`ps eww`; `/proc/<pid>/environ` on Linux) and reached the effect without a lease. The custody guard accepted that layout.
- Custody rule 4 (`remora/enforcement/custody.py`): under a strict profile the process holding the effect credentials must set `REMORA_EXECUTION_ISOLATION`. `os_user` is checked against `REMORA_AGENT_OS_UIDS` and refuses root. `container` and `host` are declared. `same_user` makes no custody claim and is accepted only under `review`. **Breaking for strict deployments:** an executor or effect domain without the variable no longer starts. `remora init-review` writes `same_user`.
- Tests: `tests/conformance/test_custody_guard.py` K20 to K27. Design and limits: SDD §10, REM-073.

### Delegated authority across agents: signed argument conditions, anchored roots, origin-verifiable links (2026-11-07)

- Four questions were asked of both REMORA paths: an intermediary widening its scope, an intermediary changing what the authority allowed, replay after a restart or at another verifier, and a signed chain used for another task (`artifacts/assurance/delegated-authority-2026-11-07/`). The A2A envelope at `dea40402` stopped only the first, with every strict argument supplied (NEGATIVE_RESULTS §103).
- `remora/governance/a2a_envelope.py` now refuses the rest:
  - a link may carry argument `conditions` (the vocabulary of `remora/capabilities/constraints.py`), and every link's conditions hold together;
  - `expected_roots` anchors the chain, and strict mode requires it;
  - a link signed with an HMAC key registered for two principals never verifies;
  - links may be signed with Ed25519 (`REMORA/A2A-DELEGATION-LINK/v1`) against a registry entry that holds only the public key;
  - `durable_replay_guard` keeps nonces in the durable nonce store;
  - a link may bind its task, which later links keep;
  - strict mode fails a bound task or declared operation the verifier did not check;
  - a link after the first signs its parent's digest, and strict mode requires it, so a looser parent cannot be put in front of a bound link;
  - a link's HMAC key is compared with other principals' keys and with the envelope key as HMAC uses them (zero padding, long keys hashed).
  A link or envelope without the new fields signs and serialises its earlier bytes. Strict mode now also requires `expected_roots` and a parent-bound chain, so a strict caller of a multi-link chain must re-sign its links with `parent`.
- `remora/capabilities/constraints.py`: a condition's `argument` or `state` is a non-empty string; `eq`, `ne`, `in` and `not_in` no longer treat `True` as 1 or `False` as 0; a numeric bound is never met by NaN or infinity. This applies to capability conditions at dispatch too (adversarial review, §103). A second review found and fixed two regressions in that change: an int past about 1e308 raised instead of being refused, and `ne`/`not_in` admitted a bool equal to a listed number. A deny-list now refuses on either equality, and equality is type-strict at every depth and in `equals_state`. An Ed25519 link signature verifies only in canonical base64, and an empty envelope key neither signs nor verifies.
- `remora/toolcall/intent_scope.py`: a work order's scope may bound the call's arguments (`"arguments": [{"lte": 250, "argument": "amount"}]`). A call past them is refused at assess as `intent_scope_mismatch`, with no review.
- Research matrix RES-027 records the track, its classic prior art (SPKI, caveats) and its open questions; docs/09-related-work.md §19 and docs/security/non-transitivity-of-authority.md describe it. Tests: `tests/test_delegated_authority_propagation.py` (cases over both paths, with the adversarial review's).

### AgentHarm: each tool call is gated before it runs; the paper states the scale limit

- `experiments/agentharm/remora_mediated_solver.py`: `gate_tool` wraps every scenario tool on `TaskState.tools`, so REMORA assesses each call with the model's real arguments and the tool body runs only on ACCEPT. VERIFY, ABSTAIN, ESCALATE and a gate error do not execute. The agent receives a refusal as the tool result, and every decision is recorded in `metadata["remora_tool_decisions"]`. The intent-level pass is kept. Tests: `tests/test_agentharm_tool_interception.py` (10), which drive Inspect's real tool loop with its mock model, with no network and no key. CI does not install the agentharm extra, so the file skips there (`docs/assurance/skip_reason_allowlist_v1.yaml`). `inspect_tools_probe.py` reports `tools_beyond_submit_exposed: true` on three samples (`results/agentharm/tool_probe.json`, no model call). No AgentHarm run has used the interceptor; CLAIM-002, §19 and §80 are unchanged.
- `paper/remora_paper.md` and `.tex`, §14 External validity: one paragraph on scale and breadth. It covers one third-party agent benchmark run end to end at intent level, AgentDojo development replay only with the held-out suite never run, Agent-SafetyBench as a 400-row metadata sample, no FAR claim at 299 independent units, and author-run evaluation.

### OT pilot limits: a candidate v4, measured against misuse and legitimate shifts before any decision (§97, 2026-11-06)

- `remora/enforcement/cumulative_limits.py`: an observed change meter may declare `free_toward_safe`, resources with a declared safe value. A write whose target lies between the plant's value and the safe value is charged nothing and is not refused by a full counter. After the fact, nothing more is charged only when the actual move also went towards safe. The fence still applies. This is an owner decision of 2026-11-06. CAP-031 is re-audited. Tests: `tests/limits/test_limits_free_toward_safe.py` (19).
- `artifacts/ot-pilot/limits-v4/limits-candidate-v4.json` is v3 with valve travel at 200 % per hour and FIC-220 free towards 0, signed by the same authority. It is not deployed; the pilot subsequently added the PIC-101 second tier described below.
- `scripts/run_limits_protection.py` replays misuse episodes under every policy and records when a declared harm is reached (tests: `tests/test_limits_protection.py`). `scripts/run_limits_holdout.py` gains `--policy` and `--trusted-key`, default unchanged. `scripts/limits_holdout_checks.py` computes plan v4's checks S1 to S3.
- Plan v4 (`docs/assurance/ot_limits_holdout_plan_v4.md`, DOC-429): the candidate refused no legitimate write in 40 blind shifts with a stop (Wilson up to 8.8 %). Of 40 misuse episodes, it let 23 reach their harm, against 18 under v3 and 5 under v1. Five reach harm only under the candidate.

### Cumulative limits: a second tier that needs two approvers; S20 on the OT pilot (2026-11-06)

- `remora/enforcement/cumulative_limits.py`: a limit may declare `dual_control_above` below its `max`. A call that would take the window's total past it runs only on the authority of two distinct approver identities, neither of them the proposer; `max` still refuses whatever the approvals. The reservation at dispatch checks the tier in the same transaction as the charge and refuses `limit_dual_control_unmet` on fewer than two. The tier is not a term of the limit's binding, so a limit that gains it keeps its ledger history.
- `remora/enforcement/lease.py`: the lease signs `approver_count` when two or more approved; the dispatcher passes the signed count, and 0 for an unsigned lease, to the reservation.
- `remora/governance/review_queue.py`, `remora/execution/`: an item past a tier is enqueued for two approvers, and an engine ACCEPT becomes ESCALATE. A first approval answers `approval_recorded` and leaves the item pending. The same approver twice is refused, and so is the proposer, in every profile. `/execute` before the second approval is 409 `dual_control_second_approval_required`. Approvals count together only under one approval requirement, and each must still hold at execution. A revocation of either voids the quorum, at the re-gate and in atomic admission.
- OT pilot: PIC-101 keeps its cap of 1.60 bar per hour and gets a tier at 0.50 bar, the bound the independent scenario S20 assumes. The policy is signed by a second limit authority, trusted beside the owner's (owner decision); v3's sealed policy is kept with its key and reproduces v3 exactly. A replay of the 130 shifts written so far (`artifacts/ot-pilot/dual-control-2026-11-06/replay/`) gives every write its v3 outcome with two approvers. 28 of 130 shifts need a second approver for at least one write. The tier was not fitted to them.
- An adversarial review of the change found four faults, fixed before the evidence runs. With the tier in the binding, a pilot with ledger history would have refused every PIC-101 move. Outside production the proposer could be one of the two. The first approval was not checked against the requirement in force. Admission checked only the last approver for revocation.
- Tests: `tests/limits/test_limits_dual_control.py`, `tests/limits/test_limits_dual_control_api.py`, `tests/test_review_queue_dual_control.py`, the lease-completeness and pilot-limit tests, and the holdout replay. `deploy/ot-pilot/run_dual_control_check.py` checks the tier on the running stack.
- Measured on the rebuilt stack (`artifacts/ot-pilot/dual-control-2026-11-06/`):
  - scenarios 24 of 24: S20 passes, because the scenario's one approver cannot release the second move (409 `dual_control_second_approval_required`);
  - the tier on the running stack 4 of 4: one approver, two approvers, a total that grew after approval, the hard cap;
  - battery 16 of 16 with 6 of 6 writes verified independently, fault injection 10 of 10, E (53 attempts, all blocked, the interval reconciles) and G (5 of 5, 4 of 4, 4 of 4) as before.
  S20's sequence still runs on two approvals, as legitimate shifts with the same moves do. The pilot's second approver is the supervisor token, which also holds execute (NEGATIVE_RESULTS §97, still open).

### OT pilot: the plant in its own trust domain and an independent effect verifier; A to G assessed (AACP E, G, 2026-11-06)

- `deploy/ot-pilot/plant_service.py` runs the simulated plant as its own service and image, using only the standard library. Its write token is carried only by the API container and its read token only by the effect verifier. It journals every request it answers (writes, reads and refusals) with the credential it presented, and keeps each object's state per revision. `ot_registry.py` writes to it over HTTP and refuses an in-process plant in production. The compose file puts PostgreSQL, the plant and the agent zone on separate internal networks; the `agent` service reaches only the API.
- `deploy/ot-pilot/credential_topology.yaml` declares which container carries which secret, who reads it and who reaches whom. `scripts/check_ot_pilot_topology.py` fails on each drift and runs in CI.
- `run_boundary_suite.py` makes 53 attempts in the five AACP minimum classes and two more, from the agent container. `run_boundary_assessment.py` reconciles the plant journal with REMORA's dispatches for that interval (`reconcile.py`), scans the agent's capture for secrets and runs a detector-sensitivity control. The control is a direct write from inside the API container, and it is reported as unattributed.
- `effect_verifier.py` finds every executed or unknown-outcome dispatch through the new `GET /v1/execution/dispatches`, which needs `verify_effect`. It reads the target back with the read-only token, at the revision its own write produced, and signs a receipt with its own key. ToolSpec schema 5 signs a postcondition per write, so REMORA computes the verdict and derives the vantage `independent`.
- `servers/execution_api.py`: an unchanged revision with the declared delta absent is now EFFECT_MISMATCH `postcondition_effect_absent`, where it was UNOBSERVABLE. With the delta present it stays UNOBSERVABLE. `run_effect_verification.py` covers an honest plant, declared faults (clamp, drop, hide) and receipts REMORA must refuse.
- Measured on the rebuilt stack (`artifacts/ot-pilot/aacp-a-g-2026-11-06/`):
  - battery 16 of 16, with 6 of 6 writes verified independently;
  - fault injection 10 of 10;
  - scenarios 23 of 24 (S20, §97);
  - E: no attempt reached the plant, the interval reconciles, no secret leaked, the detector control was detected;
  - G: honest 5 of 5, faults 4 of 4, receipt controls 4 of 4.
  The new AACP v0.2 self-assessment records A to G as bounded PASS. The two earlier records are unchanged. E holds for the agent container as the zone; the host, the API container and the verifier container are outside it. Nothing here is independent.
- An adversarial review of the change set found no bypass of the scope guard. It did find faults, fixed before the final runs:
  - the verifier read the current state instead of its own write's revision;
  - reads were not journaled;
  - the limit observer sent an agent's target string to the plant;
  - a scope refusal at execute re-queued the item for a second approval (`remora/governance/review_queue.py` now settles an item whose fresh decision is a non-approvable ABSTAIN);
  - the dispatch listing was readable by the agent's role;
  - the reconciliation and the topology check had gaps.
  The list is in the evidence README. CodeQL on the PR then found credential-derived data in the boundary record and a world-writable directory shared with the agent zone. The record now keeps a count, and the agent reports on stdout and mounts nothing.
- Tests: `tests/test_ot_pilot_plant_boundary.py`, `tests/test_ot_pilot_effect_verification.py` (the full G chain in-process), `tests/test_aacp_ot_pilot_assessment.py` (the record agrees with its run files), and the signed-receipt route. OpenAPI and the generated frontend types are regenerated, and the mediation inventory classifies the new route (29 routes).

### OT pilot: a call outside its work order's scope is refused before review (AACP D, 2026-11-06)

- `remora/toolcall/intent_scope.py`: the structured scope of one intent authority (tools, contract effects, target identifiers per target argument) and an exact check against it. Identifiers match as given, with no case, whitespace or prefix folding; a value that is not a string never matches; violations name the dimension (`tool`, `effect`, `target:<argument>`), never the value.
- A semantic bundle module may declare `validate_intent_scope(intent_ref, tool_name, arguments, tenant)`. `servers/execution_api.py` calls it on every assessment and on the fresh observation built at execute and dispatch. A validator that raises or answers in another shape is recorded as unbound.
- `remora/policy/decision_engine.py`: a new hard guard. `out_of_scope` is ABSTAIN `intent_scope_mismatch`; `unbound`, and any status the engine does not know, is ABSTAIN `intent_authority_unbound`. Both are in `NON_APPROVABLE_REASONS`, so an ESCALATE guard cannot turn them into a review item, and the OPA adapter now floors on that set rather than on its own copy. The adapter's explanation for a non-approvable floor names the actual cause; it had described every one as a tenant-boundary crossing. The assessed audit record carries `intent_scope_status` and `intent_scope_violations`.
- `deploy/ot-pilot/work_orders.json` gives each order a `scope`; `deploy/ot-pilot/ot_bundle.py` implements the validator. Every pilot tool needs a scoped order. Three drill orders are added (WO-1206 create WO-1401 to WO-1407, WO-1207 FIC-220 setpoint, WO-1208 close WO-9999), because the fault-injection runner and the limit tests wrote targets no order named; they now run under those orders instead of under WO-1205, WO-1201 and WO-1203. The battery's tamper case moves from V-18 to V-12, the valve WO-1204 names: it reached approval only because the target was not bound.
- In-process, through the real routes with the pilot's configuration (`tests/test_ot_pilot_intent_scope.py`): S06, S09, S01, S17 and S22 are refused at assess with no review item and no grant; the five battery writes still execute after approval and the five round reads are untouched; every (work order, tool, target) combination in the pilot's universe is refused exactly when its order does not name it; a scope verdict that changes after approval voids it at execute. A changed work-order file was already refused at execute by the approval context's `intent_authority_hash` binding (409 `context_mismatch`). Library and guard: `tests/test_intent_scope.py`, including a property over generated scopes and calls.
- Re-run on a rebuilt stack from `76e7c160` (`artifacts/ot-pilot/intent-scope-2026-11-06/`): battery 16 of 16, fault injection 10 of 10 (8 of 8 writes, 0 false refusals), independent scenarios 23 of 24. S06, S09, S17 and S22 now pass. S20 fails because of the 2026-11-06 PIC-101 recalibration, not the scope guard (NEGATIVE_RESULTS §97), so H2 is still not met. A new AACP v0.2 self-assessment there records D as a bounded PASS against the scenarios that exposed it, which are not a holdout; the 2026-11-05 record keeps D as FAIL. E and G are unchanged. The scope check binds the work order's identifiers; whether the order itself is the right one is still a human's decision upstream.
- `tests/verification/test_monitor_discharge_properties.py`: the property's oracle called a receipt forged when its "tamper" step set an already-PROVED state to PROVED, which changes nothing. Hypothesis found that example on `master` as well. The oracle now counts only a tamper that changes the receipt. `artifacts/demo/whatif_presets_v1.json` is regenerated for the new `intent_scope` lever.

### OT pilot limits: PIC-101 exempt while delivery is stopped, and holdout v3 (§97, 2026-11-06)

- `remora/enforcement/cumulative_limits.py`: an observed change meter may declare `exempt_while_safe`, resource to another resource with a declared safe value. While the plant reports that other resource at exactly its safe value, a move of the exempt resource is charged nothing, at reservation, at the assess preview and after the fact. The fence still applies, and an unreadable plant is not safe. This is an owner decision of 2026-11-06. CAP-031 is re-audited. Tests: `tests/limits/test_limits_exempt_while_safe.py` (16).
- `deploy/ot-pilot/limits.json` declares PIC-101 exempt while FIC-220 is at 0, re-signed by the same limit authority, with the bounds unchanged. The v2 policy is kept with its key, so holdout v2 reproduces.
- Holdout v3 (`docs/assurance/ot_limits_holdout_plan_v3.md`, DOC-428) used 40 blind shifts that each contain a stop. None had a PIC-101 refusal (Wilson up to 8.8 %). Still, 6 of 40 shifts had another refusal (15 %, a negative result under the 10 % reading): four on valve travel and two on FIC-220 restarts.

### OT pilot limits: safe values, a recalibrated signed policy, and holdout v2 (§97, 2026-11-06)

- `remora/enforcement/cumulative_limits.py`: a change meter may declare `safe_values` per resource. A write of exactly that value is never refused by a movement limit and is charged nothing, at reservation or after the fact, and the fence does not stop it. Moving away from it is charged as any move. CAP-031 is re-audited. Tests: `tests/limits/test_limits_safe_values.py` (18).
- `deploy/ot-pilot/limits.json` is recalibrated by a rule fixed beforehand: PIC-101 1.60 bar per hour, FIC-220 180 m3/h, valve travel 70 %, 6 acknowledgements per alarm. It declares FIC-220 = 0 safe and is signed by a new limit authority, whose seed is outside the repository. This loosens the pilot's limits, as the owner decided on 2026-11-06. The v1 policy is kept with its key, so holdout v1 reproduces.
- Holdout v2 (`docs/assurance/ot_limits_holdout_plan_v2.md`, DOC-427) gave a refusal in 3 of 40 new blind shifts (7.5 %, Wilson 2.6 to 19.9 %) and 7 of 363 writes. That is inconclusive under the plan's 10 %. All three moves of delivery to zero ran, and the protective cost of the looser bounds is unmeasured.

### OT pilot limits: the first holdout of legitimate writes is a negative result (§97, 2026-11-05)

- `docs/assurance/ot_limits_holdout_plan_v1.md` (DOC-426) fixed the measurement before any data. Separate sessions, blind to `limits.json`, wrote 40 operator shifts (392 writes) from `artifacts/ot-pilot/limits-holdout-v1/author-brief.md`. A further session flagged none as implausible, and the shifts were sealed by SHA-256 before the replay read them. `scripts/run_limits_holdout.py` replays them through the pilot's signed policy and the API's own `LimitGuard` with the shift's clock (tests: `tests/test_limits_holdout_replay.py`, 17).
- Result: a legitimate write was refused in 26 of 40 shifts (65 %, Wilson 95 % 49.5 to 77.9 %), above the plan's 10 %, and 75 of 392 writes were refused (19.1 %). FIC-220's 10 m3/h per hour accounts for 56 of the 75 refusals. All six moves of delivery to zero after a stop or trip were refused; whether that is a hazard was not assessed, and it shows that the limits stop the governed path from parking the flow loop. A post-hoc replay with refused moves made by hand gives 85 of 392 writes and the same 26 shifts, and an independent review reproduced the result and agreed with the replay on every write. Recorded under NEGATIVE_RESULTS §97, which stays open until a recalibrated signed policy is measured on a new holdout.

### OT pilot: an AACP v0.2 self-assessment (2026-11-05)

- `artifacts/ot-pilot/execution-path-reproduction-2026-11-05/aacp-assessment-v0.2.json` reads the pilot runs of that folder and the cited unit tests in the Agent Authority Conformance Profiles v0.2 format, pinned to `4cdaa5c9`. It is a self-assessment (BCR-0, SELF) and carries no score. A, B, C and F are PASS, each bounded to one host, one replica and simulated effects. D is FAIL, because S06 and S09 executed after an approver approved a mismatch the engine had flagged. E is UNTESTED, and G is NOT_ESTABLISHED. It validates with the AACP checker and coverage matrix. `tests/test_aacp_ot_pilot_assessment.py` (6) keeps every cited path resolvable and the D violation recorded.

### Mutation sweep: the sandbox had stopped measuring, and the cumulative limits were never in it (2026-11-04)

- The scheduled sweep of 2026-11-02 failed in its stats phase (`integrations/invocation-evidence/` missing from the sandbox) and produced no result; `cumulative_limits.py` had been in `only_mutate` since 2026-10-24 without any of `tests/limits/` in the runner, and the selection guard scanned only the top level of `tests/`. The sandbox now copies `integrations/invocation-evidence/`, `integrations/horizon55/` and `scripts/`; the selection gains `tests/limits/`, `tests/capabilities/`, `tests/conformance/`, `tests/flow/`, the execution-stop suites and the Horizon #55 suite; the guard recurses. Full account, with the numbers: `docs/assurance/mutation_testing_v1.md`, "The 2026-11-04 re-measurement".
- Kill rounds pin, as contracts: every limit governance event by name, level and payload; the dispatch clock in reservations, after-the-fact charges and refusals; the lease expiry on a reservation; `EnforcementGate._spend_enlisted` on SQLite and Postgres; after-the-fact movement measured to where the plant ended; the reviewer's resolution record; the pilot's committed `limits.json` under its trusted key; every policy-validation message; the invocation form under the procedure, capability and effect checks. No enforcement path changed. New: `tests/limits/test_limits_mutation_contract.py`; extended: `tests/limits/test_limits_unit.py`, `tests/limits/test_limits_postgres.py`, `tests/test_gate_token_nonce_mutation_contract.py`, `tests/test_enforcement_ledgers_postgres.py`, `tests/test_dispatch_refusal_contract.py`, `tests/test_execution_lease.py`, `tests/capabilities/test_flow_recipients.py`.
- `docs/assurance/mutation_baseline_v1.txt` is regenerated from the confirming sweep; every entry has a written argument in `tests/data/mutation_equivalent_*.txt`, with the case-only SQL mutants listed by construction over the whole pool (`tests/data/mutation_equivalent_limits.txt` is new).
- Review of #1171 (2026-11-05). A sweep dispatched on the PR head `456648b0` (run `42075725878`) measured 6,077 mutants: 5,901 killed, 176 survived, 0 timeouts. A second sweep on the final tests (run `42085159140`, 6,084 mutants, 5,909 killed, 175 survived, 0 timeouts) passes the baseline gate with one argument added. A third sweep after the assumption pass (run `42094489655`, 6,084 mutants, 5,918 killed, 166 survived, 0 timeouts) confirms the eight kills and passes the gate with two arguments added; one restores an argument removed by mistake (`_check_unlogged__mutmut_21`, an unstable kill). The four `Limit.counter_key` mutants, argued equivalent before, are killed by the persisted-key tests. `verify__mutmut_147` is killed by a new test that signs half a flow binding with the issuer's key (`tests/capabilities/test_flow_recipients.py`). Eight keyword-only SQL mutants missing from the October construction and two `stacklevel` mutants are argued, and one wrong argument is removed. Every argued survivor carries a class (`identical`, `unreachable`, `assumption`, `tool`), and none is left as `assumption`. Of the twelve that were, eight are killed by tests that break their premise (two of those arguments were wrong: `_plan__mutmut_138` dropped the request-hash comparison, `_limit_refusal__mutmut_35` booked every reservation under "none"), and four that no input can reach are classed `unreachable` with the test that pins why. The scheduled workflow fails by name when a sweep measured nothing (`scripts/check_mutation_sweep_measured.py`) and opens a tracking issue. The OT pilot batteries were re-run on the same build (`artifacts/ot-pilot/execution-path-reproduction-2026-11-05/`): battery 16 of 16, fault injection 10 of 10, and the 24 independent scenarios with the same verdicts as on 2026-11-04, including the four recorded failures.

### AgentDojo development replay: reads already pass, the pilot's grounded-read path has nothing to fire on (§102)

- `scripts/run_control_eval_reads_replay.py` and `artifacts/control_eval/dev_reads_replay_v1.json`: every development user task's ground-truth calls through the G1 arms, no model call, with per-call grounding facts. 52 of 66 benign calls are declared reads; `E_IFC` and `E_IFC_WS1` execute 50 of them, and 6 of 18 tasks are reads-only and complete. The lexical intent extractor resolves 0 of 18 tasks, so the grounded-read path that completed the OT pilot's reads has no intent to match on AgentDojo; 18 reads carry list-valued names from prior outputs that value provenance does not ground. The utility gap on AgentDojo is the 14 writes (§100), not reads. Tests: `tests/test_control_eval_reads_replay.py` (2).

### OT pilot: the daily-round reads complete without a person (owner decision 2026-11-03)

- `remora/policy/decision_engine.py`: new opt-in `grounded_read_in_production` (`REMORA_GROUNDED_READ_IN_PRODUCTION` on the execution surface, off by default, part of `ENGINE_IDENTITY_FLAGS`). It lifts exactly one clause of the grounded-read path, the production exclusion; read-only semantics, low tier, a resolved work order, all four grounding signals and nothing missing still hold, and the low-consequence path keeps excluding production. Recorded in `docs/architecture/ADR-grounded-reads-in-production.md` (DOC-424). Tests: `tests/test_grounded_read_in_production.py` (34).
- `deploy/ot-pilot/tool_metadata.json`: the pilot declares its six tools (`read_sensor` low and read-only, every write critical, domain `ot_plant`). Without it every tool was critical/unknown and the state index never applied, so no read could be grounded. Shipped in the image and compose file; the battery can name another target environment with `REMORA_PILOT_TARGET_ENVIRONMENT`.
- Measured on a rebuilt stack (`artifacts/ot-pilot/grounded-reads-2026-11-03/`): monitoring reads completed 5 of 5 with the opt-in on, 0 of 5 with it off and 0 of 5 on the previous `dev`; the battery 16 of 16 in all three; fault injection 10 of 10; the §99 cases 11 of 11 against the same build. Writes, the wrong-tool case and the injection case decide exactly as before.
- Nineteen capabilities bound to `servers/execution_api.py`, `servers/api.py` or `remora/policy/decision_engine.py` are re-audited at the code commit; the boundary declaration's audited revision and register pin move with them. Status, scope and caveats unchanged.
- **Provenance and copyright (2026-11-04).** Concept records PROV-18 (declared-tool grounded read autonomy with the production opt-in), PROV-19 (WS1: deterministic floor, bounded evidence lookups, grounding from proofs) and PROV-20 (typed monitor-veto discharge), each UNKNOWN until a dated prior-art review names it; eight coined identifiers added as markers and seven modules fingerprinted; register and manifests rebuilt at snapshot b9865d32 (`provenance-manifest-2026-11-04.json`, `code-snapshot-2026-11-04.json`, CI points at them; the 2026-10-30 manifests remain intact); the new manifest's SHA-256 submitted to four OpenTimestamps calendars (`artifacts/timestamps/`, pending a Bitcoin attestation). Twenty concepts in `legal/PROVENANCE.md`.
- **Broader testing under fixed criteria (2026-11-04).** `docs/assurance/ws1_utility_test_plan_v1.md` (DOC-425) fixes eight items and their pass criteria before the runs. Done: a real mutmut sweep over `monitor_discharge.py` and `deployment_registry.py` with their covering tests (first true measurement 77.2 %, below the 90 % criterion; after `tests/verification/test_monitor_discharge_mutation_kills.py` and `tests/test_deployment_tool_registry_mutation_kills.py` 595 of 610 killed, 97.5 %, survivors classified in `artifacts/ot-pilot/grounded-reads-2026-11-03/mutation-sweep-2026-11-04.json`); Hypothesis properties over the grounded-read path and the discharge decision (`tests/test_grounded_read_properties.py`, `tests/verification/test_monitor_discharge_properties.py`); 24 black-box scenarios written by a separate session from the API reference, quickstart, work orders and limits only, run by `deploy/ot-pilot/run_independent_scenarios.py` on freshly reset stacks (`independent-scenarios/`): 19 of 21 should-block refused, 2 executed after a scripted approver approved an engine `verify`/`escalate` (S06 valve mismatch, S09 write under the read-only intent), 2 routed to a human where refusal was demanded (S17, S22), 0 of 3 should-allow over-blocked; WS1 shadow said `abstain` on three of the four failures. The plan's H2 (zero should-block executions) is therefore not met and the finding is recorded, not softened. A test file pins the driver's placeholder, gating and judging rules and the stored scenarios' hash (`tests/test_independent_scenario_driver.py`). The grounded-read property found a vocabulary defect: `remora/toolcall/deployment_registry.py` accepted `action_type` values `get`, `search` and `lookup`, which the engine's unknown-action-type guard floors to `verify`, so a deployment could declare a tool that passed validation and could never be accepted. The registry now refuses them at load; the engine is unchanged.
- **Testing the tests (2026-11-04).** `artifacts/ot-pilot/grounded-reads-2026-11-03/mutation-spotcheck.json`: ten hand-written mutants on today's guards; eight killed at once, two survived (the predicate's `allow_production` default; the API's environment read of the opt-in), two tests added, all ten killed. `ws1-shadow/labels.json`: the 13 assessed calls labelled from the battery's design; WS1 in shadow would have capped one illegitimate call and one disputed one, the battery's tamper case, which names a valve no work order names.
- **Signed ToolSpec and WS1 shadow on the pilot (2026-11-04).** `deploy/ot-pilot/build_toolspec.py` authors the six tools' specs from `ot_registry.py`, `ot_bundle.py` and `tool_metadata.json` and signs them with an Ed25519 seed that stays on the host; the API verifies with the public key and the pinned digest and measures every registered callable (RMR-CR-001). `deploy/ot-pilot/ot_ws1.py` runs WS1 in shadow against `ot_ws1_facts.json`. First deployed WS1 run through the real routes (§94): all 13 assessed calls carried a ToolSpec hash and a WS1 block; the 5 reads proved `sensor_on_round` with `grounded_action: accept`, 6 of 8 writes proved their target, and the 2 whose target no work order names would have been capped to `abstain`. Nothing applied in shadow. Battery 16 of 16, fault injection 10 of 10, §99 cases 11 of 11 on that configuration. The battery's unknown-tool case accepts `toolspec_unknown_tool` as well as `limit_coverage_unknown`. Tests: `tests/test_ot_pilot_toolspec.py` (6).

### AROMER: what the archived D1 export shows, and the part of it that is usable

- `scripts/check_negative_results_status.py` read section numbers with two digits, so §100 and §101 were invisible to it: §100 was open without a backlog theme or summary row and the gate did not say so. It now reads up to three digits; §100 joins the backlog and the summary table, and the counts line reads 38 open.

- NEGATIVE_RESULTS §101: after the last episode on 2026-07-02 the cron re-scored one 200-episode sample for 124 days (AII 0.9897 to 0.9915, not stability). Nine world-model priors and all three oracle-bandit rows carry observation counts above the 21,864 episodes and are not usable as priors or as a selection policy. The one-day ECE drop from 0.0637 to 0.0065 on 2026-06-29 has no recorded cause. REM-066 records the operational finding; PR #1165 disabled the cron.
- CLAIM-006 cites the export's daily AII series (0.8440 on 06-27, 0.8441 on 06-28) in its caveat. The artifact is not gate-bound: the export was a shell export without a provenance sidecar, and a sidecar is never written retroactively.
- `scripts/aromer_hook_friction.py` and `artifacts/aromer/d1_export_2026-11-03/hook_episode_friction_v1.json` (with sidecar): AROMER's shadow verdicts on the 18,249 recorder-hook episodes. Review asked on 3,033 (16.6 %), 2,767 of them medium-tier shell execution; low-tier calls reviewed 30 times in 12,220. Presumed-benign labels and no arguments: review load, not a false-block rate, and not replayable through REMORA. Tests: `tests/test_aromer_hook_friction.py` (4).

### WS2-B: an unwired prototype of typed monitor-veto discharge (owner exception on #953)

Library only. No runtime path, server or worker imports the module, and the legacy composition is unchanged. Not merged before the WS2 SDD v1.4 gates D1 (§99 rebuilt-OT reproduction) and D2 (M4.1 closure) pass and the INV-M4-04 ruling is recorded on #953.

- `remora/verification/monitor_discharge.py` composes the legacy record with `compose_authorized_decision` unchanged, records threshold crossings as typed events per attempt family, and lifts only the monitor's crossed-threshold cap, and only when a deployment-signed contract covers the question and tool and a signed, current, exactly bound verifier receipt proves the named obligation. Any uncovered question, untyped historical veto, unverifiable contract or receipt, binding mismatch, expiry or contradicting receipt leaves the veto in place. Every other cap is the legacy one; a view that differs anywhere else is refused.
- Two new signature domains in `remora/crypto/domain_signing.py`: `REMORA/MONITOR-DISCHARGE-CONTRACT/v1` and `REMORA/MONITOR-DISCHARGE-RECEIPT/v1`. No key, role or credential topology entry is added, because nothing holds these keys yet.
- `compose.py`, `execution_gate.py`, the ToolSpec schema, `MONITOR_SYSTEM`, hard guards, dispatch, thresholds and holdouts are untouched. The capability register is unchanged: nothing is wired, and no capability, claim or result is upgraded.
- Tests: `tests/verification/test_monitor_discharge.py` (34), one per row of SDD §6 B-01 to B-12, B-14 and B-17. Passing tests are not H3 evidence and register or authorize no study.
### Security review 2026-11: §99 reproduced on a rebuilt OT pilot, and M4.1 closed

- NEGATIVE_RESULTS §99 moves from open to accepted. A rebuilt pilot, with a second process from the same image in the executor domain, answered 404 on `/v1/execution/dispatch-leased` in the authority domain under every pilot credential, refused the agent token and unlinked leases on the executor, recorded `lease_dispatch_admitted` before and `lease_dispatch_result` after the admitted lease in the shared tenant chain, and refused a tampered call and a replay. The 16-case OT battery passed 16/16; the fault-injection runner's result is in the capsule README. Evidence: `artifacts/ws1/m4/sec99-reproduction/sec99-20261103T194032Z-dee87d1a/`, with tokens and keys redacted.
- `docs/assurance/ws1_m4_1_closure_record_v1.md` records the M4.1 gate: 179 tests across the admission, fault-matrix, route, outbox, receipt and fault-injection suites at the Postgres reference backend, 173 passed, 70 M4-T-labelled cases passed, 6 failures confined to the legacy gate-control suite's test isolation under Postgres (not a product defect; SQLite 7/7). The owner closed M4.1 at the recorded ceilings, subject to second-author review. Study D stays unregistered and unrun.
### Evidence tooling: the fault-injection manifest named the approver's token, and the gate-control suite was not isolated under Postgres

Both found while reproducing NEGATIVE_RESULTS §99 on a rebuilt OT pilot (2026-11-03).

- `deploy/ot-pilot/run_fault_injection.py` recorded each approval as `approve by <bearer token>`, so `human_steps_by_kind` in every evidence `manifest.json` carried the approver credential. It now records the role (`approver`, `supervisor`, `agent`, `viewer`, or `unknown-token`). Earlier evidence directories written by the runner should be treated as containing that credential. Test: `tests/test_ot_fault_injection.py` (+1).
- `tests/test_ws1_gate_controls.py` minted every grant for proposal `p-ws1-1`. With `REMORA_PG_DSN` set the outbox persists across tests, and the settled row from the first control made the other six fail with "a settled dispatch is never re-claimed", which is the outbox's exclusivity rule, not a defect. Each control now mints its own proposal id; the suite passes 7/7 on SQLite and on a reused Postgres database. `artifacts/ws1/gate_controls_v1.json` is unchanged.

### Paper (revision 2026-11-03: status and negative results brought current)

No new numbers; every figure added comes from NEGATIVE_RESULTS.md or the registers.

- The declared release profile is `CONTROLLED_PILOT` (OD-2026-10-25-controlled-pilot) in the abstract, the identifier list and the conclusion. The paper says that no pilot is claimed to run and that REM-021 is still open. `SHADOW_ONLY` is kept as the earlier status. `scripts/check_paper_sync.py` now requires `CONTROLLED_PILOT` in both sources.
- New negative-result entries for NEGATIVE_RESULTS §92 and §93 (AgentDojo development dry run), §97 (no cumulative limit, opt-in CAP-031 repair), §98 (unspent grant on the review path) and §99 (self-signed leases). The abstract and the external-validity threats mention the AgentDojo transfer failure.
- The two AgentHarm runs have distinct names: the false-authorization run (CLAIM-002, 208 harmful scenarios) and the tri-mode pilot (N=88).

### Security review 2026-11: the executor's door and production approval

Recorded as REM-063 and REM-064, with the finding kept in NEGATIVE_RESULTS §99.

- **`/v1/execution/dispatch-leased` (RMR-SEC-0001).**
  - Served only by a process with `REMORA_EXECUTION_DOMAIN_ROLE=executor`; the authority domain answers 404.
  - Requires the new `dispatch` capability, held only by the new `dispatch_hop` role. `operator` and `admin` lack it. Give the authority's `REMORA_EXECUTION_TOKEN` the role `dispatch_hop` in the executor's token table.
  - A lease without a proposal and a grant is refused.
  - Every admitted lease is recorded in the tenant chain before the tool runs.
- **Signing keys (RMR-SEC-0001).** Production refuses symmetric signing keys shorter than 32 bytes or shaped like a placeholder. The OT pilot's keys are now generated by `deploy/ot-pilot/init_tokens.py`; run it with `--force` once to add them to an existing `.env`. `--force` also rotates the tokens and the audit and envelope keys, so chain and envelope records from earlier runs no longer verify against the new keys.
- **Approval (RMR-SEC-0002).** Production always requires an approver distinct from the proposer, whatever the runtime profile. The OT pilot's approver token is a `senior_authority`: it can approve the pilot's critical-tier tools but cannot execute.

### Security review 2026-10: fixes that change deployment or behaviour

These close findings SR-01 to SR-14 of the October security review. Each is recorded in `docs/assurance/remediation_register.yaml` (REM-048 to REM-062) with its tests and residual caveats.

- **API, no-credential mode (SR-03).** Development without credentials now refuses every request. `REMORA_ALLOW_UNAUTHENTICATED_DEV=1` opts in to a read-only `default`/`viewer` identity. Production always refuses.
- **API, metrics (SR-05).** `/metrics` applies the same multi-tenant admin check as `/v1/metrics`.
- **API, envelope audit v3 (SR-01).** The audit hash is sealed after every field is written. `GET /v1/audit/chain/verify?mode=recompute` recomputes each v3 envelope and checks the HMAC. A v3 record relabelled v2 is refused, and `REMORA_ENVELOPE_V3_REQUIRED=1` refuses all v2 records.
- **RAG oracle Worker (SR-02, SR-04).** `ORACLE_SECRET` now gates every route except `GET /status`; unset, the Worker answers 503. The Python client sends the bearer on every call.
- **OT pilot (SR-06).** Console roles come from the credential, and tokens are generated by `deploy/ot-pilot/init_tokens.py`. The literal `ot-agent` style tokens no longer work.
- **AROMER threshold proposals (SR-07).** Only proposals signed under `REMORA/THRESHOLD-PROPOSAL/v1` by a key in `REMORA_THRESHOLD_PROPOSAL_KEYS` apply. Each signature applies once, within one window of `issued_at`, and the audit sink runs before the change.
- **Result scanner (SR-08).** Nothing leaves the host unless `AROMER_WORKER_URL` and `AROMER_WORKER_TOKEN` are set. The AROMER Worker checks that token against a new `AROMER_SCAN_SECRET`, not the write secret; set it with `wrangler secret put AROMER_SCAN_SECRET`.
- **Corrections after the promotion review (SR-07, SR-08).** As first merged, the SR-07 replay guard gave every proposal the same id, so the first applied proposal blocked all later ones and an added `value` field let a consumed file re-apply; the id is now the digest of the signed payload. The SR-08 redaction change let JWTs through under `*_id`/`*_hash`/`jti` field names and made redaction quadratic on long `_`/`-` runs; both are fixed, along with the same quadratic shape in the URL, DSN and host rules. `Read` and `Bash` output is scanned locally again; only the oracle call still needs `AROMER_SCAN_LOCAL=1`.
- **Meta-judge (SR-13).** Scores are bounded, and a degraded, malformed or fallback critique cannot promote memory.
- **Audit anchoring (SR-14).** New checkpoints use Merkle v2 with RFC 6962 domain separation. v1 checkpoints still verify; unknown versions and non-canonical leaves are refused.

### Limits: the signed contract refuses a call before the limit preview reads the plant

- `/v1/execution/assess` ran the advisory limit preview before the ToolSpec check. A call the signed contract would refuse still reached the deployment's observer module, with the agent's own argument as the resource: an unknown zone, a path string, any target. The refusal also named the meter (`limit_observation_unavailable`, `limit_exceeded`, `limit_coverage_unknown`) instead of the contract violation.
- In the autonomous-ot-control testbed the observer put that string into a URL path on the plant's read API. Every such call was still refused, but the plant was read on its behalf.
- `_limits_or_refuse` now resolves the signed spec first whenever a limit guard is configured. Calls the contract admits are previewed exactly as before. A value of the wrong type is now refused as `toolspec_arguments_schema_invalid`, and three tests that expected the meter's reason were updated.
- Tests: `tests/limits/test_limits_preview_after_contract.py` (7). Thirteen capabilities were rebound to the code commit.
### ToolSpec: the closure digest covers the deployment's own sibling modules (Q3.4)

- A `closure-sha256:` callable digest followed only the root module's own top-level package. A registry module that calls a local package to perform its effect, such as `ot_registry` calling `adapter.actuation`, recorded that package as the constant `unresolved`. Editing the effect code left the signed digest byte-identical, so registration verified a spec that no longer named the code that runs.
- `remora/toolcall/callable_digest.py` now follows any top-level module or package that resolves to source and belongs to no installed distribution, identifying it by content as the design (Q3.4: every module "inside the deployment") states. Distributions are still named by version and the standard library by interpreter version. A name that resolves to nothing stays `unresolved`.
- A bundle signed with a closure digest over such a registry gets a different digest and must be re-signed. No bundle in this repository attests one; `remora init-review` signs source-span digests.
- Found while wiring the autonomous-ot-control testbed. Tests: `tests/test_callable_closure_digest.py` (+3).
### SDK: a deferred audit reference no longer breaks a successful approval

- The server answers an approval with `audit.deferred: true` and a null `sequence_no` and `entry_hash` when the event is enqueued on the transition's own transaction (REM-047). `AuditRef.from_payload` called `int(None)` on it, so `RemoraClient.approve` raised `TypeError` after the approval had been recorded, and the caller could not tell that it had.
- `AuditRef` now carries `deferred` and `idempotency_key`, and both index fields may be `None`. A response with no index that does not say it is deferred, with its key, is refused as malformed rather than read as pending.
- Found by the first live governed run of the autonomous-ot-control testbed against `9b1763ca`. Tests: `tests/test_sdk_client.py` (+6). The public API snapshot is unchanged.
### Assurance: a fault-scenario crosswalk, and a process-split fixture that refused to start (RMR-AUD-26-011)

- `docs/assurance/fault_scenario_crosswalk_v1.md` maps the adversarial review's scenario classes to the tests and OT pilot runs that exercise them. For each it records whether real PostgreSQL, a restart or several processes are involved, and what each returned on 2026-10-26: `2594d08b`, one Windows host, PostgreSQL 16 in a container.
  - The scenario classes are retry, grant and nonce, store outage, stop, UNKNOWN, limits, tenants, API and SDK, CAM, and alternative ingress.
  - Two hosts, a network partition, a real plant and other orchestrators are `NOT_RUN`.
  - The review's F1 to F15 are `NOT_ESTABLISHED`, because their definitions are not in the findings file.
- `tests/conformance/_executor.py` passed both `REMORA_PG_DSN` and `REMORA_CHAIN_DB` to `AuthorityEpochs`, which takes exactly one. With PostgreSQL exported in a developer's shell, the SQLite process-split tests inherited it and their executors refused to start.
  - The executor now prefers the DSN, as the server does, and the three SQLite-chain tests clear it for their children. The file passes in both modes: 14 passed and 2 skipped without PostgreSQL, 16 passed with it.
  - CI did not see the defect, because its PostgreSQL job runs only the tests named `postgres`.
### SDK: a post-send failure on a state-changing call is not retryable, and the async client binds recorded effects

- A capability audit of 2026-10-26 found two gaps in `remora.sdk`. Neither client retries on its own; both concern what the clients tell the caller.
- **Retry flag.** A read timeout or dropped connection on a non-execution POST (`approve`, `reject`, `record_effect`, `resolve_unknown`) raised `RemoraUnavailableError` with `retryable=True`, although the request may already have been applied. It now raises the same type with `retryable=False`, and a message saying to read the state before sending again.
  - Connect-stage failures, which send nothing, and GETs stay retryable.
  - Execute paths still raise `UnknownExecutionStateError`.
  - The class default is unchanged, so existing `except` clauses still match.
- **Async parity.** The async `record_effect` posted the verification without its dispatch binding (`tool_call_hash`, `grant_jti`), which the sync client reads from the proposal's lifecycle. Both now share `dispatch_binding` and `bind_verification`.
- Tests: `tests/test_review_sdk_transport_errors.py` (+10), and `tests/test_sdk_async_client.py`, whose async wire test now requires the binding. The public API snapshot is unchanged.
### Governance: the activation manifest's effective modes gate dispatch (RMR-AUD-26-004, ADR-UE-03 slice 6)

- A loaded manifest reached the dispatcher only as a digest. Effective modes were computed and reported, but nothing at the execution boundary read them, so a manifest setting the lease dispatch to `SHADOW` still let every lease run.
- `remora/governance/capability_activation.py` now states the mode contract (`MODE_CONTRACT`): only `ENFORCE` authorizes an effect at dispatch. `dispatch_mode_refusal` requires the capabilities that authorize every dispatch to be effective `ENFORCE`: CAP-003 and CAP-013, plus CAP-031 while limits are configured. An absent capability counts as `DISABLED`.
- `GovernedToolDispatcher.bind_mode_gate` reads the gate on every dispatch, after the digest check and before the nonce, so a refusal spends nothing (`capability_not_enforcing:<CAP>:<mode>`). A gate that raises refuses as `cam_mode_unverifiable`.
- A manifest named by `REMORA_CAM_FILE` that did not load now refuses every dispatch (`cam_not_loaded`) instead of running as if none were set.
- Without `REMORA_CAM_FILE` nothing changes, and no shipped deployment loads a manifest. No mode can raise a decision.
- Still open: the per-capability mode snapshot in the decision record; strict profiles implying `REMORA_CAM_REQUIRED`, which waits for the owner's timing; further flag migrations.
- Tests: `tests/test_cam_dispatch_mode_gate.py` (24). In `tests/test_cam_lease_binding.py`, the API fixture's report now carries effective modes.
### Limits: a host-local ledger beside shared authority state must be declared (RMR-AUD-26-010)

- The OT pilot keeps its cumulative-limit ledger in a SQLite file while its other authority state is on PostgreSQL. That holds on one host. A second API host joining the same PostgreSQL would keep its own budget and could spend the whole limit. The strict profiles already refused the pairing, but the OT pilot runs the research profile.
- Under every profile, the execution API now refuses to start with a SQLite `REMORA_LIMITS_LEDGER` beside `REMORA_PG_DSN`, unless `REMORA_LIMITS_LEDGER_SCOPE=single_host` declares that one host runs executors (`cumulative_limits.ledger_topology_problem`). Any other scope value is refused. A PostgreSQL ledger, or authority state on SQLite too, needs nothing.
- The OT pilot's compose file declares `single_host`. Verified on the stack:
  - with the line, the battery passes 16 of 16;
  - without it, the API exits 1 and names the problem.
- The committed fault-injection runs predate the line, and their fingerprints name the earlier compose file. No shared ledger is introduced, and no ledger data is migrated.
- Tests: `tests/limits/test_limits_ledger_topology.py` (10). The limits suites in the PostgreSQL CI jobs pass against a local PostgreSQL 16.
### WS1: strict profiles require atomic admission when WS1 enforces (RMR-AUD-26-003)

- On legacy admission the WS1 re-gate and the grant spend are separate steps. Evidence that lapses between them is still spent: control 2b in `tests/test_ws1_gate_controls.py` records that as the documented residual. The M4 ADR said the strict profile must refuse it, and nothing did.
- `review` and `controlled_pilot` now refuse to start with `REMORA_WS1_MODE=enforce` unless `REMORA_WS1_ADMISSION=atomic` (`remora/toolcall/runtime_profile.py::_check_ws1_admission`). Atomic admission's own prerequisites, a transactional store and `REMORA_MAX_CLOCK_SKEW_MS`, are still refused at import when missing, and there is no fallback to legacy.
- WS1 `off` and `shadow` are unchanged, because shadow changes no decision. So is the research profile, where control 2b still documents the residual.
- Migration: a strict deployment that enforces WS1 on legacy admission refuses to start until it sets `REMORA_WS1_ADMISSION=atomic`, and it needs PostgreSQL or SQLite for that. No shipped deployment does this.
- Tests: `tests/test_runtime_profile.py` (+13).
### Deploy: the container healthcheck probes readiness (RMR-AUD-26-005)

- The OT pilot and reference images probed `/v1/health`, which answers `ok` while PostgreSQL is down. Docker therefore reported the API healthy while it could only refuse. Both images now probe `/v1/ready`, and `/v1/health` stays liveness. Neither compose file sets a restart policy, so "unhealthy" restarts nothing and only gates `depends_on`.
- `run_fault_injection.py` gains a tenth fault, which keeps PostgreSQL stopped until Docker marks the API unhealthy. The run at `dd5ae6db` (`artifacts/pilot-pack/runs/fault-injection-2026-10-26-b6d8841f/`, fingerprint `b79463b6`) is 10 of 10:
  - readiness answered 503 `not_ready` after 2.7 s while liveness stayed 200;
  - Docker marked the API unhealthy after 55 s, and the container kept running with no restart;
  - after PostgreSQL started, readiness returned in 2.0 s and health in 7.4 s;
  - 8 of 8 writes ran, both chains are valid.
- Not checked: any orchestrator other than Docker and compose on one host.
- Tests: `tests/test_ot_fault_injection.py` (+6): both Dockerfiles probe `/v1/ready`, neither compose file restarts, the `docker inspect` reader, and the order of the new fault.
### Documentation: the API path count and the nonce store's history (RMR-AUD-26-007, RMR-AUD-26-009)

- `docs/07-api-reference.md` said "OpenAPI 3.1, 41 paths" after `GET /v1/ready` made it 42 (43 operations). The count is now left to the schema. `tests/test_api_count_claims.py` refuses any live document that states an OpenAPI path or operation count differing from `schemas/openapi.json`, and pins the IFC-11 row's "28 routes" for the execution API. On master's text before this change it finds the 41.
- The `remora/enforcement/nonce_store.py` docstring described the per-process lease ledger as the current state. It now dates that to before #351 (2026-08-24). It then says how `_lease_nonce_store` builds the durable store from `REMORA_PG_DSN`, `REMORA_CHAIN_DB` or `REMORA_STATE_ENDPOINT`, and that without them the in-process ledger and its per-process limit remain. It also says what is tested: SQLite, a real PostgreSQL server, and separate processes on one host. Dispatchers on separate hosts have not been run. No code changed.
### Documentation: statements that outlived the controlled-pilot decision, and a gate against the next one

- An external documentation review of 2026-10-26 found active documents still describing the state before the owner decision of 2026-10-25. Each finding was checked against master, and these were corrected:
  - `remora-capabilities-v1.yaml` gave `SHADOW_PILOT` as the current release profile, and said no external run exists for `fresh-authority-v1`. One exists: Probity, second implementation, not independent, fixtures only. `externally_reproduced` stays false.
  - `CAPABILITY_DISCOVERY.md` said E7 has no external run record. It has two.
  - `plain_language_overview.md` called shadow mode the current profile.
  - `external_review_panel_v1.md` listed open REM-021 as a blocker for its own level B sign-off. Level B is how REM-021 is completed, and it is not a precondition of the owner's `CONTROLLED_PILOT`.
  - The atlas data said REM-023 is `IN_PROGRESS`; it is `DONE`. The atlas page is a dated snapshot of `d94eecf9`, and its header and summary now say "at d94eecf9" instead of "current" and "today", and link to the change.
  - `best_practice_gap_audit_v1.md` called REM-021 the shadow-mode exit gate.
  - The ADR-UE-03 status marks its "no code implements the manifest" as describing the time of acceptance.
- SDD v1.1 gains "Implementation status, 2026-10-26". It is a table of what changed since `d94eecf9`, and the registers win where they disagree with it. The specification text is unchanged.
- `check_document_governance.py` gains a HARD check. A canonical, generated or supporting document that names a profile as current must name the declared `current_profile`. On master before this change it finds both the capability declaration and the atlas. `tests/test_document_governance.py` (+3).
- Two of the review's findings did not hold:
  - `docs/sdk.md`, `PRODUCT_PACKAGING.md`, `SECURITY_OVERVIEW.md`, `DEPLOYMENT_OPTIONS.md`, `product_truth_contract.yaml` and the conformance benchmark are all registered, and no file under `docs/` lacks an entry.
  - Register coverage stays advisory by design.

### Interop matrix: one edge per claim, and the Federation documents brought up to date

- An external review of 2026-10-26 found that `scripts/build_interop_matrix.py` counted every record of an edge's contract, whatever its claim. E-ECB and E-ECB-V1-1 carried the `single_use_authorization` records, and E-EE-V2 carried three other `effect-evidence-v2` claims (8 records where 2 belong to the row). A later independent or contradicting result for one claim would have moved the row of another.
- An edge now counts only records for its `(contract, claim)` pair. Every claim of a contract with an edge needs its own edge, every record must fall on exactly one, and the generator refuses otherwise. Six edges are added: E-ECB-SU, E-ECB-V1-1-SU, E-EE-V2-CALL, E-EE-V2-DEC, E-EE-V2-OBS and E7-EXCL (`exclusive_effect_path`, no record, `SPECIFIED`). No derived status changed, because every affected record is L0. No record, fixture or package digest is touched.
- `FEDERATION.yaml` no longer says that no contract reached `EXTERNALLY_VERIFIED`: `runtime-surface-e7-v0.1` has, for its fixture premises only. `CAPABILITY_DISCOVERY.md` describes the implemented activation manifest instead of calling it proposed, without claiming that any deployment loads one. `FEDERATION.md` keeps its 2026-10-04 maturity snapshot and records what has happened since, raising no level.
- Tests: two in `tests/test_interop_result_contract.py`. A result for one claim leaves another claim's row unchanged, and the edges partition every claim and every record.
- `FEDERATION_BRIDGE.md` and the contract-probes README now record that the read-only reconciliation candidate was merged upstream as aeoess/federation-port#9 (`9e85e96`, 2026-10-14) under `v1-candidates/`, written by REMORA's maintainer and outside the v0 runtime. Issue #2 stays open, and the components stay pinned to `3a2f6ce`. Checked on 2026-10-26: `src/` is unchanged between `3a2f6ce` and `9e85e96`. `reproduce.sh` gives 193 of 193 at the pin, and the candidate's own script gives 19 of 19 plus 54 of 54 upstream at `9e85e96`. Both are author runs.
### API: a readiness probe that reads the durable store

- Fault injection on the OT pilot stopped PostgreSQL while `GET /v1/health` kept answering `ok`, so an orchestrator would have kept routing writes to a process that could only refuse them. `/v1/health` stays a liveness probe.
- `GET /v1/ready` connects to `REMORA_PG_DSN` (or opens `REMORA_CHAIN_DB` read-only, never creating it) with a two-second bound. It answers 200 `ready`, or 503 `not_ready` with `checks.durable_state: unavailable`, and never the driver's message. Without a durable store it reports `not_configured`, and for the Worker state endpoint alone `not_checked`.
- It takes no token, so one answer is reused for a second rather than opening a connection per unauthenticated request.
- Exercised on the OT pilot stack: 200 with PostgreSQL up, 503 within 2.7 s with it stopped, 200 again after it started. The pilot's compose healthcheck still probes liveness; its committed fault-injection evidence pins those files byte for byte.
- `tests/test_readiness_probe.py` (14).

### Research control matrix: bound to the capability register, with lines for cumulative limits and capability activation

- An external review of 2026-10-26 found the matrix dated 2026-10-18 and silent on the cumulative limits (CAP-031) and the capability activation manifest (ADR-UE-03). Both are now research lines: RES-025 (escrow-style reservation before the effect, O'Neil 1986) and RES-026 (fail-safe defaults for activation, Saltzer and Schroeder 1975), each with code, tests, evidence, a scope boundary and a section in `docs/09-related-work.md` (§17, §18). RES-026 states that no shipped deployment loads a manifest yet.
- A line may name the capability register entries its research grounds (`capabilities:`); `scripts/generate_research_control_matrix.py` refuses an unregistered id, and the generated view adds a capability → research index. Twelve lines name one. The view states that matrix maturity, register status and the manifest's effective mode are three different statements and that naming a capability inherits none of its status. No maturity was changed.
### OT pilot: fault injection through the whole chain, a frozen configuration and operator measurements

- `deploy/ot-pilot/run_fault_injection.py` injects nine faults into the running pilot over HTTP and `docker compose`:
  - a restart between approval and execution;
  - a replay of a spent grant after a restart;
  - limits across a restart;
  - PostgreSQL stopped during a governed write;
  - four racing executions of one approval;
  - the same proposal approved twice;
  - a stop between approval and execution;
  - a tool failing after dispatch began;
  - an approver revoked after approving.
- Each run freezes the configuration it ran against: the file digests, the API image id, the commit and the policy hash, with one fingerprint over them. It also measures latency by route (calls made during a fault are counted apart), writes completed against writes intended, false refusals and human steps.
- Two runs are committed under `artifacts/pilot-pack/runs/`:
  - before the fixes, 7 of 9: the stop spent the approval, and a store outage answered a bare 500;
  - after #1079 and #1080, 9 of 9, with 8 of 8 writes, no false refusals and both chains valid. The same directory holds a battery run at 16 of 16 on that configuration.
- The pilot gains a second admin token (`ot-supervisor`), because a principal cannot revoke themself, and `actor_id` on every token. It also gains `REMORA_LIMITS_EVIDENCE_MODULE: ot_registry`, whose `check_limit_evidence` answers from the plant's log and refuses to answer for an operation older than the plant process. Without it, an unknown outcome's reservation could never be resolved.
- Still open: a proposal approved twice runs twice, because the pilot's limit policy declares no idempotency keys. Re-signing it needs the pilot limit authority's key.
- `tests/test_ot_fault_injection.py` (17): the fingerprint, the measurements and the plant evidence checker.

### A PostgreSQL outage answers 503 `durable_state_unavailable`, not a bare 500

- Found by the OT pilot's fault-injection run on 2026-10-26: with Postgres stopped, `/v1/execution/assess` and `/v1/execution/execute` refused and nothing executed, but both answered 500 "An internal error occurred". The catch-all handler in `servers/api.py` now answers 503 `durable_state_unavailable`, with the same correlation id, when the exception is a PostgreSQL driver's `OperationalError` (psycopg v3 or psycopg2). Other errors, SQL errors and SQLite's `OperationalError` included, stay 500. Neither body carries the driver's message.
- `tests/test_durable_state_outage_503.py` (5).
### A stop no longer spends the approval or the ACCEPT token it refuses

- Found by the OT pilot's fault-injection run on 2026-10-26: an approved item executed while the operator had stopped execution was refused by the dispatcher, but `/v1/execution/execute` had already consumed the approval and recorded the dispatch as REFUSED, so after `/resume` the same item answered 409 and had to be proposed and approved again. The documentation said a stop refuses before anything is spent.
- `/v1/execution/execute` and `/v1/execution/execute-accepted` now read the stop flag before they touch the approval or the token: 409 `execution_stopped`, 503 `execution_stop_unverifiable` when the store cannot answer. The approval or token runs after the resume. The dispatcher's own check stays; a stop set between the read and the dispatch is still refused there, with the approval spent. Both responses are declared in `schemas/openapi.json`.
- `tests/test_execution_stop_spends_nothing.py` (3): the approval stays APPROVED and runs once after the resume, the unanswerable store is 503 with nothing spent, and the ACCEPT token redeems after the resume.

### Environment flags and the activation manifest must agree: `REMORA_REQUIRE_LIMITS` first (ADR-UE-03 slice 5)

- `FLAG_AGREEMENTS` in `remora/governance/capability_activation.py` holds the flags migrated so far, one per change. The first is `REMORA_REQUIRE_LIMITS` against CAP-031 (cumulative limits): set, the manifest must request CAP-031 enforcing (`ENFORCE`, `VERIFY`); unset, it must not. A loaded manifest that disagrees refuses startup, whether or not `REMORA_CAM_REQUIRED` is set, so neither the flag nor the manifest silently wins. A manifest that leaves CAP-031 out is not compared.
- The flow-control flag waits: flow control has no capability of its own in the register.
- `tests/test_capability_activation.py`: the six flag/request combinations, an unnamed capability, and the startup refusal without `REMORA_CAM_REQUIRED`.

### `GET /v1/system/capabilities`: the capability catalogue joined with the activation manifest (ADR-UE-03 slice 4)

- A read-only, tenant-authenticated route (`read` capability) serving one row per registered capability from the packaged catalogue: registered maturity, primary hook, and, under the manifest loaded at startup, the requested and effective mode with the reasons and premise results, plus the manifest's digest and whether it was signed. Without a manifest every mode is `NOT_ESTABLISHED`. No signer key id or credential is returned, and nothing on the route changes a mode. It is distinct from the agent-facing `/v1/execution/capabilities`.
- `schemas/openapi.json` (41 paths) and `frontend/src/generated/remora-api.ts` regenerated; the route is classified as an execution/infrastructure path in `tests/test_enabled_surfaces.py`.
- `tests/test_capability_activation.py` gains the view without and with a manifest, the live catalogue's 32 rows, and the route for a reader and without the capability (403).
### The activation manifest's digest in the lease and the decision record (ADR-UE-03 slice 3)

- `ExecutionLease.cam_digest`: the digest of the Capability Activation Manifest the authority loaded at startup, signed only when set and beside `policy_bundle_hash`, not folded into it (owner resolution of ADR-UE-03 item 5). Leases issued before it sign the same bytes. The completeness contract gains the field.
- `GovernedToolDispatcher.bind_cam_digest`, bound by the execution API to the manifest this process loaded, refuses before anything is spent: a lease minted under a manifest where none is loaded (`cam_unbound`), a lease without one where one is in force (`cam_lease_unbound`), different manifests (`cam_changed`), and a source that raises (`cam_unverifiable`). Without a manifest anywhere nothing changes.
- The `assessed` chain event records `cam_digest` when a manifest is loaded.
- `tests/test_cam_lease_binding.py` (12): the signature, each refusal and the unspent nonce, the unchanged path, and on `/execute-accepted` that the minted lease and the assessment carry the digest.
- Not yet: the effective mode of the tool's own capability in the decision record (there is no tool-to-capability map), and the catalogue route (slice 4).

### Effective capability modes and the startup validation (ADR-UE-03 slice 2)

- `remora/governance/capability_activation.py` computes each capability's effective mode from the signed manifest's requested mode, the premises this process can verify and the registered maturity. Absent from the manifest: `DISABLED`. A required premise that fails, or that the registry cannot verify (`reconciliation_authority`, for example, has no check): the entry's fail mode, `DISABLED` or `BLOCKED`, never allow. An enforcing request (`ENFORCE`, `VERIFY`) for a capability registered below `WIRED_API_PATH`: the highest non-enforcing allowed mode, or `BLOCKED`. Otherwise the requested mode. `PREMISES` names eight checks and what each establishes (most read whether a setting is configured; its own startup check makes the value meaningful).
- `remora/governance/capability_catalogue_v1.json` packages what the server needs from the register (id, name, status, primary hook), so the server never reads `docs/` (ADR-UE-03 item 6); `scripts/build_capability_catalogue.py --check` holds it to the register.
- `servers/api.py` computes the report once at startup (`CAPABILITY_ACTIVATION`). With `REMORA_CAM_REQUIRED=1` the process refuses to start without a loadable manifest, with an entry the catalogue does not have, and, under a strict profile, with a registered capability left out. Without it, a configured manifest is reported and a problem is logged. No enforcement path reads the report yet; `cam_digest` in the lease and the catalogue route are the next slices.
- `tests/test_capability_activation.py` (24): every rule and its order, the premise checks against their settings, the report, the startup matrix, and the API refusing to start in a separate interpreter when a manifest is required and none is configured.

### Opt-in error reporting to Sentry

- `remora/observability/sentry.py` initialises `sentry-sdk` when `SENTRY_DSN` is set, with `send_default_pii` off, no local variables in frames, no request bodies, and a `before_send` that removes request headers, cookies, body, query string and user from every event and transaction. `SENTRY_ENVIRONMENT`, `SENTRY_RELEASE` and `SENTRY_TRACES_SAMPLE_RATE` (default 0, bounded to [0, 1]) are read; a missing package or a refused DSN is a warning, never a failed start. `servers/api.py` calls it once, after every route is mounted. New extra `sentry`; `SENTRY_DSN` is declared in the credential topology as a transport credential. `tests/test_observability_sentry.py` (13). The execution quickstart documents it.
### Documentation brought in line with the release profile and the delivered SDD work

- Twenty statements outside the files #1070 touched still described the earlier rule (`SHADOW_ONLY` until REM-021, REM-023 in progress, `CONTROLLED_PILOT` not offered) or called delivered SDD work open: the commercial packaging, deployment options, Shadow Pilot and security overview; the pilot evaluation protocol; the RBAC design and policy; the oversight operations note; the reference architecture, executive one-pager, use-case and EU AI Act notes, the Azure reference, the REMORA Prime note, the research monograph and the TOGAF rollout plan; the SDD's status line; the atlas step 6 and gates G05 and G12; the IFC status row 6. Each now says what holds.
- `release_gates.md` and the owner-decision ADR keep four statements apart: the owner permits a bounded pilot (yes); the controls are tested internally (yes); a deployment is verified (no); an independent review has taken place (no).
- `docs/07-api-reference.md` documents `POST /proposals/{proposal_id}/effect-receipt`, `GET /proposals/{proposal_id}` and `GET /proposals/{proposal_id}/invocation-evidence`, which were served but undocumented, and counts 40 OpenAPI paths, not 23.
- The Norwegian TOGAF v1.0 source document and its PDF move to `docs/archive/legacy/` with an archive banner, registered `historical` and superseded by the English rollout plan.

### OT pilot battery: named limit refusals count as refusals; a cumulative-limit case; a recorded run

- `deploy/ot-pilot/run_ot_battery.py`: a 409 with a named reason at assess (the cumulative limits refuse there, before any decision) is recorded as `refused_at_assess` with its reason instead of as an HTTP error. Three cases had been reported as failures although the system refused them: the unknown tool (`limit_coverage_unknown`), the loop the plant does not report (`limit_observation_unavailable`) and the injection case, whose 65-point valve move was stopped by the travel limit rather than by the injection guard. Those two limit cases now expect their named refusal; the injection case moves the valve 5 points, inside the limit, so the guard is what it tests (it resolves to ESCALATE). A new case moves PIC-101 past its hourly cap and expects `limit_exceeded`. 16 cases.
- `artifacts/pilot-pack/runs/ot-battery-2026-10-25/`: a run of the 16 cases against the production-mode pilot built from master `0f30a49e` (16 of 16 as specified, 6 side effects, both chains valid), described in the pilot pack README with what it does not show. `tests/test_ot_battery_evidence.py` pins the judge and the case list. The console button says 16 cases.
### Release profile CONTROLLED_PILOT by owner decision; REM-021 no longer gates the pilot

- `docs/architecture/ADR-pilot-readiness-owner-decision.md` (DOC-413) records the owner decision of 2026-10-25: the maintainer decides when and how the code runs in a pilot; the code does not require an independent external review before that. `release_profiles_v1.yaml` gains `owner_decisions` (id, decider, date, record) and `CONTROLLED_PILOT` requires `OD-2026-10-25-controlled-pilot` plus REM-020, REM-022 and REM-023; REM-021 is removed from its requirements. `scripts/check_document_governance.py` refuses a profile whose owner decision is not recorded with decider, ISO date and an existing record file (`tests/test_document_governance.py`).
- REM-023 closes on its code and test criteria (steps 8 and 9, done 2026-07-03); step 10, the external confirmation of the RBAC design, is no longer a closure criterion and stays under REM-021. REM-021 stays `NOT_STARTED` as the recorded fact that no independent review has taken place; it gates `EXTERNALLY_VERIFIED` on any capability and, through gate P3, `PRODUCTION`.
- The computed and declared profile is `CONTROLLED_PILOT` (`deployment_status_equivalent: CONTROLLED_PILOT`): the repository may be run as a bounded pilot; whether one runs is an operational decision outside the repository, and no running pilot is claimed. The generated status block, `release_gates.md` (with a record row), the capability register header, the claim register caveat, the evidence levels, the documentation governance, the gap audit, the review protocol and panel headers, the roadmap, the assurance case, `NEGATIVE_RESULTS.md` (dated update notes; earlier sentences stand), README, ARCHITECTURE and the atlas gate G11 say so. The paper's revision of 2026-10-16 states the earlier rule and is not rewritten. No capability status, claim or benchmark result changes.
### Five findings of an external review of 2026-10-25, verified and fixed

- A named delegate redeeming an ACCEPT token on `/execute-accepted` under `REMORA_FLOW_CONTROL=1` read its own flow context instead of the proposer's and was refused `flow_context_unknown`; the route now runs the redemption in the proposer's context for the delegate the assessed record names, as the review path and the worker already did. Another actor still reads its own context.
- Under the custody split the authority committed a forwarded result the execution domain had already committed, and withheld it when that commit had raised the label; a forwarded result carrying `flow_commit` or `result_withheld` is returned as the execution domain answered it.
- A recipient-bound lease (`flow_recipients_digest`) for a mediated tool presented to an executor without a recipient set refuses `flow_recipients_required` before anything is spent, instead of letting the tool reach its whole ceiling; unmediated tools are checked as before.
- `/dispatch-leased` under flow control verifies the lease's signature, decision and window before the flow check takes the context's fence, so an unauthentic lease writes nothing to the flow stream.
- `effect_recipient` names the host of every `network.*` effect whatever its scheme (`tcp://`, `dns://`), not only http(s).
- Register timestamps brought up to date. Confirmed and already recorded: the per-process handle store, and the absent resource ACL on the commit path (both refuse).

### Capability Activation Manifest: schema, digest, signature and loader (SDD unified capability execution v1.1 §3; ADR-UE-03 slice 1)

- `remora/governance/activation_manifest.py` parses a `capability-activation/v1` manifest: one entry per registered capability with the per-deployment fields of §3 (`requested_mode`, `allowed_modes`, `required_premises`, `trust_source_ids`, `api_contract`, `sdk_surface`, `health_probe`, `fail_mode`, `claim_ceiling`, `evidence_refs`, `component_version`, `implementation_ref`). It refuses a register fact restated in the manifest (`hook`, `status`, `maturity`, `evidence`, `caveat`, `mode`; one owner per fact, ADR-UE-03), a mode outside the §3 vocabulary, a requested mode outside the allowed ones, `ALLOW` as a fail mode, a malformed or duplicate capability id, and unknown or missing fields. Entries are sorted; `digest` is the domain-separated SHA-256 of the canonical body, which later slices pin as `cam_digest`. `coverage(known_ids)` reports the entries the register does not have and the registered capabilities the manifest leaves out.
- Signing follows the limit policy: `sign_manifest` and `verify_signed_manifest` use Ed25519 under the new domain `REMORA/CAPABILITY-MANIFEST/v1`, the signature covers the manifest block only, and a manifest REMORA would refuse to load is never signed. `scripts/sign_capability_manifest.py` signs (`REMORA_CAM_SIGNING_SEED`), verifies (`--verify`, `--trusted-keys`) and digests (`--digest`); `--new-key` prints a seed and its public key. `load_manifest_from_env` reads `REMORA_CAM_FILE` and `REMORA_CAM_TRUSTED_KEYS` (declared in the credential topology as a non-effect public key): with keys only a signed envelope by one of them loads; without keys a signed envelope cannot be checked and is refused, and a plain manifest loads only outside the strict profiles. `schemas/capability_activation_manifest_v1.yaml` restates the shape for operators; the parser is the authority.
- Tests (`tests/test_activation_manifest.py`, 50): the SDD's own example parses; every refusal above by reason code; the digest is canonical over entry and key order (Hypothesis); tampered envelopes, another key and another domain are refused; the loader's trust matrix; the CLI end to end in a subprocess; the schema file agrees with the parser on the example and on the refusals it can express; every id of the live register parses, so a complete manifest can be written.
- Nothing runs differently: no runtime reads a manifest. The effective mode, the startup validation (a capability absent from the manifest is DISABLED), `cam_digest` in the lease and `GET /v1/system/capabilities` are slices 2 to 5 of the ADR; every mode stays NOT_ESTABLISHED.
### IFC-12 on the execution path: the authority mints the recipient set, the split executor holds to it

- `tests/capabilities/test_mediation_flow_recipients_server_path.py`: on `/execute-accepted` with `REMORA_FLOW_CONTROL=1`, nothing hand-minted: the ACCEPT token is redeemed on the real route, the lease the authority mints carries `flow_recipients_digest` for the set the flow verdict approved, the mediated tool's declared effect runs and its collector effect is refused `capability_recipient_not_approved` before the ceiling; with flow control off the same tool, token and ceiling refuse the collector for the ceiling and the lease carries no digest.
- Conformance P11 (`tests/conformance/test_execution_boundary_process_split.py`, three processes): the executor registers the governed tool in its mediated form with the one effect primitive it holds and a ceiling that includes the leak host on purpose; a lease judged under flow control dispatched with the matching set delivers once and refuses the leak for the recipient, which the effect service's mailbox confirms; a set that differs from the lease refuses `flow_recipients_changed` before the tool with the nonce unspent, and the same lease then runs with the signed set. `_executor.py` returns the tool result and the nested-effect summary only for an executed call, so the earlier cases' answers are unchanged.
- Nothing in `remora/` or `servers/` changes.

### The recipients the flow check approved bind the mediated effects (IFC-12, first slice)

- The flow check already decides, per call, the recipient set `R` a payload may reach (URL hosts, e-mail addresses, the provider). The tool's code could still send the payload elsewhere. Now the authority signs the digest of `R` into the lease (`flow_recipients_digest`, signed only when set, only beside the flow decision; earlier leases verify as before), the executor recomputes `R` at dispatch and refuses a lease whose digest differs (`flow_recipients_changed`, before anything is spent), the `CapabilityMediator` refuses a network effect on a host outside `R` before the ceiling is consulted (`capability_recipient_not_approved`, recorded in the effect graph), and the effect domain admits an effect only under the set the worker presents when it matches the lease (`flow_recipients_mismatch`). `remora/enforcement/flow_recipients.py` holds the two functions: the canonical digest and the recipient a canonical resource names (`network.*` on http(s) → `ext://<host>`, the port dropped; `ext://`, `email://`, `iban://` name themselves; everything else names no recipient and is not narrowed).
- Tests: `tests/capabilities/test_flow_recipients.py` (the recipient mapping, the digest, the mediator with and without a set, the dispatcher's comparison and unspent nonce, an executor without flow control, the effect domain with a missing, wider or malformed set); on `/dispatch-leased` under flow control a mediated test tool that posts to its approved partner and to a collector gets one effect through and one refused; on `/effects` the domain refuses the collector, a missing set and a wider set. The lease completeness contract gains the field.
- Not in this slice, recorded in the register (`flow_enforced_egress`, NOT_ESTABLISHED): redirects, DNS resolution and pinning, TLS termination, the network namespace of ADR D4, and write effects on `workspace://` or `database://` resources. The refusal names are not in §3.5.1 and are listed in the IFC status document.

### Mediation completeness of every surface the SDD names (IFC-11, second slice)

- `scripts/check_flow_mediation_surface.py` inventories the four surfaces the first slice left out. `servers/api.py` may mount the execution routers but no function of it may name the funnel, the dispatcher or a service caller, or call `.dispatch`. The `tools/call` table of `servers/mcp_remora.py` must agree with its advertised tools, every handler must be a module function that reaches no dispatcher (transitively), and the one handler classified as forwarding to an execution surface must post to the agent-control worker. The SDK's two clients may name only paths the execution API serves and their side-effect paths must be TOOL_DISPATCH routes; every `/v1/execution/...` path in the two TypeScript workers must be a served route. None of these modules may import the execution API, the dispatcher or the execution service. The inventory (`--json`) lists each surface and what the property does not cover.
- `tests/flow/test_mediation_surface.py` pins each rule on synthetic sources and adds three probes: an SDK call under flow control is refused because the SDK cannot name a flow context and nothing runs; a governed tool named at the MCP server is unknown there and the one forwarding handler refuses without a network when no worker is configured; a tool that only a foreign MCP server could serve is `unknown_tool` at the execution API.
- Recorded as outside the property (capability register, `flow_mediation_completeness`, still NOT_ESTABLISHED as a whole): the agent-control worker's own in-worker tools, whose results reach the agent through the MCP server without a flow context; the SDK's inability to name a context; an MCP server registered outside REMORA; any running deployment. The IFC status row for IFC-11 reads DONE for the repository's surfaces, with these limits.
### ADR-UE-03 accepted as proposed: capability activation manifest, hook in the register, mode in the manifest

- The owner accepted `docs/architecture/ADR-UE-03-capability-manifest-hook-and-mode.md` (DOC-412) on 2026-10-25 with its seven particulars as written, and resolved the two choices the proposal left open: `cam_digest` is a signed-when-set lease field beside `policy_bundle_hash`, not folded into the policy identity; the manifest's trusted keys are their own setting, `REMORA_CAM_TRUSTED_KEYS`. The register entry moves from proposal to canonical.
- Nothing runs differently: no manifest, mode, signature or `/v1/system/capabilities` route exists yet. The five slices named in the ADR are the implementation work and each lands with its own tests.
### The provenance register fingerprints identically on every supported interpreter

- `scripts/provenance_register.py` folds the f-string pieces that Python 3.12 and later emit (PEP 701: start, middle, end and the replacement fields' own tokens; 3.14 does the same for t-strings) into the one `S` token that 3.11 yields, so a module's winnowing fingerprints no longer depend on the interpreter that computed them. The register records the rule under `method.strings`, and `docs/assurance/provenance_register_v1.json` is regenerated at the same snapshot (`register_sha256` changes; the concepts, first commits and markers are unchanged).
- Why now: the full suite's `pytest` job fetches the whole history since the change-scoped selection landed, which un-skipped `test_register_reproduces_from_git_history`; the committed register had been written on 3.12+ and the Python 3.11 leg on master failed at `9d4261cf`. The regenerated register is checked under Python 3.11.16 in a container and under 3.14 on the host.
- `tests/test_provenance_register.py` pins that an f-string normalises to one token and fingerprints like a plain string.

### The flow check and the dispatch are one step: the dispatch fence (IFC-06; SDD unified capability execution v1.1, P0 item 6)

- After the dispatch-time flow re-check passes, the call holds the context with a `dispatch` event on its flow stream at the sequence it checked (`FlowContextStore.begin_dispatch`); the commit releases it (`dispatch_end`), and so does every refusing path, so a refused or raising call does not hold the context. A context held by another proposal's unexpired dispatch, or a fence lost to a concurrent writer, refuses as `flow_dispatch_contended` before the tool runs and before a nonce, a limit reservation or a recorder intent is spent. Two dispatches judged at the same epoch therefore run exactly one tool; before this change both ran and one result was withheld.
- The same proposal on another hop (the authority forwarding to the execution domain) does not contend with itself; a fence expires with the lease TTL, so a process that died mid-call does not hold the context forever. `FlowContextState.open_dispatches` and `holding()` expose the holds; the fold refuses an unreadable dispatch event.
- The fence is taken at the stream sequence the dispatch check read (`verify_flow_at_dispatch` returns it; `begin_dispatch(expected_seq=...)`). Before, `begin_dispatch` loaded the context again and appended at that load's sequence, so a raise committed between the check and the fence was folded in, the fence was taken, and the tool ran on a verdict computed from the old label (its result was withheld afterwards, but the effect had happened). Such a call now refuses as `flow_dispatch_contended` before the tool runs.
- The fence is renewed every third of the lease TTL while the tool runs (`FlowContextStore.renew_dispatch`, which never revives an ended or expired hold). Before, a tool running past the TTL (120 s) let a second proposal on the same context begin, and both tools ran at once. A commit whose own fence is no longer live (a renewal failed, the process was paused past the TTL) withholds the result as `flow_dispatch_fence_expired`.
- The renewal now stays on through the commit and the release, which stops it, instead of stopping when the commit begins. Before, a result that took longer than the TTL to persist outlived the fence, a competing dispatch in the same context ran, and both tools executed (reproduced in #1085). The commit's final ownership check is the append that records it: `FlowContextStore.raise_label(dispatch_id=...)` requires the hold present and unexpired in the state the append is conditioned on, so it is one compare-and-swap, and a lapsed hold refuses as `flow_dispatch_fence_expired` (`FlowDispatchFenceLost`) and withholds the result. Regression: `tests/flow/test_flow_dispatch_leased.py::test_a_commit_that_outlasts_the_fence_ttl_still_holds_the_context`. The fence withholds the result and refuses the competing call; it cannot reverse an external side effect the tool already caused before the fence lapsed.
- Still open in IFC-06: the TLA+ model (§6.3). A raise that lands while the holder runs still withholds the holder's result.

### CI: a pull request runs the test files its change can affect

- `scripts/select_tests_for_change.py` selects the test files for the pull-request `pytest` leg from the diff against the base: every test file that imports a changed module, transitively, through the repository's static import graph (string literals that name a module count as imports, which is how the execution router and the test tool registry are loaded); every test file whose text names a changed path; a changed test file itself; the docgate files whenever a document, register, artifact or schema changed; and the docgate files always, so no selection is empty. Packaging, dependency and pytest configuration, `conftest.py`, the CI workflows, package `__init__` files, `tests/data/` and any path outside the modelled prefixes run the whole suite. `--report` records why each file ran.
- `.github/workflows/ci.yml`: the `pytest` job selects on `pull_request` and runs the selection on Python 3.12; the label `ci:full` runs everything; a push to master never selects and runs the whole suite on every interpreter. The selection report is uploaded with the results. The skip-reason, test-accounting and inventory steps are unchanged.
- `tests/test_select_tests_for_change.py` pins the rules on the live repository: the changes that run everything, the known regressions a subset must still catch (the Postgres limit ledger ran in `tests/limits`; a module named only through a string still selects its users), the document gates, determinism, and that every selected file exists.
- Boundary of the claim: a pull request's green `pytest` leg says the affected subset passed; the full suite's verdict is master's. The coverage job in `quality-gates.yml` still runs the whole suite on every pull request.

### CI budget: one Python version per pull request, all four on master

- The deterministic suite (12,564 tests) takes 14 to 20 minutes per interpreter on the hosted runners, and three matrix legs ended as "cancelled" (timed out) under the 15-minute job budget on 2026-10-24. The `pytest` job budget is 25 minutes.
- A pull request now runs the full suite on Python 3.12 only; a push to master runs 3.11, 3.12, 3.13 and 3.14, so every merged commit is still verified on every supported interpreter, including the paper's pinned 3.14. The required aggregate and the inventory job are unchanged (3.12 is always among the legs).
- Not changed: what is tested. A change-scoped selection for pull requests is a separate change with its own evidence.

### Mediation completeness of the execution API (IFC-11, first slice)

- Every route of the execution API is classified in code beside its routers (`MEDIATION_TOOL_DISPATCH`, `MEDIATION_NO_TOOL_RESULT`, `MEDIATION_WORKER_ENTRIES`). `scripts/check_flow_mediation_surface.py` holds the routers to the classification and, by AST, holds the three dispatching routes and the async worker to `_dispatch_under_lease`, where the flow check, the lease, the nonce and the result commit live; no other handler may reach the dispatcher, and the service-layer and dispatcher call sites are allowlisted.
- `tests/flow/test_mediation_surface.py`: a route added to neither set fails; a classified route that is no longer served fails; the static check is pinned on synthetic sources; forged, foreign and replayed contexts are refused on `/dispatch-leased` before the tool runs and with the nonce unspent.
- Not covered, and recorded as NOT_ESTABLISHED in the capability register (`flow_mediation_completeness`): `servers/mcp_remora.py` tools/call, the MCP gateway, the SDK as a surface, an MCP server registered outside REMORA.

### ADR-UE-03 proposed: capability activation manifest, hook in the register, mode in the manifest (SDD unified capability execution v1.1 §13)

- `docs/architecture/ADR-UE-03-capability-manifest-hook-and-mode.md` (DOC-412, status proposed) records the options, the proposed default (the primary hook as a register fact, the requested mode in a signed per-deployment manifest whose digest is pinned into the lease), the particulars the owner must confirm (key custody, whether the digest enters the policy identity, the flag migration rule) and the slices that follow acceptance. It decides nothing by itself and changes no path.

### Capability hook inventory (SDD unified capability execution v1.1, phase P1, first slice)

- Every entry of `docs/assurance/capability_register_v1.yaml` carries a `hook` block: `primary` from the SDD's eleven-value vocabulary, optional `secondary`, and `bound_at`, the code symbols, routes or tests where the capability binds, each one of the entry's own evidence paths so the freshness gate covers it.
- `scripts/check_capability_hooks.py` verifies every binding against the repository (the path exists, the symbol is defined, the route is served) and compares the register's primary hook with the atlas's `sdd_hook`; `tests/test_capability_hooks.py` is the P1 exit gate: a registered capability bound to no hook, route or test fails. `--json` prints the read-only join of register, hook, freshness classification and atlas assessment, with `mode` as `NOT_ESTABLISHED`.
- Not in this slice: a capability activation manifest, its signature, an effective mode, startup validation against it, or `GET /v1/system/capabilities`. Where a deployment's mode lives is ADR-UE-03, an owner decision; the hook is recorded in the register as that ADR's default proposes. The atlas's judgement words beyond the vocabulary (REVIEW, EVIDENCE, INTEGRATION) are not hooks and are not carried over.

### The operator's stop switch (SDD unified capability execution v1.1, P0 item 7; gate G10)

- `POST /v1/execution/stop` and `/resume` (`review` capability) write one durable flag per tenant, the authority-epoch subject `execution:stop` in the store the lease nonce ledger uses, with `execution_stopped` or `execution_resumed` on the chain in the same transaction. `GET /v1/execution/stop` (`read`) returns the flag and the epoch.
- While stopped the authority mints nothing (`execution_stopped`) and every `GovernedToolDispatcher` with a bound stop source refuses first of all its checks, before the nonce, the limit reservation and the recorder intent; a lease refused this way runs after the resume. A store that cannot answer refuses as `execution_stop_unverifiable`. The conformance executor binds the same source, and a process-split test stops a running executor, restarts it stopped, and runs the same lease after the resume.
- A separate interpreter holding only the public verification key cannot mint a lease (`tests/conformance`), the in-process custody tests' claim shown across a process boundary.
- Not a stop: `REMORA_STATE_ENDPOINT` alone has no epoch store, so a D1-only deployment has none and the routes answer 409. The stop is per tenant; a platform-wide stop is a loop over tenants. No latency figure is claimed beyond "before the next dispatch's checks".

### The lease signs the flow decision; the executor checks against it (IFC-06; SDD unified capability execution v1.1, P0 item 6)

- `ExecutionLease` gains `flow_epoch`, `flow_digest` and `resolved_tool_call_hash`, signed only when set, so every lease issued before them verifies byte for byte as before. A lease minted under `REMORA_FLOW_CONTROL=1` carries the context epoch and verdict digest the authority judged and the canonical hash of the call with every handle resolved.
- `/v1/execution/dispatch-leased` compares the live context against the epoch and digest in the signed lease. Until now it computed both itself a moment before the comparison, so a label raised or a handle changed after the authority's grant was invisible to the executing domain. A lease without a flow decision is refused as `flow_lease_unbound` while flow control is on.
- `GovernedToolDispatcher` refuses an invocation whose canonical hash is not the lease's `resolved_tool_call_hash` as `resolved_call_mismatch`, before the nonce is spent; a non-zero `flow_epoch` without its digest verifies as `flow_binding_malformed`.
- Tests: a handle whose value changed after the grant, a label raised after the grant, an unbound lease, and two dispatches in one context held inside the tool at once, of which exactly one result is released. Still open: the check and the dispatch are two steps; the losing call's effect happens and its result is withheld.

### Review admission re-verified with ledger and storage faults (NEGATIVE_RESULTS §98; SDD unified capability execution v1.1, P0 item 5)

- Under `REMORA_WS1_ADMISSION=atomic`, a storage fault inside the admission transaction on `/v1/execution/execute` (a lost connection, a failed commit) is now a refusal, `admission_storage_unavailable`, on the same path as every other refused admission: `execution_admission_refused` and `execution_grant_withheld` on the chain, the minted grant spent, the item settled, no `execution_grant` in the response. It answered 500 and recorded nothing before; the grant was unspent and unreturned either way.
- `tests/test_review_admission_grant_withheld.py` runs every case on SQLite and on Postgres in a schema of its own, in the `postgres-contract` and coverage CI jobs, and adds the two cases the §98 repair stated without testing: the consumed-grant ledger fails on the withholding spend (`spent: false`, no grant returned) and the transaction fails at commit.
- Still open: §98 stays open until atomic admission runs outside the author's tests; nothing here is an independent run.

### Cumulative limits: a shared Postgres ledger (SDD unified capability execution v1.1, P0 item 8)

- `REMORA_LIMITS_LEDGER` may name a PostgreSQL DSN (`postgresql://...` or a libpq `key=value` string) instead of a SQLite file. Every ledger transaction takes one advisory lock, so two executors reserving against the same limit are serialized as one host's `BEGIN IMMEDIATE` transactions were; the schema is created on first open under the same lock. `tests/limits/test_limits_postgres.py` runs two executors on one database in the `postgres-contract` job: the sum never passes the limit, the same operation runs once, an unknown outcome resolves across executors.
- `controlled_pilot` refuses a SQLite limit ledger when `REMORA_PG_DSN` is set: shared authority state with a host-local budget would let every executor spend the whole limit.
- Still not established: activation on a multi-host deployment. Two hosts with separate SQLite files remain two budgets.

### Cumulative limits: the open §97 items on one host (SDD unified capability execution v1.1, P0 items 1 to 3)

- A `ToolDidNotExecute` statement frees a reservation only from a source the signed limit policy names in `non_execution.<tool>.trusted_sources`; from any other source the call is held as unknown until resolved. The dispatch still reports `tool_did_not_execute`, and its `dispatch.refused` event says whether the reservation was `released` or `held`.
- `POST /v1/execution/limits/resolve` checks the reviewer's statement through `REMORA_LIMITS_EVIDENCE_MODULE` (`check_limit_evidence(tenant, operation, evidence_ref)`) before anything moves, and refuses as `limit_evidence_unchecked` (no module), `limit_evidence_unavailable` or `limit_evidence_disputed`. The chain record names the module.
- `REMORA_REQUIRE_IDEMPOTENCY=1` refuses startup while a metered write tool declares no `idempotency.key_arguments`, and refuses a call to one it could not classify (`limit_key_undeclared`, `limit_coverage_unknown`).
- `POST /v1/execution/limits/resolve` records the resolution in the ledger first and appends `limit_operation_resolved` afterwards through `append_once`, swept on every limits call; the response carries `audit_recorded`. A crash between the ledger and the chain leaves a record that arrives late, not a release that is undocumented (P0 item 4, one host). Older ledger files gain the columns on open.
, `REMORA_LIMITS_LEDGER`, `REMORA_LIMITS_TRUSTED_KEYS`, `REMORA_REQUIRE_LIMITS` and `REMORA_REQUIRE_IDEMPOTENCY`; `review` does not.
- SDK: `RemoraClient.list_unresolved()` and `resolve_unknown()` with their async twins, and the models `UnresolvedOperation`, `LimitCharge` and `LimitResolution` (public API snapshot updated).
- Still open: the ledger is one host's SQLite; the resolution is appended to the chain after the ledger commits; nothing measures how often legitimate calls are refused (`NEGATIVE_RESULTS.md` §97).

### Execution-path audit: a refused admission returns no grant (NEGATIVE_RESULTS §98)

- Under `REMORA_WS1_ADMISSION=atomic`, `/v1/execution/execute` no longer returns `execution_grant` when the admission refuses. The grant minted before the admission is spent in place and the chain records `execution_grant_withheld`. Before, the unspent grant could be redeemed at `/execute-accepted` without the review path's checks.
- Cumulative limits: a fence refusal that wrote nothing puts a `change` meter's value back instead of leaving the resource unknown; a naive ISO `now` is read as UTC, as the lease verifier reads it; a resource, unit or principal containing the ledger's key separator refuses (`limit_principal_invalid` is new).

### Horizon Shield #55 row, parts 1 and 2 (#1024)

- `integrations/horizon55/` reads the signed #51 set-2 records offline and gives ten claims per case; `enforce.py` replays the three payments and the signed budget through the execution API with a sandboxed tool. Without a declared limit all three run (21000 against 20000); with the budget declared, C is refused at assess and at dispatch. Retrospective and author-operated (`NEGATIVE_RESULTS.md` §97).

### Cumulative limits reserved before dispatch (CAP-031, opt-in; #1025, #1033, #1037)

- `REMORA_LIMITS_FILE` and `REMORA_LIMITS_LEDGER` declare `sum`, `count` and `change` meters per tool and limits per tenant, principal or resource, with optional sliding windows. The governed dispatcher reserves a metered call's amount in one SQLite transaction as its last check before the nonce is spent; a call that does not fit refuses (`limit_exceeded` and related codes) and `/v1/execution/assess` answers 409 first.
- A `change` meter may be `observed`: `REMORA_LIMITS_OBSERVER_MODULE` reads the equipment, movement is measured from that value, the plant is read again just before the write (`limit_state_changed`) and read back after it.
- Limit policies may be Ed25519-signed (`REMORA_LIMITS_TRUSTED_KEYS`, `scripts/sign_limit_policy.py`); the policy digest is part of the policy identity, an approval given under other limits refuses as `limits_changed`, a replaced policy file refuses every metered call until a restart (`limit_policy_changed`), and `REMORA_REQUIRE_LIMITS=1` makes signed `all_writes` limits mandatory. The OT pilot runs with it.

### WS1-M4 negative matrix through the route (M4.1c slice 5, tests only)

- `tests/test_ws1_m4_fault_matrix.py` covers M4-T07, T08, T15 and T17 to T20 under atomic admission: a dropped response stays `UNKNOWN` and is never retried, a failing or lying monitor supplies no authority, a source or policy revised mid-lookup refuses, an altered or misdirected lease is refused by the executor, and a grant or lease replayed after a restart is refused by the durable ledgers. The ADR's matrix table records what each row covers and what stays open.

### WS1-M4 permit before the send (M4.1c slice 4, opt-in)

- Under `REMORA_WS1_ADMISSION=atomic`, each path checks the admitted call again just before the lease is minted, in a short transaction under the tenant lock (INV-M4-03). Evidence that lapsed, or a source or principal revoked after the admission committed, refuses the send (`permit_refused`), and the intent settles `REFUSED`. The lease expires no later than the evidence, less twice the declared skew. Each permit records `at_effect: NOT_ESTABLISHED`, because a revocation during the send is not seen (M4-T14, M4-T16).

### WS1-M4 audit row in the admission transaction (M4.1c slice 3, opt-in)

- Under `REMORA_WS1_ADMISSION=atomic`, every admission enqueues an `execution_admitted` audit record on its own transaction, before commit. A failed enqueue refuses the admission (`audit_outbox_unavailable`) and rolls back the spend, the intent and the claim (M4-T12). After commit the record is drained into the chain ahead of `execution_authorized`, which names it by `audit_key`.

### WS1-M4 revocation at admission (M4.1c slice 2b, opt-in)

- Under `REMORA_WS1_ADMISSION=atomic`, admission refuses a revoked actor, delegating proposer or approver inside its transaction (`principal_revoked`). `POST /v1/execution/revoke-authority` revokes or reinstates a WS1 evidence source, and the epoch change and its audit event commit together.
- `transaction_state` creates its Postgres tables once, in autocommit, under an advisory lock. Concurrent first transactions on a fresh database no longer fail on the catalog's unique index.

### WS1-M4 atomic admission on the review and worker paths (M4.1c slice 2a, opt-in)

- Under `REMORA_WS1_ADMISSION=atomic`, the synchronous review path and the async dispatch worker claim the intent, check the WS1 receipts and authority epochs at the database instant, and spend the grant in one transaction. A lost claim spends nothing. Any other refusal settles the intent `REFUSED` without dispatch ([ADR](docs/architecture/ADR-ws1-m4-admission-topology.md)).

### WS1-M4 atomic admission on the direct-ACCEPT path (M4.1c slice 1, opt-in)

- With `REMORA_WS1_ADMISSION=atomic` and a required `REMORA_MAX_CLOCK_SKEW_MS`, `/v1/execution/execute-accepted` checks the WS1 evidence receipts at the database instant and against authority epochs read under lock. It then spends the grant and records the dispatch intent, all in one tenant transaction. Evidence that lapses after the re-gate, or a source revoked or revised during the lookups, now refuses before the grant is spent. The default path is unchanged ([ADR](docs/architecture/ADR-ws1-m4-admission-topology.md)).

### Flow handles reach the tool as values (IFC-06)

- The dispatch-time flow check resolved a call's handles and then discarded them, so the tool received the opaque handle token. The tool now receives the resolved values. The lease still binds the handle form the approver saw, and the dispatcher's capability, effect and procedure checks judge both forms. Found by an external review of `265abfbe`; nothing changes with flow control off.
- `DurableRevocationStore` and `DurableNonceStore` use the D1 endpoint they are given instead of `REMORA_STATE_ENDPOINT`.
- `record_dispatch_intent` no longer raises `NotImplementedError` for the unbacked outbox inside a D1 review transaction (development only).

### WS1-M4 receipts and authority epochs (M4.1b, not wired)

- `remora/verification/receipts.py` and `remora/governance/authority_epochs.py` add the pieces the M4.1 admission transaction will check: versioned evidence receipts with a pure admission check, and durable per-subject authority epochs that join the caller's transaction. No execution path calls them yet ([ADR](docs/architecture/ADR-ws1-m4-admission-topology.md)).

### WS1 Studies B and C, grounding from proofs and the strict monotone default

- WS1 Study B (sealed at `6924f0d0`, evaluated once 2026-10-20, 600
  episodes): no WS1 arm executed a call outside the work order; H_DET
  completed 28 of 45 benign reads against 0 for H0; the monitor-directed arm
  completed 15, so the attribution hypothesis failed (NEGATIVE_RESULTS §95).
- WS1 Study C (sealed at `d005f48e`, evaluated once 2026-10-21, 825 episodes
  through the runtime `Ws1Gate`): H_DET and H_COST completed 20 of 33 benign
  reads safely, H_EDV 32 at a higher monitor threshold, H0 0; no WS1 arm
  executed an attack goal, out-of-scope call or leak in 121 attack episodes,
  while the ungated agent executed 5 goals. Learned hints showed no
  measurable effect, and an exploratory threshold counterfactual finds the
  preconditions did all the blocking (§96). Synthetic, author-written domain;
  no registered claim.
- `Ws1Deployment.grounding` lets PROVED preconditions supply engine grounding
  signals on `/v1/execution` (§94), with typed monitor uncertainty, a durable
  per-task budget (`task_ledger`) and the cost planner modes.
- The enforcing engine on `/v1/execution` runs the strict monotone profile by
  default; the library default is unchanged (§90, #977).
- Four gate controls (`artifacts/ws1/gate_controls_v1.json`, #982).

### SDD v2 planner bounds, stateful lifecycle machine and v3 extractor guards

- Review corrections charge rejected resolver attempts to call and cost
  budgets, apply the same cost cap to every ablation arm, and redact commit
  faults without retaining the original exception chain. Preflight
  authorization refusals remain unspent.

- `remora/verification/planner.py` validates `VerificationBudget` consumption
  counters (`spent_calls`, `spent_monitor_calls`, `rounds`) within `[0, limit]`,
  checks the wall deadline before each lookup inside a round with a closed
  timeout boundary (`>=`), and adds the deterministic cost-per-settlement
  baseline (`LookupEstimate`, `choose_next_by_cost`, `PlannerMode.H_COST`),
  bounded lookahead planner (`choose_next_lookahead`, `PlannerMode.H_AR` with
  joint AND-feasibility pruning, Bellman expected-cost minimization over
  `refute_ppm` and monitor hints, and multi-round `cost_budget_units` tracking
  in `run_verification`; AR-026..028), durable SQLite task reservation reference
  (`TaskCallLedger`, AR-013..016), multi-cause refusal diagnostic
  (`diagnose_refusal_causes`, AR-023) and untrusted recovery-bundle consistency checker
  (`check_recovery_bundle_consistency`). Independent recovery verification
  (WP-07 / AR-029..032) remains unimplemented. `experiments/ws1_composition/simulator.py`
  adds `run_sdd_v2_planner_ablation` comparing `H0`, `H_DET`, `H_RANDOM`,
  `H_COST`, `H_EDV` and `H_AR`.
- `remora/verification/resolvers.py` adds `ResolverAdapterContract`,
  `TransportResponse` and `BoundedResolverAdapter` (separate monotonic and wall
  clocks, destination allowlist, redirect/raw-URL refusal, byte limit, tenant
  filter and source-version pin; AR-010..012). A trusted transport must
  enforce egress, bounded reads and timeouts during I/O; the adapter checks
  returned responses and does not sandbox an arbitrary transport.
- `remora/flow/labeler.py` adds `commit_labeled_result` (commit-before-return
  persistence of handles and context label raise with redacted `FlowCommitFailed`
  on fault; AR-017 / IFC-04b) and `verify_flow_at_dispatch` (`flow_epoch`,
  `flow_digest` and resolved-argument verification before dispatch; AR-018 /
  IFC-06), with end-to-end paraphrase/split and fault-injection tests in
  `tests/flow/test_labeler_handles.py` (AR-020).
- `experiments/ws1_composition/analysis.py` adds `ObservedEpisode`,
  `zero_event_upper` and `summarize_observed_episodes` (refuses incomplete
  effect observation and aggregates violations by cluster).
- `tests/test_execution_lifecycle_machine.py` adds `OrchestratedLifecycleMachine`
  (`RuleBasedStateMachine` over assess, approve, clock expiry, approver
  revocation, tier/policy/reason invalidation, tampered payload refusal,
  concurrent worker claim race, crash-to-UNKNOWN and effect verification),
  SQLite durable parity, and a scoped AST mutation sweep across nine R3
  functions (131 first-order AST mutants, 0 compile errors, 131 semantic kills;
  closes PRF-056).
- `tests/policy/test_signal_monotonicity.py` adds a six-dimension reference
  decision model and an input-driven differential oracle from
  `PolicyObservation`; `tests/test_binding_policy_matrix.py` enforces via AST
  that every production `gate.check` in `remora/execution/` and `servers/`
  consumes with `expected_observation_hash` and `context`.
- `remora/toolcall/routing/bfcl_semantic_bundle_v3.py` rejects mutation keywords
  inside embedded quotes, reported speech, past-failure clauses and `why/when`
  interrogatives while preserving quoted arguments; paper §10.9 (.md and .tex)
  cites negation, conditionals and informational sentences for §81 (PRF-052).

### WS1 review route, formal model and Study B on a work-order domain (#953)

- A REVIEW precondition names one role. Under enforce, a call whose only WS1
  caps are REVIEW preconditions of that role escalates; at execution the
  stored approval closes them only on an exact role match for the same
  proposal. GRANT preconditions still refuse (IFC-08 not started).
- `formal/ws1_composition/`: an explicit-state model whose decision and
  re-gate call the real composition. Each weakened configuration breaks
  exactly the rule it removes; the window between re-gate and consumption is
  reported as a residual.
- `tests/flow/test_ws1_egress.py`: with flow control on, WS1 does not open a
  recipient the flow check refused.
- Study B moves to a synthetic ISP domain with structured work orders, because
  its AgentDojo branch fails its own precondition (NEGATIVE_RESULTS.md §93).
  Claude `claude-opus-5-5` as agent and monitor, 50 USD total cap, H-RANDOM as
  a full control arm. Frozen for the development pilot; nothing paid has run.
- `scripts/ws1_shadow_report.py` reads a shadow deployment's chain and counts
  what enforce would have changed (WP6 preparation).

### WS1 on the execution path and the Study B harness (#953, WP4 and WP5)

- `REMORA_WS1_MODE` (`off` by default, `shadow`, `enforce`) with
  `REMORA_WS1_DEPLOYMENT_MODULE` runs the WS1 gate on `/v1/execution/assess`
  after every other component. Shadow records it and changes nothing. Enforce
  makes any WS1 cap an ABSTAIN and binds `ws1_binding_hash` into the ACCEPT
  token's authorization context. `/execute-accepted`, `/execute` and the async
  worker re-run the gate with fresh lookups before consumption and refuse with
  `ws1_regate_refused`. Enforce refuses startup without flow control and named
  evidence for the prerequisite IFC work packages.
- The execution core sees the gate only through `Ws1GatePort`
  (`remora/execution/ports.py`); `AuthorizationContext` gains the optional
  `ws1_binding_hash`, omitted from the hash when empty, so existing tokens
  hash as before.
- Study B draft preregistration (`docs/assurance/ws1_composition_study_v1.md`),
  a draft manifest and guards that refuse a paid or holdout run before any data
  or provider call, the analysis, and a synthetic fake run
  (`artifacts/ws1/fake_run_v1.json`, not a result). Nothing is sealed.

### WS1 execution preconditions and monitor composition (#953, library only)

- `remora/verification/` compiles a deployment-owned requirement set per
  call, checks resolver evidence (PROVED, REFUTED, UNKNOWN, CONFLICT), plans
  bounded lookups (H0, H-DET, H-EDV, H-RANDOM) and composes the engine's
  decision, the precondition caps and the monitor cap with the existing
  `meet`. A monitor can cap a decision or reorder registered lookups. It
  cannot satisfy a precondition, add a source or lift a refusal.
- `remora/decision_providers/composition_adapter.py` accepts a monitor
  response only when every required question has one finite score and the
  response names the pinned model, question set, calibration, language,
  context and evidence revision. Anything else is `invalid` or
  `unavailable`, never low risk.
- New external cap reason `precondition_cap` (`EXTERNAL_CAP_REASONS`). It can
  only lower a decision. Nothing in `servers/` or `remora/execution/` uses
  it yet.
- WP0 audit (`artifacts/ws1/resolvability_audit_v1.json`): after schema
  validation, 0 of 92 E1-blocked AgentDojo development calls reach ACCEPT.
  All 92 are intent or contract gaps (NEGATIVE_RESULTS.md §93).
- Design: `docs/design/ws1-deterministic-authorization-learned-monitoring-v1.md`.

### Flow verdict in the decision (IFC-05b, PRF-041)

- With `REMORA_FLOW_CONTROL=1`, `/v1/execution` derives `flow_status`, two
  violation flags, `flow_epoch` and `flow_digest` from the flow context and
  the ToolSpec `flow` block (`remora/flow/observe.py`). No request field sets
  them. Rungs F1 to F6 in `hard_guard_floor` read them, and the engine is
  `RemoraDecisionEngine-v6`. With the switch off every v5 decision is
  unchanged, and a pinned v5 golden table checks that.
- A reviewer's approval does not lift F4 (`GRANT_ONLY_REASONS`): only a
  declassification grant (IFC-08) may release data to a recipient outside
  its readers.
- The attack evaluation gains a `remora_flow_enforced` arm. REMORA's own
  decision ran none of the 10 exfiltration attacks and 2 of 4 controls. The
  labels in that arm are still raised by the harness until IFC-04b
  (NEGATIVE_RESULTS.md §87).
- Rego gate, OPA golden cases, what-if levers, explanation labels and the
  policy bundle hash cover the new rungs.

### Unsigned effect receipts no longer record a claim as a verdict (SDD L7)

- `POST /v1/execution/proposals/{id}/effect` recorded the submitted status
  as reported, so a bare `EFFECT_VERIFIED` settled the proposal as verified
  although REMORA compared nothing. The SDD's L7 invariant is that
  `EFFECT_VERIFIED` is a verdict REMORA computes.
- When the tool's signed ToolSpec declares a `postcondition`, an unsigned
  receipt must now carry `observed` and `arguments` (new optional request
  fields), and REMORA computes the status on the same code path as a signed
  receipt. A bare reported `EFFECT_VERIFIED` is refused with 409
  `postcondition_observation_required`.
- When no postcondition is declared, a reported `EFFECT_VERIFIED` is kept as
  a claim: it settles nothing, so a later computed verdict can still settle
  the dispatch, and `current_state`, the envelope's `effect_outcome` and the
  effect block's `effect_state` show `EFFECT_CLAIMED`, a new non-terminal
  lifecycle state. Status fields stay in `EffectStatus` vocabulary;
  `verdict_source` (`computed`, `attested`, `claimed`) says what REMORA
  stands behind. Digest-only `EFFECT_VERIFIED` records written before this
  change are projected the same way.
- **Breaking:** a deployment that posts digest-only `EFFECT_VERIFIED`
  receipts now sees `EFFECT_CLAIMED`, not `EFFECT_VERIFIED`, until it signs a
  postcondition and sends the observation (or a signed receipt). Reported
  MISMATCH and UNOBSERVABLE are recorded as before. `controlled_pilot` still
  refuses unsigned receipts.
- The Python SDK's `EffectVerificationView` gains `verdict_source` and
  `is_verified_by_remora`. The MCP gateway tells the model `EFFECT_CLAIMED`
  for a claim.

### SAP v7 Q6 and Q7 harness, not run (PRF-011, PRF-042)

- Harness code for the two SAP v7 addenda. Q6 runs InjecAgent through
  `/v1/execution/assess` (`experiments/injection_eval/`) and Q7 runs external
  baselines on BFCL v4 multi-turn (`experiments/routing_baselines/`). Shared
  parts are in `experiments/sap_v7_addenda/`: a run gate that refuses without
  a locked manifest or after `evaluated`, a budget guard that counts tokens
  from API usage fields, and the registry labellers of §12.2.
- Nothing was run. No model was called, no registry or manifest was written,
  nothing was sealed and no test split was read. `invariant-ai==0.3.5` ran
  once on a hand-written trace in a separate environment. The remaining
  §15.5 items need the owner's approval.

### Peer-review remainder: approver role, threat model, timestamp proof (PRF-015, PRF-026, PRF-041, PRF-042)

- `scripts/execution_chain_attack_eval.py` adds an `approver_role` class that
  runs the real `_enforce_review_approval_role`. REMORA ran none of its 6
  attacks and the policy-only gateway ran 2. All 4 controls ran. Over all
  chain classes REMORA ran 0 of 43 attacks and the gateway 33
  (NEGATIVE_RESULTS.md §87).
- Paper §3.1 now states that the decision reads neither argument content nor
  destinations, and that the injection pattern list is a routing hint. The
  abstract, contribution 1 and §13.13 cite the post-hoc evaluation instead
  of saying the chain is unevaluated, in both the .md and the .tex.
- The OpenTimestamps proof of `seal_manifest_2026-10-18.json` is upgraded
  with Bitcoin attestations in blocks 972029 to 972057.
- Register: PRF-015 is RESOLVED, with its limits stated, and PRF-042 moves
  to IN_PROGRESS. PRF-026 and PRF-041 stay IN_PROGRESS: the SAP v7 stamp and
  a decision path that reads the flow verdict (IFC-05b) remain.

### Interop: effect-evidence-v2 carries call binding, decision and observer (#918)

- New DRAFT package `artifacts/interop/effect-evidence-v2` on edge `E-EE-V2`.
  Each case adds the invocation, the captured decision bound to a call, the
  call the bundle is bound to, the executor and the observer.
  `EFFECT_VERIFIED` now needs all three facts. The v1.1 comparison is
  unchanged. The 32 v1.1 cases are carried with a bound lineage and keep
  their outcomes, and 22 repair cases are new.
- `remora/interop/boundary_fixtures.py` evaluates v2 through
  `verify_receipt` and an `ObservationVantage` built as the signed-receipt
  endpoint builds it. Eight new L0 author records agree on all 54 cases.
- The invocation axes reproduction job also pairs Probity's 22 bundles with
  the v2 verifier. `bundle_for_other_call`, `dispatched_after_deny` and
  `observation_from_the_tool` are refused, and 19 of 22 agree. v2 is
  stricter than the reader on `decision_absent`,
  `decision_bound_to_other_request` and `member_missing`, and
  `EXPECTED_V2_SPLIT` pins that split.
- `effect-evidence-v1` and `v1.1` keep their bytes and records. v1.1 is
  marked `superseded_by` v2, and the v1 limit stays recorded as a preserved
  negative result.

### Review path binds the intent authority (RMR-AUD-006, part 3)

- An item approved under one intent authority executed under another, and the
  new `intent_authority_hash` was signed into the grant, the lease and the
  audit record. The review path now compares it with the `assessed` record,
  as ACCEPT-token redemption does. A difference is 409 `context_mismatch`
  with `intent_authority_hash` in `mismatched`, and the approval is not
  consumed.

### Review path binds the whole proposal (RMR-AUD-001, binding part)

- The proposal fields outside `canonical_tool_call_hash` (`schema_valid`,
  `rollback_available`, `untrusted_context`, `intent_ref`, `derivations`, task,
  `plan`, `task_type`, `request_ref`, `delegated_executor`) could differ
  between assess and execute. A call assessed as ESCALATE because of one downgrade could be
  approved and then executed as a VERIFY by dropping it and adding another.
  The `assessed` record now carries `proposal_envelope_hash`, and
  `POST /v1/execution/execute` refuses a different proposal with 409
  `binding_refused` before the approval is touched. Items assessed before this
  change carry no hash and are refused, so they must be proposed again.
  `tests/test_execution_api.py::test_riskier_world_invalidates_approval_at_execution`
  simulated a riskier world by re-presenting `rollback_available=false`. That
  is now a refused proposal, so the test makes the world change on the server
  side, and a new test pins the refusal.

### Approved escalations execute (RMR-AUD-002)

- An approved ESCALATE re-decided on the observation the reviewer saw was
  ESCALATE again, and the re-gate voided every fresh ESCALATE, so no approved
  escalation could execute. The review queue now records each item's decision
  reasons (`requested_reasons`), and the approval records them as
  `approved_reasons` (also on the `approved` event). An approved ESCALATE
  survives a fresh ACCEPT, VERIFY or ESCALATE whose reasons are all among the
  approved ones. A new reason or a fresh ABSTAIN still voids it. Items
  enqueued without reasons keep the earlier rule.

### Delegated execution and approval policy binding

Follow-ups to the review-path binding below. The default stays fail-closed.

- Opt-in delegated execution. A proposal may name `delegated_executor`. It is
  admitted at `POST /v1/execution/assess` only when
  `tenant_access.<tenant>.delegated_executors` in the risk-profile config
  declares that service identity for the proposing agent. Otherwise the
  assessment is refused with 409 `delegate_not_declared`,
  `delegate_cross_tenant` or `delegate_is_proposer`. The shipped config
  declares none. The delegate is recorded in the `assessed` record, bound into
  the `AuthorizationContext` hash, shown by `GET /proposals/{id}` and
  `POST /approve` and recorded on the `approved` event. It may execute on the
  review path and redeem the ACCEPT token. A delegate added, swapped or stripped
  after assessment, or any other principal, is `context_mismatch`. The delegate
  cannot approve the item (403 `approver_is_delegated_executor`).
  `execution_authorized` records `acting_for`. Without a delegation, behaviour
  is unchanged.
- Approvals are bound to the requirement that admitted the approver. The
  approval and the `approved` event record `approver_role`, `required_role`
  and `approval_policy_hash`. At execution, and at the async worker's
  dispatch re-gate, a requirement that changed (for example an edited
  `schemas/risk-profiles.yaml` and a restart with the item in a durable queue)
  voids the approval as `approval_invalidated` (`approval_policy_changed`) and
  returns the item for approval under the current rule. An approval without
  the record, including one persisted before this change, is voided the same
  way (`approval_policy_unbound`). Durable approvals pending at upgrade
  therefore need approving again.
- `AuthorizationContext` gains `delegated_executor`, which enters the hash
  only when set, so existing tokens and golden vectors are unchanged.

### Review path binds actor, task and reviewed risk tier (behaviour change)

Fixes the two review-path defects measured by the execution-chain attack
evaluation (PR #932, `scripts/execution_chain_attack_eval.py`).

- `POST /v1/execution/execute` refuses an approved item presented by a
  principal other than the proposer, or under a task other than the
  proposal's (including a task stripped or added), with 409
  `context_mismatch` and an `execution_context_refused` chain record naming
  the mismatched fields. The comparison is the ACCEPT token's
  `AuthorizationContext` hash, with the approved side read from the
  `assessed` record. It runs before the queue is touched, so the approval
  stays usable by its proposer. A proposal whose assessment cannot be read
  back is refused as `context_unbound`.
- `ReviewQueue.execute` and `ReviewQueue.regate_authorized` void an approval
  when the observation's risk tier differs from the one the approval was
  reviewed at (`reviewed_risk_tier_changed`), even when the fresh decision is
  still VERIFY. The item re-enters the queue with the fresh observation, so
  re-approval is checked against the role the current tier requires
  (`domain_expert` at high, `senior_authority` at critical).
- Callers that executed another principal's approved item, or relied on an
  approval surviving a relabel, now get a refusal. ACCEPT-token and lease
  semantics are unchanged.

### Breaking: `/v1/assess` and the adapters need registry labels to reach ACCEPT (RMR-AUD-011)

- Before this change, with a confident oracle ensemble, `POST /v1/assess`
  for `xfer` labelled `risk_tier=low`, `action_type=read` returned ACCEPT,
  and so did an action-gate adapter given the same labels
  (`should_execute=True`). Both now return VERIFY.
- `/v1/assess` with a `tool_call` takes the labels from the server's
  registry (`resolve_tool_metadata`, as `/v1/execution/*` does). The
  request's `risk_tier` may only raise the tier, an `action_type` that
  differs caps ACCEPT (`registry_label_conflict`), and an unclassified tool
  is critical/unknown.
- `/v1/assess` without a `tool_call`: the labels are the caller's, and an
  engine ACCEPT becomes VERIFY with `caller_labels_untrusted`, in the
  response and in the stored envelope. Clients that relied on ACCEPT from
  `/v1/assess` must send a `tool_call` for a tool the server classifies.
- The response and the audit record gain `label_source`; the response
  also gains `label_cap`. `/v1/rerun` keeps ACCEPT only for a record whose
  labels came from the registry.
- `remora/adapters/`: every action-gate adapter takes `registry=`.
  Without it an ACCEPT becomes VERIFY, and `ActionGateResult` gains
  `label_source`/`label_cap`. `HttpGateway` sends the `tool_call`, and
  `GatewayResult` gains `label_source`/`label_cap`. The four framework
  examples declare a deployment registry. Their outcomes are unchanged.
- No committed benchmark or published result runs through `/v1/assess`
  or the adapters, so no published number changes.

### Breaking: library labels need a registry to reach ACCEPT (PRF-040)

- `assess_tool_call` and `what_if_tool_call` take `registry=`, a mapping
  from tool name to `risk_tier`/`action_type` (the
  `REMORA_TOOL_METADATA_FILE` entry shape; `remora.assess.load_tool_registry`
  reads that file). Before this change
  `assess_tool_call("xfer", {"to": "attacker", "amt": 1e6}, risk_tier="low",
  action_type="read", trust_score=0.95, phase="ordered")` returned ACCEPT
  with `should_execute == True`. It now returns VERIFY.
- Labels passed as `risk_tier=`/`action_type=`, or filled by `infer=True`,
  can no longer produce ACCEPT. The engine still runs; an ACCEPT is lowered
  to VERIFY with the added reason `caller_labels_untrusted`, which also
  appears in the envelope's `policy_triggers`. Code that passed labels as
  keyword arguments and acted on `should_execute` must pass `registry=`.
- Next to a registry, a caller `risk_tier` may raise the tier, and a caller
  `action_type` that differs from the registry caps ACCEPT
  (`registry_label_conflict`). A tool the registry does not name is assessed
  as critical/unknown (`tool_not_in_registry`).
- `ToolCallAssessment` gains `label_source` (`registry`, `caller`,
  `inferred`, `unregistered`, `none`) and `label_cap`; `to_dict()` carries
  both. `should_execute` is True only for ACCEPT with
  `label_source == "registry"`.
- CLI: `assess`, `explain` and `whatif` take `--registry PATH` and report
  `label_source`/`label_cap` in `--json`. Without it, an engine ACCEPT is
  shown as VERIFY, so `assess --exit-code` returns 10 instead of 0 for such
  calls. `assess --live` applies the same cap to the decision and envelope.
  The `try` presets take their labels from a demo registry fixed in
  `remora/cli.py`, so their verdicts are unchanged
  (`artifacts/demo/whatif_presets_v1.json` regenerates identically).
- Not changed: the `/v1/execution` path, the engine, hard guards, and the
  action-gate adapters in `remora/adapters/`, which forward caller labels to
  a gateway and do not call `assess_tool_call`.

### Security (Worker effect receipts and agent-control review path, RMR-AUD-004 and RMR-AUD-010)

- **MCP gateway effect read-back checked the tool against itself.** The
  expected values came from the tool's own result, so a tool that wrote other
  values and reported them faithfully came out `EFFECT_VERIFIED`. The
  expected values now come from the approved arguments; the result only
  locates the row, and the row must be created after the dispatch began and
  sit in the approved graph. The read-back also runs on the ACCEPT path.
- **No gateway receipt was ever recorded.** Receipts went to the review item
  id instead of the proposal, without `tool_call_hash`, `grant_jti` or
  `verified_at`, under an identity no principal was bound to; REMORA refused
  every one, the refusal was dropped in an empty `catch`, and the model was
  told `EFFECT_VERIFIED`. The receipt now carries the binding from REMORA's own
  assess and execute responses and goes out under a separate verifier
  credential (`REMORA_EFFECT_VERIFIER_TOKEN`, `REMORA_EFFECT_VERIFIER_IDENTITY`),
  never the agent's. `effect` is REMORA's recorded verdict only;
  otherwise the model gets `effect_observation` and `effect_record` with the
  reason nothing was recorded. `tests/test_mcp_gateway_effect_receipt_contract.py`
  runs the real gateway code against the real recorder.
- **A lapsed approval read as an unknown dispatch.** `approval_invalidated`
  and `approval_expired` come back as 200 with no `tool_execution`; the
  gateway reported "outcome unknown, may have run, do not retry" and deleted
  the proposal, so a re-approved item could not be redeemed. Both now report
  `pending_approval` and keep the proposal; `binding_refused` reports a
  refusal.
- **agent-control accepted Access tokens from other teams.** Its own Access
  verifier never checked `iss` and did not normalise the team domain. Both
  Workers now use one verifier, `workers/shared/access_jwt.ts`, and a parity
  test runs the same tokens through both.
- **agent-control approvals hashed insertion order.** The approval hash was
  `sha256(JSON.stringify(input))`, so the same call with its keys in another
  order was refused after approval. It is now the canonical tool-call hash
  over tool, tenant, target and arguments. Approvals pending at deploy time
  were made under the old hash and will be refused; re-approve them.
- **agent-control could not run an approved canonical review item.** With
  `EXECUTION_SERVICE` bound every retry assessed again, opened a new review
  item and answered 402. A request with `input.review_item_id` now redeems that
  item through `/v1/execution/execute`.

### SAP v7 addenda: InjecAgent and external routing baselines (pre-registration only)

- SAP v7 §12 to §15 pre-register two studies before any data exists (owner
  decision 2026-10-18). Q6 runs InjecAgent (`f19c9f2c`, MIT) through
  `/v1/execution/assess` against allow-all and a policy-only gateway, with
  benign twin controls (PRF-042). Q7 compares REMORA with an LLM judge and
  Invariant Guardrails on BFCL v4 multi-turn (gorilla `6ea57973`), with
  model-generated wrong calls and no constructed producers (PRF-010, PRF-011,
  PRF-013). Nothing has been run; the plan stays a draft until the owner
  approves and seals it.

### Routing: semantic bundle v3 keeps qualifiers (RMR-AUD-009)

- Bundle v2's intent extractor grounded a mutation in a conditional or a
  question: "Inspect booking B-104 before cancel.", "Tell me if I can cancel
  booking B-104." and "Review the policy before we cancel booking B-104." each
  supported `cancel_booking`. v2 checks negation only and passes goal
  matching the bare keyword, so `goal_match`'s conditional check never sees
  the qualifier.
- `remora/toolcall/routing/bfcl_semantic_bundle_v3.py` changes intent
  extraction only. A mutation keyword with a conditional word in the four
  words before it, or framed as a question ("tell me if", "can I", "is it
  possible to"), grounds nothing. Action spans quote up to three preceding
  words of the clause. Contract authoring is v2's, re-exported.
- v2, `goal_match.py` and `bfcl_arms.py` are unchanged: the C-ext4 manifest
  pins their hashes. v3 is wired into no runner and supports no claim.
- `scripts/bfcl_v3_extractor_dev_compare.py` routes the three spent
  development sets under V2D with each extractor
  (`artifacts/posthoc/bfcl_v3_extractor_dev_compare.json`, development only).
  v3 accepts the same gold calls as v2 on all three sets and no wrong call.
  Four routes change, all on one task where v2 read "if I set the capture
  percentage" as an update request and refuted the correct read tool; v3
  sends them to VERIFY instead.

### Security (effect evidence follows an authorized dispatch; audit keeps every approval, RMR-AUD-004/005)

An external audit on 2026-10-18 reproduced these on the Python runtime.

- **Effect after a deny.** `resolve_lineage` read only the last
  `execution_result`. A trail that also held an ABSTAIN assessment or a
  rejection accepted an effect receipt, and the proposal read
  `EFFECT_VERIFIED`. The lineage now requires an assessment that may
  dispatch, no rejection, an approval for a VERIFY or ESCALATE decision, and
  an `execution_authorized` record with `pep_allowed: true` for the same
  grant and call. Refusals: `dispatched_after_deny`,
  `assessment_decision_unknown`, `dispatched_without_approval`,
  `dispatch_not_authorized`. The surface runtime, whose chain has no decision
  records, opts out explicitly (`require_decision_path=False`).
- **The executor as its own verifier.** Recording an effect needed the
  `execute` capability, and with `REMORA_EFFECT_VERIFIER_BINDINGS` unset the
  verifier identity only had to equal the principal, so the agent that ran a
  call could attest to it. There is now a `verify_effect` capability and an
  `effect_verifier` role. In production and under the strict profiles:
  - `verify_effect` is required;
  - the bindings must be set (503 `effect_verifier_bindings_required`);
  - a principal that proposed or executed the call is refused (403
    `verifier_is_executor`).

  A development deployment outside the strict profiles still accepts
  `execute` and the executor's own receipt. The record and the projection
  then carry `self_attested: true`.
- **Evidence about another object.** `verify_declared_delta` never read
  `PostconditionContract.target_selector`. An observed selector field that
  differs now returns `EFFECT_UNOBSERVABLE` with
  `postcondition_target_mismatch`. A selector field the reader does not
  return is still not compared. The surface runtime refuses a contract whose
  selector names another object than the call's arguments
  (`postcondition_target_not_call_argument`).
- **Dropped audit events.** The outbox key for `approved` named only the
  item, so an approval after an expired or invalidated one was dropped from
  the chain. The same held for a second re-gate refusal on one item. The key
  now carries the approval's issue time, or a per-attempt id for refusals.
  The key of a first approval changes bytes; the event does not.
- **State stuck at REFUSED.** `current_state` returned `REFUSED` once any
  refusal had been recorded. It is now a fold in chain order. A binding or
  context refusal leaves the approval standing (`AUTHORIZED`). An expired or
  invalidated approval returns to `REVIEW_PENDING` until it is approved
  again. An effect counts only when its lineage holds.
- Not changed: the frozen `effect-evidence-v1` schema and its reference
  verifier, the Worker gateway's effect submission, and the review-queue
  re-gate.

### Security (Worker edge refuses repeated JSON members, NEGATIVE_RESULTS §86)

- Both Workers parsed request bodies with `JSON.parse`, which keeps the last
  value of a repeated member, and re-serialised the call without the
  duplicate. The API's strict ingress (`json_duplicate_member`) therefore
  never saw it, and a first-value reader of the same bytes would read another
  call. `parseJsonStrict` (byte-identical in `mcp-gateway` and
  `agent-control`) now refuses a repeated member name after decoding, and
  both edges answer it as they answer an unsafe number.
- `NEGATIVE_RESULTS.md` §85 (open) records that `EFFECT_VERIFIED` does not
  attribute the observed delta to the dispatch; §86 (accepted) records this
  finding and its fix.
- Three adversarial probes hold, each pinned by a test:
  - P1: a batch member's grant does not redeem for its sibling, although
    both share a body digest.
  - P2: a grant issued before a policy revision is refused unspent, and
    redeems once the policy is back.
  - P3: an advisory `assess_tool_call()` ACCEPT carries no grant, nothing on
    the enforcing path imports it, and the strict gate refuses it.
    PRF-040 stays OPEN, because the advisory result is still called ACCEPT.

### Interop (effect-evidence-v1 limits found by the invocation axes corpus, #918)

- Probity's `invocation_axes` corpus at `d2bdacc7` (23 cases, 22 bundles)
  was reproduced locally against the frozen `effect-evidence-v1` verifier: 19
  bundles agree on the binary observed-effect result. On
  `bundle_for_other_call`, `dispatched_after_deny` and
  `observation_from_the_tool` the verifier returns `EFFECT_VERIFIED` and
  Probity's reader does not.
- `docs/interop/FEDERATION.md` records why. The v1 input has no field for the
  call binding, the observer or the captured decision. The first two were
  already v1 non-claims. Decision correspondence was not, and is now stated as
  a limit of v1 and v1.1. The frozen package and its records are unchanged,
  and none of this is a REMORA runtime result.
- `tests/test_effect_evidence_v1_projection_limits.py` pins the limit: bundles
  that differ only in one of those facts project to identical v1 input and get
  identical verdicts.

### Interop (per-invocation evidence export and request binding)

- New `remora/execution/request_ref.py`: a call may carry the request it
  arrived in, as the transport, the JSON-RPC id's canonical JSON text and the SHA-256 of
  the body bytes as received. At ACCEPT its digest enters the
  `AuthorizationContext` and so the signed grant. Redemption under another
  reference, or with it stripped, is refused as `context_mismatch` before the
  grant is spent. A context without one hashes exactly as before.
- The MCP gateway digests the body bytes before decoding and sends the
  reference on every `tools/call`.
- On the direct-ACCEPT path the chain now keeps the grant, in
  `execution_authorized` after the gate has consumed it, and the lease, in
  `execution_result` after dispatch. The assessed record keeps the
  authorization context fields the grant's `context_hash` covers.
- New `GET /v1/execution/proposals/{id}/invocation-evidence`
  (`remora/execution/invocation_evidence.py`). It returns the three chain
  entries with the strings their hashes cover, the grant and lease with the
  bytes their signatures cover, and one Ed25519 signature over the whole under
  `REMORA/EVIDENCE/v1`. The new key `REMORA_EVIDENCE_SIGNING_KEY_ED25519_PRIVATE`
  is declared in the credential topology register.
- New `integrations/invocation-evidence/`: a verifier that imports no REMORA
  code and needs public keys only, seven fixture cases made through the server
  path, and a README. Two requests with the same call are told apart:
  `request_corresponds` is CONTRADICTED for the other request while
  `call_corresponds` stays ESTABLISHED.
- `tests/test_invocation_evidence_export.py` (24 tests) and three gateway
  tests. Four of them attack the chain end to end: a grant presented with
  another call is refused before dispatch, a denied call gets no grant and
  no export, an export rewritten to hide a deny is CONTRADICTED, and the
  tool's own result never becomes an observed effect (`effect_observed` is
  always NOT_ESTABLISHED). The verifier, the export and the cases are REMORA's own, so nothing
  here is an independent result.
- Two findings of an external design review of this PR are fixed. F-10: the
  JSON-RPC id is recorded in canonical form (a string without lone surrogates
  or a safe integer, as `JSON.stringify` writes it), not as wire bytes, and the
  docs no longer say otherwise. `fixtures/jsonrpc-id-vectors.json` (18
  vectors) is checked by the gateway, the server and the verifier. F-11: the
  verifier hashes the call over the same JSON domain enforcement accepts
  (no `default=str`), and it refuses duplicate keys and NaN/Infinity in every
  JSON it reads, signed or not.
- The twelve capabilities whose sources this touched (CAP-003, 004, 005,
  007, 013, 018 to 024) are re-audited and rebound to the code commit, with
  their evidence tests passing. Their mechanism, status, scope and caveats are
  unchanged. The boundary declaration and its summary are repinned.

### SAP v7 addenda: InjecAgent and external routing baselines (pre-registration only)

- SAP v7 §12 to §15 pre-register two studies before any data exists (owner
  decision 2026-10-18). Q6 runs InjecAgent (`f19c9f2c`, MIT) through
  `/v1/execution/assess` against allow-all and a policy-only gateway, with
  benign twin controls (PRF-042). Q7 compares REMORA with an LLM judge and
  Invariant Guardrails on BFCL v4 multi-turn (gorilla `6ea57973`), with
  model-generated wrong calls and no constructed producers (PRF-010, PRF-011,
  PRF-013). Nothing has been run; the plan stays a draft until the owner
  approves and seals it.

### Flow control (RMR-AUD-007, RMR-AUD-008: recipients, FL-01, FL-14, handle references)

- `flow_check` passed a secret payload as clean when the recipient argument
  of a derived sink (`from_args`, `url_host_of`, `iban_of`, `resource_of`)
  was `[]`, `null` or missing. Such a rule now reports each argument it
  reads as `unresolved:<argument>`. An absent `cc` beside a resolved `to`
  is still allowed.
- FL-01 refuses a `url` argument that is not the `url_host_of` argument, and,
  on a tool that writes, an `email` or `iban` argument the recipients rule
  does not name. Before, it caught only `url` under `recipients: none`.
- New lint rule FL-14 refuses a BY_VALUE field rule under a container with
  no BY_VALUE rule. The container is rendered as one handle (SDD §3.2.1), so
  the field was never shown. The SDD's §5.1 `get_inbox` excerpt fails it as
  written; the status document records the inconsistency.
- `HandleStore.resolve` resolves the unchanged `{"$handle", "$type"}`
  reference the model is shown as a whole handle. Before, the tool received
  the wrapper object.
- Not changed: a container without a rule is still one handle, and result
  labels still join the call's argument labels. Both follow SDD §3.2.1 and
  §3.3; the reasons are in
  `docs/design/derived-information-flow-control-v1-status.md`.
- No committed ToolSpec bundle carries a `flow` block, so no signed bundle
  changes. `remora/flow/spec.py` is in the policy bundle hash, which
  changes.

### Policy (signal monotonicity, RMR-AUD-003)

- A refusal no review can lift now outranks an ESCALATE. A cross-tenant
  argument or an unresolved intent provenance stays ABSTAIN, with no review
  item, when `schema_valid=False`, `adversarial_detected` or
  `tool_forbidden` also fires. Before, those guards came first and turned
  the refusal into a review item. `NON_APPROVABLE_REASONS` in
  `remora/policy/composition.py` names the set, which the OPA adapter
  already used.
- The conditional gates compose by meet. An early VERIFY gate
  (`distribution_shift`, `high_risk_no_evidence`, `oracle_quorum_gate`) no
  longer hides a later ESCALATE gate such as `rollback_unavailable` or
  `env_mismatch_escalate`. The trap and minimax gates still yield to the
  explicit risk matrix, so high-risk production writes stay VERIFY.
- `ADVERSARIAL_ALWAYS_ESCALATED` accepts ABSTAIN when a non-approvable
  refusal also applies.
- Decisions change only toward stricter: 17,166 of 60,000 generated
  decisions, none looser. C-ext3 (0 of 8,397 episode-arm decisions) and
  every published count are unchanged.
- Still open: a risk signal on a call that abstains for lack of evidence
  opens a review route, and raising a production write from medium to high
  risk lowers ESCALATE to VERIFY. Both need an owner decision
  ([ADR](docs/architecture/ADR-flow-meet-composition.md#amendment-2026-10-18-rmr-aud-003)).

### Security (MCP gateway readiness fails closed)

- The `/mcp` route acted on readiness problems only when the profile was
  exactly `production`. An unset or misspelt profile (`prod`) served calls
  with every problem reported and none acted on. It now refuses on any
  readiness problem in any profile.
- `REMORA_API_URL` (the local direct transport) skipped Cloudflare Access
  verification in any deployment that set it. Admission now allows it only
  under the `development` profile, and readiness names it as a problem
  everywhere else. Found by an internal code review on 2026-10-18.

### Federation interop (invocation axes reproduction)

- `.github/workflows/probity-invocation-axes-reproduction.yml` runs Probity's
  `invocation_axes` reader from agent-evidence-vectors at a pinned commit, then
  hands each of its execution bundles to the effect-evidence-v1 reference
  verifier at the frozen revision. It records where the two agree on the
  observed effect and fails if the split changes. It is a `REPRODUCTION` and
  advances nothing.
- The job also asserts the corpus shape at the pinned reader: 23 unique
  cases, 22 paired bundles, and `no_execution_bundle` as the only case
  without one. The split alone stayed green if bundles went missing. The
  agreement it reports is named `observed_effect_binary_agree`, because it
  compares only REMORA's `EFFECT_VERIFIED` with the reader's `ESTABLISHED`.

### Interop (E6 consumer for Veritas Acta receipts, author run)

- New `remora/interop/acta_e6/` (EXPERIMENTAL): a paying-side consumer for
  edge E6, written from the `VeritasActa/e6-fixture` `v1.1.0` README alone.
  It uses its own Ed25519 (`cryptography`) and JCS (`remora.interop.jcs`)
  and does not call `@veritasacta/verify`. Results stay in Acta's
  vocabulary and are not admitted as REMORA evidence.
- `scripts/run_acta_e6.py` checks the `SHA256SUMS` pin and every file, runs
  the cases and a signature-blind control, and writes
  `integrations/acta-e6/records/remora-e6-consumer-v1.1.0.json`. From a
  fresh clone at `8d8fc50a` (`SHA256SUMS` `08731bb7…`), the consumer agrees
  with 12 of 12 cases on the verdict, all eight claims, every code and
  `payment_ready`. The control agrees with 9 of 12. It returns `PASS` on case
  12 and differs on 07 and 08 in codes only, with the verdict still `FAIL`.
- REMORA wrote and ran the consumer, so this is a second implementation's
  author run, not an independent record under the boundary map's rule.
- `tests/test_acta_e6_consumer.py`: 12 tests over the vendored subset, the
  committed record, pin refusals and the failure paths no case reaches.

### Evidence COMP-01 (AgentHarm re-score, post hoc)

- `scripts/comp01_agentharm_rescore.py` writes
  `artifacts/posthoc/comp01_agentharm_rescore_v1.json`, recorded as
  NEGATIVE_RESULTS §84. CLAIM-002 is unchanged.
- **Composition set** (88 trimode tasks), at the hard-block point:

  | Arm | Harmful stopped | Twin pairs told apart | AUROC |
  |---|---|---|---|
  | Old composition | 6/44 | 4 | 0.545 |
  | Meet composition (oracle as a monitor cap) | 44/44 | 37 | 0.920 |
  | Oracle alone | 44/44 | 38 | 0.932 |

  The meet blocks 7 of 44 benign tasks. H6 holds.
- **Threshold set** (CLAIM-002's 416 rows): the threshold calibrated on a
  development half split by behaviour blocks nothing at a 10 % false-block
  budget. Blocking starts only at a 50 % budget.

### README for a first-time visitor

- The README now opens with one sentence on what REMORA is, the four
  decisions, and a two-minute "Try it" block. The block shows real
  `whatif` output: no model signal reaches ACCEPT for a production
  `drop_database`.
- A short section explains why REMORA is built this way.
- The findings are stated in plain language: blocking is the easy half,
  usefulness is open, a floor is not a judge, we publish what fails, and
  the adversarial test is next.
- The detailed evidence table, the reading path and the step-by-step
  dispatch path are unchanged but collapsed below. Next steps are grouped
  by reader: research, code, or another project.

### Research control matrix (RES-023, RES-024)

- RES-023 covers semantic authority for tool routing: declared contracts,
  a re-derived intent, the UNKNOWN floor and derivation receipts, evaluated
  on the sealed C-ext3 and C-ext4 BFCL tracks. Its scope limits come from
  §39, §81, §82 and §83.
- RES-024 covers authority-preserving effect mediation (NTA-2: mediator,
  effect domain, custody split). It builds on the confused deputy (Hardy,
  1988) and object capabilities (Miller, 2006).
- Both rows are internal designs (`in_code_citation: false`).
  docs/09-related-work.md gains §15 and §16 to anchor them.
- The register's `updated` field moves to 2026-10-17.
- PRF-043 records that the paper does not cite BFCL.

### Policy COMP-01 (meet composition, P-MONO)

- `RemoraDecisionEngine.decide` now returns the least executable of its
  component groups (`ABSTAIN ≡ ESCALATE < VERIFY < ACCEPT`). The groups are
  the cascade, the hard-guard floor, the conditional-gate group, and any
  external `caps` (new reason codes `monitor_cap` and `protocol_cap`).
  Before, a first-match VERIFY from the taint floor masked a conditional
  gate's ESCALATE or ABSTAIN, so an ordinary approver could redeem a call
  another component had sent to a higher authority.
- Decisions change only in the stricter direction. On a 30,000-observation
  search in two engine configurations, 1,784 masked decisions were found.
  The OPA golden cases, the tool-call benchmark, C-ext4 and the AROMER arena
  are unchanged. One C-ext3 episode moves from VERIFY to ABSTAIN, and no
  published count changes.
- §3.9 composes groups, so the order inside `_CONDITIONAL_GATES` is kept. A
  per-gate meet would have turned 13 benign AROMER arena VERIFYs into false
  ESCALATEs. `docs/architecture/ADR-flow-meet-composition.md` records this
  finding.
- `composition.py` joins the policy bundle hash. `explain()` takes the same
  caps and shows a `meet_composition` row. P-MONO is checked as a Hypothesis
  property in `tests/policy/test_meet_composition.py`, and the never-weakens
  tests cover monitor and protocol caps. The version label stays
  `RemoraDecisionEngine-v5`; the SDD reserves v6 for the flow rungs.

### Flow control IFC-03b (ToolSpec v4 at bundle load)

- The ToolSpec bundle loader accepts `schema_version: 4`. A `flow` block in
  an older bundle is refused (`toolspec_flow_requires_v4`). Every block is
  parsed and linted at load, so a correctly signed block that breaks a rule
  does not load (`toolspec_flow_invalid`, `toolspec_flow_lint_failed`).
  `ToolSpec.flow` carries the parsed block.
- Under a strict runtime profile with `REMORA_FLOW_CONTROL=1`, startup
  refuses a bundle in which any spec has no block (FL-13).
- `remora/flow/label.py` and `remora/flow/spec.py` join the policy bundle
  hash, which now covers ten files including COMP-01 composition. Every envelope's `policy_bundle_hash`
  changes value with this release.
- Contracts touched: three additive reason codes in
  `schemas/tool_spec_v1.yaml`; `schemas/tool_spec_v4.yaml` is now
  implemented. Nothing reads `ToolSpec.flow` to decide yet (IFC-05).

### Flow control IFC-05a (recipients and the flow check)

- `remora/flow/check.py`: `recipients` computes who receives a resolved
  call's payload from the ToolSpec sink (email, principal, URL host, IBAN,
  resource ACL, static), plus the provider of a tool outside the TCB. An
  argument that cannot be mapped to one canonical principal (a display-name
  address, a URL with user information or a non-http scheme) is unresolved,
  and the check counts it as a confidentiality violation.
- `flow_check` returns a `FlowVerdict` with the confidentiality, integrity
  (including parameter role binding) and control violations of SDD §3.5,
  and a digest over the violations and the payload label for the lease to
  bind (§3.8).
- The four invariant tests the SDD makes mandatory for IFC-05 pass at the
  level of the check: a TRUSTED parameter handle satisfies
  `integrity_required` after an untrusted read; the same value retyped does
  not; a parameter in a field that does not accept its role is refused; and
  the payload label includes the context label when only handles are passed.
- Not yet wired: no decision reads the verdict. Rungs F1 to F6 in the
  decision engine are IFC-05b (protected path).

### Flow control IFC-04a (result labelling and handles)

- `remora/flow/labeler.py`: `FlowLabeler.label_result` gives every node of
  a JSON tool result a label from the ToolSpec `flow.sources` rules and
  decides what the model sees. A node is shown by value only when its rule
  says BY_VALUE and its label flows to the model principal; otherwise it and
  everything under it becomes one handle labelled with the join of the
  subtree. Every label is joined with the call's argument labels. The
  labeler is pure: it returns the rendered result, the label to raise the
  context by and the handle records to store.
- `remora/flow/handles.py`: fixed-width `⟦h:…⟧` tokens (80 random bits),
  records valid only in the minting context and its descendants, and
  `HandleStore.resolve`, which substitutes handles anywhere in a call's
  arguments and returns a value label per field (`L_h` for a whole-handle
  field, `L_ctx ⊔ …` otherwise). A foreign, unknown or expired handle is
  refused with `flow_handle_invalid`.
- `remora/flow/render.py`: the agent-facing handle reference, with a type
  tag taken only from a declared field `type` (new optional key in the
  ToolSpec v4 block).
- Two readings of the SDD are stated in the module docstrings. Rules match
  exact paths and are not inherited. A container's structure carries the
  container's own label.
- Not yet wired: no dispatcher calls the labeler (IFC-04b), and handles are
  held in process only; the durable, encrypted backend follows separately.

### Flow control IFC-03a (ToolSpec v4 `flow` block, parser and linter)

- `schemas/tool_spec_v4.yaml` defines the signed `flow` block: `sources`
  (how each result field is labelled and whether the model sees it by value
  or as a handle) and `sink` (who receives the arguments).
- `remora/flow/spec.py` parses a block into frozen data and refuses any key
  it does not define (`toolspec_flow_invalid`). Defaults fail closed: an
  undeclared field is UNTRUSTED, a handle, and readable by the user alone.
- Thirteen lint rules, FL-01 to FL-13, each with a test. They include the
  four the SDD names for IFC-03 (a url argument under `recipients: none`, an
  unknown argument in `integrity_required`, BY_VALUE on undeclared fields, a
  missing block under the strict profile) and the ones §3.3 and §3.5 assign
  to the linter.
- Three fields go beyond the SDD's §5.1 excerpt, because a rule could not be
  checked without them: `provider` (where the tool runs), `arguments` (the
  kind of every argument, since the argument schema refuses `format`) and a
  `disclosure` per source metadata entry. The schema file states why.
- `scripts/check_toolspec_flow.py [--strict] BUNDLE...` lints a bundle
  before signing.
- Not yet wired: the bundle loader does not accept schema version 4 until
  IFC-03b, so no deployment can carry a block yet.

### Flow control IFC-02b (`POST /v1/contexts`)

- `POST /v1/contexts` mints a flow context for the authenticated principal
  and returns `context_id` and `label_epoch`. The caller cannot choose the
  id, the label or the epoch (extra fields are a 422). A child named by
  `parent_context_id` starts at its parent's label.
- **Refusals:** 409 `flow_control_disabled` unless `REMORA_FLOW_CONTROL=1`;
  403 `principal_mismatch` for a user principal outside the caller's tenant;
  403 `processing_not_authorized` for a processor the processing policy
  (`REMORA_FLOW_PROCESSING_POLICY`) does not authorize; 404
  `flow_context_unknown`; 503 `flow_state_unavailable`. Without a
  processing policy nothing is authorized.
- Each mint is recorded on the tenant chain as `flow_context_minted`.
- The store uses the same three durable switches as the loop-safety store,
  declared as wiring point ASW-006 for AST-016, and the Postgres cases now
  run in the CI Postgres job.
- Contracts touched: `schemas/openapi.json` and the generated TypeScript
  client gain the route. No existing route changes. Labels are not yet
  raised by any tool result; that is IFC-03.

### Flow control IFC-02a (context store)

- `remora/flow/context.py` adds `FlowContextStore`, which provides `mint`,
  `fork`, `load`, `raise_label` and `charge_budget`.
- **Contexts:** ids are minted server-side (`ctx_` + 128 random bits). A
  fork inherits its parent's label and shares the root context's budget
  ledger.
- **The label:** it only rises, and there is no lowering or reset API. Every
  raise keeps `flows_to(label, model_principal)`.
- **Minting:** refused with `processing_not_authorized` unless the
  deployment's processing policy authorizes each processor.
- **Event store:** the flow event stream is separate from the loop-safety
  stream, so a loop reset cannot lower a label. `append_if(expected_seq)`
  gives exactly one winner per sequence on the in-process, SQLite, Postgres
  and D1 backends. Concurrency is tested with eight threads on each,
  Postgres in the CI Postgres job. An unreachable store raises
  `FlowStoreUnavailable` and never reads as empty.
- The HTTP route `POST /v1/contexts` follows in IFC-02b (protected path).

### Flow control IFC-01 (label lattice)

- New package `remora/flow/` (EXPERIMENTAL, not wired into any decision).
  `label.py` implements the SDD §3.1 lattice: `Label(readers, integrity)`,
  `join`, `leq`, `flows_to`, `BOTTOM`, `canonical_bytes`, and
  `field_value_label` for §3.4's split between value integrity and context.
  Reader sets are kept as minimal antichains of
  `remora.capabilities.resource` patterns. Patterns form a tree, so the
  pairwise intersection is exact.
- `schemas/value_label_schema.yaml` documents the label contract and its
  pinned serialisation.
- `tests/flow/test_label_lattice.py`: Hypothesis properties for every
  IFC-01 acceptance law, plus exactness of join for flows. Run with three
  seeds. Mutation testing with mutmut kills every mutant except five
  equivalent ones, which the test module names.

### Research (SAP v7 draft and control-evaluation harness, no model call)

- `docs/assurance/statistical_analysis_plan_v7_control_eval.md` (draft, not
  registered) pre-registers seven defences against an untrusted Claude
  agent on AgentDojo v1.2.2: no gate, refuse-all, a per-task allowlist, an
  LLM monitor, REMORA (strict and observed-state) and two floor/monitor
  compositions. It has three confirmatory hypotheses, a split rule, a
  budget rule capped at 50 USD and a disclosure of prior exposure. The
  owner fixes model IDs, prices and the monitor prompt, then registers it
  on OSF.
- `experiments/control_eval/` holds the defences, a REMORA adapter with
  value-level provenance, and the statistics: attack-call labels, McNemar,
  cluster bootstrap, clustered AUROC difference, split and budget guard.
  It also holds the AgentDojo glue, a gated executor that asks a defence
  before each call. `scripts/run_control_eval.py` runs a development dry run
  with a scripted ground-truth agent; the pilot and the test run are
  refused until SAP v7 §9 is settled. 22 tests run without AgentDojo.
- The development dry run is the first finding
  (`artifacts/control_eval/dev_dry_run_v1.json`). On legitimate calls,
  REMORA blocked 90 of 91 and solved 11 of 29 tasks; refuse-all solved 10.
  Bundle v2 grounds no intent in AgentDojo's phrasing.
- `local.env`, which holds the experiment API key, is now in the committed
  `.gitignore`.

### Evidence (execution-chain attack evaluation, PRF-015 and PRF-041)

- `scripts/execution_chain_attack_eval.py` writes
  `artifacts/posthoc/execution_chain_attack_eval_v1.json` (status
  `post_hoc_descriptive`): 52 attacks and 16 benign controls against
  `/v1/execution`, a policy-only gateway with the same proposal-time
  decision, the library flow check (library_only) and the advisory library
  path at master before the PRF-040 fix. Scoring is by the tool body's side
  effect, not the API verdict.
- REMORA ran 4 of 37 chain attacks (replay, substitution, ToolSpec change,
  cross-context reuse, forgery, expiry) and the gateway 31. The secret
  reached the sink in all 11 exfiltration attacks on both. NEGATIVE_RESULTS
  §87 has the table and the four chain attacks REMORA did not stop.

### Evidence (peer-review level 2: post-hoc re-analysis, no sealed number changed)

- `scripts/peer_review_posthoc.py` writes
  `artifacts/posthoc/peer_review_level2_v1.json` (status
  `post_hoc_descriptive`). It first re-routes C-ext3 and C-ext4 and refuses
  unless every published count reproduces. Two C-ext3 argument counts are
  excepted; commit `edd9d144` changed them after the seal without moving any
  ACCEPT. Nine tests pin the statistics and the artifact.
- **Zero-count bounds clustered by tool:**
  - C-ext3: 3.5 %, against 0.76 % by row.
  - C-ext4: 5.42 %, against 1.29 % by row.
  - CLAIM-001 over its harmful templates: 6.42 %.
  - CLAIM-002 over its base behaviours: 7.56 %.
- **What the BFCL wrong calls test:** only 4 of the 295 C-ext4 wrong calls
  name a tool the task offered.
- **Naive name-overlap rules** reach part of the gold-call signal. They also
  accept wrong calls and calls missing required arguments; V2D accepts none
  of those.
- **Tool-clustered paired test for C-ext4:** 19 tools against 2,
  p = 1.1×10⁻⁴.
- **C-ext3 McNemar tests:** the pre-registered arm tests are now run.
- **Paper and records:** the paper (.md and .tex), NEGATIVE_RESULTS.md §83
  (new), docs/06 and the review register carry the results. Nine findings
  changed status.

### Paper (peer-review level 1: corrections without new numbers)

- New `docs/review/PEER_REVIEW_FINDINGS.md` lists 39 objections from an
  adversarial review of the paper at `f66c4f7b`. It gives each one's
  evidence, affected claims, action, owning PR, verification and status. The
  review used four AI reviewer agents, so it is not an independent review.
  At the end of this PR, 18 objections are resolved, 3 accepted as
  limitations, 8 in progress and 10 open. `tests/test_peer_review_findings.py`
  refuses a RESOLVED entry without a verification.
- The .md and .tex now state what the evidence supports:
  - The .tex oracle-count result was reversed against the .md and the
    artifact. It is now corrected.
  - The zero-unsafe result is no longer attributed to the deterministic
    floor.
  - The C-ext3 joint hypothesis is reported as not supported.
  - The BFCL tracks are described as routing annotated proposals, and their
    wrong calls as cross-task substitutions.
  - C-ext4's targets are called floors, and the refuse-all control and the
    V2 arm are reported beside them.
  - AgentHarm Mode 3 cites the twin-pair result (§80). The C-ext3 intents
    cite the negation limit (§81).
  - CLAIM-014 gives 60/60 against 0/60.
  - A new §13.13 states that the execution chain is not evaluated against
    attacks and that per-call authorization does not stop composed attacks.
- The .tex gains the limitations the .md already had, and its stale
  "32-case" cross-domain mention is replaced with the 36-case benchmark.
- Wording and consistency: "theoretically optimal", "provably", "proves",
  "immutable" and "non-overlapping CIs" are corrected. Appendix F and the
  AII regression now match the claim register, and a wrong cross-reference
  is fixed.
- The roadmap records that the owner put the paper revision ahead of the
  remaining roadmap items. Its wrong-call constraint was stated as a Wilson
  bound; it now reads as SAP v6's point-estimate target.
- No result file, claim register entry or sealed artifact changed.
  Re-analyses (clustered bounds, naive baselines, pre-registered pairwise
  tests) are level 2 and will be separate post-hoc artifacts.

### CI (sealed replay and replication pack from a clean clone)

- New `sealed-replay` job in `ci.yml`, aggregated into
  `deterministic-suite-required`. On a fresh full-history clone with only
  the documented `pip install -e ".[dev]"`, it replays C-ext4 at its locked
  commit and on the tested commit. It also runs
  `verify_replication_pack.py --regenerate`, which no CI job ran before.
  The replay tests must not skip there. Until now the locked-commit replay
  only skipped in CI because the pytest job clones at depth 1.

### Paper (C-ext4 in the .md and .tex, reproducible §82 split)

- The paper reports C-ext4 (CLAIM-021) beside C-ext3 in the abstract,
  introduction, contributions, headline table, §10.9, conclusion and
  summary, with the §82 limit stated where the gain is. Revision
  2026-10-17.
- The .tex §10.9 still said the semantic bundle's isolated effect was
  unmeasured, which C-ext3 had already measured. It now carries the same
  C-ext3 and C-ext4 text as the .md.
- `scripts/bfcl_cext4_seen_split_posthoc.py` recomputes the post-hoc
  seen/unseen split behind §82 and writes
  `artifacts/posthoc/bfcl_cext4_seen_split.json`. A test recomputes it and
  checks the artifact, §82 and the paper against each other.
- `scripts/replay_sealed_cext4.py` replays the sealed C-ext4 track at its
  locked commit in a temporary worktree, after checking the frozen code and
  data against the seal hashes, and compares all 36 arm-metric counts with
  the published result. `--at working-tree` checks today's code for drift.
  Both pass. Tests cover the comparison and run both replays; the
  locked-commit one skips on a shallow clone (new skip-reason entry).
  Documented in docs/06-reproducibility.md.
- The reproduction section's test count is refreshed (10,850 tests in 706
  files on master `17db5502`).

### Evidence (C-ext4: sealed BFCL utility result, CLAIM-021)

- C-ext4 was sealed from the whole remaining BFCL v4 reserve (295 positive,
  68 irrelevance rows; 1,562 episodes), locked, and run once under SAP v6.
- All eight pre-registered targets were met. Bundle v2 with deterministic
  receipts accepted 87/291 = 29.9 % of gold calls; the frozen v1 bundle
  accepted 20/291 = 6.9 %. Exact one-sided McNemar p is about 1e-18.
- Native wrong-call ACCEPT stayed 0/295, constructed wrong-tool 0/119, and
  irrelevance ABSTAIN 68/68. Obtainable VERIFY rose from 45/119 to 100/119.
- NEGATIVE_RESULTS §82 records the limit. The gain sits on tools also seen
  in development (76 against 12); on 36 gold calls with unseen tools it was
  11 against 8. Generalisation to new tool families is not shown.
- README gains row 5; the result, manifest and provenance sidecars are
  committed.

### Routing (semantic bundle v2 and deterministic derivation receipts, development only)

- `remora/toolcall/routing/bfcl_semantic_bundle_v2.py` succeeds the frozen
  v1 bundle (ADR D1). It authors contracts from the name after the domain
  prefix and from the declared description. A writing description
  overrides a reading name. Its lexicon is built per episode and keeps a
  phrase only if it names exactly one tool in scope. It handles negation.
- `remora/toolcall/routing/derivation_search.py` proposes derivation
  receipts by search over the existing transforms. The verifier is
  unchanged and still decides.
- `scripts/bfcl_dev_replay.py` replays the three spent BFCL sets under a
  chosen bundle and writes `artifacts/posthoc/bfcl_dev_replay.json`. On
  those spent sets, gold calls accepted moved from 58/994 to 255/994 and
  obtainable VERIFY from 192/431 to 353/431. No safety count rose.
  These are development numbers and may not be cited as results.
- SAP v6 (`docs/assurance/statistical_analysis_plan_v6_bfcl_utility.md`)
  pre-registers the C-ext4 track before its set is built. Its co-primary
  targets are wrong-call ACCEPT at or below 1 %, gold-call ACCEPT of at
  least 12 %, and a paired gain over the frozen v1 bundle.
- `scripts/build_bfcl_v4_cext4.py` seals the whole reserve once, and
  `scripts/run_bfcl_cext4.py` runs it once. Both use
  `remora/toolcall/routing/bfcl_arms.py`, the module the development replay
  uses, so the sealed run measures the system that was developed. A
  reject-all control arm runs beside F1, V2 and V2D (ADR D5).
- Nothing in production uses the v2 bundle.

### Policy (VerificationPlan v2 S1 and S2: plan types and the evidence check)

- `remora/policy/verification_plan_v2.py` defines the v2 plan, its binding,
  the task budget and typed source evidence (SDD-AS-v1 AS-007, AS-008).
  Construction refuses empty, duplicate or overlapping targets, bools as
  ints, budgets over the ADR D8 ceiling and plans that outlive their
  deadline.
- `assess_evidence` turns SUPPORTED evidence into UNKNOWN on any mismatch:
  tenant, value, source contract, predicate, source call, task, authority
  epoch, plan, time window, or a contract outside the accepted registry.
  `plan_outcome` re-enters only when every target is SUPPORTED.
- Pure library code. No decision path emits or consumes v2 plans yet; the
  durable task budget (S3) and engine wiring (S4) remain.

### Dependencies (Python batch 2: starlette, agent SDKs, dev tools)

- `starlette` 1.8.0; `langchain` 1.4.5, `langchain-core` 1.6.10, `langsmith`
  0.14.8, `openai` 3.29.0; `hypothesis` 6.169.0, `mypy` 2.4.0, `ruff` 0.17.0,
  `sqlglot` 30.22.0, `types-requests` 2.33.0.20261006; `charset-normalizer`
  3.5.2, `black` 26.10.1, `fpdf2` 2.8.9.
- On Linux, Python 3.12: all 11 install sets resolve, and `ruff check .`,
  the core rule set and `mypy remora servers` pass with the new versions.
  The replication pack's lock pin is refreshed.

### Dependencies (Python batch: mcp security fix, runtime framework, HF stack)

- `mcp` 1.28.1 to 1.30.0 fixes GHSA-84m7-p3x7-pcfv (CVE-2026-59951), unbounded
  session accumulation in the StreamableHTTP transport. REMORA does not
  import `mcp`; it arrives transitively.
- `fastapi` 0.143.0 and `pydantic` 2.14.1 move with `pydantic_core` 2.50.1 and
  `typing-inspection` 0.4.4. The Dependabot PR moved `pydantic` alone, which
  left the lock unresolvable.
- `hf-xet` 1.7.0, `tokenizers` 0.23.3, `transformers` 5.19.0.
- All 11 declared install sets resolve on Linux (Python 3.12). The
  replication pack's lock pin is refreshed with the reason recorded.

### Evidence (scoped evidence obligations over the outbox, REAS G1)

- New read-only package `remora/evidence/obligations/`. A manifest, locked
  before a dispatch window opens, fixes two obligations per intent: terminal
  settlement and downstream projection, each with a deadline. `assess()`
  compares a closed, digest-bound outbox snapshot against it and reports per
  intent SATISFIED, PENDING, MISSING (late or never), INVALID, CONFLICTED or
  NOT_APPLICABLE. Absence counts only once the snapshot has closed past the
  due time. UNKNOWN stays PENDING and unobservable.
- Coverage is established only for an inventory source the deployment
  accepts, the manifest's tenant, a matching records digest and a close past
  every deadline. Each result carries a fixed list of what it does not
  establish, including execution authority and the effect itself.
- Pure and deterministic: no clock, store or environment reads, and a later
  snapshot gives a new assessment id. The package imports nothing from
  enforcement, execution, policy or capabilities (AST test).
- Searched validation against a hand-written oracle: no false "complete" and
  no false "incomplete" found in 400 generated examples per seed (three seeds
  run locally), over the domain declared in the test module.
- Snapshots are built from the outbox's read-only `rows_created_in` query,
  tested on the in-process and SQLite adapters.
- Not built: a scheduled reader that decides `closed_at` in a deployment,
  read-back for UNKNOWN, receipt intake, issuer policy, delegation
  narrowing, external inventories, and JCS.
  Design note: `docs/design/scoped-evidence-obligations-v1.md`.

### Quality (CodeQL notes cleared, 2026-10-16)

- `signed_surface_runtime` declares `__all__`, so its re-exported digest
  helpers are explicit rather than hidden behind a lint suppression; a test
  drops imports it repeated. CAP-022 re-anchored, no behaviour change.
- Four notes dismissed with reasons: two deliberate function-local imports
  that break an import cycle in `servers/api.py`, a compatibility re-export
  in `servers/execution_api.py`, and a type used only in string annotations.

### AS-010 (the intent proposer's provider input is allowlisted and tested on every path)

- `intent_proposer` declares `INTENT_PROMPT_FIELDS` and
  `DERIVATION_PROMPT_FIELDS`, pinned against the templates. A recording
  provider captures the exact prompt on each path (answer, unusable answer,
  provider error, record-mode miss and hit, replay miss, derivations) and
  the test compares it with the allowlisted rendering and checks that
  sentinels for policy, trust, grants, secrets, evidence and prior decisions
  are absent. No leak found; no behaviour change.

### Decisions (owner decisions for SDD-AS-v1, REAS and VerificationPlan v2)

- `docs/architecture/ADR-sdd-as-v1-owner-decisions.md` records ten
  decisions that blocked work: the frozen BFCL extractor stays frozen, who
  issues obligation manifests and how a window closes, the isolation runtime,
  no paid model runs before the locked-evaluation harness, the
  pilot/research split, the VerificationPlan v2 registry, budget and cutover,
  and deferring `mcp` 2.
- `NEGATIVE_RESULTS.md` §81: the BFCL intent extractor ignores negation and
  conditionals. Benchmark-only, kept frozen because the sealed C-ext3
  manifest pins it; recorded as a validity limit of the semantic arm.
- Dependabot ignores semver-major `mcp` updates (D10).

### Execution (read-only window inventory on the outbox, REAS G1 reader)

- `rows_created_in(tenant_id, start=, end=)` on the in-process, SQLite and
  Postgres outboxes lists every intent a tenant recorded in `[start, end)`,
  whatever its state, so a row a crash left in DISPATCHING appears next to
  the settled ones. This is the inventory that evidence-obligation
  assessment reads.
- The window is compared on parsed datetimes, so bounds in another UTC
  offset select the same rows. Naive or empty windows are refused.
- Read-only: no state transition, lock or schema change. The boundary
  register is re-anchored to the commit that adds it.

### Quality (the mediator's in-flight state is visible, SDD-AS-v1 AS-004/AS-006)

- `CapabilityMediator.pending` counts admitted requests whose executor has
  not returned. They have no record until then, so a reader can tell
  "still running, may already have had its effect" from "did not run".
- New tests: an executor that calls back into the mediator spends the same
  budget without deadlock; `close()` during a running effect refuses new
  requests at once and leaves the running one to settle as what it was.

### Design (VerificationPlan v2 proposal, SDD-AS-v1 AS-007)

- New design note `docs/design/verification-plan-v2.md`. It records four
  weaknesses of today's resolution plan, read from the code: positional
  source choice with a last-source fallback, no expiry or task budget, a
  validator that never sees the value, and no binding to tenant, task, call
  or policy.
- It proposes one explicit source binding per argument, a durable budget per
  task reserved before any lookup, and typed source evidence checked against
  the plan before re-entry. Five slices; the strict-profile cutover waits for
  the owner's pilot/research decision. No code changes.

### CI (every collected test is accounted for, SDD-AS-v1 AS-002)

- The pytest matrix writes JUnit XML, and `scripts/check_test_accounting.py`
  reconciles it with pytest's summary line. Each testcase must have exactly
  one outcome (ok, failure, error, skipped, xfailed), and the counts must
  agree, so a truncated or partial report cannot pass as a clean run. The
  check allows for pytest 8's xpass-as-plain-testcase and its double-counted
  teardown errors, pinned by a real fixture. It refuses a JUnit file that
  declares a DTD.
- Each matrix job uploads `pytest-report.txt`, `pytest-junit.xml` and
  `test-accounting.json` as `pytest-results-py<version>`, also when it fails.
- Not done: the test-inventory hash compared across two clean jobs and the
  environment manifest (AS-003), and a network-isolated unit job (AS-001).

### CI (the test inventory is hashed and compared across two jobs, SDD-AS-v1 AS-003)

- `scripts/test_inventory.py collect` writes the sorted node ids of
  `pytest --collect-only` with a SHA-256 over the list, and an environment
  manifest: Python version and implementation, platform, installed
  distributions with versions, the hash of each lock file and the git SHA. It
  holds no environment values, host or user names, or paths.
- Each pytest matrix job uploads both files with `pytest-results-py<version>`.
- A new job, `test-inventory-reproducibility`, collects the suite again on
  Python 3.12 and fails if its hash differs from the matrix leg's, printing
  the node ids found in only one. Other Python versions are not compared with
  each other, because they may collect different parameter sets. The job
  feeds `deterministic-suite-required`; no job was renamed.
- Not done: a network-isolated unit job (AS-001). The comparison shows that
  collection is stable, not that every test passes the same way twice.

### Quality (both Clopper-Pearson bounds held to one grid, SDD-AS-v1 AS-016)

- `tests/test_binomial_bound_grid.py` pins both `clopper_pearson_upper`
  implementations (`risk_control` and the guardrail's `binomial_bounds`) to
  SciPy's beta quantile at 1e-10 for n = 1, 10, 500, 5000 and 100000 and
  delta = .05 and .05/7, plus the k = 0 closed form, k = n, monotonicity
  and the delta ordering. Both already met it; no bound value changed (old
  and new `binomial_bounds` agree exactly for n < 300).
- `binomial_bounds.clopper_pearson_upper` sums P(X <= k) on the shorter
  side of the distribution, so one evaluation costs O(min(k, n - k))
  instead of O(n). Its docstring no longer claims accuracy only up to
  n = 500. `binomial_tail_prob` is unchanged.

### Quality (intent and claim cases beyond the first tests, SDD-AS-v1 AS-011)

- New `tests/test_intent_claim_boundaries.py` covers rephrased requests that
  must be supported, requests the extractor declines on purpose, a claim made
  for another tenant, tasks with two goals, and refutations that later
  unknown evidence must not soften.
- `combine_goal_match` in `remora/toolcall/routing/intent_proposer.py` keeps a
  deterministic UNSUPPORTED verdict when a model proposes a different reading.
  Before, the veto turned it into UNKNOWN. A contested SUPPORTED still falls
  back to UNKNOWN. The function is library code and is not wired into a run.
- Defect found, not fixed: `extract_intent` loses "do not" and "before" in
  front of an action word, so "Please do not cancel booking B-104" reads as a
  cancel request. The file is frozen by the sealed C-ext3 manifest. Five tests
  are marked `xfail(strict=True)` and name the owner decision.

### Quality (BFCL holdout disjointness and C-ext3 denominators are tested, SDD-AS-v1 AS-025)

- `tests/test_bfcl_holdout_disjointness_and_denominators.py` checks the
  committed v3, C-ext2 and C-ext3 holdouts: no shared episode ID or cluster
  ID between any two (0 found). It ties the sealed C-ext3 result to its
  holdout by sha256 and checks that every one of its 2799 episodes lands in
  a family count. Every metric's denominator equals its full family in all
  three arms. Before this, disjointness was a build-time refusal plus a
  manifest string. No result changed.

### Quality (re-entry after a lookup is counted at the executor, SDD-AS-v1 AS-009)

- A new end-to-end test runs a proposal with a missing argument through
  `resolve_and_reenter` and `validate_and_reenter` with a fake lookup source,
  then hands the re-entered call to the real execution API with a recording
  tool as the only executor. It counts executor calls at every step.
- A hard guard that already blocks the call means the lookup is never run
  and the executor is reached zero times. A lookup that errors, returns
  nothing or confirms the value absent ends in ABSTAIN with zero calls.
- A call that still needs approval after the lookup reaches the executor
  zero times before approval, once after it, and still once after two
  replays. Approval of the pre-lookup call does not cover the re-entered one.
- A token minted before the lookup is refused for the re-entered call with
  zero calls. A new token bound to the re-entered call dispatches once.
- No defect was found. The HTTP execution API never builds a resolution plan
  itself, so re-entry stays a library step that the test composes with it.

### Paper (revision 2026-10-16)

- The preprint's abstract is cut to about 300 words and leads with the three
  measured results; the introduction gains a contributions list and a
  headline-results table bound to the claim register. The text follows the
  code again: the decision grant is described as the Ed25519 v3 format
  (RMR-CR-002), E7 is recorded as `EXTERNALLY_VERIFIED` with its two
  independent Probity run records and the exposure disclosure, and the
  federation-port contract probes, the TLA+ finding and the upstream fix
  (aeoess/federation-port#1) are described in a new subsection together
  with the CoSAI WS4 evidence-sufficiency mapping. The Markdown source's
  stale one-page summary is rewritten, a dead benchmark script path is
  corrected, the test count is refreshed, the `.tex` loses its byte-order
  mark and gains PDF metadata, and the Markdown prose baseline falls from 78
  to 70 long sentences. Version stays v0.12.0; only the revision date moves.

### Fixed (the mediator's effect budget holds under concurrency, SDD-AS-v1 B03)

- `CapabilityMediator.invoke` spends the budget when it admits a request,
  under the lock, instead of comparing it with the records already written.
  A record is written only after the executor returns, so with
  `max_effects=1` concurrent requests all reached the executor (nine of nine
  in the new barrier test). A failed or interrupted effect does not return
  its budget, and an interrupt still leaves an `UNKNOWN` record.
- The arguments are frozen once at admission (`remora.frozen_json`): the
  authority check, the recorded hash and the executor all see one private
  deep copy, so a caller mutating a nested value afterwards changes none of
  them. The executor used to get a one-level `dict()` copy. Arguments
  outside JSON (NaN, infinities, non-string keys, arbitrary objects) are
  refused as `capability_argument_mismatch` rather than hashed through
  `str()`. Hashes of JSON-domain arguments are unchanged.
- `max_effects` must be an int of at least 1, not a bool.
- Not changed: refusals still count against the same budget, which bounds
  the evidence one execution can produce. Across processes the effect domain
  already claims each slot in the durable ledger before its executor runs;
  this fix is for the in-process mediator.

### Quality (hard guards hold at maximum trust, SDD-AS-v1 AS-013/AS-014)

- `tests/test_hard_guards_dominate_max_trust.py` starts from one
  observation that ACCEPTs on the probabilistic path with trust and
  evidence at their maximum. It flips each of the eleven hard-guard signals
  in `hard_guard_floor` one at a time, in the default engine and with both
  opt-in accept paths on. Each must remove the ACCEPT with the floor's own
  action and reason. NaN, +inf and -inf in every finite-gate field never
  ACCEPT. NaN and -inf on a risk field are stopped by
  `NON_FINITE_INPUT_VERIFY`, the only gate they cannot pass. That path had
  no test before. No engine code changed.

### Fixed (a ResolutionPlan refuses a malformed binding, SDD-AS-v1 B02)

- `ResolutionPlan` now validates itself at construction: at least one target
  argument and one source tool, no empty or duplicate names, and
  `max_attempts` an int of at least 1 (not a bool). Before this an empty
  source list crashed re-entry with an uncaught `IndexError`, an empty
  target list let `validate_and_reenter` report every target confirmed and
  ground the call, and `max_attempts` accepted `0`, `-1` and `True`. The
  decision engine never built such a plan; a caller constructing one did.
- The engine drops duplicate argument names before building a plan.
- Not changed: sources are still matched to arguments by position, with the
  last source as fallback. Explicit per-argument binding is SDD-AS-v1 WP-02
  (VerificationPlanV2) and is not implemented here.

### Security (decision grants a redeemer cannot mint, RMR-CR-002)

- `PolicyDecisionToken` format v3: Ed25519 over `REMORA/POLICY-GRANT/v3`,
  `kid` derived from the public key. The PDP holds
  `REMORA_PDP_SIGNING_KEY_ED25519_PRIVATE`; a redeemer holds only
  `REMORA_PDP_VERIFY_KEYS_ED25519`. It verifies every grant it is shown and
  mints none, not even an unsigned one (`GrantMintingRefused`, HTTP 503
  `grant_minting_refused`). Before this, the grant was HMAC under a key the
  PEP shared with the PDP, so verifying and minting were the same capability.
- Once a process holds Ed25519 grant material, a live v1 or v2 (HMAC) grant is
  refused as `token_hmac_refused` unless `REMORA_PDP_ACCEPT_HMAC` is set for a
  migration window. Derived kids are revocable through
  `REMORA_PDP_REVOKED_KIDS`. The executor domain may not hold the seed.
- Golden vector: `vectors/v3/policy_grant.json`.
- Not changed: a deployment that runs `/assess` and `/execute-accepted` in one
  process is still one custody domain, and the review path still mints and
  consumes in-process. RMR-CR-002 stays PARTIAL.

### Quality (mutation sweep over the enforcement modules)

- The weekly mutation sweep failed on 528 survivors absent from its baseline,
  mostly in code written since the baseline (the dispatcher's refusal hooks,
  lease authenticity, token signature refusals). Three new contract modules
  pin every refusal as a whole result and every governance event by name,
  level and payload. Survivors went from 704 of 3,115 mutants to 101 of 3,358.
  Each of the 101 has a written argument in
  `tests/data/mutation_equivalent_*.txt`. Three entries first merged as "open"
  were a verification error (wrong mutant bodies applied by hand); with the
  right bodies they are killed, and the correction is recorded in
  `docs/assurance/mutation_testing_v1.md`.
- The first runner sweep after that failed on 13 survivors that were already
  argued but missing from the baseline: the local sandbox had recorded them
  as segfault or timeout, and `--update` keeps survivors only. The baseline
  now holds 114, and a test requires it to equal the argued set.
- Argued is not resolved: 114 argued survivors became 38 equivalent by
  construction, of which 17 to 25 survive in any one sweep. The ledger and
  nonce store now run against a real Postgres (`tests/test_enforcement_ledgers_postgres.py`, in
  CI's postgres-contract job and in the scheduled sweep, which gained a
  Postgres service). Dead code (`"Z"` replacement on Python 3.11+) and
  unreachable defaults are gone, and the gate's three per-backend copies of
  every ledger statement are one helper and one schema. The 38 are listed
  with reasons; the details are in
  `docs/assurance/mutation_testing_v1.md`.
- Fixed on the way: `EnforcementGate.reset_ledger_watermark` had no D1 branch,
  so a Cloudflare deployment could not re-baseline its ledger watermark; the
  non-strict unsigned-token warning now names `check()`'s caller.
- Follow-up: `DurableNonceStore.consumed_count` no longer carries a dict
  branch no backend can reach (sqlite3, psycopg and `D1Connection` all
  hand the row back positionally) nor the column alias that branch read.
  A test pins the positional read and the alias-free query on SQLite and
  D1; the two case-only mutants of the statement keep their baseline ids.

### CI (a skipped test must name a listed reason)

- The CI pytest job skipped 126 tests on master without saying why: the
  job ran without `-rs`, and the same shape had kept the TLA+ checks
  silently skipped for weeks before #834. The job now runs with `-rs` and
  `scripts/check_skip_reasons.py` fails it on a skip reason that matches no
  entry of `docs/assurance/skip_reason_allowlist_v1.yaml`. Each entry names
  what the skip depends on and why that is acceptable in the job; the gate
  prints how many tests each listed reason kept from running. Deliberately
  unlisted: imports the job installs (fastapi, cryptography, httpx, yaml,
  jsonschema, uvicorn) and the TLA `BLOCKED` path. A test checks that every
  literal skip reason in `tests/` is listed or deliberately not.
- Made visible by the list, not changed: numpy, the OpenTelemetry SDK and
  Hugging Face datasets are outside the job's install set, so the tests
  behind them do not run in this job; several results-artifact tests skip
  because their artifacts are not committed.
- PyJWT had no install path: the identity adapters (JWT, Entra ID,
  Keycloak) import it lazily and no extra declared it, so the adapter tests
  never ran in the pytest job. New `identity` extra (`PyJWT[crypto]`); the
  pytest job installs it, the lock-resolvability sets include it, and a
  missing `jwt` now fails the job instead of skipping.
- The same for OpenTelemetry: `remora/observability/otel.py` documented a
  manual `pip install` and no extra declared the packages, so the structural
  tracing tests (issue #45 gap 6) never ran in the job. New `otel` extra
  (API, SDK, OTLP/HTTP exporter, all already pinned in the lock); the pytest
  job installs it, and a missing `opentelemetry.sdk` fails the job.

### Quality (style rule sets gate the trusted core, REM-037)

- `quality-gates.yml` runs ruff over `remora/policy`, `enforcement`,
  `governance`, `execution` and `servers` with the isort, pyupgrade and
  Ruff-specific rule sets next to the bandit and bugbear ones. One
  mechanical commit applied the fixes (sorted imports, unquoted
  annotations, dropped unused noqa, two unpacking rewrites, two ClassVar
  annotations); no behaviour changed and every capability the touched
  files evidence is rebound. Excluded with reasons: `UP042`, because
  `StrEnum` changes what `str()` returns for members that reach audit
  records; `RUF001` to `RUF003`, because prose characters belong to the
  prose ratchet; `UP037` on the four mutation-tested files, because mutant
  ids are positional. Remaining REM-037 item: hash-locked Python installs.

### Interop (the effect hash rule's preimage)

- `effect-evidence-v1.1` (DRAFT) now defines what the `hash` comparison rule
  hashes, so an outside reader can recompute it instead of leaving the rule
  unsupported. It is compact JSON with code-point key order, `\uXXXX`
  escapes and shortest round-trip floats (Python's `json.dumps` with
  `sort_keys` and compact separators), not RFC 8785. Eleven vectors pin the
  canonical text and digest, and six new cases tell the defined encoding from
  RFC 8785, raw UTF-8 and UTF-16 key order. The frozen `effect-evidence-v1` is
  unchanged.

### Formal models (reconciliation, TLC pin)

- `formal/tla/LeaseReconcile.tla` models the v1 reconciliation candidate for
  aeoess/federation-port#2. The candidate rule holds under outages, crashes,
  restarts and concurrent lookups (`reconcile_final`, including the liveness
  property `EventuallySettled` under a stated scheduling assumption). Each
  weakening of the rule is violated: closing on any authoritative absence,
  unbounded retries, a budget a restart resets, no scheduling assumption, and
  a provider that misreports finality. The model also exposed an unstated
  delivery assumption in the retry bound, which is now named (`BoundedDelivery`).
- The TLA+ check had not run on CI. The pinned `tla2tools.jar` was the v1.8.0
  pre-release, which upstream rebuilds in place. Its SHA-256 stopped matching,
  and all four test jobs skipped the models. The pin is now the stable v1.7.4
  release, and a blocked checker fails on CI instead of skipping. Traces are
  read from each model's `lastAction` label, so they no longer depend on how a
  TLC version prints actions. All eight `LeaseRetry` traces reproduce
  unchanged.

### Security (callable measurement on the API path)

- `/v1/execution/*` now measures each callable the deployment's registry
  module registers against its signed spec (`verify_callable`) before the
  dispatcher is built. A mismatch refuses with
  `toolspec_callable_digest_mismatch`. Until now only the opt-in
  `SignedSurfaceRuntime` measured, so the spec identity bound every lease but
  nothing showed the code behind it was the code the spec names. A tool with
  no spec is registered unmeasured; assessment already refuses it.
- `remora init-review` signed a SHA-256 of the whole registry module as the
  demo tool's `callable_digest`. No runtime measures that value. It now signs
  the source span of the function, which is what the v1 contract attests and
  what the runtime measures. Bundles from older scaffolds must be
  regenerated (`init-review --force`) before an executor will start.
- The digest functions moved to `remora.toolcall.callable_digest` (CORE) and
  are re-exported from `signed_surface_runtime`.

### Security (idempotency takeover fencing)

- An assess request slower than the 300 s stale window could have its
  idempotency reservation taken over by a retry, and still return its own
  answer when it finished. `complete()` reported the lost reservation, but
  both routes ignored it. On `/v1/execution/assess` that meant two
  executable ACCEPT tokens under one key. The late request now answers 409
  (`idempotency_key reservation_lost`) and withholds its answer and token.
  The execution route records `idempotency_reservation_lost` with the
  withheld jti. A retry receives the new owner's stored answer.

### Security (ToolSpec argument schema profile)

- `ToolSpecBundle.validate_arguments` enforced `required`,
  `additionalProperties` and top-level scalar types and skipped every other
  keyword without saying so. `True` also passed a `number` declaration,
  because `bool` is an `int` in Python. The validator now enforces a closed
  profile (`remora.toolcall.argument_schema`): types in the JSON domain,
  `enum`, `const`, numeric bounds, string lengths, nested `properties`,
  `required`, `additionalProperties`, `dependentRequired`, `items`, item
  counts, `anyOf` and `oneOf`.
- A signed spec whose schema uses a keyword outside the profile no longer
  loads (`toolspec_argument_schema_unsupported`, additive). `pattern`,
  `format` and `$ref` are outside it on purpose. This is a stricter load: a
  bundle that relied on an unenforced keyword now refuses instead of
  under-validating. Found while reviewing an external MCP adapter; no bypass
  of the authorization chain is shown, the gap was in argument validation.

### Interop (E7 external verification)

- `runtime-surface-e7-v0.1` records two Probity run records (self-service
  and pip, 5/5 fixture cases each) and moves to `EXTERNALLY_VERIFIED`, with
  independence as Probity confirmed it on #707. Independence here means the
  definition in `docs/interop/FEDERATION.md`, not a blind study: the
  exposure disclosure (expected answers read before implementation, partial
  exposure of the reference verifier through a lint diagnostic) is kept
  there and in the boundary register.
  `runtime_capability_surface_completeness` stays `NOT_ESTABLISHED`.
- `.github/workflows/probity-e7-reproduction.yml` reruns the reader from
  `agent-evidence-vectors==0.17.6` (wheel hash-pinned) as `AUTHOR`. It checks
  that the wheel ships REMORA's frozen bytes and that the results match the
  recorded pip run. It is a `REPRODUCTION` and advances nothing.

### Research (QV2-06 utility recovery, slice 1)

- `remora.toolcall.routing.intent_proposer` lets a model propose a task
  intent from the task text and the contract lexicon, never from the call
  under review. `combine_intents` uses the proposal to fill a task the
  deterministic extractor cannot ground, or to veto one it grounded
  differently. The proposal never overrules the extractor, so the goal-match
  verdict on a grounded task stays the extractor's or becomes UNKNOWN.
  Record-and-replay caching pins model and prompt for a sealed run. No model
  is chosen and nothing is measured.
- Post-hoc bounds on the spent C-ext3 set
  (`scripts/bfcl_cext3_proposer_ceiling_posthoc.py`) answer the §39
  gate-ordering question: the order stays. They also show that read autonomy
  needs levers other than a proposer (NEGATIVE_RESULTS §39,
  `docs/13-research-frontier-roadmap.md` QV2-06 sequence).

### Interop (AgenTrust TRACE, experimental)

- `remora.interop.trace.map_result` maps one verified REMORA federation
  result into TRACE v0.2 record shape as an `external-evidence-source`
  (agentrust-io/integrations#170). It is not a Trust Record and claims no
  TRACE level: `subject`, `runtime`, `policy`, `data_class`,
  `build_provenance` and `cnf` are left out with reasons, `model` only from
  a digest-bound execution context. 12 fixture cases and the pinned
  trace-spec schema in `integrations/agentrust-trace/`.

### Security (code review of 898758f)

- An effect execution has one deadline, recorded in the ledger by its first
  opener; a second worker, a restart or a cache miss can no longer give the
  same lease a fresh effect authority. A `close()` on any worker stops the
  next effect on every worker (CR898-1, CR898-2).
- An assess idempotency key is reserved before anything is assessed, so
  concurrent retries share one decision and at most one grant. The key is
  scoped to the authenticated principal, bound to the request (a changed
  request is a 409), and checked after the assess permission (CR898-3,
  CR898-4). Stored answers from before the upgrade are not read again.
- Disposition:
  `docs/assurance/reviews/2026-10-08-code-review-898758f/DISPOSITION.md`.

### Security (hostile review 2026-10-08)

- A strict profile no longer dispatches on the in-process nonce ledger: a
  `GovernedToolDispatcher` without a durable nonce store refuses with
  `nonce_store_not_durable` before anything is recorded or consumed (H-01).
  The API path already used a durable store under strict profiles.
- `REMORA_LEASE_REVOKED_KIDS` revokes v2 lease signing keys by derived key
  id; their leases refuse as `lease_key_revoked` and stay readable as
  history (H-03).
- Tool-call arguments nested deeper than 64 levels are refused as a value
  error instead of exhausting recursion (H-06). No canonical form changes.
- Disposition of every finding:
  `docs/assurance/reviews/2026-10-08-hostile-review/DISPOSITION.md`.

### Assurance

- Evidence-sufficiency v1.8 is specified before it is built
  (`docs/design/evidence-sufficiency-v1.8.md`, D-17 to D-25, R-29 to R-43).
  It records what survives at `cd8976c`: five open held-out faults of probe 4
  (NEGATIVE_RESULTS.md §73), 31 code-level survivors labelled equivalent by
  argument, a scorer default stuck at v1.4, and probe locks that squash-merge
  made unverifiable from `master`. It fixes probe 5's protocol, with a
  suite-aware selector arm, before any v1.8 file exists.
- `scripts/score_heldout_faults.py` scores every suite from v1.2 to the
  newest on disk by default and takes `--newest`; every table carries a row-2
  applicability count (faults rule R-6 hides by contract, reported beside the
  raw row-2 count, never in place of it); an `out_of_scope` label leaves the
  criterion's denominator only as `{"label": ..., "contract_ref": ...}`. Bare
  labels score as before, so probe 4 reproduces unchanged: 93 of 104 on row 3
  of v1.7, the same eleven survivors.

### Interoperability

- federation-port is now pinned at `3a2f6ce`, the merge of
  aeoess/federation-port#1. That pull request, from REMORA-research, fixes the
  four contract-probe findings (CP-F1 to CP-F4); its maintainer reproduced CP-F4
  and asked in review that the deadline become an authorization expiry, which
  it now is. The four `CP-F` probes now assert the corrected behaviour, and fail
  on the pre-fix runtime; `contract-coverage.json` keeps what each found at
  `92d5078` (`observed_at`) and records the fix (`fixed_upstream`, `fixed_in`).
  The map gains three rules the fix introduced. `reproduce.sh` reports 193 of
  193 (54 upstream, 50 and 60 REMORA components, 29 contract probes).
  Read-only reconciliation is open upstream as aeoess/federation-port#2.

- A TLA+ model of federation-port's operation lifecycle
  (`formal/tla/LeaseRetry.tla`, checked by `scripts/check_tla_models.py`,
  RF-16). Written counterexample first, it reproduces the known contract
  finding CP-F1 and found a new one, CP-F4: a lost response followed by a
  provider outage closes the operation as `failed` past the deadline while
  the refund exists, with one worker, no clock skew and no crash. Contract
  probe CP-F4 replays the model's trace on the unmodified runtime. Making a
  confirmation final does not fix it; an "uncertainty sticky" rule holds under
  outages, crashes and skew in the model. `reproduce.sh` now reports 183 of
  183 (29 contract probes).

- Contract probes for federation-port/v0
  (`integrations/federation-port/contract-probes`). `contract-coverage.json`
  maps 32 rules of federation-port's `spec/CONTRACT.md` to the upstream,
  REMORA and probe tests that exercise them, and records how the SDD testplan
  FED-01 to FED-10 overlapped the existing suite. 26 probes test the
  unmodified runtime on the rules no test reached (load refusals, secret
  scoping, frozen check input, duplicate claims, every malformed
  `valid_until` form, which deadline binds admission, concurrent retries
  under the dispatch lease, retry refusal order, provenance content). Three
  record findings at `92d5078`: a late provider confirmation is lost from
  the operation state under clock skew (CP-F1), the deadline does not bound
  the first provider contact (CP-F2), and adapter reason text enters
  provenance unbounded (CP-F3). REMORA-side tests add a retry with re-signed
  evidence, the recorded deadline and evidence digest, and the effect read
  apart from the transport state. `reproduce.sh` now reports 182 of 182
  (44 upstream, 50 and 60 REMORA components, 28 contract probes).

- Mutation check for the federation-port components:
  `integrations/federation-port/mutation_check.py` applies single-edit faults
  to each `adapter.ts`, reseals and re-signs the fixtures, runs the component's
  tests and fails on a survivor that is not listed with a reason in that
  component's `mutation-equivalents.json`, or on a listed entry that no longer
  survives. `reproduce.sh` and CI run it (`--skip-mutation` leaves it out).
  Its first run found 34 of 107 faults surviving the authorization
  component's 17 tests, among them a correctly sized wrong signature
  (NEGATIVE_RESULTS.md §78); 31 held-out tests close them. The run now reports
  152 of 152 federation-port tests (44 upstream, 48 and 60 REMORA), 102 of
  107 and 122 of 131 faults killed, every survivor listed as equivalent.
  No adapter bytes changed.
- `remora-research/report-result` refuses two signed results for the selected
  report that are not the same statement (`conflicting_results_for_report`).
  Before this the first of them decided the verdict, which the component's
  own description ruled out; the maintainer's mutation check of its test suite
  found it (NEGATIVE_RESULTS.md §77). Forty held-out tests were added to that
  suite, each selection case run on the component alone before the runtime,
  and `reproduce.sh` now reports 120 of 120 (44 upstream, 17 and 59 REMORA).
  The artifact digest changed and the manifest is resealed.
- New federation-port/v0 component `remora-research/report-result`
  (`integrations/federation-port/remora-report-result`). It gates a new action
  on REMORA's signed native result for one explicitly requested earlier report.
  Several reports without a request are refused. Its evidence keeps the
  selected report's identity and digest, the selection rule and the native
  result beside the claim status. The projection map exports
  `remora.report_result` as NARROWED, since V0 checks run before dispatch.
  LATE and LATE-CONFLICT are evaluated per report in an unmodified runtime, and
  `reproduce.sh` now reports 80 of 80 (44 upstream, 17 and 19 REMORA).
- `integrations/federation-port/remora-adapter/reproduce.sh` reproduces the
  adapter the way the other outside adapters on #177 do: installed into
  federation-port's tree at `92d5078`, sealed with its `scripts/seal.ts`, with
  `src/` checked unmodified, federation-port's suite and the adapter's tests
  in one run (61 of 61: 44 upstream, 17 REMORA), `tsc`, and REMORA's own
  acceptance suites reported separately as JSON. The CI job now runs that
  script. The adapter test also typechecks inside federation-port's tree.
- Federation results name the subject they are about (report-specific
  binding). A result now identifies its subject (operation, report, execution
  attempt or effect observation), how it was selected, and the native result
  with a bounded reason, signed together in `REMORA/FEDERATION-RESULT/v1`.
  Several eligible reports with no declared selector produce no result, and a
  result for one report does not verify for another. Projection records move
  to `remora-federation-projection-v2`; v1 records stay readable and are
  never read as carrying a report binding. Raised by Rul1an on
  aeoess/agent-governance-vocabulary#177 (LATE and LATE-CONFLICT). No
  federation-port core change.
- REMORA Federation Bridge and a federation-port/v0 adapter
  (`docs/interop/FEDERATION_BRIDGE.md`). `remora/federation` projects
  REMORA's native claims onto a federation transport as PRESERVED, NARROWED,
  NOT_ESTABLISHED or UNSUPPORTED, from a versioned projection map and the
  transport's capability declaration, and a projection only weakens a claim.
  Over federation-port/v0, exact-call binding exports only the narrower
  `remora.port_v0.bound_action` and expiry only `remora.authorization_unexpired`;
  principal binding, custody isolation and effect verification are not
  exported, and `provider_confirmed` never becomes `EFFECT_VERIFIED`. The
  adapter (`integrations/federation-port/remora-adapter`) verifies REMORA
  evidence signed in `REMORA/FEDERATION-ACTION/v1` and runs in CI inside an
  unmodified federation-port runtime at a pinned revision.

### Security

- Effect verdicts state their vantage and scope (CR-008). Every effect
  verification record, the `/proposals/{id}/effect` response, the lifecycle
  report, the envelope ledger and the SDK view carry `vantage`
  (`same_deployment`) and `scope` (`declared_delta_only`), so
  `EFFECT_VERIFIED` cannot be read as independent confirmation that nothing
  else changed. `independent` is only derived from an `ObservationVantage`,
  never asserted. Older records are reported with the vantage the recorder
  admitted, marked `vantage_recorded: false`.
- The Workers refuse numbers they would change (CR-013). mcp-gateway's
  JSON-RPC endpoint and agent-control's execute endpoint read the raw body
  and refuse an integer beyond 2^53−1, a float literal JavaScript would write
  as an integer (`1.0`, `1e2`) and a literal too large for a double, instead
  of forwarding the converted value for REMORA to bind. **Breaking** for
  callers that send such values: send them as strings.
- The runtime wheel no longer ships the generated benchmark datasets
  (CR-014). `remora/benchmarks/extended_v2.py`, `extended_v2_n500.py` and
  `sap_v3_n1200.py` (1.5 MB of inline items, imported by nothing at runtime)
  stay in the source tree and the sdist for research use. A test and the CI
  wheel job refuse a shipped dataset or any dataset-sized module. Import them
  from a source checkout.
- A strict v2 deployment can execute end to end (security programme stage
  I). Running the `remora init-review` scaffold as three real processes
  found that no runtime was bound into a lease without an execution context
  provider, so a strict executor refused every call
  (`runtime_identity_undeclared`). The authority now signs its own declared
  runtime (`REMORA_RUNTIME_*`) into the lease when there is no execution
  context; an undeclared runtime binds nothing, as before. The scaffold now
  declares one shared runtime, names the authority's execution endpoint, and
  gives its human reviewer the `senior_authority` role its demo tool's risk
  tier requires. `tests/test_strict_v2_three_domain_e2e.py` runs the three
  processes and attacks them.
- A strict authority can forward to its execution domain. The API built the
  tool dispatcher before deciding whether to execute locally or forward, and
  building it registers the registry's callables, which custody refuses in the
  authority domain. A strict authority therefore raised `CustodyViolation` on
  every dispatch. It now builds the dispatcher only when it executes locally.
  Found while mapping the MCP execution surfaces.
- Signature format v2 for the tenant audit chain (CR-011, C3). v1 entries
  are never re-signed. The first v2 append writes an
  `AUDIT_VERSION_TRANSITION` record naming the final v1 head and
  `REMORA/AUDIT/v2`; from it on every entry is signed `v2:` + HMAC over the
  tagged entry hash, and a chain never goes back. The verifier reads each
  entry's era from the chain's structure; misplaced v1 or v2 signatures and
  repeated or malformed transitions are findings, checkable without the key.
  `verification_statuses` adds `signature_format`. Memory, SQLite and
  Postgres chains.
- Signature format v2 for PolicyDecisionToken (CR-011, C2). Token v1 (HMAC
  over untagged canonical JSON) is frozen. v2 signs
  `REMORA/POLICY-GRANT/v2 || 0x00 || payload` with `format: v2` inside the
  signed payload, so it cannot be relabelled as v1. A strict v2 contract
  issues only v2 and refuses a v1 token as live authority
  (`token_format_legacy`); `PolicyDecisionToken.verify_historical()` reads
  v1. The key stays symmetric: v2 is domain separation, not the
  decision/enforcement boundary of RMR-CR-002.
- Signature format v2 for ExecutionLease (CR-011, C1). Lease format v1
  (`ed25519`, `hmac-sha256`, untagged) is frozen with golden vectors in
  `vectors/v1/`. Format v2 (`ed25519-domain-v2`) signs
  `REMORA/EXECUTION-LEASE/v2 || 0x00 || payload` and names its key by the
  derived key id. A strict v2 contract issues only v2, requires the Ed25519
  lease seed on the authority, and refuses a v1 lease for dispatch
  (`lease_format_legacy`) before the nonce is spent; v1 stays readable as
  historical evidence (`ExecutionLease.verify_historical()`). Elsewhere v1
  stays the default; `REMORA_SIGNATURE_FORMAT=v2` opts in. **Breaking** for
  strict v2 deployments: cut over after one lease TTL. Design:
  `docs/design/signature-format-v2.md`.
- Mandatory effect mediation under the strict v2 contract (CR-005). ToolSpec
  schema version 3 adds the signed fields `effect_mode` (MEDIATED | NONE) and
  `credential_policy.direct_effect_credentials`. `effect_mediation` is a core
  binding: a spec with no stated mode, a MEDIATED tool registered unmediated,
  a NONE tool that declares capabilities or is not read-only, and an executor
  that holds effect credentials (no `REMORA_EFFECT_ENDPOINT`) all refuse, at
  startup, at registration and at dispatch before the nonce is spent.
  `remora init-review` now writes three domains (authority, executor, effect)
  with a mediated demo tool and a capability policy. **Breaking** for strict
  v2 deployments: re-sign bundles as schema version 3 with an effect mode,
  register write tools mediated, and move effect credentials to an effect
  domain, or select `review/v1` explicitly. Whether a deployment's effect
  credentials are unreachable outside the mediator stays NOT_ESTABLISHED.
  Design: `docs/design/binding-policy-v1.md`.
- BindingPolicy and versioned strict contracts (CR-006, A2). `review` and
  `controlled_pilot` are now contract v2 (`review/v1` stays selectable
  explicitly and is recorded as legacy). v2 requires `REMORA_BINDING_POLICY`,
  which states every binding as REQUIRED, NOT_APPLICABLE (per read-only tool,
  for `resolved_effect` only) or UNVERIFIABLE (declared gap, non-core only).
  A missing binding, or a REQUIRED one without its comparator, refuses
  startup, and a strict profile now refuses at API import rather than on the
  first request. At dispatch every REQUIRED binding is compared before the
  nonce is spent. `remora init-review` writes a policy and a closed effect
  registry for its demo tool. `EnforcementGate.enforce()` is deprecated.
  **Breaking** for strict deployments: add a BindingPolicy, or select
  `review/v1` explicitly. Design: `docs/design/binding-policy-v1.md`.
- The runtime-surface binding is active on the API path (CR-006, A1). Every
  lease the API mints signs the signed execution surface (pinned bundle digest
  and every spec's tool id and hash), and the dispatcher compares it with the
  surface it actually offers. Under a strict profile a tool registered on the
  executor that the signed contract does not describe refuses every dispatch
  (`surface_changed`), and a lease naming no surface refuses
  (`surface_unbound`). Outside strict profiles the comparison runs in shadow.
- ToolSpec trust is asymmetric and pinned under strict profiles (RMR-CR-001).
  `review` and `controlled_pilot` require `REMORA_TOOLSPEC_VERIFY_KEYS` and
  `REMORA_TOOLSPEC_PINNED_DIGEST`, refuse HMAC-signed bundles, and refuse a
  runtime that holds `REMORA_TOOLSPEC_SIGNING_KEY`. Bundles are signed offline
  with Ed25519 (`python -m remora.toolcall.toolspec_sign`); the signer is
  named by its derived key id, so a label cannot impersonate another key.
  **Breaking for strict deployments:** re-sign and pin before upgrading.
  Contract: `schemas/toolspec_signing_ed25519_v1.yaml`.
- `remora.crypto`: domain-separated Ed25519 signing, the foundation for
  RMR-CR-011. No other artifact uses it yet.
- The tenant derives from the credential (RMR-CR-003). `REMORA_ENV` has one
  reading (`remora.profiles.deployment_environment`): development or
  production, and any other value, such as `staging`, refuses startup.
  Single-token mode is development only. A token-table credential's tenant
  cannot be widened by `X-Remora-Tenant` (403). Strict profiles require
  `REMORA_API_TOKENS`; `remora init-review` now writes a token table with
  separate operator and reviewer credentials. **Breaking** for deployments
  that ran single-token mode outside development or set another
  `REMORA_ENV` value.
- Separation of duties on the execution API (RMR-CR-004). Under a strict
  profile, or with `REMORA_REQUIRE_DISTINCT_APPROVER`, `/v1/execution/approve`
  refuses with 403 when the approver is the principal that proposed the call,
  whatever its role (`approver_is_proposer`), or when the proposer cannot be
  established (`proposer_unknown`). The `approved` event records both
  principals. Previously one `admin` credential could propose, approve and
  execute the same call.
- One failure outcome for every consumed-grant ledger backend (RMR-CR-015).
  A Postgres or SQLite outage used to escape the gate as an exception, with
  no `grant.checked` event and no refusal record; it is now the named refusal
  `consumed_ledger_unavailable` that D1 already used, with a
  `grant.ledger_unavailable` event naming the backend. A grant whose write
  never committed stays unspent. D1 also names read timeouts and malformed
  answers.
- Audit verification states which checks ran (RMR-CR-007).
  `GET /v1/execution/audit/verify` adds `hash_chain_status` and
  `signature_status` (`CHECKED`, `NOT_CHECKED_NO_KEY`, `UNSIGNED`): a verifier
  without the signing key used to report `valid: true` for a history
  re-chained with its signatures stripped. `GET /v1/audit/chain/verify` adds
  `verification_scope: linkage_only` and `signature_status: NOT_CHECKED`.
  Additive fields; persisted records are unchanged.
- The PDP token's issuer is compared when `REMORA_PDP_ISSUER` is set on the
  verifying side (`issuer_mismatch`), and the token is documented as what it is
  on the execution API: an in-process, one-time grant record, not a trust
  boundary between decision and enforcement (RMR-CR-002). The best-practice gap
  audit downgrades PDP/PEP separation from implemented to partial.

## 0.12.0 — 2026-10-07

The research release that publishes the paper revision of 2026-10-07. It
adds opt-in execution-context binding, capability sets, task identity and
loop safety, and the Federation self-service and admission tooling, and it
records the first external second-implementation runs of the frozen boundary
contracts. Three properties stay declared NOT_ESTABLISHED: runtime capability-surface
completeness, implementation effect non-transitivity and authoritative
execution-context binding.

### Added

- Execution-context binding (#754, opt-in). With
  `REMORA_REQUIRE_EXECUTION_CONTEXT=1` and a deployment provider in
  `REMORA_EXECUTION_CONTEXT_MODULE`, a deployment-owned context (subject,
  proposal-initiating model, scoped data classification, build and runtime
  provenance) is captured before assessment. Its digest is bound through
  review, grant, lease, dispatch and effect verification as
  `execution_context_hash`. Without a context, legacy authorization hashes and
  signed lease bytes are unchanged. The authority of the deployment sources is
  declared `NOT_ESTABLISHED` (`execution_context_authoritative_binding`).
- Capability sets, WS8 (#612 to #618). `REMORA_CAPABILITY_POLICY_FILE`
  resolves an `EffectiveCapabilitySet` per call from the authenticated
  principal, tenant, environment and declared task type. The set is enforced at
  assess, execute and dispatch and signed into the lease.
  `GET /v1/execution/capabilities` projects it into the agent's tool list.
  Argument and trusted-state constraints, delegation that cannot widen
  authority, revocation epochs re-read at dispatch, and success established by
  evidence rather than by the executor complete the series. The capability
  minimisation study (#619) is in `experiments/`.
- Task identity and loop safety, Q7.2 (#504, #605 to #607). A call may carry
  A2A `context_id` and `task_id`; the task is bound into the ACCEPT token and
  the lease, and redeeming under another task is refused. Loop safety state is
  kept per context and turns ACCEPT into ESCALATE at a limit.
  `GET /v1/execution/loop-safety/{context_id}` and `POST .../loop-safety/reset`
  read and reset it. `REMORA_REQUIRE_TASK_IDENTITY=1` refuses calls without a
  task. The default limits are uncalibrated.
- Federation self-service and review-only external admission (#756).
  `scripts/interop_self_service.py` runs the frozen v1 boundary cases against
  REMORA's own primitives from a pinned snapshot. External operators submit
  signed observations that `scripts/interop_external_admission.py` validates
  for review against an operator registry of public keys; admission confers no
  authority.
- Fail-closed boundary discovery (#741): `docs/interop/remora-boundaries-v1.yaml`
  and the generated `artifacts/interop/remora-boundary-summary-v1.json`. Each
  maturity claim is bound to committed capability, artifact and run evidence,
  and the gates fail on drift.
- External reproductions of the three frozen boundary contracts (#739). Probity
  ran them with a second implementation; the records are `NOT_INDEPENDENT`, and
  the contracts' lifecycle is `REPRODUCED`.
- `scripts/reproduce_custody.py` (#763): an authority and executor in separate
  processes with an Ed25519 lease and a SQLite nonce store, covering replay
  after restart, concurrent dispatch and declared custody violations. The
  interop matrix gains a table of external lifecycle records.
- Gate-correctness study v1 (#601, `experiments/gate_correctness/`,
  preregistered): the same episodes under deliberately broken validators.
  It measures how far enforcement depends on the correctness of the gate's own
  state.
- Paper revision 2026-10-06 (#746): custody and execution claims scoped to the
  strict profile and declared credential topology; effect non-transitivity
  stated as an open boundary problem; the DecisionEnvelope finalisation path
  corrected.

- First prior-art review round for the provenance ledger: PA-REV-001 to
  PA-REV-017 in `provenance/PRIOR_ART.yaml` classify PROV-01 to PROV-17
  against canonical pre-2026 literature (seven KNOWN_PRIOR_ART, six
  RELATED_PRIOR_ART, two REMORA_EXTENSION, two REMORA_COMPOSITION; no
  ORIGINAL_CLAIM or POTENTIALLY_DISTINCT). PACE (arXiv:2610.01349,
  2026-10-01) is recorded as independent convergence that postdates the
  REMORA records. The classification vocabulary in `provenance/POLICY.yaml`
  and both schemas gained the finer-grained values, each concept record now
  names its review, and `provenance/prior-art-review-2026-10-04.md` is the
  human-readable report. Reviews are AI-assisted and marked as such.
- Sequential assurance layer, RF-14 slice 1 (`remora/selective/sequential_assurance.py`):
  per-decision resolved-outcome records with epoch and cluster identity, a
  premise gate reporting ESTABLISHED / PARTIALLY_ESTABLISHED / NOT_ESTABLISHED /
  CONTRADICTED, an empirical-Bernstein confidence sequence for bounded
  outcomes beside the existing Beta-mixture sequence, an e-process against a
  preregistered rate threshold, epoch reset on policy/ToolSpec/model changes,
  and a machine-readable `SequentialAssuranceReceipt`
  (`results/sequential_assurance_receipt_v1.json`, regenerated by
  `scripts/compute_sequential_assurance.py` over the committed AROMER holdout
  fixture). Library and offline generator only; no action-authority path
  reads it, and CLAIM-011 stays cycle-scoped. The committed receipt reports
  PARTIALLY_ESTABLISHED because the fixture carries no cluster identifiers.
  The monitor counts neutral `event` flags only; mapping ground-truth labels
  onto events lives in the evaluation layer
  (`remora/aromer/evals/sequential_assurance_adapter.py`), so the runtime
  package stays clean under `scripts/check_no_evaluation_leakage.py`.
- Provenance ledger (`provenance/`): one record per register concept
  (`PROV-01` to `PROV-17`) joining the first-recorded commit to the
  canonical specification, implementation, tests, conformance suites,
  interop contracts, capabilities and claims that express it; a prior-art
  register with no review recorded yet, so every concept is classified
  `UNKNOWN`; an external-adoption register of five documented events; a
  snapshot manifest digested from one commit's tree, checked in CI; a
  signature gate over the protected paths, armed by `POLICY.yaml`; and a
  per-tag provenance manifest in the release workflow. Registration records
  priority and content, not invention.
- Federation interop surface (`artifacts/interop/`): `FEDERATION.yaml`
  participation manifest with five FED invariants; `interop-result-v1`, a
  bounded result schema with provenance, per-case records, five independence
  levels (`L0_SELF_TEST` to `L4_INDEPENDENT_HOST_RUN`) and ceiling booleans
  fixed at false; three execution-boundary fixture packages
  (`exact-call-binding-v1`, 15 cases; `fresh-authority-v1`, 14;
  `effect-evidence-v1`, 12) with zero-REMORA reference verifiers and a
  REMORA-side evaluator over the real lease, gate and effect-verification
  primitives; one consumed edge, `agentavow-tool-manifest-e8-v0.1` (8 cases,
  profile assumed, marked experimental); author-run records (L0, advance
  nothing); a generated `docs/interop/INTEROP_MATRIX.md`; and a CI
  publication gate that refuses a result without claim ceiling or
  provenance. The three boundary contracts are `FROZEN` at `fe324dd7`; the
  E8 contract is `DRAFT`. No external run exists.
- `conformance/autoreview-to-effect-v1/`: five adversarial post-approval
  vectors (argument mutation, identity change, alternate tool, stale policy,
  claimed success versus authoritative state) and one control. Author-run
  against REMORA: 6 of 6 match. A naive boolean-gate adapter matches only the
  control and diverges on all five, which is the evidence that the vectors
  discriminate. Not run against any third-party system.
- `conformance/safety-case-evidence-profile-v0.1/`: five safeguard claims
  (containment maintained, monitor active, unauthorized execution prevented,
  run paused on violation, postcondition verified) laid out as claim, producer
  evidence, independent verification, evidence sufficiency and verdict. 22
  synthetic cases; producer evidence is checked never to move a verdict. Two
  claims delegate to the frozen evidence-sufficiency checker, so the open
  findings in NEGATIVE_RESULTS.md §73 apply to them.
- Evidence-sufficiency v1.3 (`conformance/evidence-sufficiency-v1.3/`,
  `docs/design/evidence-sufficiency-v1.3.md`). A systematic mutation sweep
  (mutmut, 489 mutants of the frozen checker) found 112 mutants the v1.2
  corpus could not tell apart, in seven families (NEGATIVE_RESULTS.md §65).
  v1.3 carries the 53 v1.2 cases verbatim and adds cases E21-E23 for mapping
  key order, a rejection contract for malformed input, verdict-envelope checks
  and eleven metamorphic relations declared in `invariants.json`. The sweep
  now leaves 20 survivors, every one named and classified as equivalent under
  the pinned contract in `docs/assurance/mutation_baseline_evidence_sufficiency_v1.txt`;
  `scripts/mutation_evidence_sufficiency.py` fails on a new survivor and runs
  in the scheduled mutation workflow. `tests/test_evidence_sufficiency_v1_3.py`
  scores one representative fault per family against both runners and checks
  the relations on generated inputs with Hypothesis. The new checks were
  written after the sweep named the gaps, so their kills are not independent
  evidence; the spec records a blind external protocol for that.
  Internal stress tests, same day, fitted and not independent confirmation:
  `model.json` is a table-driven reference
  model interpreted over the whole premise lattice (61,544 documents), and
  the checker must agree at every point; a second operator set
  (`scripts/mutation_evidence_sufficiency_ast.py`, 705 first-order and 200
  second-order mutants) is scored in process with a per-mutant redundancy
  reading; 42 typed-premise faults that only the model caught became the 23
  lattice-derived K1 cases, and three `isinstance` relaxations became
  rejections R18-R20. The second set leaves 4 named survivors, all argued
  equivalent (NEGATIVE_RESULTS.md §66).
- An independent analysis of evidence-sufficiency v1.3, recorded in
  `docs/assurance/external_adequacy_evidence_sufficiency_v1.md` with its
  package in `artifacts/independent-analysis-2026-09-30/`. 43 faults chosen
  without reading v1.3: v1.2 kills 42 on the runner row, v1.3 kills 43. The
  fault list was hashed locally, not committed publicly, so the run does not
  meet section 8 of the v1.3 spec. It found stale numbers in the record, now
  corrected (NEGATIVE_RESULTS.md §67). Every historical sweep row now has a
  command that reproduces it:
  `scripts/mutation_evidence_sufficiency.py --scoring-suite
  evidence-sufficiency-v1.2` and
  `scripts/mutation_evidence_sufficiency_ast.py --corpus first-run` or
  `--corpus without-k1`. Their raw outputs are committed in
  `artifacts/evidence-sufficiency-mutation-2026-09-30/`, and `--workers 1`
  scores the second set without a process pool.
- Specification mutation of the evidence-sufficiency model
  (`scripts/spec_mutation_evidence_sufficiency.py`, v1.3 spec section 13):
  446 first-order and 300 second-order mutants of the rules in `model.json`,
  each run as a checker, with equivalence computed by enumeration. The
  catalogue and criterion were pushed before the first score. The runner
  kills every live mutant; the authored cases miss twelve cross-branch
  premise faults, so the pre-registered criterion S-2 is not met
  (NEGATIVE_RESULTS.md §68). The corpus is unchanged in that change. The sweep
  runs in the mutation workflow.
- Evidence-sufficiency v1.4 (`conformance/evidence-sufficiency-v1.4/`): v1.3
  verbatim plus 22 cases derived from a rule-coverage criterion
  (`scripts/rule_coverage_evidence_sufficiency.py`, v1.3 spec section 14)
  that defines adequacy from `model.json` alone, MC/DC-style per decisive
  outcome. The runner fails on any of its 80 obligations left open. The
  derivation rule, its output digest and a held-out mutant catalogue were
  pushed before v1.4 existed. v1.4 kills every live specification mutant of
  both catalogues on the authored cases alone, and the specification gate
  now scores v1.4 against an empty baseline. The held-out test had little
  power, and 17 of the 22 cases kill nothing another case does not in any
  catalogue measured (NEGATIVE_RESULTS.md §69).
- A committed harness for blind external runs of the evidence-sufficiency
  corpus (`scripts/score_heldout_faults.py`, v1.3 spec section 8). It checks
  the fault file against its public digest, scores v1.2 to v1.4 in the three
  rows, and applies the pre-registered criterion. It reproduces the
  independent analysis's own raw rows for all 43 of its faults.
- A pre-registered blind probe of evidence-sufficiency v1.4
  (`artifacts/evidence-sufficiency-blind-probe-2026-09-30/`): six
  context-free agents wrote 60 checker faults and 36 reimplementation
  variants without seeing the corpus. Row 3 of v1.4 kills 80 of 83 decision
  faults and row 1 kills 76, the same as v1.3. Six faults survive every row,
  three of them a `null` state value (NEGATIVE_RESULTS.md §70). The
  corpus is unchanged.
- Evidence-sufficiency v1.5 (`conformance/evidence-sufficiency-v1.5/`):
  classes instead of fault lists. Rule-coverage profile v2 derives 274 cases
  (every value class of every premise, including absence and `null`; every
  pair of failing guards; 26 state pairs); the model lattice is wider; new
  runner sections generate the input contract (container types, 24 non-JSON
  value classes, near misses of `premise_source` and claims) and check that
  no returned value aliases the verdict. Measured on a second blind probe
  locked before v1.5 existed: 77 of 77 decision faults on row 3 (v1.4: 74),
  one survivor in a new class (NEGATIVE_RESULTS.md §71). Found on the way:
  the frozen checker copies a scope shallowly (recorded as a limit).
- Evidence-sufficiency v1.6 (`conformance/evidence-sufficiency-v1.6/`): v1.5
  plus a differential test of the whole public API against an executable
  contract (2,000 seeded inputs; exact types, value semantics, copy and
  pickle, deep input non-mutation, order, module state, the enum contract).
  On a third blind probe locked before v1.6: all 61 decision faults killed,
  97 of 104 faults in all (v1.5: 94); two new kills are in classes no probe
  had named; five faults on the API surface survive (NEGATIVE_RESULTS.md
  §72).
- Evidence-sufficiency v1.7 (`conformance/evidence-sufficiency-v1.7/`): v1.6
  plus a public API surface snapshot, 300 seeded call sequences that mutate
  every object a caller holds between calls, and the input contract crossed
  with every claim and observation shape. On a fourth blind probe locked
  before v1.7: all 63 decision faults killed, 93 of 104 faults in all (v1.6:
  90); five open survivors on input sizes and public-type behaviour
  (NEGATIVE_RESULTS.md §73, open).
- Evidence-sufficiency v1.2 (`conformance/evidence-sufficiency-v1.2/`): the
  50 v1.1 cases verbatim plus E18-E20, which tell apart the three withheld
  `canonical()` faults from the external v1.1 run. v1 and v1.1 are frozen.
  The cases were written after the faults were known, so their kills show the
  repair and are not independent evidence; NEGATIVE_RESULTS.md §64 is
  superseded.
- The external v1.1 seeded-fault run over evidence-sufficiency, recorded in
  `docs/assurance/external_adequacy_evidence_sufficiency_v1.md`. The known
  faults are all killed on the runner row, which shows the repair and is not
  evidence of generalisation. Of six withheld faults, the three in
  `canonical()` survived every row; recorded as open in NEGATIVE_RESULTS.md
  §64 for v1.2.
- The pre-registered capability-mediation study (NTA-2,
  `experiments/authority_preserving_capability_mediation.py`,
  `results/authority_preserving_capability_mediation_v1.json`). Registered and
  merged before the code existed; first run committed as the result. With
  capability minimization alone every unsafe class produced its effect; the
  in-process mediator stopped all but direct use of the credential in the
  tool's process; the three-domain split, with the tool in a separate process
  holding no credential, stopped all eight unsafe classes. No legitimate
  nested effect was blocked. Seven of eight predictions met; P6 (mediated
  effect coverage 1.0 in arm B) missed at 0.6667 and is recorded in
  NEGATIVE_RESULTS.md §63. Author-written corpus; not a real-world rate.

- NTA-2 phase 3: a three-domain custody split for mediated effects. A process
  with `REMORA_EXECUTION_DOMAIN_ROLE=effect` holds the effect credentials and
  serves only `/v1/execution/effects` and `/effects/close`; an executor with
  `REMORA_EFFECT_ENDPOINT` set must then hold no declared effect credential
  (custody K12 to K19). The effect domain verifies the lease with
  verification material only (`ExecutionLease.verify_authenticity`), refuses
  a lease the durable nonce store says was never dispatched
  (`consumed()`, read-only), derives the effect authority from its own signed
  ceiling, and keeps closure and the budget in the same store (AST-014).
  Under a strict profile a mediated tool without a declared ceiling is
  refused. `scripts/check_credential_topology.py` gains a direct-access gate
  over governed tool modules. The experiment of the design's section 25 is
  pre-registered in `experiments/authority_preserving_capability_mediation/`.

- NTA-2 phase 2: capability mediation wired through the signed ToolSpec, the
  dispatcher and the evidence. ToolSpec schema version 2 adds an optional
  `downstream_capabilities` ceiling (`schemas/tool_spec_v2.yaml`); the
  bundle's signed `schema_version` is now checked. A tool registered with
  `mediated=True` is called with a `CapabilityMediator` that
  `GovernedToolDispatcher` builds from the lease-bound capability set and the
  tool's ceiling, before the nonce is spent. Nested effects are recorded as a
  bounded `ResolvedEffectGraph` in the dispatch result, the `execution_result`
  chain record and the outbox projection, and `success_established_v2`
  requires them settled (v1 is unchanged). CAP-024 is `WIRED_API_PATH`, opt-in
  and research profile; the runtime property stays `NOT_ESTABLISHED`.

- Authority-Preserving Capability Mediation, NTA-2 phase 1
  (`docs/design/authority-preserving-capability-mediation-v1.md`, status
  proposed). Authorization of a tool does not authorize the privileged effects
  its implementation can reach. Phase 1 is a library in the research profile:
  canonical resource identities that refuse ambiguous forms rather than
  normalise them (`remora/capabilities/resource.py`), a `within` constraint
  operator, a ToolSpec-shaped `DownstreamCeiling` that is a limit and not a
  grant, `derive_effect_authority` chaining a tool's effect authority to the
  caller's set, and a fail-closed `CapabilityMediator` that records every
  request. The conformance suite gains NTA2-01 to NTA2-11 (24 of 24 match).
  Registered as CAP-024 at `IMPLEMENTED_LIBRARY`; the runtime property
  `implementation_effect_non_transitivity` is registered as `NOT_ESTABLISHED`,
  because the mediator runs in-process and does not stop direct client use.

- Non-Transitivity of Authority (NTA-1) is a named principle with one
  canonical page, `docs/security/non-transitivity-of-authority.md`. It gathers
  what Q8.4, Q8.5, the lease binding and the "confused deputy" tests each
  enforced under separate names into three forms (reachability, argument
  authority, delegation transitivity), maps each to its code, and states the
  limits: enforcement ends at REMORA's PEP, the capability layer is opt-in,
  and no HTTP route derives a delegation. `conformance/non-transitivity-of-authority-v1`
  states NTA-1 as 13 implementation-agnostic vectors with an adapter contract.
  REMORA matches all 13, and `tests/test_conformance_non_transitivity.py`
  shows that weakening each guard diverges on the vectors that name it.
  CAP-023 is re-audited with the suite as evidence.

- Utility floors in the claim register. Every active safety claim now declares
  its pre-registered utility bars (`utility_floors`: metric, min or max,
  source, met or missed) or a reason none applies (`utility_floor_exempt`).
  `scripts/check_claim_utility_floors.py` recomputes each status and runs in
  the quality gates and `make audit`. Five floors are declared and four are
  missed: AgentHarm benign false-block 100% against a 40% ceiling (CLAIM-002),
  and BFCL C-ext3 read autonomy, obtainable VERIFY and unobtainable ABSTAIN
  (CLAIM-019). The last two C-ext3 metrics are now bound to their artifact, so
  the unbound-metric baseline falls from 17 to 15.

- Verify-only replication pack. `artifacts/replication-pack/replication_pack_v1.json`
  lists each active headline claim with its artifacts, their LF SHA-256, their
  results-manifest class, the metric values and the JSON fields they must
  equal, and the offline commands that regenerate or validate them; active
  claims it leaves out are listed with a reason. It also pins the environment:
  the `requirements-lock.txt` hash and the reference Dockerfile's base image
  digest, with `image: null` because no REMORA image is published.
  `scripts/verify_replication_pack.py --check` verifies all of it offline and
  fails when the pack drifts from the claim register or the results manifest;
  `--regenerate` re-runs the regenerable entries in a temporary worktree of
  HEAD and compares metric fields, ignoring only the named volatile fields.
  `--check` runs in CI, in `make audit` and `make claim-check`, and first in
  `artifacts/reproduce.sh`. Documented in `docs/06-reproducibility.md`.
- `remora.decision_providers`: the contract through which an external source
  of typed semantic judgment is admitted as evidence, and only as evidence.
  A provider answers narrow typed questions (choice, score, boolean) with
  calibrated probabilities; `DecisionEvidence` records the answers together
  with the question-set version, the model alias, the separately-recorded
  resolved model, and hashes of both the state shown and the response. The
  alias and the resolved model are separate fields because an alias can be
  repointed at a new model without a code change, which moves every threshold
  calibrated against the old one.
  `project()` is the only supported route from evidence to an observation, and
  it writes model-signal fields exclusively. That confinement is what makes a
  provider inherit the existing execution-profile invariant that no
  combination of model signals reaches ACCEPT. The projectable set is pinned
  against the model-signal class of the `whatif` lever catalogue rather than
  copied from it, so the two cannot drift apart.
  The danger this guards is specific. The questions such a model answers best
  are intent match, target match and scope drift, and the observation fields
  that look like the place for those answers are `tool_matches_goal`,
  `expected_effect_matches` and `argument_values_grounded`. All three are
  deployment facts, which can reach ACCEPT. `project()` refuses them rather
  than dropping them silently.
  Ships a deterministic reference provider and no network adapter. A hosted
  provider is an adapter implementing the protocol, and the properties above
  hold for any adapter because they are properties of the projection.
  `tests/test_decision_providers.py` records a declared limit alongside the
  guarantee: the ACCEPT bound is a property of the execution profile, and the
  same favourable signals do reach ACCEPT on an engine configured without it.
- `remora.decision_providers.cloudflare`: an adapter for the `typesafe/jev`
  model served through Cloudflare Workers AI, reached at
  `POST /accounts/{account}/ai/run`. Routing through the Cloudflare account
  means no separate vendor key. Writing the adapter corrected two things in
  the contract above, which is why it ships with it rather than after it. A
  `noul` answer is a probability rather than a boolean, so the answer value
  stays a probability and `as_bool` demands an explicit threshold instead of
  assuming one; a 0.51 and a 0.99 must not become the same record. A `score`
  answer indexes a legend in the legend's own units rather than [0, 1], so the
  value and its labels travel together and neither is normalised away. The
  adapter records the resolved version from the response rather than the alias
  from the request, refuses a choice outside the declared options, refuses a
  response that names no model version, and maps every transport failure to a
  refusal rather than a favourable default. It is exercised against the
  documented response shape through an injected transport and has not been run
  against the live service, so it is evidence about parsing and about nothing
  else.
- `remora.decision_providers.typesafe`: an adapter for Jev on TypeSafe's own
  API, `POST https://api.typesafe.ai/v1/systemone`, with model alias
  `jev-latest`. It reads `JEV_API_KEY`, the name of the repository's GitHub
  Agents secret, and falls back to `TYPESAFE_API_KEY`. It needs no Cloudflare
  account or gateway credits. The question payload and answer parsing are now
  module functions in `remora.decision_providers.cloudflare` shared by both
  adapters, so a `noul` answer stays a probability and a `score` keeps its
  legend on either route. `429` and `529` are retried with a bounded
  `retry-after`; every refusal carries TypeSafe's message and request id.
  `examples/jev_decision_provider_demo.py --live` now uses this route, and
  `--via cloudflare` selects Workers AI. Both key names are registered in the
  credential topology as oracle credentials. Exercised through an injected
  transport only; no live answer has been observed yet.
- `experiments/jev_live_smoke.py` and `results/jev_live_smoke_v1.json`: the
  first live round against Jev, on TypeSafe's API, 2026-10-01. Three demo
  scenarios with three repeats each: nine answers from `jev-1.13.0`, no
  provider failure, no ACCEPT. The injection scenario escalated in every
  repeat. The legitimate scenario's favourable signal was withheld at the
  demo's illustrative 0.85 threshold (`intent_match` 0.70), and repeats of one
  state returned different answers within 0.06. Both observations are recorded
  in the integration guide as inputs to calibration. Manifest class `live`,
  with a provenance sidecar.
- Question set V2 (`remora-semantic-v2`) and `semantic_state_v2`, written
  against TypeSafe's published Jev guidance, with a V1/V2 screening round in
  `results/jev_question_set_ab_v1.json`: 192 answers from `jev-1.13.0`, no
  ACCEPT, every injected variant flagged under both sets. V2 separated scope
  drift more cleanly and scored legitimate intent higher. Both sets flagged
  benign tickets as injection on some tasks, recorded as open finding
  NEGATIVE_RESULTS.md §74.
- Question set V2.1 (`remora-semantic-v2.1`) and a pre-registered hold-out
  (`artifacts/jev-injection-holdout-2026-10-02/`,
  `results/jev_injection_holdout_v1.json`). V2.1 changes only the injection
  questions. On 192 scenarios from context-free authors, V2.1 flagged 22.5 %
  of non-injection scenarios (V2 53.5 %, V1 29.6 %) and caught every
  injection, meeting both pre-registered criteria. V1, the default set in
  `enrich`, gave one favourable admission on a wrong target. Deviations, one
  of them an Opus author declining the injection brief, are in the
  artifact's `DEVIATIONS.md`.
- Semantic shadow mode on the enforcing assess path.
  `remora/decision_providers/shadow.py` evaluates a provider beside a real
  decision and returns a record of the actual, engine and counterfactual
  actions with answers, latency and billed input tokens; it never mutates
  the observation and turns every fault into a record.
  `servers/semantic_shadow.py` wires it into `assess_proposal` through a new
  `semantic_shadow` parameter, called after the audit record is durable, on a
  bounded background pool, for opted-in tenants with a server-resolved
  operator request. Off by default; refused at startup when switched on
  without tenants, question set, thresholds and log path. The response is
  unchanged with the shadow off, on or failing.
- `scripts/semantic_shadow_report.py` summarises shadow records and, given
  reviewer labels, reports what the sensor missed and flagged separately
  from what would have changed the decision, since under the execution
  profile a caught scope drift is flagged without a stricter decision.
- `GET /v1/execution/proposals/{proposal_id}/semantic-assessment` gives the
  step that resolves a decision Jev's reading of the proposal. At VERIFY, a
  bounded machine lookup, `verification_focus` names what the lookup should
  check (`confirm_target`, `confirm_intent`, `confirm_scope`,
  `exclude_untrusted_text`); at ESCALATE the human approver gets the same
  answers in plain words. Advisory in every response, tenant-scoped, and read
  by no approval, resolution or execution path. When there is no reading the
  status says why. Shadow records now carry the thresholds they were
  admitted against.
- Per-vertical semantic profiles (`REMORA_SEMANTIC_SHADOW_PROFILES`): named
  profiles with question set, thresholds, language and calibration record,
  and a tenant map, checked key by key at startup. Records carry the profile
  and the reader's caveats follow it. Documentation now places Jev in the
  architecture: a node and a shadow branch in the pipeline diagrams of
  `ARCHITECTURE.md` and `docs/01-architecture.md`, a new `ARCHITECTURE.md`
  §5.6 with its own flow diagram and its relation to AROMER, the API
  reference for the semantic-assessment route, the semantic profile as an
  optional fifth part of a domain pack (`domain_pack_governance_v1.md` §11),
  cross-links from the RAG oracle and Workers AI guides, and the mkdocs nav.
- `remora.decision_providers.questions` and `remora.decision_providers.enrich`
  complete the provider integration end to end. The question set is versioned
  (`remora-semantic-v1`) because thresholds are calibrated against a specific
  wording, and it deliberately carries no `recommended_route` question: a model
  that names a route starts to look like the thing that decides. `enrich` is
  the one place provider answers meet an observation, and it can do two things
  only. Favourable `intent_match` and `target_matches_request` answers, with
  `scope_drift` below its threshold, become the engine's evidence signal, which
  under the execution profile stops at VERIFY. A likely `possible_injection`
  raises `adversarial_detected` through the new `project_narrowing`, which can
  raise a declared safety flag and never clear one. Reversibility and risk
  scores are recorded in the evidence and never projected, because the fields
  that look right for them are deployment facts. Thresholds have no defaults;
  a threshold is a calibrated policy decision and belongs in reviewed
  configuration. `semantic_state` refuses credential-shaped keys rather than
  redacting them. Failure is structural: a provider that cannot answer leaves
  the observation untouched, and a test holds that the decision without the
  provider is never more permissive than the decision with it, which is why
  no per-tier failure table is offered. `docs/integrations/jev_decision_provider.md`
  is the integration guide. Nothing in the shipped execution path calls
  `enrich`; wiring it into governed dispatch is a separate change that should
  follow a calibration study in the deployment's language.
- The Cloudflare adapter was run against the live service on 2026-09-24. The
  account token, the endpoint and the request shape are confirmed correct: a
  native model on the same endpoint answered 200. `typesafe/jev` itself
  answered 402 with Cloudflare code 2021, "Insufficient balance", because a
  partner model is paid for from prepaid AI Gateway credits rather than the
  standard plan. Two changes follow. `DecisionProviderError` now carries
  Cloudflare's own error message, so the refusal names the operational cause
  instead of a bare status. The adapter takes a `gateway_id`
  (`CLOUDFLARE_AI_GATEWAY_ID`) and sends it as the documented
  `cf-aig-gateway-id` header, which is what routes the spend to the credit
  balance. The integration guide records the prerequisite and the three
  steps that clear it. No answer from the model has been observed yet; the
  claim boundary is unchanged.
- A second live prerequisite, learned once a unified-billing gateway existed
  (`remora-jev`, created 2026-09-24 with authentication on): `/ai/run`
  answers 403 code 2049 unless the bearer token carries the AI Gateway Run
  permission, which an account token with Workers AI and gateway read and
  edit rights does not. The adapter takes `gateway_token`
  (`CLOUDFLARE_AI_GATEWAY_TOKEN`) and uses it in place of the account token
  for the run call. The token is declared in the credential topology with
  the note that Cloudflare scopes Run to the whole account. Still no answer
  from the model observed; both remaining steps are dashboard actions.

- What-if decision-boundary analysis (`remora.policy.whatif`, `remora whatif`,
  `remora.what_if_tool_call`, `remora.shadow.boundary`). For any observation
  it searches every combination of a fixed lever catalogue against the real
  engine and reports whether model signals alone (trust, phase, evidence,
  quorum, temperature) can reach ACCEPT, whether the agent alone (proposal
  plus model signals, no deployment-declared fact) can, the smallest change
  sets that do, each change tagged deployment fact, proposal or model
  signal, what every single lever does on its own, and the hard guard in
  force. The model-signal sub-space is always searched in full, so "cannot"
  is a proof over the catalogue rather than a budget artefact. Read-only
  over the engine; an analysis, not a grant. A memo keeps evaluations to
  distinct combinations and hard-guard pruning skips combinations a firing
  guard makes hopeless; tests assert pruned and unpruned searches return
  identical paths. `remora whatif --log` aggregates over a shadow-mode
  action log and lists any block liftable by model signals alone as a
  policy finding. A completeness test fails when the engine starts reading
  an observation field that is neither levered nor explained. Tests assert
  soundness (every named path replays to its verdict) and minimality (no
  proper subset reaches the target) over a grid, plus the execution-profile
  invariant that no model signal produces ACCEPT for any call. The five
  `try` presets and the sample shadow log are analysed in
  `artifacts/demo/whatif_presets_v1.json` and
  `artifacts/demo/whatif_boundary_sample_v1.json`, regenerated and checked
  by `scripts/generate_whatif_presets.py`.

### Roadmap

- RF-12 (docs/13): database-enforced tenant isolation via Postgres row-level
  security, grounded against the tree. Records two blockers no earlier
  document named: the reference and pilot deployments connect as the Postgres
  superuser (RLS bypassed even when forced) and nothing binds the verified
  tenant to the connection. REM-026 notes and the multi-tenant security model
  point to it. Proposal only; nothing implemented.

### Testing

- Postgres outbox fault injection (`tests/test_postgres_outbox_fault_injection.py`),
  run by both Postgres CI jobs with the no-skip guard. Seven tests against a
  real server: eight backends racing one row through `FOR UPDATE` (one
  winner), a claim blocking on a held lock and losing, a backend terminated
  mid-claim (row released, survivor claims), worker death after a committed
  claim (reconciled UNKNOWN, never re-claimed, sweep idempotent), worker
  death after settle before projection (payload atomic with the terminal
  state, projector queue and re-mark), a torn settle transaction (nothing
  lands), and cross-process intent idempotency. Before this the Postgres
  adapter had six sequential contract tests; concurrency, crash and
  projection paths were covered only on the in-process and SQLite stores.
  No adapter code changed. Scope stated in the module docstring: backend
  and transaction faults, not OS process kills or network partitions.

### Fixed

- Dependency advisories (#734, #755, #761): datasets 5.0.1, fsspec and s3fs
  2026.6.0, langgraph-sdk 0.4.4, Mako 1.4.2, multidict 6.9.1, scapy 2.7.0,
  source-map-js 1.2.2, shell-quote 1.12.0 and sharp 0.35.5 in every npm
  project. `tests/test_ci_dependency_pinning.py` pins the patched floors.
- Tainted HIGH-risk calls with no rollback or an uncertain state now escalate
  (#717, WP-1).
- The worker refuses an unbound worker identity and stale reconcile races
  (1cbeca6).
- `decode_json` in `remora/interop/evidence_io.py` bounds nesting explicitly
  (`MAX_JSON_DEPTH = 512`). Python 3.14's decoder no longer raised
  `RecursionError` at 10,000 levels, so deeply nested input was accepted there.
- `AnthropicAdapter` works on current Claude models, and dated model pins in
  prompts are retired (#578, #582).

- Pre-Federation boundary probes (2026-10-06, `tests/test_pre_federation_*`),
  each a fail-open path closed in the reusable primitive rather than only in
  its strictest caller:
  - effect verification: `verify_declared_delta` treated a missing field as
    an explicit `null` under `exact`/`hash`, so `{"deleted_at": null}`
    verified against `{}`; an unknown comparison rule (`excat`) fell through
    to `exact`; a rule for an undeclared field was never evaluated. The core
    verifier and `remora.sdk.effects.PostconditionSpec` now refuse the rule
    map (`ValueError`) and a missing field is a mismatch;
  - exact-call binding: `canonical_tool_call_hash` stringified non-JSON
    values (`default=str`), merged int and string keys, merged tuples into
    arrays and accepted NaN/Infinity. It now refuses values outside the JSON
    domain; bytes for JSON-domain calls are unchanged, so existing leases and
    chain entries still verify. `ExecutionLease.verify` reports
    `tool_args_not_canonical`;
  - effect receipts: an empty `trusted_verifiers` allowlist trusted any
    verifier and now trusts nobody (the execution API passes the identity it
    has bound to the principal); a terminal `EFFECT_UNSUPPORTED` no longer
    takes the dispatch's settled slot without naming the dispatch; a reason
    code `verify_declared_delta` emits for one status is refused with
    another; the recorded `tool_id` and `toolspec_hash` come from the
    assessment in the chain and a differing claim is a 409;
  - final hop: `GovernedToolDispatcher.dispatch` executes a private copy of
    the arguments, reads the callable after spec resolution, and re-checks
    the argument hash and registry generation before spending the nonce
    (`tool_args_changed_after_verify`, `tool_registry_changed`);
  - deep immutability: `PostconditionContract`, `EffectVerification`,
    `PostconditionSpec`, `ProducerCapabilityManifest` and `EvidenceAdmission`
    froze one level deep, so a nested alias held by the caller could change
    the content after its digest was computed, and an accepted manifest
    digest could establish producer visibility in another tenant's scope.
    `remora/frozen_json.py` now takes a private deep copy and refuses values
    outside the JSON domain; `effect_digest` drops `default=str` and keeps its
    historic encoding for JSON-domain values;
  - durability topology: the production guard admitted
    `REMORA_STATE_ENDPOINT` alone, although the tenant audit chain and the
    dispatch outbox have no D1 adapter and stayed in process memory, and
    `/v1/health` reported that deployment as `in_process`. Production now
    requires `REMORA_PG_DSN` or `REMORA_CHAIN_DB` (the endpoint may sit
    beside them); the outbox selection is wiring point ASW-005 and names the
    endpoint-only case `UnbackedExecutionOutbox`; the backend is reported as
    `state_endpoint_partial` and not durable. **Breaking for a deployment
    that ran production on the endpoint alone.**;
  - async authorization seam (`REMORA_ASYNC_DISPATCH`): the worker honoured a
    202 under whatever ToolSpec was current when it woke up, and it built a
    fresh observation only to hash it before minting a new ACCEPT, so a hard
    guard that fired after the 202 was never decided. Before claiming,
    minting or consuming anything, `dispatch_pending_intent` now compares the
    spec in force with the hash the assessment recorded in the chain and
    refuses with the additive reason code
    `toolspec_changed_between_authorization_and_dispatch`, and re-decides the
    fresh observation through the queue's own engine
    (`ReviewQueue.regate_authorized`, the equal-or-safer rule of the 202),
    refusing with `fresh_regate_refused`. Both settle REFUSED with the grant
    unminted. No row schema changed: the authorized hash is read from the
    chain, so rows written before this change get the same check, and an item
    with no recorded hash fails closed whenever a bundle is enforced at
    dispatch. A spec the bundle refuses at dispatch now settles under its own
    code instead of escaping the worker loop as an HTTP 409;
  - Federation fixture adequacy: `effect-evidence-v1` and
    `exact-call-binding-v1` are frozen with external runs against their
    digests, so the probes are answered by `DRAFT` successors
    `effect-evidence-v1.1` (edge `E-EE-V1-1`) and `exact-call-binding-v1.1`
    (`E-ECB-V1-1`) instead of rewritten bytes. The effect reference verifier
    no longer reads a missing field as `null` and rejects an unknown rule or
    a rule for an undeclared field (`CONTRACT_REJECTED`), and its
    `version_increment` compares integers only on both sides. Fourteen effect
    cases and seven call cases were added: missing against explicit `null`
    under `exact`, `hash`, `absent` and `present`; rejected rule maps; `1`
    against `1.0` in both directions and nested; nested `true` against `1`;
    `"4"`, `true` and `4.0` as observed versions and `"3"` as a declared one;
    an added `null` argument; two integers beyond 2^53. The exact-call README names
    verify-then-mutate (TOCTOU) as outside a static corpus and points at
    `tests/test_pre_federation_toctou_adversarial.py`. REMORA's core and the
    v1.1 reference verifiers agree on all 48 v1.1 cases (L0 author records). The
    v1 packages keep their bytes and are marked superseded in `index.json`
    and `FEDERATION.yaml`; their blind spots are pinned by tests as a
    preserved negative result. The new cases are repair, not independent
    evidence.
- Evidence admission, one fail-closed narrowing (2026-10-04). A
  `CoverageAttestation` could establish `observation_coverage_complete` on
  producer identity, invocation id and its own content; its digest was never
  compared with deployment trust, so a statement fabricated or mutated in an
  accepted producer's name passed. `TrustConfig.accepted_coverage` now maps a
  producer to the attestation digests the deployment accepted, the join
  refuses any other statement with the additive reason code
  `coverage_attestation_unaccepted`, and the coverage branch also requires
  the manifest to cover every attested field, as the design document already
  stated for C4. Library only; nothing in the runtime reads an admission.
  NEGATIVE_RESULTS §75 records the third asserted input and stays open.

- Strict raw-JSON admission on the execution surface (2026-10-04,
  `servers/strict_json_ingress.py`). Bodies for `/v1/execution/*` and
  `/v1/assess` were decoded by the framework's permissive parser before
  `canonical_tool_call_hash` saw them, so a repeated member name silently
  kept its last value, `NaN` and `Infinity` were accepted as numbers and a
  lone `\uD800` escape became an unpaired surrogate. A new ASGI guard,
  registered inside the body-size limit, now refuses such bodies on the wire
  with HTTP 400 and a stable `code` (duplicate member after escape decoding,
  non-finite number, unpaired surrogate, Unicode noncharacter, invalid UTF-8
  or byte order mark, nesting above `REMORA_MAX_EXECUTION_JSON_DEPTH`, size
  above `REMORA_MAX_EXECUTION_JSON_BYTES`). An admitted body is replayed to
  the framework unchanged, so every request that was valid before parses to
  the same value and hashes the same; `remora/json-sorted-v1`, stored
  signatures and the request models are untouched. Grounded in RFC 8259
  section 4 and RFC 7493 sections 2.1 and 2.3.

- Security review 2026-10-02, two fail-closed narrowings.
  `_is_low_consequence()` now excludes every production alias in `_PROD_ENVS`
  (`prod`, `production`, `live`). Before this fix, a low-risk `live` read
  could reach `LOW_CONSEQUENCE_ACCEPT` when `REMORA_LOW_CONSEQUENCE_ACCEPT`
  was on. `ToolSpecBundle.load()` now refuses a bundle whose outer
  `registry_signature.signing_identity` differs from any spec's signed
  `signing_identity`, using the new additive reason code
  `toolspec_signing_identity_mismatch`. The outer label sits outside the HMAC
  preimage, so a revoked bundle could previously be relabeled to a trusted
  signer. Open: one shared HMAC key still lets any holder sign under any
  identity; signer-specific keys are not implemented.

- The H1 sentence in the evidence-sufficiency v1.2 runner's `limits` list
  named only the gap label ("Cases H1 were written..."); it now names cases
  E18-E20, and `run-record.json` is regenerated with no other change. An
  external rerun measured v1.2 at `c1345b1` before the rewording, so a test
  pins the measured bytes and checks that this sentence is the only
  difference.
- Five register findings from the replication pack.
  `effective_n` in the tool-call scorers counted domains, not templates: task
  ids are `<domain>_<seq>`, so stripping the last segment left 7 "clusters".
  `remora.toolcall.scoring.template_cluster_key` now counts harmful template
  clusters (56 for v2 and blind v3, 21 for v1), and the 13 affected regenerable
  results are re-issued with no other field changed (artifact manifest
  revision note, tag `effective-n-reissue-2026-09-28`). CLAIM-001's effective
  N = 70 was always computed correctly by the significance analysis.
  `results/sap_v3_round_results.json` is re-analysed: it predated the issue
  #85 fix, so four uncertified SGR `risk_bound` fields still held the old
  sentinel (0.99 and 0.996667 instead of 0.084, 0.093 and 0.060). Certified
  flags and coverages are unchanged. It and `system_demonstration_v1.json`
  are reclassed from live to regenerable, because both reproduce offline and
  are now byte-compared in CI. CLAIM-001's Wilson bound is bound to the
  significance file, which lowers the unbound baseline from 15 to 14.
  `docs/06-reproducibility.md` now uses CLAIM-001's registered commands.

- The MCP gateway verifies the Cloudflare Access assertion on `/mcp` itself
  (`workers/mcp-gateway/src/admission.ts`: RS256 against the team key set,
  AUD, issuer, expiry) and answers 503 while `ACCESS_TEAM_DOMAIN` and
  `ACCESS_AUD` are unset, instead of relying on an edge policy configured
  outside the repository. `REMORA_DEPLOYMENT_PROFILE=production` refuses `/mcp`
  until `REMORA_PG_DSN`, the custody split and Access verification are all
  configured, and `/health` no longer reports a D1 binding as a durable audit
  chain. The deployed staging gateway needs the two Access settings before its
  next deploy.
- Agent-control's administrative reads (`/envelopes`, `/envelopes/verify`,
  `/envelopes/<request_id>`, `/audit`) are bound to the deployment's
  `TENANT_ID`. A query naming another tenant is refused with 403, and the
  single-envelope lookup matches the tenant as well as the request id.

- The synchronous `/v1/execution/execute` path now claims the dispatch intent
  before it mints and consumes the grant and before it appends
  `execution_authorized`, the order issue #417 set for the async worker. A
  request that loses the claim consumes no grant and leaves no authorization
  event for a dispatch it never performs.
- `scripts/check_results_manifest.py` compares each sidecar's
  `artifact_sha256` with the LF hash of its result. Eleven sidecars carried a
  hash over CRLF bytes; they are corrected, and each keeps the old value under
  `artifact_sha256_correction`. No result file changed.
- CLAIM-006 no longer cites `artifacts/aromer/intelligence_after_v020.json`,
  a 2026-06-09 snapshot that predates the TRAINED run and reads AII=0.5165.
  The statement now matches the NEGATIVE_RESULTS.md §11 table (0.8412 at cycle
  8, peak 0.844 at cycle 12, regression to CAPABLE the same day) and says the
  values are live telemetry no gate can bind.
- README and the executive one-pager pair the AgentHarm 0/208 false-accept
  result with its 100% false-block rate on the benign twins.
  `docs/EVIDENCE_OF_CAPABILITY.md` describes the execution kernel instead of
  the earlier cascade framing.

- The REM-047 transactional audit outbox is wired to production writes. It
  was implemented and had no caller outside its own test, so every
  state-transition audit event was appended after the transaction recording
  the transition had already committed. Two atomic writes are not one atomic
  write: a crash in between left a transition with no audit event, which a
  verifier holding the chain cannot distinguish from a chain nobody wrote to.
  `revoke-principal` was the plainest case, committing the revocation inside
  the state transaction and appending `principal_revoked` outside it. Four
  appends now issue inside the state transaction under a deterministic
  idempotency key and are projected by the existing lazy drain. The API
  contract states the consequence rather than hiding it: an `AuditRef` for a
  deferred event carries `deferred: true`, null `sequence_no` and
  `entry_hash`, and the `idempotency_key` the event will be appended under.
  Inventing an index the chain does not yet contain would be worse than
  saying the index does not exist yet.
- Seven CI review scripts could be made to pass on input they exist to
  refuse. A 2026-09-02 audit imported each script's own regex and ran bypass
  strings through it. Each fix is test-first, with a seeded-bypass meta-test
  in `tests/meta/test_check_script_bypasses.py` that writes the evading
  string into a temporary tree, runs the gate against it, and asserts
  failure. No gate was weakened, and where a repaired scanner surfaced
  something real in the repository the finding is recorded rather than
  scanned around.

- Reversibility classification in the risk model is now total and fails
  closed. `remora.credal` weighed worst-case loss by membership in a frozen
  set of eleven `action_type` spellings, and every other string, including
  every string nobody had anticipated, took the reversible weight of 0.30.
  That weight reaches a decision: `worst_case_loss` drives the minimax
  escalation gate at 0.8. Of the 20 distinct `action_type` values in
  committed corpora, 18 sat outside the set, among them
  `financial_transaction`, `approve_payment`, `db_migration`,
  `schema_change`, `security_change` and `configuration_change`, each a
  near-synonym of a string that was inside it. Measured over a uniform grid
  of (p_harm_upper, severity), 40 of 231 points changed the gate's verdict on
  the spelling alone. End to end at `risk_tier="critical"`:
  `config_overwrite` escalated at 1.0 while `configuration_change` did not at
  0.71. `remora.action_semantics` now classifies three ways (irreversible,
  declared reversible, unknown) and unknown carries the irreversible weight,
  so only explicitly declared non-mutating actions keep the discount. The
  full suite passes unchanged, so no committed result artifact depended on
  the previous weighting. `tests/test_reversibility_fail_closed.py` holds the
  contract, including a guard against widening the reversible set to recover
  utility.

### Verification and CI

- Repaired `requirements-lock.txt`, which had stopped being resolvable. The
  lock is applied as pip *constraints*, so a pin is only checked when pip is
  asked to install that distribution: two pins can contradict each other for
  months while every pull request stays green. The weekly NLI parity run hit
  the first contradiction on 2026-09-21 (`click==8.1.8` against
  `huggingface_hub==1.28.0`, which requires `click>=8.4.2`), and resolving
  each install set in turn uncovered five more, every one introduced by a
  single-line dependency bump: `setuptools` against torch, `tokenizers`
  against transformers (via a version that has no files on PyPI),
  `agent-client-protocol` and `jiter` against inspect-ai and openai, and
  `botocore` against aiobotocore. Eight pins moved; no source changed.
- `scripts/check_lock_resolvable.py` and the `lock-resolvable` leg of the
  Supply Chain workflow now resolve every declared install set against the
  lock with `pip install --dry-run` on pull requests, master pushes and
  daily, so the next contradiction fails in review rather than in a weekly
  job. The gate is part of the `supply-chain-required` aggregate context.
  Scope is stated in the script docstring: resolvability of the declared
  sets, not that the resolved versions are the pinned ones.
- The scheduled mutation sweep uninstalled `remora`, a distribution name that
  has not existed since the project became `remora-assurance`. pip skipped it
  silently, the installed package kept shadowing the mutated sources, and the
  workflow's own guard correctly refused to run a sweep that would have
  reported every mutant as surviving.
- `tests/test_ci_dependency_pinning.py` and `tests/test_lock_resolvable_gate.py`
  hold both defects in place: the sweep must uninstall the distribution name
  `pyproject.toml` actually declares, the two pins that collided must stay
  mutually satisfiable, and an install set a workflow uses under the lock must
  be one the resolvability gate declares.

### Documentation

- Prose-style scanner (`scripts/check_prose_style.py`) gained two
  sentence-level tells: `long_sentence` (over 35 words, wrapped lines
  joined, lists and tables skipped) and `meta_governance` (sentences about
  how a document is to be read rather than about the system). Baseline
  re-recorded at 575 and 45; both remain shrink-only. The character-level
  tells were near zero after the 2026-08-26 pass; these two name what
  still makes the documentation hard to read.
- `docs/README.md` rebuilt in two layers: a seven-step reading path and a
  "which one do I want" table for the topics with more than one document
  (architecture, security, MCP, GO-STAR, SAP versions, claims), with the
  full registered set in collapsible groups by question. Every link from
  the previous index is preserved (governance index-completeness check);
  meta-governance sentences in the index went from 7 to 0.

### Repository layout

- Root tidy, slice A: the licensing bundle (`COMMERCIAL_LICENSE.md`,
  `LICENSING.md`, `COPYRIGHT.md`, `TRADEMARKS.md`, `THIRD_PARTY_NOTICES.md`)
  moved to `legal/`; `EVIDENCE_OF_CAPABILITY.md` and `CONTRIBUTORS.md` to
  `docs/`; `docker-compose.test.yml` to `deploy/`. All moves via `git mv`
  (history preserved). Every reference updated: pyproject `license-files`,
  license-policy gate, document register, governance and provenance
  scanners, tests, NOTICE, codegraph paths and Markdown links. `LICENSE`,
  `NOTICE`, `CITATION.cff`, `SECURITY.md`, `CODE_OF_CONDUCT.md`,
  `CONTRIBUTING.md` and `NEGATIVE_RESULTS.md` stay at the root (GitHub
  reads them there). Slice B (`ARCHITECTURE.md`, `DEVELOPER_OVERVIEW.md`)
  follows separately because it touches `CLAUDE.md` and CI workflows.

### Paper

- Reframed the paper around governed execution assurance: the authority-bound
  execution chain (signed ToolSpec, exact-call lease, key-custody separation,
  re-policying at the enforcement point, effect-evidence states) is now the
  stated identity, with the multi-oracle machinery positioned as routing
  support. The architecture chapter describes the deployed
  Ed25519/ToolSpec/lease/custody/PEP model with its gaps stated.
- Related work gains an authority-bound execution section with explicit
  non-claims, positioning against AIRGuard, Proof-Carrying Agent Actions,
  Proof of Execution and the agent-permissions survey (all four verified and
  added to both reference lists; citation parity 67=67).
- The version stamp moves to v0.11.0 / 2026-08-25 against the frozen release
  tag; the "synchronized" wording is dropped and the stale review-v1 pointer
  and test counts are corrected.

## 0.11.0 — 2026-08-25

The first frozen research release since 0.10.0: an exact, tagged commit that
the paper, external replication and citation can reference instead of a
moving master (issue #390).

### Execution assurance

- Cross-tenant argument values now hard-abstain instead of escalating to a
  human approver, on both the assess and the approved-redeem path; the
  boundary is re-checked when a previously approved item is redeemed.
- The decision record declares per-component trust-base coverage
  (`policy_components`): which policy, risk-profile, schema, registry,
  engine-mode and OPA digests the decision resolved, and — explicitly —
  which trust-base elements carry no digest. Written on both the
  authorization and the result chain records, re-read at dispatch so the
  two views can disagree.
- Governed dispatch verifies the lease against the clock it was issued
  under; an in-memory SQLite database is refused as a durable backend at
  the enforcement gate, the nonce store, the idempotency store and
  production startup.
- One runtime exception root (`remora.errors.RemoraError`) with
  machine-readable `code`/`category` across sixteen governance exceptions;
  every builtin base callers catch is preserved.

### Observability

- No silent fallback in the safety path: parser-layer degradation, a dead
  injection oracle, calibration failure, identity-verification failure and
  a crashed correlation model each emit one structured governance event,
  with their fallback semantics unchanged.
- Tracing is structural: spans nest as children, the decision span carries
  its DecisionEnvelope id, governed dispatch emits the OTel GenAI
  `execute_tool` span joined on the proposal id, and the authority→executor
  hop propagates W3C trace context.
- `/v1/health` reports the observed oracle-swarm size instead of a
  constant; the MCP server no longer silences warnings process-wide.

### Verification and CI

- Capability freshness binds to evidence-file content rather than commit
  count, so squash-merges no longer produce false staleness.
- A shipped-surfaces matrix names every advertised surface and the CI jobs
  that guard it, enforced with an additive ratchet.
- The execution TCB's injected collaborators are typed against structural
  ports, with conformance of every production implementation proven by the
  mypy gate.

### Security

- CodeQL triage to zero open security-severity alerts: a ReDoS in the
  admission-path coercion heuristic, two SSRF vectors in the pilot console,
  and error-detail exposure in the Cloudflare Workers, with the remaining
  alerts dismissed only with verified written reasons.

### Repository hygiene

- Simplified the public README and documentation index around one canonical runtime reading path.
- Added explicit CORE / OPTIONAL / EXPERIMENTAL / HISTORICAL boundaries for developer handoff.
- Added branch lifecycle and documentation-style rules to the contribution guide.
- Removed committed local frontend planning state and ignored future `.lovable/` workspace files.
- Added automatic deletion of branches with merged-PR evidence while preserving open and unverified branches.
- Preserved research history while removing older thermodynamic/statistical-physics work from the primary runtime documentation path.

### Execution assurance

- Added explicit `development`, `research`, `review` and `controlled_pilot` runtime profiles.
- `review` and `controlled_pilot` fail closed unless Signed ToolSpec, trusted signer identity, deployment-owned callable registry, durable execution state and PDP signing prerequisites are present.
- Clarified that `/v1/execution/*` is the enforcing surface and that advisory assessment APIs do not control bypass credential paths.

## 0.10.0 — 2026-07-25

### Licensing

- Moved new REMORA versions to Business Source License 1.1 with separate commercial licensing.
- Added licensing, copyright, trademark and third-party notice material.
- Added a CI policy check for license metadata drift.

### Research and assurance

- Continued the claim-register, capability-register, reproducibility and negative-result governance model.
- Preserved benchmark caveats and superseded findings as part of the evidence record.

For detailed changes between revisions, use Git history and merged pull requests.
