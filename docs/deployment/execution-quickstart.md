# Execution-path deployment quickstart

The shortest path from a clean machine to a governed `assess`, `approve`,
`execute`, `dispatch` round with a durable, verifiable audit trail. Everything
here is the enforcing path (`/v1/execution/*` + `GovernedToolDispatcher` under
an `ExecutionLease`), not the advisory library call.

For a new developer, external reviewer or pilot partner, **use the strict
runtime profile below**. It deliberately refuses the weaker registry-only path
so a handoff cannot accidentally demonstrate a configuration that would never
be acceptable for a controlled deployment.

**Read this first: what this deployment is and is not.** REMORA governs the
tools *you register with it*. The PEP is not unbypassable until the dispatcher
fronts the real credentials for those tools: an application that keeps a
second, ungoverned path to the same side effects has opted out of enforcement.
Status per capability is recorded in
[`../assurance/capability_register_v1.yaml`](../assurance/capability_register_v1.yaml).

## 1. Install

```bash
# From a clone (what every other document in this repo assumes):
python -m pip install -e ".[api,postgres]"

# Or build a wheel first and install that:
python -m build            # writes dist/remora_assurance-<version>-py3-none-any.whl
python -m pip install "dist/remora_assurance-<version>-py3-none-any.whl[api,postgres]"
```

The package is not published to PyPI: REMORA is source-available under
BUSL-1.1, so install from a clone or from a wheel you built.

The wheel ships `remora/`, `servers/` and `schemas/`. `api` pulls FastAPI and
uvicorn; `postgres` pulls the drivers used by durable multi-worker paths.

For a source checkout:

```bash
python -m pip install -e '.[dev,api,postgres]'
```

## 2. Select the handoff profile first

For technical review:

```bash
export REMORA_RUNTIME_PROFILE=review
export REMORA_ENABLED_SURFACES=execution
```

For a bounded pilot:

```bash
export REMORA_RUNTIME_PROFILE=controlled_pilot
export REMORA_ENV=production
export REMORA_ENABLED_SURFACES=execution
```

The profiles mean:

| Profile | Signed ToolSpec | Durable execution state | Intended use |
|---|---:|---:|---|
| `development` | optional | optional | local development/tests |
| `research` | optional | optional | benchmarks/shadow research |
| `review` | **required** | **required** | external developer/reviewer handoff |
| `controlled_pilot` | **required** | **required** | bounded pilot; also requires `REMORA_ENV=production` |

An unset `REMORA_RUNTIME_PROFILE` remains `research` for backward compatibility.
Nothing is silently promoted into a stronger trust contract.

### Optional authoritative execution context

Set `REMORA_REQUIRE_EXECUTION_CONTEXT=1` and
`REMORA_EXECUTION_CONTEXT_MODULE=my_app.execution_identity` to require the
execution-context binding on assessment, review, ACCEPT redemption and
dispatch. Existing profiles do not enable it automatically.

The module exports `execution_context_provider`, implementing
`ExecutionContextProvider` from
[`remora/governance/execution_identity.py`](../../remora/governance/execution_identity.py):

| Method | Deployment responsibility |
|---|---|
| `capture(proposal_id, tenant, principal, tool_call_hash)` (keyword arguments) | Return an immutable `ExecutionContextV1` from trusted session, inference-gateway and deployment records. Its subject must match the authenticated principal, and its proposal, tenant and call must match the arguments. |
| `current_build_provenance_digest()` | Return the executor's current build-provenance SHA-256 digest from deployment-owned state. |
| `data_scope_valid(context)` | Return exactly `True` only while the recorded classification and declared access scope remain valid under deployment policy. |

Provider failures must raise `ExecutionContextRefused` with a bounded reason;
they must not return guessed values. Capture requires a deployment-declared
runtime hash, a build-provenance digest and named authorities with evidence
references for subject, initiating model, runtime and data scope. V1 accepts
no arbitrary extensions, floats or free-form metadata maps. Digest values are
lowercase SHA-256 hex; authority references are identifiers, not evidence
validated independently by REMORA.

The model authority's evidence reference must identify the exact initiating
inference event. A current model configuration or an ambiguous match between
identical calls is insufficient; the provider must refuse capture when it
cannot establish that lineage.

Capture happens before assessment. The context digest enters the observation,
the grant's call/context/proposal binding and authorization-context hash, and
the signed lease. Review and workers read the original canonical context from
the tenant chain; they never recapture it. The executor checks its own cached
startup runtime identity, current build provenance and classification validity
before consuming the lease nonce. It does not compare the initiating model to
a currently active model.

In a custody split, configure the provider on both domains. The authority
captures the intended executor runtime identity; the executor supplies its own
build and data-scope checks. The remote hop carries the historical context,
whose digest and lineage must match the signed lease. Runtime declarations
remain deployment assertions, not hardware attestation.

The tenant chain retains canonical context bytes and their digest on the
assessment. Execution results retain the context hash, execution ID (the
single-use grant JTI) and dispatch-check evidence. Durable outbox settlement
preserves these fields for crash recovery. Persistence across restart requires
the durable chain configuration described below; an in-memory development
chain is not durable evidence.

Effect receipts for a context-bound dispatch must carry its `execution_id`
and `execution_context_hash`. SDK consumers pass the latter to `verify_effect`
and use the recorded execution ID, rather than a locally invented ID.
Evidence export projects the historical context without consulting today's
provider or configuration. This path implements no TRACE exporter or TRACE
signing identity.

`execution_context_authoritative_binding` remains `NOT_ESTABLISHED` pending
deployment evidence for source authority and the end-to-end property. Neither
`runtime_capability_surface_completeness` nor
`implementation_effect_non_transitivity` is upgraded. Data scope covers
`proposal_input` and/or `declared_tool_access`; it does not classify unknown
downstream data.

## 3. Configure the strict execution path

For `review` and `controlled_pilot`, the execution path refuses to resolve tool
metadata unless these trust prerequisites are present:

| Variable | Purpose | Strict profile |
|---|---|---:|
| `REMORA_TOOLSPEC_BUNDLE` | Signed authority for callable identity, schema, risk/action metadata, target policy, credential scope and idempotency contract | **required** |
| `REMORA_TOOLSPEC_VERIFY_KEYS` | Ed25519 public keys trusted to sign the bundle. The runtime can verify with them and author nothing; each signer is named by its derived key id | **required** |
| `REMORA_TOOLSPEC_PINNED_DIGEST` | The one bundle this deployment accepts. A signature proves who signed, the pin proves which bundle is current | **required** |
| `REMORA_TOOLSPEC_SIGNING_KEY` | v1 HMAC model, outside strict profiles only. A strict runtime that holds it is refused at startup in every role, because an HMAC verifier can author bundles | **refused** |
| `REMORA_TOOL_REGISTRY_MODULE` | Deployment-owned callable registry; callers cannot inject tools | **required** |
| `REMORA_BINDING_POLICY` | BindingPolicy for the v2 contract (a bare `review`/`controlled_pilot` is v2): every binding REQUIRED, NOT_APPLICABLE or UNVERIFIABLE, each REQUIRED comparator present at startup ([design](../design/binding-policy-v1.md)) | **required (v2)** |
| `REMORA_EFFECT_REGISTRY_MODULE` | Closed effect registry (`build_resolver()`); required when `resolved_effect` is REQUIRED, and a missing one is never NOT_APPLICABLE | **required (v2)** |
| `REMORA_PG_DSN` or `REMORA_CHAIN_DB` | Durable execution state: tenant chain, review state and one-time-grant ledger | **required** |
| `REMORA_AUDIT_ANCHOR_PATH` and `REMORA_AUDIT_ANCHOR_KEY` | Signed head anchor for the tenant chain, written after every commit and checked by `/audit/verify` (`integrity_scope: EXTERNALLY_ANCHORED`). Without it, someone who can rewrite the chain store, head included, leaves a chain that verifies. Put the path on append-only storage the chain's writer cannot rewrite; the key needs at least 32 bytes. A path without a key is refused at startup. On an existing chain, record a first anchor with `anchor_head(tenant)`; it covers history as found ([SDD §8](../design/aacp-audit-integrity-remediation-sdd-v1.md)) | optional |
| `REMORA_PDP_SIGNING_KEY` | Signs the short-lived PDP → PEP grant | **required** |
| `REMORA_ENVELOPE_SIGNING_KEY` | Signs each envelope's audit hash; without it every audit record is written with `signature: null` and the chain is tamper-evident in name only | **required** |
| `REMORA_EXECUTION_DOMAIN_ROLE` | `authority` or `executor`: which half of the custody split this process is (property E). An unset role is refused, because one process being both halves is what the split removes | **required** |
| `REMORA_EXECUTION_ISOLATION` | How the process holding the effect credentials is isolated from agent code: `os_user` (checked against `REMORA_AGENT_OS_UIDS`, the agent's uid list; not root), `container` or `host` (declared), or `same_user` (no custody claim; `review` only). Another process of the same OS user reads this process's environment, credential included ([SDD §10](../design/aacp-audit-integrity-remediation-sdd-v1.md)) | **required** on the credential holder |
| `REMORA_EFFECT_CREDENTIAL_ENV_NAMES` | Comma-separated names of the environment variables that hold downstream effect credentials. The authority domain must not hold them; the executor must. Empty is refused as vacuous | **required** |
| `REMORA_SEMANTIC_BUNDLE_MODULE` | Module exposing `resolve_intent` (or `resolve_intent_detailed`). Strict profiles require a resolver (property D): without one every call would hard-abstain, so startup refuses instead | **required** |

Fastest path to a configuration that satisfies all of the above:

```bash
remora init-review          # writes .remora/ with keys, bundle, registry, intents
set -a; . .remora/authority.env; set +a
remora doctor               # every strict prerequisite, named, before serve
```

Hand-written equivalent:

```bash
export REMORA_RUNTIME_PROFILE=review
export REMORA_ENABLED_SURFACES=execution

export REMORA_TOOLSPEC_BUNDLE=/run/remora/toolspec-bundle.json
# Both printed by the offline signer, which keeps the seed:
#   python -m remora.toolcall.toolspec_sign --seed-file signer.seed \
#       --bundle unsigned.json --out /run/remora/toolspec-bundle.json
export REMORA_TOOLSPEC_VERIFY_KEYS='<ed25519 public key, hex>'
export REMORA_TOOLSPEC_PINNED_DIGEST='<bundle digest>'
export REMORA_TOOL_REGISTRY_MODULE=my_app.remora_registry
export REMORA_PDP_SIGNING_KEY='replace-me-too'
export REMORA_ENVELOPE_SIGNING_KEY='replace-me-as-well'
export REMORA_LEASE_SIGNING_KEY='replace-me-three'

# Custody split (property E) and intent provenance (property D). The
# authority process holds no effect credential; run a second process with
# REMORA_EXECUTION_DOMAIN_ROLE=executor that holds ACME_SMTP_PASSWORD and
# REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC instead of the signing keys.
export REMORA_EXECUTION_DOMAIN_ROLE=authority
export REMORA_EFFECT_CREDENTIAL_ENV_NAMES=ACME_SMTP_PASSWORD
export REMORA_SEMANTIC_BUNDLE_MODULE=my_app.remora_semantic_bundle

# Multi-worker / partner-shaped review:
export REMORA_PG_DSN='postgresql://remora:...@postgres/remora'

# Or, for a single-node technical review:
# export REMORA_CHAIN_DB=/var/lib/remora/execution.db
```

Production refuses a symmetric signing key shorter than 32 bytes or shaped
like a placeholder (`replace-me`, `change-me`, `example`, and so on). Generate
each key with `python -c "import secrets; print(secrets.token_hex(32))"`.

`/v1/execution/dispatch-leased` is served only by the executor process, and
only to the `dispatch` capability. In the executor's `REMORA_API_TOKENS`, give
the authority's `REMORA_EXECUTION_TOKEN` the role `dispatch_hop`, which holds
nothing else. No agent-facing role, and not `admin`, can present a lease
(RMR-SEC-0001). Every lease the executor admits is recorded in its tenant
chain before the tool runs. A lease that names no proposal or grant is
refused.

Key generation:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

### Production server prerequisites

`REMORA_ENV=production` additionally requires the API/auth and control-plane
settings enforced by `servers/api.py`, including tenant-aware tokens and a
durable DecisionEnvelope store.

If **only** `REMORA_ENABLED_SURFACES=execution` is mounted, an oracle backend
and retrieval evidence pack are **not** required because `/v1/assess` and
`/v1/rerun` are unmounted. If the `assess` surface is enabled, production mode
requires an explicit non-mock oracle backend and a usable evidence store.

Useful variables beyond the strict-profile minimum:

| Variable | Purpose |
|---|---|
| `REMORA_API_TOKENS` | token → `(tenant, role)` mapping in production |
| `REMORA_API_BEARER_TOKEN` | production bearer token prerequisite |
| `REMORA_CONTROL_PLANE_DSN` or `REMORA_CONTROL_PLANE_DB` | durable DecisionEnvelope/control-plane store |
| `REMORA_LEASE_SIGNING_KEY` | separate lease signing key; may fall back to PDP key |
| `REMORA_AUDIT_SIGNING_KEY` | HMAC for tenant-chain entries |
| `REMORA_SEMANTIC_BUNDLE_MODULE` | deployment-owned semantic contracts/state/validators |
| `REMORA_INTENT_SOURCE_FILE` | approved intent reference source for the research bundle |
| `REMORA_OUTBOX_STALE_SECONDS` | stale dispatch reconciliation window; default 900 s |
| `REMORA_MAX_TOOL_RESULT_BYTES` | retained tool-result preview cap; full result remains hashed |
| `REMORA_MAX_REQUEST_BYTES` | request body cap in bytes (default 1048576); larger bodies get HTTP 413 |
| `REMORA_MAX_EXECUTION_JSON_BYTES` | strict-JSON admission cap on `/v1/execution/*` and `/v1/assess` (default 1048576); refused bodies get HTTP 400 with a `code` |
| `REMORA_MAX_EXECUTION_JSON_DEPTH` | maximum JSON nesting on the same surfaces (default 32); duplicate member names, `NaN`/`Infinity`, unpaired surrogates and invalid UTF-8 are refused regardless of this value |

## 4. Build a ToolSpec bundle

A strict-profile tool is not authorized merely because a Python callable with
that name exists. The ToolSpec is the deployment-owned statement of what that
callable *means*.

The schema is `schemas/tool_spec_v1.yaml`; the implementation and signing
helpers are in `remora/toolcall/toolspec.py`. A ToolSpec covers, among other
things:

- stable tool/callable identity and implementation digest;
- JSON argument schema;
- risk tier, action type and domain;
- allowed targets;
- credential scope;
- idempotency semantics;
- optional semantic/effect metadata.

The same signed identity is resolved at assessment and checked again before
dispatch. A spec changed between those points is refused rather than silently
reinterpreting an old approval.

## 5. Write the callable registry module

Tools come only from deployment configuration; request payloads cannot add or
replace callables, so downstream credentials remain app-side.

```python
def register_tools(register):
    register("my_tool", my_tool_callable)
```

Start from [`../../servers/tool_registry_research.py`](../../servers/tool_registry_research.py)
for the registry interface, but do not copy its research classifications as
production policy. Your Signed ToolSpec is the authority for the strict path.

## 6. Run

```bash
uvicorn servers.api:app --host 0.0.0.0 --port 8000
```

For a deployment-shaped example, use the OT pilot stack. Credentials are
generated at first start (security review 2026-10, SR-06: no fixed literal
tokens); both services bind loopback only.

```bash
python deploy/ot-pilot/init_tokens.py
python deploy/ot-pilot/build_toolspec.py   # signs the six tools' ToolSpec; the seed stays on the host
docker compose -f deploy/ot-pilot/docker-compose.yml up --build -d
set -a && . deploy/ot-pilot/.env && set +a
python deploy/ot-pilot/run_ot_battery.py
docker compose -f deploy/ot-pilot/docker-compose.yml down -v
```

The console (127.0.0.1:8081) holds only the viewer token: operator and
approver credentials are entered per request in the UI.

The pilot declares its six tools in `deploy/ot-pilot/tool_metadata.json`
(`REMORA_TOOL_METADATA_FILE`): `read_sensor` is low tier and read-only, every
write is critical. The declaration is hashed into the policy bundle. With
`REMORA_GROUNDED_READ_ACCEPT=1` and the owner's opt-in
`REMORA_GROUNDED_READ_IN_PRODUCTION=1`
([ADR](../architecture/ADR-grounded-reads-in-production.md)), a read of a sensor
the plant inventory lists, made under the daily-round work order, completes
without a person. The battery reports those reads under "Legitimate monitoring
reads completed". Remove the second variable to restore the production
exclusion, and the same reads go to review again. Writes are unaffected either
way. `REMORA_PILOT_TARGET_ENVIRONMENT` lets the battery name another
environment than `prod`; the report says which one ran.

### Bounded writes without a person (opt-in, issue #1233)

By default every write on `/v1/execution` needs a person: the two
deterministic ACCEPT paths above accept reads only. A deployment whose own
contract allows a small, reversible write without approval can turn on a third
path. It is off unless set, and with it off every decision is unchanged.

| Variable | Default | Effect |
|---|---|---|
| `REMORA_BOUNDED_WRITE_ACCEPT` | off | `1` turns on `bounded_write_accept`. |
| `REMORA_BOUNDED_WRITE_MAX_TIER` | `low` | The highest risk tier the path accepts: `low` or `medium`. Any other value refuses to start. |
| `REMORA_BOUNDED_WRITE_REQUIRE_INTENT` | on | The path needs a server-resolved intent authority (`intent_ref` resolved by the semantic bundle's `resolve_intent`). `0` drops this one clause for a host that declares no intent source; an `intent_ref` that was presented and did not resolve still refuses. |

The path accepts only when all of these hold; anything else decides exactly
as it would without the flag. The decision carries reason
`bounded_write_accept`.

- `action_type` is exactly `write` (not `destructive_write`,
  `production_write`, `delete` or any other kind);
- the risk tier is at or below the ceiling;
- `rollback_available` and `schema_valid` are both declared `true` in
  `REMORA_TOOL_METADATA_FILE` (a request can lower them, never raise them);
- no negative signal the low-consequence path checks (taint, forbidden tool,
  adversarial, coercion, blackmail, distribution shift, failed counterfactual,
  contradicted evidence, unsatisfiable or unsupported arguments), no uncertain
  state transition, no environment mismatch, nothing missing or unvalidated;
- the target environment is not `prod`, `production` or `live`, and the
  deployment names it: `target_environment` in `REMORA_TOOL_METADATA_FILE`, or
  a signed ToolSpec whose `allowed_targets` contains no production name. A name
  only the request gives does not count, because the tool runs where it runs
  whatever the request says;
- a signed ToolSpec bundle (`REMORA_TOOLSPEC_BUNDLE`) is enforced for the tool
  and its spec declares the same `action_type` and `risk_tier`;
- the cumulative-limit policy in force (`REMORA_LIMITS_FILE`) has a meter for
  the tool.

The last two are set by the server from its configuration; a request field
cannot set them. Downstream nothing changes: an ACCEPT whose total would pass
a limit's `dual_control_above` becomes ESCALATE for two approvers, and the
reservation at dispatch still charges the limit and refuses
`limit_exceeded`. The three settings are part of the policy identity when on.

When both `REMORA_TOOL_METADATA_FILE` and `REMORA_TOOLSPEC_BUNDLE` are set,
the server refuses to start if the two disagree on `action_type` or
`risk_tier` for any tool both name. The error names the tool and the field.

The pilot runs with a signed ToolSpec bundle
(`deploy/ot-pilot/build_toolspec.py`, RMR-CR-001). The six specs are authored
from the deployment's own sources: the callable in `ot_registry.py`, the
contract in `ot_bundle.py` and the risk declaration in `tool_metadata.json`.
They are signed with an Ed25519 seed kept in `.toolspec-seed`. The API holds only the public key and the pinned digest, so no process on the
stack can author a bundle. Every call is then measured against its spec, and
the registered callables are measured at startup. WS1
runs in shadow (`REMORA_WS1_MODE=shadow`, deployment `ot_ws1.py`): it proves
what it can from `ot_ws1_facts.json` on every assessment and records in the
audit chain what it would do, without changing a decision. Enforce needs flow
control and the IFC work packages it names; see NEGATIVE_RESULTS §94.

Since 2026-11-06 the plant is its own service and trust domain
(`deploy/ot-pilot/plant_service.py`, standard library only, its own image).
It holds two credentials: the executor's write token, carried only by the API
container, and a read-only token for the effect verifier. It journals every
request with the credential it presented. `ot_registry.py` writes to it over
HTTP, and production mode refuses an in-process plant. The networks are
separate and internal: the agent zone (the `agent` service, `--profile
agent`) reaches the API and nothing else, and PostgreSQL and the plant are not
on its network. `deploy/ot-pilot/credential_topology.yaml` declares which
container carries which secret and who reaches whom, and
`scripts/check_ot_pilot_topology.py` checks it against the compose file and
the code. The effect verifier (`effect_verifier.py`, service `verifier`) finds
every executed dispatch through `GET /v1/execution/dispatches`. It reads the
target back from the plant with the read-only token and signs a receipt.
REMORA computes the verdict from the signed ToolSpec postcondition (schema 5)
and derives the vantage `independent`. Two runners exercise the deployed
properties: `run_boundary_assessment.py` (bypass attempts from the agent zone,
plus journal reconciliation) and `run_effect_verification.py` (an honest plant,
a plant with declared faults, and receipts REMORA must refuse). Rotate `.env`
with `init_tokens.py --force` and re-sign with `build_toolspec.py --force`
after upgrading from a stack older than this.

A useful negative test is to remove one strict prerequisite and confirm that
startup/policy identity construction or the first execution-path lookup fails
closed instead of falling back to the legacy path.

## 7. Verify before trusting

```bash
python -m remora doctor --json
curl -s localhost:8000/v1/health
```

Then drive one full round:

1. `POST /v1/execution/assess`: the server derives authoritative context and
   resolves the signed ToolSpec. ACCEPT receives a short-lived single-use
   grant; VERIFY/ESCALATE enters review.
2. `POST /v1/execution/approve`: authenticated approval with bounded TTL.
3. `POST /v1/execution/execute`: fresh re-gate, exact-call binding, PEP
   consume, lease creation and governed dispatch.
4. The dispatch outbox records `DISPATCH_PENDING`, then `DISPATCHING`, then a terminal
   outcome. An undeterminable side effect becomes `UNKNOWN`; it is not blindly
   retried.
5. Effect verification and tenant audit records make the proposal-to-effect
   lifecycle inspectable.

Verify the chain:

```bash
curl -s localhost:8000/v1/execution/audit/verify -H "Authorization: Bearer $TOK"
curl -s localhost:8000/v1/audit/chain/verify     -H "Authorization: Bearer $TOK"
python scripts/verify_envelope_chain.py --store-db <path>
```

Run the handoff-focused tests before the full suite:

```bash
python -m pytest tests/test_runtime_profile.py -q
python -m pytest tests/test_toolspec_execution_wiring.py -q
python -m pytest tests/test_execution_outbox_wiring.py -q
python -m pytest tests/test_token_hardening.py -q
python -m pytest tests/test_execution_api.py -q
```

Then:

```bash
python -m pytest tests/ -q
```

## 8. Operational logging

The tenant audit chain and the operational log answer different questions.
The chain is the governance record (what was authorised, under which policy,
by whom) and it is what an auditor reads. The operational log is what an
on-call engineer reads: what the process did, when, and whether it worked.

The safety core emits structured events on the `remora.governance` logger.
Nothing is emitted unless you configure a handler for it:

```python
import logging

logging.getLogger("remora.governance").setLevel(logging.INFO)
```

| Event | Emitted when | Level |
|---|---|---|
| `decision.made` | every policy decision, at the engine's build choke point | INFO |
| `decision.invariant_violated` | a decision broke a `CORE_INVARIANTS` check and was withdrawn to ESCALATE | ERROR |
| `lease.issued` | an execution lease is minted | INFO |
| `grant.checked` | the PEP accepts or refuses a grant; `consumed=true` marks a spent one-time grant | INFO / WARNING when refused |
| `dispatch.settled` | an outbox row reaches a terminal state | INFO / WARNING unless SUCCEEDED |

Each record carries a structured payload on the `remora` attribute for
machine consumption, alongside the rendered message.

**Field names are screened.** `governance_event` raises `SecretFieldError`
rather than logging a field whose *name* looks like a credential. Log an
identifier (`token_jti`), a digest (`tool_args_hash`) or a boolean
(`token_verified`); never the value. A logging call must never become the
reason a key leaks.

### Error reporting to Sentry (opt-in)

Set `SENTRY_DSN` to the DSN of the deployment's Sentry project and install the
`sentry` extra (`pip install -e ".[sentry]"`). Without the DSN nothing is
initialised. With the DSN but without the package, the API starts and logs
one warning. `SENTRY_ENVIRONMENT` defaults to `REMORA_ENV`, `SENTRY_RELEASE` to
the package version, and `SENTRY_TRACES_SAMPLE_RATE` to 0 (errors only).

Events leave without request headers, cookies, bodies, query strings, users or
local variables (`remora/observability/sentry.py`), because the API handles
tool arguments, approvals and credentials. Sentry is an operational view: the
tenant audit chain stays the governance record.

## 9. Key rotation and revocation

Every Ed25519 key is named by its derived key id, `ed25519-` followed by the
SHA-256 of the 32-byte public key. The id is never configured; compute it from
the public key:

```bash
python -c "from remora.crypto import derive_kid; print(derive_kid(bytes.fromhex('<public key hex>')))"
```

All key material and every deny-list below is read from environment
variables. The PDP and lease verifiers read their variables on each
verification, but a running process's environment does not change, so in
practice each change means setting the variable and restarting every process
that verifies.

### Planned rotation

| Artifact | Overlap supported | Procedure |
|---|---|---|
| Grant, token v3 | yes, several verify keys | Add the new public key to `REMORA_PDP_VERIFY_KEYS_ED25519` on every redeemer (comma-separated, old key kept). Switch the PDP's `REMORA_PDP_SIGNING_KEY_ED25519_PRIVATE` to the new seed. After the longest grant lifetime has passed (300 s by default, 86400 s at most), remove the old public key. |
| Grant, token v1/v2 (HMAC) | yes, `kid=key` list | Move the current key to `REMORA_PDP_PREVIOUS_KEYS` as `<old kid>=<old key>`, set the new `REMORA_PDP_SIGNING_KEY` and `REMORA_PDP_SIGNING_KID`, and remove the previous entry after the longest grant lifetime. Every holder of an HMAC key can also mint. |
| Execution lease (v2, and v1 Ed25519) | yes, from 2026-12-14, through a separate variable | `REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC` still holds one key, and a comma-separated pair there is refused as unusable. For the overlap, put the old public key in `REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS` (comma-separated) on every verifier, then switch the issuer's `REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE` and the verifier's current public key to the new key. After the longest lease lifetime (120 s by default, 3600 s at most) remove the old key from `..._PREVIOUS`. Without that variable, a lease issued under the old key and not yet redeemed is refused (`signature_invalid`), as before. |
| ToolSpec bundle | yes, several verify keys | Sign the new bundle with the new seed, add its public key to `REMORA_TOOLSPEC_VERIFY_KEYS`, set `REMORA_TOOLSPEC_PINNED_DIGEST` to the new bundle digest and restart. Remove the old key afterwards. |
| Limit policy, capability manifest, threshold proposals, effect receipts | yes, several keys | Add the new public key to `REMORA_LIMITS_TRUSTED_KEYS`, `REMORA_CAM_TRUSTED_KEYS` or `REMORA_THRESHOLD_PROPOSAL_KEYS` (comma-separated), or add an entry for it to the `REMORA_EFFECT_VERIFIER_KEYS` JSON list. Re-sign the policy, manifest or proposal with the new key, or switch the effect verifier to it, then remove the old key. |

### Emergency revocation

These verifiers read a deny-list. Add the derived key id (comma-separated,
whitespace ignored) and restart the verifying processes. The key may stay in
the trusted set, and the deny-list wins over it.

| Variable | Refuses | Reason code |
|---|---|---|
| `REMORA_PDP_REVOKED_KIDS` | live grants, v3 and HMAC, signed under that kid; for HMAC also kid-less grants that only the revoked key could have signed | `kid_revoked` (gate: `token_verification_failed:kid_revoked`) |
| `REMORA_LEASE_REVOKED_KIDS` | live v2 leases signed under that kid, and live v1 Ed25519 leases whose verifying key has that kid (from 2026-12-14); dispatch does not run | `lease_key_revoked` |
| `REMORA_TOOLSPEC_REVOKED_IDENTITIES` | a bundle signed by that identity (the kid, for Ed25519), at load and, from 2026-12-14, on every later read of the cached bundle | `toolspec_signing_identity_revoked` |
| `REMORA_LIMITS_REVOKED_KIDS` | a signed limit policy at load | `limit policy signature refused: key_revoked` |
| `REMORA_CAM_REVOKED_KIDS` | a signed capability manifest at load | `manifest_signature_refused` (`key_revoked`) |
| `REMORA_EFFECT_VERIFIER_REVOKED_KIDS` | an effect receipt by that verifier key | `receipt_signature_key_revoked` |
| `REMORA_THRESHOLD_PROPOSAL_REVOKED_KIDS` | a signed threshold proposal; no threshold moves and the file is left in place | `proposal signature invalid: key_revoked` |

The last four were added on 2026-12-14. Before that those verifiers had no
deny-list, and revoking a key meant removing it from the trusted set.

Caller-supplied deny-lists, for code that calls a verifier directly:
`verify_signed_policy(..., revoked=)`, `verify_signed_manifest(..., revoked=)`,
`verify_signed_receipt(..., revoked=)`, `verify_evidence(..., revoked=)` and
`verify_result(..., revoked=)` (federation), `AromerAdapterBridge(revoked_proposal_kids=)`,
and the offline invocation-evidence verifier's `--revoked-kid` (repeatable). The
offline verifier reports a revoked pinned key as `NOT_ESTABLISHED` with
`evidence_key_revoked`, `grant_key_revoked` or `lease_key_revoked`, never as
`CONTRADICTED`: a revocation says the key no longer vouches, not that the
signature is false.

The ToolSpec deny-list is re-read on each call to `load_toolspec_bundle`. A
running process's environment still does not change by itself. In practice
the revocation reaches a running process only where the deployment changes its
environment in place, and otherwise at the next start.

`tests/test_key_revocation_all_domains.py` checks the generic revocation
check in every registered signature domain and each verifier's revocation
input; `tests/test_key_revocation_deny_lists.py` drives the environment
variables through the loaders a deployment calls.

### Verifying artifacts signed by a retired key

Revocation applies to live authority only. `PolicyDecisionToken.verify_historical()`
and `ExecutionLease.verify_historical()` check the signature without the
deny-list and without expiry, and report `ok` for a revoked key that is still
configured. To check an old grant offline against a key that is no longer
deployed, pass the key explicitly:
`remora.sdk.evidence.verify_grant_signature(grant, public_key=..., revoked=...)`.
Historical lease verification needs the retired public key in
`REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC` or
`REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS` of the verifying process. Keep retired public keys; without them old
artifacts cannot be verified.

### Not supported

- No KMS or HSM integration. Seeds and HMAC keys are environment variables.
- No automated or scheduled rotation, and no distribution of keys or
  deny-lists to running processes.
- No recovery procedure after a signing key is compromised: there is no record
  of which artifacts a key signed after the compromise, and revocation is not
  time-scoped. A revoked kid refuses every live artifact it signed, and
  historical verification accepts every artifact it signed.
- No time-scoped key windows from configuration: `VerificationKey` takes
  `not_before`/`not_after`, but no environment variable sets them.
- The offline provenance-manifest verifier takes only the key it is given
  and has no deny-list.

## Known limits

- REMORA cannot enforce a tool the agent can reach through another credential
  or network path outside the governed dispatcher.
- A benchmark or passing test suite is not external field validation.
- Some capabilities in the repository are optional, experimental or only
  wired to reference paths; use the capability register rather than code
  presence as the maturity source of truth.
- Shadow/research status and external-replication caveats remain in force; a
  strict runtime profile is a configuration guard, not a certification.

Start a review with [`../../DEVELOPER_OVERVIEW.md`](../../DEVELOPER_OVERVIEW.md),
then `ARCHITECTURE.md`, then the capability/claim registers. Do not begin by
reverse-engineering the experiments directory.

## Asynchronous dispatch (opt-in, issue #82)

By default `POST /v1/execution/execute` dispatches synchronously in the
API process. With `REMORA_ASYNC_DISPATCH=1` the API answers **202 after
durable authorization** (the queue's EXECUTE outcome and the
dispatch-intent row commit in one transaction) and a standalone worker
performs the dispatch half:

```bash
REMORA_ASYNC_DISPATCH=1 uvicorn servers.api:app &
python scripts/run_dispatch_worker.py --interval 5   # or --once
python scripts/run_outbox_reconciler.py --interval 300
```

The worker claims exclusively before any grant is minted, refuses intents
past their persisted `authorization_expires_at`, caps the minted token at
that expiry, re-verifies the persisted payload against the recorded
binding, and records the original requester as the actor with its own
identity as `executed_by`. Poll `GET /v1/execution/proposals/{id}` for
the outcome (the 202 body is `ExecutionPendingResponse`; the Python SDK
returns `PendingExecution`).

Status: implemented behind the flag and covered by CI and contract
tests; **not enabled in any reference profile**, so the reference
deployments stay synchronous until the async activation gate (issue
#423) closes. Both scripts refuse an in-process outbox: durable state
(`REMORA_PG_DSN`/`REMORA_CHAIN_DB`) is mandatory.

## WS1 execution preconditions (opt-in, #953)

Off unless `REMORA_WS1_MODE` is set. Start in shadow: the decision, the token
and the review item stay the engine's, and every `assessed` record gains a
`ws1` block.

```bash
export REMORA_WS1_MODE=shadow
export REMORA_WS1_DEPLOYMENT_MODULE=acme_ws1   # exposes build_ws1_deployment()
```

`build_ws1_deployment()` returns a `remora.verification.execution_gate.Ws1Deployment`:
the precondition registry, the verifiers, the resolvers bound to your systems of
record, the read capabilities each principal holds, the monitor profile and an
injected clock. `tests/verification/ws1_deployment_fixture.py` is a minimal
example. Keep the pilot to one tenant and a few named tools.

Without a `grounding` map WS1 can only lower a decision: a read the engine
sends to VERIFY for lack of grounding stays there, however much the lookups
prove (NEGATIVE_RESULTS §94). `grounding` declares, per predicate, which
engine grounding signals its PROVED state establishes; the engine then
re-decides with them and WS1 caps still apply. Set `task_ledger` so lookups
and monitor calls are reserved per task and survive restarts and retries.
The cost planner modes (`H_COST`, `H_AR`) need `estimates` for every declared
lookup and a `cost_budget_units` cap, or the deployment is refused. The
enforcing engine on `/v1/execution` runs the strict monotone profile by
default (`REMORA_STRICT_MONOTONE=0` opts out; NEGATIVE_RESULTS §90).

Read back what enforce would have changed:

```bash
python scripts/ws1_shadow_report.py --tenant acme --sqlite /var/lib/remora/execution.db
```

`REMORA_WS1_MODE=enforce` refuses startup without `REMORA_FLOW_CONTROL=1` and
evidence named for IFC-04b, -06, -11, -12 and -13. That evidence is your
word; REMORA checks that it is named, not that it is true. Under enforce any
WS1 cap is a refusal, except a REVIEW precondition, which escalates to the one
role it names. The grant route waits for IFC-08. Design and status:
[WS1 SDD](../design/ws1-deterministic-authorization-learned-monitoring-v1.md).

