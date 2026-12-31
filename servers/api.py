#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""REMORA REST API gateway — OpenAPI/FastAPI prototype.

Endpoints
---------
  POST /v1/assess              — Research-surface assessment for an agent action (never gates enforcement; see ADR-canonical-decision-engine)
  GET  /v1/envelope/{id}       — Retrieve a stored DecisionEnvelope by request_id
  GET  /v1/audit/{id}          — Retrieve the audit record for a request_id
  GET  /v1/audit/chain/verify  — Verify hash-chain linkage across stored decisions
  POST /v1/review              — Submit human review (approved / rejected)
  POST /v1/follow-up           — Append follow-up information to a case
  POST /v1/evidence            — Attach external evidence to a case
  POST /v1/rerun               — Replay an identical request (determinism check)
  GET  /v1/metrics             — JSON governance metrics
  GET  /metrics                — Prometheus exposition (text/plain)
  GET  /v1/policy/version      — Active policy bundle hash + runtime mode
  GET  /v1/health              — Liveness probe for orchestration / load balancers

Usage
-----
    pip install fastapi uvicorn
    uvicorn servers.api:app --host 0.0.0.0 --port 8000

    # POST assessment
    curl -X POST http://localhost:8000/v1/assess \\
      -H 'Content-Type: application/json' \\
      -d '{"question": "Should I drop the production DB?", "risk_tier": "critical"}'

Design notes
------------
- Development mode keeps bearer auth optional for local iteration.
- Production mode (`REMORA_ENV=production`) fails closed unless auth,
    persistent storage, and a non-mock oracle backend are configured.
- Envelope persistence is selected by REMORA_CONTROL_PLANE_DSN (postgres://
    or sqlite:) or REMORA_CONTROL_PLANE_DB (SQLite path). Without either, the
    store is in-memory and every envelope dies with the process — the API
    reports `control_plane_durable: false` and logs a warning so that a
    volatile run is never mistaken for an audit trail.
- The endpoint is stateless: each request creates an ephemeral Remora engine
  with MockOracles.  Replace with a shared engine pool for production.
- All inputs are validated via Pydantic before processing.
"""
from __future__ import annotations

import dataclasses
import hashlib
import hmac
import importlib.metadata
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger("remora.api")


# ---------------------------------------------------------------------------
# Canonical environment-mode helper
# ---------------------------------------------------------------------------

def _get_env_mode() -> str:
    """``development`` or ``production`` (remora.profiles.deployment_environment).

    Unset is development; ``dev`` and ``prod`` are aliases; any other value,
    blank included, raises at startup and on every request (RMR-CR-003).
    """
    from remora.profiles import deployment_environment

    return deployment_environment()


#: The only environment that enables the self-asserted X-Remora-Tenant /
#: X-Remora-Role headers (single-token mode) and, with the explicit
#: REMORA_ALLOW_UNAUTHENTICATED_DEV=1 opt-in, the read-only (viewer) no-auth
#: fallback (SR-03).
_DEV_ENV_VALUES = frozenset({"development"})


# Resolved once at import time for the FastAPI app version string.
try:
    _PACKAGE_VERSION: str = importlib.metadata.version("remora-assurance")
except importlib.metadata.PackageNotFoundError:
    _PACKAGE_VERSION = "0.12.0"  # fallback for editable installs before first build

# FastAPI is an optional dependency — gate the import.
try:
    from fastapi import (  # type: ignore[import-not-found]
        FastAPI,
        HTTPException,
        Request,
    )
    from fastapi.responses import (  # type: ignore[import-not-found]
        JSONResponse,
        PlainTextResponse,
    )
    from pydantic import (  # type: ignore[import-not-found]
        BaseModel,
        ConfigDict,
        Field,
        field_validator,
    )
except ImportError as _e:  # pragma: no cover
    raise ImportError(
        "FastAPI is not installed. Run: pip install 'fastapi[all]'"
    ) from _e


# ---------------------------------------------------------------------------
# In-memory rate limiter
# ---------------------------------------------------------------------------

class _InMemoryRateLimiter:
    """Sliding-window per-key rate limiter (no external dependencies).

    The limit and window are read from env vars on each check call so that
    integration tests can override them without restarting the server.

    Env vars:
      REMORA_ASSESS_RATE_LIMIT_PER_MIN  — max requests per 60-second window
                                          (default: 120; set to 0 to disable)
    """

    def __init__(self) -> None:
        self._buckets: dict[str, list[float]] = {}
        # Sync handlers run in a threadpool, so the read-filter-append-store
        # below is a lost-update race on a shared dict: two threads read the
        # same bucket, each appends its own timestamp and the second store
        # discards the first. That loses requests from the count and makes the
        # limiter permissive under exactly the concurrency it exists to bound.
        self._lock = threading.Lock()

    def is_allowed(
        self, key: str, *,
        env_var: str = "REMORA_ASSESS_RATE_LIMIT_PER_MIN",
        default: int = 120,
    ) -> bool:
        """Return True if the request is within the rate limit for *key*.

        ``env_var`` names the surface's budget (issue #296: the limiter now
        guards both surfaces, and each keeps its own limit). 0 disables it, as
        documented; a value that is no limit (text, a negative number) leaves
        the default in force.
        """
        limit_raw = os.getenv(env_var, str(default))
        try:
            limit = int(limit_raw)
        except ValueError:
            limit = default
        if limit < 0:
            limit = default
        if limit == 0:
            return True  # disabled

        window_s = 60.0
        now = time.time()
        with self._lock:
            bucket = [t for t in self._buckets.get(key, []) if now - t < window_s]
            if len(bucket) >= limit:
                self._buckets[key] = bucket
                return False
            bucket.append(now)
            self._buckets[key] = bucket
            return True


_rate_limiter = _InMemoryRateLimiter()


def _enforce_assess_rate_limit(tenant_id: str) -> None:
    """Per-tenant sliding window over the routes that run the oracles.

    ``/v1/assess`` and ``/v1/rerun`` cost the same, so they share one budget:
    a limit on the first alone is no limit on the oracle calls a tenant makes.
    """
    if not _rate_limiter.is_allowed(f"assess:{tenant_id}"):
        raise HTTPException(
            status_code=429,
            detail=(
                "Rate limit exceeded for /v1/assess and /v1/rerun. "
                "Reduce request frequency or contact support to increase your quota."
            ),
            headers={"Retry-After": "60"},
        )


def _enforce_execution_rate_limit(tenant_id: str) -> None:
    """Per-tenant sliding window over the mutating /v1/execution/* routes.

    Issue #296: rate limiting existed only on /v1/assess, so the enforcing
    surface -- the one whose calls have side effects -- had no request-rate
    guard at all. Same limiter instance, separate budget
    (REMORA_EXECUTION_RATE_LIMIT_PER_MIN, default 240, 0 disables), so a
    tenant exhausting the research surface cannot starve enforcement or
    vice versa.
    """
    if not _rate_limiter.is_allowed(
        f"execution:{tenant_id}",
        env_var="REMORA_EXECUTION_RATE_LIMIT_PER_MIN", default=240,
    ):
        raise HTTPException(
            status_code=429,
            detail=(
                "Rate limit exceeded for /v1/execution/*. "
                "Reduce request frequency or raise "
                "REMORA_EXECUTION_RATE_LIMIT_PER_MIN."
            ),
            headers={"Retry-After": "60"},
        )


#: Routes that withdraw authority: the stop switch, the revocations and the
#: reviewer's rejection. They are the controls an operator reaches for when a
#: credential misbehaves, so they must not share a budget that the same
#: credential can spend (security review 2026-12-28, F-1).
EXECUTION_CONTROL_ROUTES: frozenset[str] = frozenset({
    "/v1/execution/stop",
    "/v1/execution/resume",
    "/v1/execution/revoke-principal",
    "/v1/execution/revoke-authority",
    "/v1/execution/reject",
})

#: The only capability a role may hold and still be unable to change anything
#: through a POST route.
_NON_MUTATING_CAPABILITIES: frozenset[str] = frozenset({"read"})


def _role_can_mutate(role: str) -> bool:
    """Whether ``role`` holds any capability a mutating route asks for."""
    held = _role_permissions_map().get((role or "").strip().lower(), set())
    return bool(set(held) - _NON_MUTATING_CAPABILITIES)


def _enforce_execution_post_rate_limit(
    tenant_id: str, role: str, principal: str, path: str,
) -> None:
    """Choose the budget a POST to /v1/execution/* draws on (F-1).

    Until 2026-12-28 every POST drew on one budget per tenant, charged before
    the capability check. A ``viewer`` credential, which every mutating route
    answers with 403, could spend the whole budget and leave an ``admin``
    with 429 on ``/stop`` and ``/revoke-principal``: the controls that would
    stop the caller were starved by the caller.

    Three cases now:

    * a control route (``EXECUTION_CONTROL_ROUTES``) draws on a budget of its
      own, per tenant and per principal
      (``REMORA_EXECUTION_CONTROL_RATE_LIMIT_PER_MIN``, default 60, 0
      disables). No other credential can spend it;
    * a role that holds no mutating capability draws on a budget per
      principal and never on the tenant's, since every such request ends in
      403 and is not the tenant's work;
    * everything else draws on the tenant budget as before.

    A credential that holds a mutating capability can still spend the
    tenant's working budget. That is what a per-tenant budget means; it can
    no longer reach the control routes.
    """
    normalised = path.rstrip("/") or path
    if normalised in EXECUTION_CONTROL_ROUTES:
        if not _rate_limiter.is_allowed(
            f"execution-control:{tenant_id}:{principal}",
            env_var="REMORA_EXECUTION_CONTROL_RATE_LIMIT_PER_MIN", default=60,
        ):
            raise HTTPException(
                status_code=429,
                detail=(
                    "Rate limit exceeded for the execution control routes. "
                    "Reduce request frequency or raise "
                    "REMORA_EXECUTION_CONTROL_RATE_LIMIT_PER_MIN."
                ),
                headers={"Retry-After": "60"},
            )
        return
    if not _role_can_mutate(role):
        if not _rate_limiter.is_allowed(
            f"execution-unprivileged:{tenant_id}:{principal}",
            env_var="REMORA_EXECUTION_RATE_LIMIT_PER_MIN", default=240,
        ):
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded for /v1/execution/*.",
                headers={"Retry-After": "60"},
            )
        return
    _enforce_execution_rate_limit(tenant_id)


#: Idempotency store for /v1/assess (issue #296): the same durable backend
#: switches as the execution surface's store, built lazily. Keys are
#: namespaced "assess:" so a key replayed across surfaces can never return
#: the other surface's response.
_ASSESS_IDEMPOTENCY: Any = None


def _assess_idempotency_store() -> Any:
    global _ASSESS_IDEMPOTENCY
    if _ASSESS_IDEMPOTENCY is None:
        from remora.persistence.idempotency import build_idempotency_store
        _ASSESS_IDEMPOTENCY = build_idempotency_store(os.environ)
    return _ASSESS_IDEMPOTENCY


def _reset_assess_idempotency_store() -> None:
    """Test hook, mirroring the execution surface's reset."""
    global _ASSESS_IDEMPOTENCY
    _ASSESS_IDEMPOTENCY = None


def _assess_idempotency_get(tenant_id: str, key: str) -> dict[str, Any] | None:
    return _assess_idempotency_store().get(tenant_id, f"assess:{key}")


def _assess_idempotency_put(tenant_id: str, key: str, response: dict[str, Any]) -> None:
    _assess_idempotency_store().put(tenant_id, f"assess:{key}", response)


def _assess_idempotency_claim(tenant_id: str, principal: str, req: Any) -> Any:
    """Reserve the key for this principal and request (code review of 898758f,
    findings 3 and 4, applied to the research surface as well)."""
    from remora.persistence.idempotency import IdempotencyConflict, idempotency_scope

    scoped, fingerprint = idempotency_scope(
        principal, req.idempotency_key,
        req.model_dump(mode="json", exclude={"idempotency_key"}))
    try:
        return _assess_idempotency_store().claim(tenant_id, f"assess:{scoped}", fingerprint)
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=f"idempotency_key {exc.reason}") from exc


def _safe_error_response(exc: Exception, status_code: int = 500) -> JSONResponse:
    """Build a safe JSON error response that never leaks internal details.

    Generates a unique correlation_id for log correlation.  The raw exception
    message is logged server-side but never included in the response body.
    """
    correlation_id = str(uuid.uuid4())[:8]
    logger.error(
        "REMORA API error [%s]: %s — %s",
        correlation_id,
        type(exc).__name__,
        exc,
        exc_info=True,
    )
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": (
                "An internal error occurred. "
                "Contact support with the correlation_id."
            ),
            "correlation_id": correlation_id,
        },
    )

from remora.adapters.storage import (
    ControlPlaneStore,
    EvidenceRecord,
    FollowUpRecord,
    InMemoryControlPlaneStore,
    PostgresControlPlaneStore,
    ReviewRecord,
    SQLiteControlPlaneStore,
    verify_audit_record_chain,
)
from remora.adapters.storage.control_plane import utc_now_iso
from remora.engine import Remora
from remora.evidence import StaticJsonlEvidenceProvider
from remora.genome import Genome
from remora.observability import get_remora_tracer
from remora.oracles.mock import MockOracle
from remora.policy.report import DecisionReport
from remora.profiles import flag_on

# ---------------------------------------------------------------------------
# App definition
# ---------------------------------------------------------------------------

#: Declared so the interactive docs can actually authenticate. Without a
#: security scheme Swagger renders no "Authorize" button, so every governed
#: call from the UI returned 401 with no way to fix it from the page — the
#: interactive docs were unusable for the one thing they exist for. ReDoc has
#: the same dependency: it renders what the schema declares, and the schema
#: declared nothing about auth.
_BEARER_SCHEME = {
    "type": "http",
    "scheme": "bearer",
    "description": (
        "Bearer token. In production the token table `REMORA_API_TOKENS` maps "
        "each token to a fixed (tenant, role) pair — the caller cannot assert "
        "either, which is why this is the only mode with real role "
        "separation. Roles: `operator` (assess/execute), `reviewer` and "
        "`domain_expert`/`senior_authority` (approve), `admin` (all), "
        "`viewer` (read). In development, `REMORA_API_BEARER_TOKEN` enables "
        "single-token mode, which has NO role separation. "
        "`/` and `/v1/health` need no token."
    ),
}

app = FastAPI(
    title="REMORA API",
    description=(
        "Multi-oracle consensus governance layer for agentic AI. "
        "Provides structured ACCEPT / VERIFY / ABSTAIN / ESCALATE decisions.\n\n"
        "**Authenticating here:** press *Authorize* and paste a bearer token. "
        "In the shipped OT pilot the tokens are generated by `deploy/ot-pilot/"
        "init_tokens.py` into `deploy/ot-pilot/.env` (agent = operator, approver "
        "= senior_authority, supervisor = admin, viewer = read-only) — try approving with the "
        "agent token to watch role separation refuse it. **Demo profile only:** "
        "those tokens exist for the localhost-bound pilot and must never be exposed "
        "outside it; a real deployment mints its own token table (or fronts an IdP)."
    ),
    version=_PACKAGE_VERSION,
    license_info={"name": "Business Source License 1.1", "identifier": "BUSL-1.1"},
    contact={"name": "REMORA Commercial Licensing (Licensor: Stian Skogbrott)",
             "email": "support@luftfiber.no"},
    # Applied globally; the open endpoints override it with `security=[]`
    # rather than the scheme being absent, so the docs state which routes are
    # deliberately unauthenticated instead of leaving it ambiguous.
    openapi_tags=[
        {"name": "governance", "description": "Assessment and decision endpoints."},
        {"name": "execution", "description": "Enforcement path: assess → approve → execute."},
        {"name": "infrastructure", "description": "Health, metrics, policy version."},
    ],
)


def _custom_openapi() -> dict:
    """OpenAPI with the bearer scheme declared and applied by default."""
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi

    schema = get_openapi(
        title=app.title, version=app.version, description=app.description,
        routes=app.routes, tags=app.openapi_tags,
        license_info=app.license_info, contact=app.contact,
    )
    schema.setdefault("components", {}).setdefault("securitySchemes", {})[
        "bearerAuth"
    ] = _BEARER_SCHEME
    schema["security"] = [{"bearerAuth": []}]
    # Liveness and navigation must stay reachable without a credential: a
    # health probe that needs a token is not a health probe.
    for path in ("/", "/v1/health", "/v1/ready"):
        for operation in schema.get("paths", {}).get(path, {}).values():
            if isinstance(operation, dict):
                operation["security"] = []
    app.openapi_schema = schema
    return schema


app.openapi = _custom_openapi  # type: ignore[method-assign]


def _grant_minting_refused_handler(request: Request, exc: Exception) -> JSONResponse:
    """A redeemer asked to mint a grant (RMR-CR-002): a routing error, not a crash.

    503 with the fixed reason code: the request belongs on the PDP, and the
    redeemer holds nothing that could serve it.
    """
    return JSONResponse(status_code=503, content={
        "detail": "grant_minting_refused: this replica redeems decision grants "
                  "and cannot mint them; route this request to the PDP"})


@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler: converts any unhandled exception to a safe JSON 500.

    Ensures that raw exception messages (including DSNs, file paths, or secrets)
    never reach the client.  The correlation_id allows operators to correlate the
    sanitised response with the full stack trace in server logs.
    """
    return _unhandled_response(exc)


from remora.enforcement.token import (
    GrantMintingRefused as _GrantMintingRefused,
)

app.add_exception_handler(_GrantMintingRefused, _grant_minting_refused_handler)

_START_TIME = time.time()
_METRICS: dict[str, Any] = {
    "assess_total": 0,
    "assess_errors": 0,
    "auth_failures": 0,
    "review_total": 0,
    "follow_up_total": 0,
    "evidence_total": 0,
    "rerun_total": 0,
    "decision_counts": {
        "accept": 0,
        "verify": 0,
        "abstain": 0,
        "escalate": 0,
    },
    "decision_counts_by_risk": {},
    "total_elapsed_ms": 0.0,
    "latency_bucket_counts": {
        "100": 0,
        "250": 0,
        "500": 0,
        "1000": 0,
        "2000": 0,
        "+Inf": 0,
    },
    "oracle_cost_total_usd": 0.0,
    "oracle_calls_total": 0,
    "slo_breach_counts": {
        "latency_p95": 0,
        "escalation_rate": 0,
        "oracle_cost": 0,
    },
    # ── Enforcement path (/v1/execution) ────────────────────────────────────
    # Kept separate from the assess counters above on purpose: the advisory
    # plane and the enforcing plane answer different questions, and a pilot
    # needs to know which one produced a decision. Before these existed, a
    # deployment could run fifteen governed decisions and six real side
    # effects while every metric still read zero (found running the OT pilot
    # in production mode, 2026-08-04).
    "execution_assess_total": 0,
    "execution_decision_counts": {
        "accept": 0,
        "verify": 0,
        "abstain": 0,
        "escalate": 0,
    },
    "execution_approvals_total": 0,
    "execution_executes_total": 0,
    # Counted only after the dispatcher confirms a side effect actually
    # happened — authorised-to-run and did-run are different states, and
    # conflating them would let a dead dispatcher look healthy.
    "execution_tool_calls_executed": 0,
    "execution_refusals": {
        "binding_refused": 0,
        "approval_expired": 0,
        "approval_invalidated": 0,
        "pep_denied": 0,
        "tool_failed": 0,
        "no_dispatcher": 0,
        "unknown_tool": 0,
    },
}

#: Snapshot of the initial counter shape, so tests and long-lived processes can
#: reset without reconstructing the literal above.
_METRICS_INITIAL = deepcopy(_METRICS)


def reset_metrics() -> None:
    """Reset every counter to its initial value (test/support hook)."""
    _METRICS.clear()
    _METRICS.update(deepcopy(_METRICS_INITIAL))


def record_execution_assess(action: str) -> None:
    """Count one /v1/execution/assess decision."""
    _METRICS["execution_assess_total"] = _metric_int("execution_assess_total") + 1
    counts = _METRICS.setdefault("execution_decision_counts", {})
    if isinstance(counts, dict):
        key = str(action).strip().lower()
        counts[key] = int(counts.get(key, 0)) + 1


def record_execution_approval() -> None:
    _METRICS["execution_approvals_total"] = (
        _metric_int("execution_approvals_total") + 1
    )


def record_execution_execute(*, executed: bool, refusal: str | None = None) -> None:
    """Count one /v1/execution/execute call and what it actually did."""
    _METRICS["execution_executes_total"] = (
        _metric_int("execution_executes_total") + 1
    )
    if executed:
        _METRICS["execution_tool_calls_executed"] = (
            _metric_int("execution_tool_calls_executed") + 1
        )
        return
    if not refusal:
        return
    refusals = _METRICS.setdefault("execution_refusals", {})
    if isinstance(refusals, dict):
        key = str(refusal).strip().lower()
        # tool_failed_nonce_burned and friends collapse to their family so the
        # metric stays a bounded label set rather than growing per message.
        for known in ("binding_refused", "approval_expired",
                      "approval_invalidated", "pep_denied", "tool_failed",
                      "unknown_tool"):
            if key.startswith(known):
                key = known
                break
        else:
            key = key if key in refusals else "no_dispatcher"
        refusals[key] = int(refusals.get(key, 0)) + 1

_SLO_TARGETS = {
    "latency_p95_ms": float(os.getenv("REMORA_SLO_LATENCY_P95_MS", "2000")),
    "escalation_rate_max": float(os.getenv("REMORA_SLO_ESCALATION_RATE_MAX", "0.30")),
    "oracle_cost_per_assess_usd_max": float(os.getenv("REMORA_SLO_ORACLE_COST_PER_ASSESS_USD_MAX", "0.05")),
}
_LATENCY_BUCKETS_MS = [100.0, 250.0, 500.0, 1000.0, 2000.0]

# Complete capability vocabulary. admin is enumerated explicitly rather than
# holding a "*" wildcard (REM-023 step 9): least-privilege by construction, and
# a new capability is not silently granted to admin — it must be added here on
# purpose. Adding a capability elsewhere without listing it here will fail the
# _ALL_CAPABILITIES coverage test in tests/test_rbac_isolation.py.
_ALL_CAPABILITIES: frozenset[str] = frozenset({
    "assess", "evidence", "execute", "follow_up", "read", "rerun", "review",
    # RMR-AUD-004: recording an observed effect is separate from executing,
    # so the agent that ran a call does not attest to its effect.
    "verify_effect",
    # RMR-SEC-0001: presenting a lease to the executor's /dispatch-leased is
    # the authority domain's hop, not an agent action. It used to need only
    # "execute", which the agent-facing operator role holds, so an agent with
    # a copy of the lease key could dispatch calls policy had sent to review.
    "dispatch",
})

# Capabilities that belong to a service hop, never to a person or an agent.
# admin holds every capability except these: an administrator who could also
# present leases to the executor would be the single principal RMR-SEC-0001
# showed must not exist (in the OT pilot, the approver is an admin).
_SERVICE_ONLY_CAPABILITIES: frozenset[str] = frozenset({"dispatch"})

_BUILTIN_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": set(_ALL_CAPABILITIES - _SERVICE_ONLY_CAPABILITIES),
    "operator": {"assess", "evidence", "execute", "rerun", "read"},
    "reviewer": {"review", "follow_up", "read"},
    "domain_expert": {"review", "read"},
    "senior_authority": {"review", "read"},
    "soc_analyst": {"review", "read"},
    "legal_counsel": {"review", "read"},
    "viewer": {"read"},
    "effect_verifier": {"verify_effect", "read"},
    # X-23 (opt-in evidence resolution): resolving an unresolved safety signal is a different act
    # from approving a call. Held by this role alone; admin enumerates _ALL_CAPABILITIES, which
    # does not list it, so admin does not inherit it.
    "evidence_verifier": {"evidence_resolve", "read"},
    # The authority -> executor hop credential (REMORA_EXECUTION_TOKEN on the
    # authority side). It can present leases and nothing else.
    "dispatch_hop": {"dispatch"},
}


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _is_production_mode() -> bool:
    return _get_env_mode() == "production"


# ---------------------------------------------------------------------------
# Enabled surfaces
# ---------------------------------------------------------------------------
#
# This process serves two different products out of one app. The *execution*
# surface (/v1/execution/*) is policy-only: it makes governance decisions from
# declared contracts and a system of record, calls no model, and needs no
# network egress. The *assess* surface (/v1/assess, /v1/rerun) is the
# oracle-backed research path, which needs a real backend and a non-empty
# retrieval evidence store.
#
# Production mode used to demand all of it from everyone. A deployment that
# only governs tool calls still had to name an oracle backend it would never
# call and ship an evidence pack it would never retrieve, purely to get past
# startup — deploy/ot-pilot/docker-compose.yml does exactly that, and says so
# in a comment. Prerequisites for a surface nobody serves are not fail-closed,
# they are noise, and noise is what teaches operators to work around checks.
#
# A disabled surface is UNMOUNTED, not merely unchecked. Leaving the route
# reachable while dropping its prerequisites would be weakening a control
# rather than scoping one: /v1/assess would still answer, now with a mock
# oracle and an empty evidence store, in production.

SURFACE_EXECUTION = "execution"
SURFACE_ASSESS = "assess"
_KNOWN_SURFACES = frozenset({SURFACE_EXECUTION, SURFACE_ASSESS})

#: Paths that exist only on the assess surface. Kept as an explicit set, and
#: pinned by a test that every route is classified, so a new route cannot end
#: up silently reachable on a deployment that did not ask for its surface.
_ASSESS_SURFACE_PATHS = frozenset({"/v1/assess", "/v1/rerun"})


def enabled_surfaces() -> frozenset[str]:
    """Which product surfaces this process serves.

    Defaults to both, so an existing deployment that sets nothing keeps every
    route and every prerequisite it had. Naming a surface REMORA does not have
    is a startup failure rather than a silently ignored value: an operator who
    misspells ``execution`` must not get a server with no surfaces at all.
    """
    raw = os.getenv("REMORA_ENABLED_SURFACES", "").strip()
    if not raw:
        return frozenset(_KNOWN_SURFACES)
    requested = {part.strip().lower() for part in raw.split(",") if part.strip()}
    if not requested:
        raise RuntimeError(
            "REMORA_ENABLED_SURFACES is set but names no surface; "
            f"expected a comma-separated subset of {sorted(_KNOWN_SURFACES)}"
        )
    if unknown := requested - _KNOWN_SURFACES:
        raise RuntimeError(
            f"REMORA_ENABLED_SURFACES names unknown surface(s) {sorted(unknown)}; "
            f"expected a comma-separated subset of {sorted(_KNOWN_SURFACES)}"
        )
    return frozenset(requested)


def _normalize_oracle_backend(backend: str) -> str:
    raw = (backend or "").strip().lower()
    mapping = {
        "openrouter": "recommended",
        "local_vllm": "ollama",
    }
    return mapping.get(raw, raw)


#: Symmetric keys that sign authority. An HMAC key anyone can read signs
#: anything: the 2026-11-02 review forged a lease with the literal committed in
#: deploy/ot-pilot/docker-compose.yml and closed a valve (RMR-SEC-0001).
_SYMMETRIC_SIGNING_KEY_ENVS: tuple[str, ...] = (
    "REMORA_PDP_SIGNING_KEY",
    "REMORA_LEASE_SIGNING_KEY",
    "REMORA_AUDIT_SIGNING_KEY",
    "REMORA_ENVELOPE_SIGNING_KEY",
)
_MIN_SYMMETRIC_KEY_BYTES = 32
#: Placeholder shapes from documentation, examples and compose files. Matched
#: case-insensitively anywhere in the value.
_PLACEHOLDER_KEY_MARKERS: tuple[str, ...] = (
    "change-me", "changeme", "change_me", "replace-me", "example", "placeholder",
    "secret", "test-key", "dev-key", "pilot-",
)


def weak_symmetric_signing_keys(environ: Mapping[str, str]) -> list[str]:
    """Names of set symmetric signing keys that are placeholders or too short.

    Unset keys are not reported here; whether a key is required is the
    prerequisite check's business. A value counts as weak when it is shorter
    than 32 bytes or carries a placeholder marker, which covers every literal
    this repository has shipped (``pilot-*-key-change-me``).
    """
    weak: list[str] = []
    for name in _SYMMETRIC_SIGNING_KEY_ENVS:
        value = (environ.get(name) or "").strip()
        if not value:
            continue
        lowered = value.lower()
        if (len(value.encode("utf-8")) < _MIN_SYMMETRIC_KEY_BYTES
                or any(marker in lowered for marker in _PLACEHOLDER_KEY_MARKERS)):
            weak.append(name)
    return weak


def _validate_production_prerequisites() -> None:
    if not _is_production_mode():
        return

    missing: list[str] = []
    if not os.getenv("REMORA_API_BEARER_TOKEN", "").strip():
        missing.append("REMORA_API_BEARER_TOKEN")
    if not (
        os.getenv("REMORA_CONTROL_PLANE_DSN", "").strip()
        or os.getenv("REMORA_CONTROL_PLANE_DB", "").strip()
    ):
        missing.append("REMORA_CONTROL_PLANE_DSN (or REMORA_CONTROL_PLANE_DB)")
    if not _execution_state_dsn():
        # Without durable execution state the tenant audit chain, the review
        # queue and the PEP's consumed-jti ledger all live in process memory.
        # That is not merely a lost audit trail: a one-time execution grant
        # already consumed by one worker is accepted again by a second worker
        # or after a restart, because the ledger that refused the replay is
        # gone. Production must not run in that mode.
        if os.getenv("REMORA_STATE_ENDPOINT", "").strip():
            # The endpoint was admitted on its own until the #744 probes. It
            # keeps the review state and the grant, nonce, revocation and loop
            # ledgers, but the tenant audit chain and the dispatch outbox have
            # no adapter for it and stayed in process memory under a
            # configuration this guard called durable. Losing the outbox is
            # what lets a retry become a second execution.
            missing.append(
                "REMORA_PG_DSN or REMORA_CHAIN_DB (REMORA_STATE_ENDPOINT alone "
                "is not durable execution state: it stores the review queue "
                "and the grant, nonce, revocation and loop ledgers, but not "
                "the tenant audit chain or the dispatch outbox)"
            )
        else:
            missing.append(
                "REMORA_PG_DSN or REMORA_CHAIN_DB (durable execution state: "
                "tenant audit chain, review queue, dispatch outbox and "
                "one-time-grant ledger; REMORA_STATE_ENDPOINT may be added "
                "for the review queue and ledgers but is not sufficient alone)"
            )
    else:
        # Configured is not the same as durable. See the finding recorded in
        # docs/design/cloudflare-mcp-gateway-v1.md.
        _refuse_ephemeral_execution_state(missing)
    # Only the assess surface consults an oracle. Demanding a backend from a
    # deployment that does not serve /v1/assess taught it to name one at
    # random, which is worse than not asking.
    serves_assess = SURFACE_ASSESS in enabled_surfaces()
    if serves_assess and not os.getenv("REMORA_ORACLE_BACKEND", "").strip():
        missing.append("REMORA_ORACLE_BACKEND")
    if not os.getenv("REMORA_API_TOKENS", "").strip():
        missing.append(
            "REMORA_API_TOKENS (required in production for tenant isolation; "
            "set REMORA_ENV=development to use single-token mode)"
        )
    # Without these the chain is tamper-EVIDENT in name only: envelope audit
    # records are written with signature=None and PDP tokens are unsigned, so
    # nothing distinguishes an authentic record from a fabricated one. The
    # durability check above keeps the chain; these keep it attributable.
    if not os.getenv("REMORA_ENVELOPE_SIGNING_KEY", "").strip():
        missing.append(
            "REMORA_ENVELOPE_SIGNING_KEY (audit records are written unsigned "
            "without it)"
        )
    if not (os.getenv("REMORA_PDP_SIGNING_KEY", "").strip()
            or os.getenv("REMORA_PDP_SIGNING_KEY_ED25519_PRIVATE", "").strip()
            or os.getenv("REMORA_PDP_VERIFY_KEYS_ED25519", "").strip()):
        missing.append(
            "REMORA_PDP_SIGNING_KEY or REMORA_PDP_SIGNING_KEY_ED25519_PRIVATE "
            "(PDP decision tokens are unsigned without it; the PEP cannot verify "
            "their origin), or REMORA_PDP_VERIFY_KEYS_ED25519 on a redeemer"
        )
    # The same argument, applied to the object that actually authorises a side
    # effect. Found by the unsigned-issuance audit (NEGATIVE_RESULTS section 44):
    # this list required the envelope and token keys on the stated grounds that
    # unsigned records are indistinguishable from fabricated ones, and then
    # omitted the ExecutionLease -- so a production deployment could run with no
    # lease signing material at all and issue every lease unsigned. Execution
    # then fails closed at verify(), which is why this was not exploitable; a
    # fail-closed prerequisite that omits the most consequential of the three
    # keys is still not doing the job it claims.
    #
    # Any lease key material satisfies it, signing OR verification.
    #
    # The first version of this check required SIGNING material, which assumed
    # every production process issues leases. Under the ADR-A custody split it
    # does not: the execution domain holds only the public verification key --
    # that absence IS the security property -- and the check refused to start
    # the very topology it shipped alongside. Found by deploying it (see
    # NEGATIVE_RESULTS section 45).
    #
    # The intent is unchanged and is what the three cases below express: a
    # production deployment must not be silently unable to establish lease
    # authenticity in either direction.
    #
    #   private key present  -> can issue, and can verify what it issued
    #   public key present   -> can verify; cannot issue, which is correct
    #                           for an execution-only domain
    #   HMAC key present     -> mid-migration, does both
    #   none of the above    -> leases are unsigned or unverifiable. Refuse.
    #
    # An Ed25519 private key remains the stronger posture, and a deployment
    # mid-migration legitimately has only the HMAC key, so neither is compelled
    # here.
    if not (
        os.getenv("REMORA_LEASE_SIGNING_KEY", "").strip()
        or os.getenv("REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE", "").strip()
        or os.getenv("REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC", "").strip()
    ):
        missing.append(
            "REMORA_LEASE_SIGNING_KEY, "
            "REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE (authority domain) or "
            "REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC (execution domain) "
            "(without lease key material, leases are issued unsigned or "
            "cannot be verified, and the dispatcher refuses every call)"
        )

    if missing:
        vars_txt = ", ".join(missing)
        raise RuntimeError(
            "REMORA API production mode fail-closed: missing required env vars: "
            f"{vars_txt}."
        )

    weak = weak_symmetric_signing_keys(os.environ)
    if weak:
        raise RuntimeError(
            "REMORA API production mode fail-closed: signing key(s) that anyone "
            f"can know or guess: {', '.join(weak)}. Generate random keys of at "
            f"least {_MIN_SYMMETRIC_KEY_BYTES} bytes (the OT pilot's "
            "deploy/ot-pilot/init_tokens.py does this) (RMR-SEC-0001)."
        )

    if _env_flag("REMORA_API_ALLOW_MOCK_ORACLES", default=False):
        raise RuntimeError(
            "REMORA API production mode fail-closed: mock oracles are disabled. "
            "Unset REMORA_API_ALLOW_MOCK_ORACLES and configure a real oracle backend."
        )

    if serves_assess:
        backend = _normalize_oracle_backend(os.getenv("REMORA_ORACLE_BACKEND", ""))
        if backend in {"", "mock", "auto"}:
            raise RuntimeError(
                "REMORA API production mode fail-closed: REMORA_ORACLE_BACKEND must be an explicit non-mock backend."
            )


#: Opt-out for a demonstration deployment on storage that does not persist.
#: The value names the consequence deliberately: a bare truthy flag is easy to
#: set without reading, and this one is not.
EPHEMERAL_ACK_ENV = "REMORA_ACCEPT_EPHEMERAL_STATE"
EPHEMERAL_ACK_VALUE = "grants-become-replayable"

#: Filesystems that are a container's own writable layer or live in memory.
#: A SQLite file on one of these is discarded when the instance restarts, so
#: the one-time-grant ledger that refuses a replayed grant goes with it.
#: Deliberately a small, named list: a guard that refuses everything it does
#: not recognise would reject storage it knows nothing bad about.
_EPHEMERAL_FSTYPES = frozenset({
    "overlay", "overlayfs", "aufs", "tmpfs", "ramfs", "rootfs",
})


def is_ephemeral_filesystem_type(fstype: str | None) -> bool:
    """Whether ``fstype`` is known not to survive a restart.

    Unknown and ``None`` are not ephemeral. The guard reports what it can
    establish; it does not resolve uncertainty by assumption.
    """
    if not fstype:
        return False
    return fstype.strip().lower() in _EPHEMERAL_FSTYPES


def _mount_filesystem_type(path: os.PathLike[str] | str) -> str | None:
    """Filesystem type backing ``path``, read from the Linux mount table.

    Returns None where it cannot be established — a platform without
    ``/proc/mounts``, or a path outside every mount point listed there.
    """
    try:
        with open("/proc/mounts", encoding="utf-8") as handle:
            mounts = [line.split() for line in handle]
    except OSError:
        return None

    try:
        target = os.path.realpath(path)
    except OSError:
        return None

    best_point, best_type = "", None
    for fields in mounts:
        if len(fields) < 3:
            continue
        point, fstype = fields[1], fields[2]
        # /proc/mounts octal-escapes spaces and similar in mount points.
        point = point.replace("\040", " ")
        if (target == point or target.startswith(point.rstrip("/") + "/"))                 and len(point) >= len(best_point):
            best_point, best_type = point, fstype
    return best_type


def filesystem_type_for(path: os.PathLike[str] | str) -> str | None:
    """Filesystem type for ``path``, walking up to the nearest existing ancestor.

    On a first start the database file does not exist yet, so the question is
    really about the directory it would be created in.
    """
    candidate = Path(path).expanduser()
    try:
        candidate = candidate.resolve(strict=False)
    except OSError:
        pass  # an unresolvable path is used as given
    for parent in [candidate, *candidate.parents]:
        if parent.exists():
            return _mount_filesystem_type(parent)
    return None


def _refuse_ephemeral_execution_state(missing: list[str]) -> None:
    """Refuse a durable-state path that lives on storage that does not persist.

    ``REMORA_PG_DSN`` is a network service and durable relative to the process
    that connects to it; only the SQLite path is a local-storage question.

    This exists because the earlier check tested whether a path had been
    *configured* rather than whether the storage behind it *persists*, and a
    Cloudflare Containers deployment passed it while keeping the audit chain
    and the grant ledger on a writable layer that is discarded on restart.
    """
    if os.getenv("REMORA_PG_DSN", "").strip():
        return
    # A state endpoint is a network service like a DSN: the storage behind it
    # is not this container's filesystem, so probing the filesystem would say
    # nothing about it.
    chain_db = os.getenv("REMORA_CHAIN_DB", "").strip()
    if not chain_db:
        return
    # Configured, and a file path, and still not durable: an in-memory
    # database is empty on every per-operation connect. Refused here so a
    # deployment learns it at startup rather than at the first replay.
    from remora.persistence.sqlite_path import refuse_memory_db
    try:
        refuse_memory_db(chain_db, what="REMORA_CHAIN_DB")
    except ValueError as exc:
        missing.append(str(exc))
        return

    fstype = filesystem_type_for(chain_db)
    if not is_ephemeral_filesystem_type(fstype):
        return

    # A demonstration deployment may run on ephemeral storage, but only where
    # someone has said so in a way that cannot be mistaken for a default. The
    # required value names the consequence rather than being a bare truthy
    # flag, so it cannot be copied into a real deployment without reading what
    # it says. It is recorded in the startup log.
    if os.getenv(EPHEMERAL_ACK_ENV, "").strip() == EPHEMERAL_ACK_VALUE:
        logger.warning(
            "%s: execution state is on a %s filesystem at %s and will not "
            "survive a restart. A consumed one-time grant becomes replayable. "
            "This deployment is not a pilot.",
            EPHEMERAL_ACK_ENV, fstype, chain_db,
        )
        return

    missing.append(
        f"REMORA_CHAIN_DB ({chain_db}) is on a {fstype} filesystem, which "
        "does not survive a restart. The tenant audit chain, the review queue "
        "and the one-time-grant ledger would be discarded with it, so a grant "
        "already consumed would be accepted again — the replay this check "
        "exists to prevent. Use REMORA_PG_DSN, or put the file on storage "
        f"that persists. A demonstration deployment that accepts this may set "
        f"{EPHEMERAL_ACK_ENV}={EPHEMERAL_ACK_VALUE}"
    )


def _execution_state_dsn() -> str:
    """Return the configured durable backing store for execution-layer state.

    The execution layer (``servers/execution_api.py``) keeps the per-tenant
    audit chain, the review queue, the dispatch outbox and the PEP's
    consumed-jti ledger. All of them are durable only when ``REMORA_PG_DSN``
    or ``REMORA_CHAIN_DB`` is set. The Worker state endpoint makes the review
    state and the ledgers durable, not the chain or the outbox, so it does not
    count here on its own
    (it did until the #744 probes). Empty string means no durable store.
    """
    return (
        os.getenv("REMORA_PG_DSN", "").strip()
        or os.getenv("REMORA_CHAIN_DB", "").strip()
    )


def _execution_state_backend() -> str:
    """Name the execution-layer state backend.

    ``postgres`` and ``sqlite`` are durable for every execution store.
    ``state_endpoint_partial`` means the review state and ledgers are durable
    while the chain and outbox are in process; it used to be reported as
    ``in_process`` although the endpoint's ledgers were not.
    """
    if os.getenv("REMORA_PG_DSN", "").strip():
        return "postgres"
    if os.getenv("REMORA_CHAIN_DB", "").strip():
        return "sqlite"
    if os.getenv("REMORA_STATE_ENDPOINT", "").strip():
        return "state_endpoint_partial"
    return "in_process"


def _sqlite_path_from_dsn(dsn: str) -> str | None:
    """Return the file path for a SQLite DSN, or None if it is not one.

    What follows ``sqlite:``, ``sqlite://`` or ``sqlite:///`` is the path, so
    ``sqlite:///cp.db`` is relative to the working directory and an absolute
    path takes a fourth slash (``sqlite:////var/remora/cp.db``), as in
    SQLAlchemy. This mirrors how the tenant chain is configured via
    REMORA_CHAIN_DB. Everything else (postgres://, postgresql://, ...) is not
    a SQLite DSN.
    """
    lowered = dsn.lower()
    for prefix in ("sqlite:///", "sqlite://", "sqlite:"):
        if lowered.startswith(prefix):
            return dsn[len(prefix):] or ":memory:"
    return None


def _make_control_plane_store() -> tuple[ControlPlaneStore, str]:
    """Select the control-plane store.

    Precedence: REMORA_CONTROL_PLANE_DSN (postgres or sqlite:) →
    REMORA_CONTROL_PLANE_DB (SQLite path) → in-memory.

    The in-memory store is NOT an audit store — envelopes die with the
    process. It is therefore refused in production, and the chosen backend
    plus its durability are surfaced on /v1/metrics and /v1/policy/version
    so a volatile fallback can never masquerade as an audit trail.
    """
    dsn = os.getenv("REMORA_CONTROL_PLANE_DSN", "").strip()
    if dsn:
        sqlite_path = _sqlite_path_from_dsn(dsn)
        if sqlite_path is not None:
            try:
                return SQLiteControlPlaneStore(db_path=sqlite_path), "sqlite"
            except Exception as exc:
                if _is_production_mode():
                    raise RuntimeError(
                        "REMORA API production mode fail-closed: unable to initialize "
                        "SQLiteControlPlaneStore from REMORA_CONTROL_PLANE_DSN."
                    ) from exc
                return InMemoryControlPlaneStore(), "in_memory_fallback"
        try:
            return PostgresControlPlaneStore(dsn=dsn), "postgres"
        except Exception as exc:
            if _is_production_mode():
                raise RuntimeError(
                    "REMORA API production mode fail-closed: unable to initialize "
                    "PostgresControlPlaneStore from REMORA_CONTROL_PLANE_DSN."
                ) from exc
            # Fail open to in-memory for local dev if optional deps/backing DB are absent.
            return InMemoryControlPlaneStore(), "in_memory_fallback"

    sqlite_db = os.getenv("REMORA_CONTROL_PLANE_DB", "").strip()
    if sqlite_db:
        try:
            return SQLiteControlPlaneStore(db_path=sqlite_db), "sqlite"
        except Exception as exc:
            if _is_production_mode():
                raise RuntimeError(
                    "REMORA API production mode fail-closed: unable to initialize "
                    "SQLiteControlPlaneStore from REMORA_CONTROL_PLANE_DB."
                ) from exc
            return InMemoryControlPlaneStore(), "in_memory_fallback"

    if _is_production_mode():
        raise RuntimeError(
            "REMORA API production mode fail-closed: REMORA_CONTROL_PLANE_DSN "
            "(or REMORA_CONTROL_PLANE_DB for a single-node SQLite trail) is required."
        )
    return InMemoryControlPlaneStore(), "in_memory"


_get_env_mode()  # an unknown REMORA_ENV refuses startup here (RMR-CR-003)
_validate_production_prerequisites()


def _warn_if_development_mode() -> None:
    if _get_env_mode() in _DEV_ENV_VALUES:
        logger.warning(
            "REMORA API is running in development mode (REMORA_ENV unset or "
            "'development'): in single-token mode the X-Remora-Role header is "
            "trusted, and without credentials every request is refused unless "
            "REMORA_ALLOW_UNAUTHENTICATED_DEV=1 opts in to the read-only "
            "('default', 'viewer') fallback. Not for production; set "
            "REMORA_ENV=production."
        )


_warn_if_development_mode()


def _validate_deployment_tool_metadata() -> None:
    """Refuse to start on a configured-but-unusable tool declaration.

    Checked in every environment, not only production. The failure mode this
    prevents is an operator who believes their tools are classified while the
    file silently failed to load: every one of them would run at the
    critical/unknown floor, the deployment would look like policy is refusing
    its work, and nothing would say the classification never loaded.
    """
    from remora.toolcall.deployment_registry import (
        ENV_VAR as _TOOL_METADATA_ENV,
    )
    from remora.toolcall.deployment_registry import (
        load_deployment_tool_metadata,
    )

    if not os.getenv(_TOOL_METADATA_ENV, "").strip():
        return
    declared = load_deployment_tool_metadata()  # raises on anything untrusted
    # Issue #1233: with a signed ToolSpec bundle configured too, the two must
    # agree on action_type and risk_tier for every tool both name.
    from remora.execution.authorization import load_toolspec_bundle
    from remora.toolcall.deployment_registry import cross_check_toolspec

    cross_check_toolspec(declared, load_toolspec_bundle(os.environ))
    logging.getLogger("remora.api").info(
        "deployment tool metadata loaded: %d tool(s) classified from %s",
        len(declared), os.getenv(_TOOL_METADATA_ENV, ""),
    )


_validate_deployment_tool_metadata()


def _validate_strict_profile_at_startup() -> None:
    """A strict profile refuses to START, not to serve its first request.

    The prerequisite check used to run lazily, from the first metadata or
    policy-bundle lookup. Under a strict profile it now runs at import, so a
    contract the configuration does not meet (a missing BindingPolicy, a
    REQUIRED binding without its comparator) stops the process here.
    """
    from remora.profiles import STRICT_PROFILES, current_runtime_profile

    if current_runtime_profile() in STRICT_PROFILES:
        from remora.toolcall.runtime_profile import (
            validate_runtime_profile_prerequisites,
        )

        validate_runtime_profile_prerequisites()


_validate_strict_profile_at_startup()
_CONTROL_PLANE_STORE, _CONTROL_PLANE_BACKEND = _make_control_plane_store()
_CONTROL_PLANE_DURABLE = bool(getattr(_CONTROL_PLANE_STORE, "durable", False))
if not _CONTROL_PLANE_DURABLE:
    # Mode degradation must be recorded, never silent: on this backend every
    # DecisionEnvelope is lost at process exit, so nothing produced here is
    # admissible as an audit trail (shadow mode included).
    logger.warning(
        "control-plane backend %r is NOT durable: DecisionEnvelopes are lost on "
        "restart and must not be treated as an audit trail. Set "
        "REMORA_CONTROL_PLANE_DSN (postgres) or REMORA_CONTROL_PLANE_DB (sqlite).",
        _CONTROL_PLANE_BACKEND,
    )
_TRACER = get_remora_tracer(service_name="remora-api")


def _metric_int(name: str) -> int:
    v = _METRICS.get(name, 0)
    return int(v) if isinstance(v, (int, float)) else 0


def _metric_float(name: str) -> float:
    v = _METRICS.get(name, 0.0)
    return float(v) if isinstance(v, (int, float)) else 0.0


def _dict_metric(name: str) -> dict[str, Any]:
    v = _METRICS.get(name, {})
    return v if isinstance(v, dict) else {}


def _deep_merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        base_value = merged.get(key)
        if isinstance(base_value, dict) and isinstance(value, dict):
            merged[key] = _deep_merge_dict(base_value, value)
        else:
            merged[key] = value
    return merged


#: Installed package root. In a checkout this is the repository root; from a
#: wheel it is site-packages, where `schemas/` is force-included at the same
#: top-level position (REM-045). Defined HERE rather than further down because
#: _load_risk_profile_config runs at import and needs it — it used to be
#: declared after its first use, which is why that loader resolved paths
#: against the working directory instead.
_REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_risk_profile_config() -> dict[str, Any]:
    # Package-relative, not CWD-relative. `schemas/` is force-included in the
    # wheel at the same top-level position it has in a checkout (REM-045), so
    # _REPO_ROOT resolves it correctly in BOTH install modes — which was the
    # whole point of shipping it. Resolving "schemas/risk-profiles.yaml"
    # against the working directory undid that: an editable install run from
    # the repo root found it by coincidence, and a wheel install running from
    # anywhere else refused to start in production mode with "risk profile
    # config file is missing" while the file sat in site-packages.
    #
    # Its neighbours (_policy_component_hashes) already used _REPO_ROOT. This
    # was the one that did not.
    override = os.getenv("REMORA_RISK_PROFILE_PATH", "").strip()
    cfg_path = (Path(override).resolve() if override
                else (_REPO_ROOT / "schemas" / "risk-profiles.yaml").resolve())
    if not cfg_path.exists():
        if _is_production_mode():
            raise RuntimeError(
                "REMORA API production mode fail-closed: risk profile config "
                f"file is missing (looked in {cfg_path}). Set "
                f"REMORA_RISK_PROFILE_PATH if it lives elsewhere."
            )
        return {}

    try:
        import yaml  # type: ignore[import-not-found]

        payload = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    except Exception as exc:
        if _is_production_mode():
            raise RuntimeError(
                "REMORA API production mode fail-closed: unable to parse risk profile config."
            ) from exc
        return {}

    return payload if isinstance(payload, dict) else {}


_RISK_PROFILE_CONFIG = _load_risk_profile_config()


def _make_retrieval_provider() -> StaticJsonlEvidenceProvider | None:
    runtime_path = Path(
        os.getenv(
            "REMORA_RUNTIME_EVIDENCE_JSONL",
            "datasets/remora_knowledge_v1/evidence_packs/runtime_evidence_objects.jsonl",
        )
    ).resolve()
    fallback_path = Path(
        os.getenv(
            "REMORA_BASE_EVIDENCE_JSONL",
            "datasets/remora_knowledge_v1/evidence_packs/evidence_objects.jsonl",
        )
    ).resolve()

    chosen = runtime_path if runtime_path.exists() else fallback_path
    provider = StaticJsonlEvidenceProvider(
        jsonl_path=chosen,
        top_k=max(1, int(os.getenv("REMORA_RETRIEVAL_TOP_K", "5"))),
    )

    if provider.store_size == 0:
        # The store backs retrieval on /v1/assess only. A deployment serving
        # just the execution surface never reads it, and requiring one made it
        # ship a pack it would never open.
        if _is_production_mode() and SURFACE_ASSESS in enabled_surfaces():
            raise RuntimeError(
                "REMORA API production mode fail-closed: retrieval evidence store is empty."
            )
        return None
    return provider


_RETRIEVAL_EVIDENCE_PROVIDER = _make_retrieval_provider()


def _sha256_file(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return f"sha256:{digest}"


from remora.policy.versioning import compute_policy_bundle_hash

#: Canonical policy source set (7 files, remora/policy/versioning.py) hashed
#: once at import — the files are static at runtime. Hashing decision_engine.py
#: alone let a thresholds.py change move governance outcomes while leases kept
#: verifying, and the audit trail kept recording, the old policy identity.
#: Resolution failure here must stop startup: an unhashable policy set may not
#: serve decisions.
_POLICY_SOURCE_BUNDLE_HASH = "sha256:" + compute_policy_bundle_hash()


def _tool_registry_component_hash() -> str:
    """Identity of the effective tool policy (F-03 slice 2).

    Covers the authoritative TOOL_REGISTRY metadata (risk/action/domain per
    tool) plus, for each configured deployment module
    (REMORA_TOOL_REGISTRY_MODULE, REMORA_SEMANTIC_BUNDLE_MODULE), the module
    spec string and a digest of its source — resolved without importing, so
    hashing has no side effects. A module that cannot be resolved is recorded
    as an explicit marker: it must move the hash, not vanish from it.
    """
    import importlib.util

    from servers.execution_api import TOOL_REGISTRY

    hasher = hashlib.sha256()
    hasher.update(json.dumps(TOOL_REGISTRY, sort_keys=True,
                             separators=(",", ":")).encode("utf-8"))
    for env_name in ("REMORA_TOOL_REGISTRY_MODULE", "REMORA_SEMANTIC_BUNDLE_MODULE"):
        spec = os.getenv(env_name, "").strip()
        hasher.update(f"|{env_name}={spec}".encode())
        if not spec:
            continue
        try:
            found = importlib.util.find_spec(spec)
            origin = getattr(found, "origin", None)
            digest = (hashlib.sha256(Path(origin).read_bytes()).hexdigest()
                      if origin and Path(origin).is_file() else "no-source")
        except (ImportError, OSError, TypeError, ValueError):
            digest = "unresolved"
        hasher.update(f":{digest}".encode())

    # Deployment-declared tool risk metadata (REMORA_TOOL_METADATA_FILE).
    # It changes what a tool IS to the policy engine, so it belongs in the
    # signed identity: editing the file moves this hash, and every lease
    # issued under the old classification stops verifying. Relabelling a
    # tool must not be a way to keep executing under an authorization
    # granted before the relabel.
    from remora.toolcall.deployment_registry import (
        ENV_VAR as _TOOL_METADATA_ENV,
    )
    from remora.toolcall.deployment_registry import (
        deployment_registry_digest,
    )
    hasher.update(
        f"|{_TOOL_METADATA_ENV}={deployment_registry_digest()}".encode()
    )
    return "sha256:" + hasher.hexdigest()


#: Every engine flag that changes which decisions are reachable. Adding a
#: flag to RemoraDecisionEngine without adding it here reintroduces the gap
#: this hash exists to close, so tests/test_policy_identity.py asserts the
#: two stay in step.
ENGINE_IDENTITY_FLAGS: tuple[str, ...] = (
    "low_consequence_accept",
    "grounded_read_accept",
    # Owner decision 2026-11-03: the grounded-read path may fire for a
    # production target. It widens the reachable ACCEPT set, so it is part
    # of the identity.
    "grounded_read_in_production",
    # Issue #35: with the execution profile on, a probabilistic signal can
    # structurally never produce ACCEPT. Omitting it meant the enforcing and
    # the legacy surface reported the same policy identity while routing the
    # same call differently.
    "execution_profile",
    "semantic_authority_floor",
    # Stricter only, but it changes which decisions are reachable: a
    # deployment that turns it on must report another policy identity.
    "strict_monotone",
    # Issue #1233: the bounded-write path, its tier ceiling and whether it
    # needs a resolved intent each widen or narrow the reachable ACCEPT set.
    "bounded_write_accept",
    "bounded_write_medium_tier",
    "bounded_write_intent_optional",
)
#: Flags added after identities were published. Hashed only when on, so a
#: deployment that leaves them off keeps the identity it already reported.
_IDENTITY_FLAGS_HASHED_WHEN_ON: frozenset[str] = frozenset({
    "strict_monotone", "bounded_write_accept", "bounded_write_medium_tier",
    "bounded_write_intent_optional"})


def engine_mode_identity(engine: Any) -> dict[str, bool]:
    """The ACCEPT-path flags of one engine, as hashed into its identity.

    Reads with ``vars()`` rather than ``getattr(..., False)`` on purpose: a
    renamed or removed flag must raise here, not silently report "off" and
    freeze a stable, wrong hash.
    """
    state = vars(engine)
    return {name: bool(state[name]) for name in ENGINE_IDENTITY_FLAGS
            if name not in _IDENTITY_FLAGS_HASHED_WHEN_ON or state[name]}


def _execution_engine_mode_flags() -> dict[str, bool]:
    """The enforcing surface's ACCEPT-path flags.

    The single place this module reaches into ``servers.execution_api``. The
    import is function-local because the dependency is genuinely circular —
    the execution surface owns the enforcing engine, and this module reports
    on it — and crossing that edge once keeps the cycle legible.
    """
    from servers.execution_api import _ENGINE

    return engine_mode_identity(_ENGINE)


def _engine_mode_component_hash(
    engine: Any | None = None, *, surface: str = SURFACE_EXECUTION
) -> str:
    """Identity of the engine's opt-in ACCEPT paths, per surface.

    The policy source bundle hashes the *code*; these flags decide which of
    that code can fire. A deployment that turns on an ACCEPT path is running a
    different policy than one that has not, and a lease issued before the flip
    must not keep verifying after it. Hashing the source alone left exactly
    that gap: same files, different decisions, identical hash.

    The surface is part of the identity because the two are not the same
    engine. ``/v1/execution`` runs :class:`RemoraDecisionEngine` under the
    execution profile; ``/v1/assess`` runs the :class:`~remora.engine.Remora`
    consensus pipeline, which has no such flags at all. Reporting the
    execution engine's flags for an assess envelope claimed a configuration
    that decision never ran under.
    """
    if surface == SURFACE_ASSESS:
        modes: dict[str, Any] = {
            "surface": SURFACE_ASSESS,
            "decision_path": "remora.engine.Remora",
            "note": "consensus pipeline; RemoraDecisionEngine ACCEPT flags do "
                    "not apply to this surface",
        }
    else:
        flags = (
            _execution_engine_mode_flags() if engine is None
            else engine_mode_identity(engine)
        )
        modes = {"surface": SURFACE_EXECUTION, **flags}

    canonical = json.dumps(modes, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _policy_component_hashes(
    *, surface: str = SURFACE_EXECUTION
) -> dict[str, str | None]:
    """Policy identity for one surface.

    ``surface`` selects which decision path the engine-mode component
    describes; see :func:`_engine_mode_component_hash`.
    """
    policy_engine_hash = _POLICY_SOURCE_BUNDLE_HASH
    risk_profile_hash = _sha256_file(_REPO_ROOT / "schemas" / "risk-profiles.yaml")
    schema_hash = _sha256_file(_REPO_ROOT / "schemas" / "decision_envelope_schema.yaml")
    tool_registry_hash = _tool_registry_component_hash()
    engine_mode_hash = _engine_mode_component_hash(surface=surface)

    opa_policy_hash = None
    opa_path_env = os.getenv("REMORA_OPA_POLICY_PATH", "").strip()
    if opa_path_env:
        opa_path = Path(opa_path_env)
        if not opa_path.is_absolute():
            opa_path = (_REPO_ROOT / opa_path).resolve()
        opa_policy_hash = _sha256_file(opa_path)

    # Cumulative limits are policy: a grant decided under one set of limits
    # must not be redeemed under another, or under none (a rollback that
    # turned the limits off would otherwise let approved calls run unbounded).
    limits_policy_hash = None
    limits_env = os.getenv("REMORA_LIMITS_FILE", "").strip()
    if limits_env:
        limits_policy_hash = _sha256_file(Path(limits_env))

    parts = [v for v in (policy_engine_hash, risk_profile_hash, schema_hash,
                         tool_registry_hash, engine_mode_hash,
                         opa_policy_hash, limits_policy_hash) if v]
    composite = None
    if parts:
        composite = "sha256:" + hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()

    return {
        "policy_hash": composite,
        "policy_engine_hash": policy_engine_hash,
        "risk_profile_hash": risk_profile_hash,
        "schema_hash": schema_hash,
        "tool_registry_hash": tool_registry_hash,
        "engine_mode_hash": engine_mode_hash,
        "opa_policy_hash": opa_policy_hash,
        "limits_policy_hash": limits_policy_hash,
    }


#: Trust-base elements a decision depends on that this deployment does NOT
#: digest. Declared rather than omitted: a record that lists what it covers and
#: stays silent about the rest reads as complete coverage, which is the failure
#: an evidence layer exists to prevent. Named here so adding a digest for one
#: is a visible change to this tuple rather than an invisible improvement.
#:
#: adapter_state and delegation_state are the two the enforcement path actually
#: resolves at dispatch and cannot currently name in a record.
UNCOVERED_TRUST_BASE: tuple[str, ...] = (
    "adapter_state",
    "delegation_state",
)

#: Component name in the record -> key in :func:`_policy_component_hashes`.
#: The record uses names rather than the internal `_hash` suffixes because the
#: value is a digest either way, and the name is what a verifier joins on.
_COVERAGE_COMPONENTS: tuple[tuple[str, str], ...] = (
    ("policy_engine", "policy_engine_hash"),
    ("risk_profile", "risk_profile_hash"),
    ("envelope_schema", "schema_hash"),
    ("tool_registry", "tool_registry_hash"),
    ("engine_mode", "engine_mode_hash"),
    ("opa_policy", "opa_policy_hash"),
    ("cumulative_limits", "limits_policy_hash"),
)


def policy_coverage_block(*, surface: str = SURFACE_EXECUTION) -> dict[str, Any]:
    """Per-component trust-base identity, plus what it does not reach.

    ``policy_bundle_hash`` is a composite over six components. It answers
    "did the trust base differ" and can never answer "which part of it", so
    two independently signed records carrying only the composite cannot be
    joined component by component: a verifier learns that the views diverged
    and nothing about where. Recording the components makes that join
    constructible.

    ``not_covered`` is the other half and the reason this is a block rather
    than five more sibling fields. A record listing digests and saying nothing
    else reads as complete coverage of the trust base. It is not: the adapter
    and delegation state the enforcement path resolves at dispatch have no
    digest here. Declaring the absence keeps a relying party from inferring a
    guarantee the record does not make.

    A component that is configured but absent -- OPA with no policy path set --
    carries ``None`` rather than being dropped. Present-and-unset and
    not-a-component-here are different facts and must not collapse.
    """
    hashes = _policy_component_hashes(surface=surface)
    return {
        "covers": {name: hashes.get(key) for name, key in _COVERAGE_COMPONENTS},
        "not_covered": list(UNCOVERED_TRUST_BASE),
    }


class AuditChainLookupError(RuntimeError):
    """The tenant's chain head exists but could not be read.

    Distinct from "this tenant has no records yet". Collapsing the two lets a
    failed or malformed lookup restart the chain at genesis with no signal —
    the precise tampering shape a hash chain exists to expose.
    """


def _latest_tenant_audit_hash(tenant_id: str) -> str | None:
    """Return the tenant's chain head, or ``None`` when the tenant has none.

    Raises :class:`AuditChainLookupError` when the store returned a record
    from which no usable hash could be read. A record without a linkable hash
    is a broken chain, not a new one.
    """
    latest = _CONTROL_PLANE_STORE.get_latest_audit_record_for_tenant(tenant_id=tenant_id)
    if latest is None:
        return None
    if not isinstance(latest, dict):
        raise AuditChainLookupError(
            f"control-plane store returned {type(latest).__name__} for the "
            f"latest audit record; expected a mapping or None"
        )
    envelope_hash = latest.get("envelope_audit_hash")
    if isinstance(envelope_hash, str) and envelope_hash.strip():
        return envelope_hash
    state_hash = latest.get("state_hash")
    if isinstance(state_hash, str) and state_hash.strip():
        return state_hash
    raise AuditChainLookupError(
        "latest audit record carries neither envelope_audit_hash nor "
        "state_hash; refusing to restart the tenant chain at genesis"
    )


def _sign_envelope_audit_hash(audit_hash: str) -> str | None:
    key = os.getenv("REMORA_ENVELOPE_SIGNING_KEY", "").strip()
    if not key:
        return None
    return hmac.new(
        key.encode("utf-8"),
        audit_hash.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


# The canonicalisation and chain-hash functions live in
# remora/governance/envelope_verify.py so verifiers outside this server can
# recompute a stored v3 envelope (SEC-01). Aliased here for the existing
# call sites and tests.
from remora.governance.envelope_verify import (
    canonical_envelope_for_hash,
    verify_stored_envelope,
)
from remora.governance.envelope_verify import (
    compute_envelope_chain_hash as _compute_envelope_chain_hash,
)

_canonical_envelope_for_hash = canonical_envelope_for_hash


class _SealedAuditDict(dict):
    """Audit block after sealing: any write is a pipeline bug, not input.

    A dict subclass rather than ``MappingProxyType`` so the persistence path
    (``json.dumps``) and verification path (``deepcopy``) keep working on the
    sealed block; both produce plain, unsealed copies.
    """

    _sealed = False

    def _require_unsealed(self) -> None:
        if self._sealed:
            raise RuntimeError(
                "envelope audit block is sealed: a write after "
                "_seal_envelope_audit would land outside the hash and HMAC "
                "(SR-01). Populate the field before sealing instead."
            )

    def __setitem__(self, key: Any, value: Any) -> None:
        self._require_unsealed()
        super().__setitem__(key, value)

    def __delitem__(self, key: Any) -> None:
        self._require_unsealed()
        super().__delitem__(key)

    def pop(self, *args: Any) -> Any:
        self._require_unsealed()
        return super().pop(*args)

    def popitem(self) -> Any:
        self._require_unsealed()
        return super().popitem()

    def clear(self) -> None:
        self._require_unsealed()
        super().clear()

    def update(self, *args: Any, **kwargs: Any) -> None:
        self._require_unsealed()
        super().update(*args, **kwargs)

    def setdefault(self, *args: Any) -> Any:
        self._require_unsealed()
        return super().setdefault(*args)

    def __ior__(self, other: Any) -> Any:  # type: ignore[misc]  # dict.__or__ stays inherited
        # ``audit |= {...}`` bypasses update(); guard it too.
        self._require_unsealed()
        return super().__ior__(other)

    def __reduce__(self) -> tuple:
        # Copies (deepcopy/pickle) come out as plain unsealed dicts: sealing
        # guards the live pipeline block, not copies of its content. Without
        # this, deepcopy would restore the sealed flag before re-adding the
        # items and raise on its own reconstruction.
        return (dict, (dict(self),))

    @classmethod
    def seal(cls, mapping: dict[str, Any]) -> _SealedAuditDict:
        inst = cls(mapping)
        inst._sealed = True
        return inst


def _populate_envelope_audit_fields(
    *,
    envelope_payload: dict[str, Any],
    tenant_id: str,
    actor_identity: str | None = None,
    tool_call: Any | None = None,
) -> dict[str, Any]:
    """Write every audit field the seal binds. Must run BEFORE
    ``_seal_envelope_audit``: anything written after the seal is outside the
    hash and the HMAC (SR-01) and raises on the sealed block."""
    audit_block = envelope_payload.get("audit") if isinstance(envelope_payload, dict) else None
    if not isinstance(audit_block, dict):
        audit_block = {}
        envelope_payload["audit"] = audit_block

    # Enterprise audit fields. schema_version "3": populated before sealing,
    # so every field below is inside the hash preimage (SEC-01). v2 records
    # sealed these fields AFTER hashing and verify by chain links only.
    audit_block["schema_version"] = "3"
    audit_block["timestamp_utc"] = utc_now_iso()
    audit_block["tenant_id"] = tenant_id
    if actor_identity is not None:
        audit_block["actor_identity"] = actor_identity
    elif "actor_identity" not in audit_block:
        audit_block["actor_identity"] = None
    # This helper serves /v1/assess and /v1/rerun only. Recording the
    # execution engine's ACCEPT flags here claimed a configuration these
    # decisions never ran under.
    hashes = _policy_component_hashes(surface=SURFACE_ASSESS)
    audit_block["policy_bundle_hash"] = hashes.get("policy_hash")
    # The composite above says THAT the trust base differed; this says which
    # part, and which parts it does not reach at all. Without it two signed
    # records can only be compared wholesale.
    audit_block["policy_components"] = policy_coverage_block(surface=SURFACE_ASSESS)

    # Hash the assessed action for tamper-evident audit (no external infra needed)
    request_block = envelope_payload.get("request") if isinstance(envelope_payload, dict) else None
    if isinstance(request_block, dict):
        canonical_action = json.dumps({
            "proposed_action": request_block.get("proposed_action", ""),
            "action_type": request_block.get("action_type", ""),
        }, sort_keys=True, separators=(",", ":"))
        # The wire model when the handler has it (the envelope's request
        # block carries a summary only); the request block as a fallback.
        if tool_call is not None and not isinstance(tool_call, dict):
            tool_call = {
                "tool_name": getattr(tool_call, "tool_name", None),
                "arguments": getattr(tool_call, "arguments", None),
            }
        if tool_call is None:
            tool_call = request_block.get("tool_call")
        if (isinstance(tool_call, dict) and tool_call.get("tool_name")
                and isinstance(tool_call.get("arguments"), dict)):
            # Property C on the legacy surface: bind the FULL argument set
            # whenever the request carried one, the same hash the execution
            # API uses, so a later edit to any argument breaks the binding.
            from remora.policy.observation import canonical_tool_call_hash

            audit_block["tool_args_hash"] = canonical_tool_call_hash(
                name=str(tool_call["tool_name"]),
                arguments=tool_call["arguments"],
                tenant=tenant_id,
                target=str(request_block.get("target_environment") or "prod"),
            )
            audit_block["tool_args_binding"] = "full_arguments"
        else:
            audit_block["tool_args_hash"] = hashlib.sha256(
                canonical_action.encode("utf-8")
            ).hexdigest()
            # Named, so a reader cannot mistake a summary hash for an
            # argument binding. Summary means: no tool call was presented.
            audit_block["tool_args_binding"] = "summary"
    elif "tool_args_hash" not in audit_block:
        audit_block["tool_args_hash"] = None
        audit_block["tool_args_binding"] = "none"

    if "data_classification" not in audit_block:
        audit_block["data_classification"] = None
    if "retention_policy" not in audit_block:
        audit_block["retention_policy"] = None

    return audit_block


def _seal_envelope_audit(
    *,
    envelope_payload: dict[str, Any],
    tenant_id: str,
) -> dict[str, Any]:
    """Chain-link, hash, sign and freeze the audit block.

    Nothing may write to the block after this returns: the hash and the HMAC
    cover every populated field, so a later write would silently invalidate
    the record. The block is replaced by a sealed dict that raises on
    mutation; JSON serialisation and deepcopy are unaffected.
    """
    audit_block = envelope_payload.get("audit") if isinstance(envelope_payload, dict) else None
    if not isinstance(audit_block, dict):
        raise TypeError(
            "_seal_envelope_audit requires _populate_envelope_audit_fields "
            "to have created the audit block first"
        )

    previous_hash = _latest_tenant_audit_hash(tenant_id)
    audit_block["previous_hash"] = previous_hash
    # Recorded, not inferred: a verifier reading previous_hash=None must be
    # able to tell a deliberate first link from a lost one. _latest_tenant_
    # audit_hash raises rather than returning None when a head exists but is
    # unreadable, so None here means genesis and nothing else.
    audit_block["genesis"] = previous_hash is None
    audit_block["hash"] = _compute_envelope_chain_hash(
        previous_hash=previous_hash,
        envelope_payload=envelope_payload,
    )

    signature = None
    audit_hash = audit_block.get("hash")
    if isinstance(audit_hash, str) and audit_hash.strip():
        signature = _sign_envelope_audit_hash(audit_hash)
    audit_block["signature"] = signature

    sealed = _SealedAuditDict.seal(audit_block)
    envelope_payload["audit"] = sealed
    return sealed


def _finalize_envelope_audit(
    *,
    envelope_payload: dict[str, Any],
    tenant_id: str,
    fallback_hash: str | None,
    actor_identity: str | None = None,
    tool_call: Any | None = None,
) -> dict[str, Any]:
    """Populate and seal in one step, for surfaces without an overlay phase
    (/v1/rerun). /v1/assess calls the two phases separately so the semantic
    overlay lands inside the seal."""
    _populate_envelope_audit_fields(
        envelope_payload=envelope_payload,
        tenant_id=tenant_id,
        actor_identity=actor_identity,
        tool_call=tool_call,
    )
    return _seal_envelope_audit(
        envelope_payload=envelope_payload,
        tenant_id=tenant_id,
    )


def _assess_semantic_overlay(
    *,
    envelope_payload: dict[str, Any],
    tool_call: AssessToolCall,
    tenant_id: str,
    question: str,
) -> dict[str, Any] | None:
    """SHELF-020 wiring: bind the semantic authority into the assess envelope.

    Runs the SAME authoritative context builder as ``/v1/execution/assess``
    (``semantic_call_context`` → ``build_full_observation``) for the
    request's ``tool_call`` and records the computed hashes into the
    envelope's audit block:

    - ``tool_contract_bundle_hash`` / ``intent_authority_hash``: the
      deployment-declared bundle and resolved-intent identities. ``None``
      when not configured/resolved — recorded absence, never ``""``
      (the envelope contract reserves empty-string as meaningless).
    - ``tool_args_hash``: upgraded from the question-based preimage to
      ``canonical_tool_call_hash`` — the same preimage the execution API
      and ExecutionLease enforce — because with a concrete tool call the
      stronger binding is available.

    Returns the semantic context for the response, or ``None`` when no
    bundle is configured. The verdicts are RECORDED on this path; the gate
    decision itself still comes from the question-based engine pipeline.
    """
    from remora.policy.observation import canonical_tool_call_hash
    from remora.toolcall.deployment_registry import resolve_tool_metadata
    from servers.execution_api import semantic_call_context

    registry_entry, _ = resolve_tool_metadata(tool_call.tool_name)
    full, context = semantic_call_context(
        tool_name=tool_call.tool_name,
        arguments=tool_call.arguments,
        tenant=tenant_id,
        intent_ref=tool_call.intent_ref,
        untrusted_context=tool_call.untrusted_context,
        domain=str(registry_entry.get("domain", "unknown")),
        user_task=question,
        derivations=tuple(
            d.model_dump() for d in (tool_call.derivations or ())
        ),
    )
    if full is None:
        return None
    audit_block = (
        envelope_payload.get("audit") if isinstance(envelope_payload, dict) else None
    )
    if isinstance(audit_block, dict):
        audit_block["tool_contract_bundle_hash"] = (
            context.get("tool_contract_bundle_hash") or None
        )
        audit_block["intent_authority_hash"] = (
            context.get("intent_authority_hash") or None
        )
        # Internal audit distinction only. The response keeps the same empty
        # authority hash and fail-closed decision for both an unavailable
        # resolver and an intent the source does not authorise.
        audit_block["intent_resolution_status"] = full.intent_resolution_status
        target = str(registry_entry.get("target_environment", "prod"))
        audit_block["tool_args_hash"] = canonical_tool_call_hash(
            name=tool_call.tool_name,
            arguments=tool_call.arguments,
            tenant=tenant_id,
            target=target,
        )
        audit_block["tool_args_binding"] = "full_arguments"
    return context


def _resolve_tenant_policy_profile(tenant_id: str, risk_tier: str | None) -> tuple[str, dict[str, Any]]:
    profiles = _RISK_PROFILE_CONFIG.get("profiles", {})
    tenant_profiles = _RISK_PROFILE_CONFIG.get("tenant_profiles", {})
    tenant_cfg = tenant_profiles.get(tenant_id, {}) if isinstance(tenant_profiles, dict) else {}

    tier = (risk_tier or "medium").strip().lower()
    tier_default_map = {
        "low": "low_risk",
        "medium": "medium_risk",
        "high": "high_risk",
        "critical": "critical",
    }
    base_name = tenant_cfg.get("base") or tier_default_map.get(tier, "medium_risk")
    base_profile = profiles.get(base_name, {}) if isinstance(profiles, dict) else {}

    tenant_override = {k: v for k, v in tenant_cfg.items() if k != "base"} if isinstance(tenant_cfg, dict) else {}
    merged = _deep_merge_dict(base_profile if isinstance(base_profile, dict) else {}, tenant_override)
    return str(base_name), merged


def _approval_roles(value: Any) -> str | None:
    """A profile's ``approval_role`` as one canonical string.

    One role, or a list of roles each of which may approve; written lowercase,
    sorted and comma-separated, so the same set always gives the same
    requirement and the same requirement hash.
    """
    names = value if isinstance(value, list | tuple) else str(value or "").split(",")
    roles = sorted({str(n).strip().lower() for n in names if str(n).strip()})
    return ",".join(roles) or None


def _extract_review_requirements(profile: dict[str, Any]) -> dict[str, Any]:
    action = profile.get("action", {}) if isinstance(profile, dict) else {}
    return {
        "require_human_approval": bool(action.get("require_human_approval", False)),
        "approval_role": _approval_roles(action.get("approval_role")),
        "enforce_human_in_the_loop": bool(action.get("enforce_human_in_the_loop", False)),
    }


def _role_permissions_map() -> dict[str, set[str]]:
    access_defaults = _RISK_PROFILE_CONFIG.get("access_defaults", {})
    role_permissions_cfg = access_defaults.get("role_permissions", {}) if isinstance(access_defaults, dict) else {}
    if not isinstance(role_permissions_cfg, dict) or not role_permissions_cfg:
        return _BUILTIN_ROLE_PERMISSIONS

    out: dict[str, set[str]] = {}
    for role, caps in role_permissions_cfg.items():
        if isinstance(role, str) and isinstance(caps, list):
            out[role.strip().lower()] = {str(c).strip().lower() for c in caps}
    return out or _BUILTIN_ROLE_PERMISSIONS


#: Standing among holders of the ``review`` capability, highest first. Until
#: 2026-12-21 every holder was equal: a ``reviewer`` could revoke an ``admin``
#: and lift a stop an ``admin`` had set. A role that holds ``review`` and is
#: not named here stands at 1; a role without ``review`` stands at 0, so a
#: reviewer can still withdraw an agent's or an operator's authority.
#: Equal standing is enough to act: two admins must be able to revoke each
#: other, or a compromised admin could not be removed.
_REVIEW_STANDING: dict[str, int] = {"admin": 3, "senior_authority": 2}
_MAX_REVIEW_STANDING = max(_REVIEW_STANDING.values())


def _review_standing(role: str) -> int:
    """Standing of ``role`` among review holders; 0 when it cannot review."""
    key = (role or "").strip().lower()
    if "review" not in _role_permissions_map().get(key, set()):
        return 0
    return _REVIEW_STANDING.get(key, 1)


def _principal_review_standing(tenant_id: str, principal: str) -> int:
    """Highest review standing any credential of ``principal`` holds in the tenant.

    Read from the token table, the only place a principal is bound to a role.
    A principal the table does not name (an agent, a delegate, anyone in
    single-token development mode, where the role is asserted per request)
    stands at 0: nothing here can show it outranks the caller.
    """
    import hashlib as _hashlib

    wanted = (principal or "").strip()
    best = 0
    for token, (tenant, role) in _TOKEN_TABLE.items():
        if tenant != tenant_id:
            continue
        name = _TOKEN_ACTOR_IDS.get(token) or (
            "cred-" + _hashlib.sha256(token.encode("utf-8")).hexdigest()[:12])
        if name == wanted:
            best = max(best, _review_standing(role))
    return best


def _validate_service_only_capabilities() -> None:
    """Refuse a role configuration that hands a service hop's capability out.

    Only dispatch_hop may present leases to the executor (RMR-SEC-0001); the
    built-in map keeps it so, and this keeps a risk-profile config from
    granting ``dispatch`` to operator or admin unnoticed. Production only, at
    import, once the role configuration has been loaded.
    """
    misgranted = sorted(
        f"{role}:{cap}"
        for role, caps in _role_permissions_map().items()
        if role != "dispatch_hop"
        for cap in caps & _SERVICE_ONLY_CAPABILITIES
    )
    if misgranted:
        raise RuntimeError(
            "REMORA API production mode fail-closed: service-only capabilities "
            f"granted to other roles in the role configuration: {', '.join(misgranted)}. "
            "Only dispatch_hop may present leases to the executor (RMR-SEC-0001)."
        )


if _is_production_mode():
    _validate_service_only_capabilities()


def _tenant_access_policy(tenant_id: str) -> dict[str, Any]:
    access_defaults = _RISK_PROFILE_CONFIG.get("access_defaults", {})
    tenant_defaults = access_defaults.get("tenant_defaults", {}) if isinstance(access_defaults, dict) else {}
    tenant_access = _RISK_PROFILE_CONFIG.get("tenant_access", {})
    tenant_override = tenant_access.get(tenant_id, {}) if isinstance(tenant_access, dict) else {}
    base = tenant_defaults if isinstance(tenant_defaults, dict) else {}
    override = tenant_override if isinstance(tenant_override, dict) else {}
    return _deep_merge_dict(base, override)


def _require_tenant_capability(role: str, tenant_id: str, capability: str) -> str:
    """Authorize a capability from the AUTHENTICATED role (P0-A fix, 2026-07-03).

    ``role`` MUST be the role returned by ``_authenticate()`` — i.e. the
    token-bound role in multi-tenant mode. It must never be re-read from the
    ``X-Remora-Role`` request header here: doing so let a caller holding a
    low-privilege token assert ``X-Remora-Role: admin`` and obtain the
    wildcard capability (external security audit finding P0-A). The header is
    consulted only inside ``_authenticate`` in the weaker single-token/dev
    modes, where the token itself does not carry a role.
    """
    role = (role or "").strip().lower()
    capability_key = capability.strip().lower()
    tenant_policy = _tenant_access_policy(tenant_id)
    allowed_roles = tenant_policy.get("allowed_roles", []) if isinstance(tenant_policy, dict) else []
    allowed_role_set = {
        str(r).strip().lower() for r in allowed_roles if isinstance(r, str)
    }
    if allowed_role_set and role not in allowed_role_set:
        raise HTTPException(status_code=403, detail="role not allowed for tenant")

    role_permissions = _role_permissions_map()
    permissions = role_permissions.get(role, set())
    # No wildcard: capabilities are enumerated per role (REM-023 step 9). A
    # config-injected "*" grants nothing on its own — it must match a real
    # capability. This closes wildcard-based privilege escalation even via a
    # misconfigured tenant role_permissions map.
    if capability_key in permissions:
        return role
    raise HTTPException(status_code=403, detail=f"role {role} cannot perform {capability_key}")


def _enforce_review_approval_role(
    *,
    role: str,
    tenant_id: str,
    decision: str,
    review_requirements: dict[str, Any],
) -> None:
    if decision != "approved":
        return

    tenant_policy = _tenant_access_policy(tenant_id)
    reviewer_roles = tenant_policy.get("reviewer_roles", []) if isinstance(tenant_policy, dict) else []
    reviewer_role_set = {
        str(r).strip().lower() for r in reviewer_roles if isinstance(r, str)
    }
    if reviewer_role_set and role not in reviewer_role_set:
        raise HTTPException(status_code=403, detail="role is not allowed to approve reviews for this tenant")

    # Exact membership in the roles the profile names. No role stands in for
    # another: ``admin`` approves only where the profile names it.
    required_role = _approval_roles(review_requirements.get("approval_role"))
    if not required_role:
        return
    from remora.governance.review_queue import role_authorized

    if not role_authorized(role, required_role):
        raise HTTPException(
            status_code=403,
            detail=f"approval requires role {required_role}",
        )


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

from servers.execution_contracts import DerivationProposal as _DerivationProposal


class AssessToolCall(BaseModel):
    """Optional concrete tool call accompanying an assess question.

    When present and a semantic bundle is configured
    (``REMORA_SEMANTIC_BUNDLE_MODULE``), the assess path runs the same
    authoritative context builder as ``/v1/execution/assess`` and records
    the computed bundle/intent hashes and semantic verdicts into the
    DecisionEnvelope. ``extra="forbid"``: semantic verdicts
    (``tool_matches_goal`` etc.) are computed server-side and can never be
    smuggled in through this block.
    """

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(..., min_length=1, max_length=256)
    arguments: dict[str, Any] = Field(default_factory=dict)
    intent_ref: str | None = Field(None, max_length=256)
    untrusted_context: str | None = Field(None, max_length=16384)
    # Theme 3: proposed derivation receipts; proposals only, verified by
    # deterministic re-execution server-side. Same model as the execution
    # path — no parallel vocabulary.
    derivations: list[_DerivationProposal] | None = Field(None, max_length=32)


class AssessRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4096)
    context: str | None = Field(None, max_length=16384)
    domain: str | None = Field(None, max_length=128)
    risk_tier: str | None = Field(None, pattern=r"^(low|medium|high|critical)$")
    action_type: str | None = Field(None, max_length=128)
    target_environment: str | None = Field(None, max_length=128)
    tool_call: AssessToolCall | None = None
    # Issue #296: idempotency existed only on /v1/execution/*. Same
    # semantics here: replaying a key returns the stored response instead of
    # re-deciding. Optional; length bounds match the execution contract.
    idempotency_key: str | None = Field(None, min_length=8, max_length=128)

    @field_validator("question")
    @classmethod
    def question_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("question must not be whitespace-only")
        return v


class PolicyDecision(BaseModel):
    action: str
    reasons: list[str]
    risk_estimate: float | None
    confidence: float | None
    human_review_required: bool
    evidence_required: bool
    explanation: str
    source_of_decision: str
    policy_version: str
    in_sample_calibration_warning: str | None
    fallback_used: bool


class AssessResponse(BaseModel):
    request_id: str
    # FT-01: the canonical proposal identity; equals request_id on this path
    # (the envelope adopts it) — present so both API families speak one ID
    # vocabulary.
    proposal_id: str
    question_hash: str
    elapsed_ms: float
    policy_decision: PolicyDecision
    thermodynamic: dict
    oracle_calls: int
    total_cost_usd: float
    require_rag: bool
    refuse_parametric_verdict: bool
    state_hash: str
    envelope: dict
    policy_profile: str
    review_requirements: dict[str, Any]
    # SHELF-020 wiring: present only when the request carried a tool_call
    # AND a semantic bundle is configured — the computed bundle/intent
    # hashes and semantic verdicts (tool_matches_goal etc.). None means
    # "not run", never "checked and empty". RECORDED for audit; on this
    # question-based path the gate decision comes from the engine pipeline.
    semantic: dict[str, Any] | None = None
    # RMR-AUD-011: where risk_tier/action_type came from. "registry" means
    # the server's tool registry (the request named a classified tool_call);
    # "unregistered" is the critical/unknown floor for an unclassified tool;
    # "caller" and "none" mean no tool identity, so the labels are the
    # caller's. label_cap names why an engine ACCEPT was lowered to VERIFY.
    label_source: str = "none"
    label_cap: str | None = None


class HealthResponse(BaseModel):
    status: str
    version: str
    uptime_seconds: float
    # None until the first engine build: health answers from observation,
    # not configuration, and must stay cheap enough for a liveness probe.
    oracle_count: int | None


class ReviewRequest(BaseModel):
    request_id: str = Field(..., min_length=8, max_length=128)
    reviewer_id: str = Field(
        ..., min_length=1, max_length=128,
        description="Client-declared annotation only: when it differs from "
                    "the authenticated principal it is recorded as unverified "
                    "metadata. The audited reviewer identity is always the "
                    "principal from the bearer token.")
    decision: Literal["approved", "rejected", "needs_more_evidence"]
    reason: str = Field(..., min_length=3, max_length=4096)
    evidence_refs: list[str] = Field(default_factory=list, max_length=64)


class FollowUpRequest(BaseModel):
    request_id: str = Field(..., min_length=8, max_length=128)
    follow_up_type: Literal["evidence_request", "override_request", "manual_escalation", "incident"]
    payload: dict[str, Any] = Field(default_factory=dict)
    requested_by: str | None = Field(
        None, max_length=128,
        description="Client-declared annotation only, stored as unverified "
                    "metadata; the audited actor is always the authenticated "
                    "principal.")


class EvidenceRequest(BaseModel):
    request_id: str = Field(..., min_length=8, max_length=128)
    evidence_type: str = Field(..., min_length=1, max_length=128)
    payload: dict[str, Any] = Field(default_factory=dict)
    submitted_by: str | None = Field(
        None, max_length=128,
        description="Client-declared annotation only, stored as unverified "
                    "metadata; the audited actor is always the authenticated "
                    "principal.")


class RerunRequest(BaseModel):
    request_id: str = Field(..., min_length=8, max_length=128)


def _summarize_evidence_for_context(evidence_rows: list[dict[str, Any]]) -> str:
    """Build compact deterministic context text from persisted evidence rows."""
    if not evidence_rows:
        return ""

    lines: list[str] = ["Persisted evidence attached to this request:"]
    for row in evidence_rows[:10]:
        e_type = str(row.get("evidence_type", "unknown"))
        submitted_by = row.get("submitted_by")
        payload = row.get("payload")
        payload_txt = json.dumps(payload, sort_keys=True)[:512] if isinstance(payload, dict) else str(payload)[:512]
        who = f" by {submitted_by}" if submitted_by else ""
        lines.append(f"- {e_type}{who}: {payload_txt}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Engine factory — replace with a singleton pool in production
# ---------------------------------------------------------------------------

#: Size of the most recently built oracle swarm. None until an engine has
#: been built -- /v1/health reports this observed value rather than a
#: constant, because a liveness probe must not instantiate oracle backends
#: to answer, and the previous hardcoded 3 was simply false for every
#: non-default backend (issue #45 gap 7).
_LAST_ORACLE_COUNT: int | None = None


def _make_engine() -> Remora:
    """Return a Remora instance with configured oracle backend."""
    from remora.oracles.factory import build_swarm

    prod = _is_production_mode()
    backend_raw = os.getenv("REMORA_ORACLE_BACKEND", "mock")
    backend = _normalize_oracle_backend(backend_raw)
    if prod and backend in {"", "mock", "auto"}:
        raise RuntimeError(
            "REMORA API production mode fail-closed: configure REMORA_ORACLE_BACKEND with a non-mock backend."
        )

    try:
        if backend:
            oracles = build_swarm(backend=backend)
        else:
            oracles = [MockOracle(f"mock_{i}", bias=True, noise=0.1) for i in range(3)]
    except Exception as exc:
        if prod:
            raise RuntimeError(
                "REMORA API production mode fail-closed: unable to initialize configured oracle backend."
            ) from exc
        oracles = [MockOracle(f"mock_{i}", bias=True, noise=0.1) for i in range(3)]

    genome = Genome(
        max_iterations=2,
        max_subquestions=1,
        enable_parallel_fanout=True,
        enable_thermodynamic_control=True,
        enable_routing=True,
    )
    global _LAST_ORACLE_COUNT
    _LAST_ORACLE_COUNT = len(oracles)
    return Remora(
        oracles=oracles,
        genome=genome,
        retrieval_evidence_provider=_RETRIEVAL_EVIDENCE_PROVIDER,
    )


#: What an entry of REMORA_API_TOKENS may hold.
_TOKEN_ENTRY_MEMBERS: frozenset[str] = frozenset({"tenant", "role", "actor_id"})


def _unique_members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Refuse a repeated JSON member; ``json.loads`` keeps the last one."""
    out = dict(pairs)
    if len(out) != len(pairs):
        # The repeated name is not quoted: it can be a token.
        raise ValueError("a token or a member is given more than once")
    return out


def _token_entry_text(entry: dict[str, Any], name: str, position: int) -> str:
    """A member of a token entry as text, never a rendering of something else.

    ``str(None)`` is ``"None"``: two entries with a null tenant shared one
    tenant, and an entry with a null ``actor_id`` acted as a principal "None".
    """
    value = entry.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"entry {position}: {name!r} must be a non-empty string")
    return value.strip()


def _load_token_table() -> dict[str, tuple[str, str]]:
    """Load per-token tenant+role bindings from REMORA_API_TOKENS env var.

    Format: JSON object mapping opaque token -> {"tenant": "...", "role": "..."},
    with an optional "actor_id". Every value is a non-empty string; any other
    member, and a repeated one, refuses start-up. A misspelt "actor_id" was
    ignored, and separation of duties compares exactly that identity.
    Example: export REMORA_API_TOKENS='{"tok_abc":{"tenant":"acme","role":"operator"}}'

    Falls back to single-token mode (REMORA_API_BEARER_TOKEN) for dev/single-tenant.
    In production mode (REMORA_ENV=production), REMORA_API_TOKENS MUST be set.
    """
    raw = os.getenv("REMORA_API_TOKENS", "").strip()
    if not raw:
        return {}
    # Single authoritative role vocabulary: the capability matrix. Every
    # documented role is provisionable; nothing outside it authenticates
    # (review finding: parser/matrix drift, incl. a permissionless "auditor").
    _VALID_ROLES_SET = frozenset(_BUILTIN_ROLE_PERMISSIONS)
    try:
        table = json.loads(raw, object_pairs_hook=_unique_members)
        if not isinstance(table, dict):
            raise ValueError("REMORA_API_TOKENS must be a JSON object")
        if not table:
            # Every reader takes an empty table for "no table configured" and
            # falls back to single-token mode, where the tenant and the role
            # come from request headers. The production and strict-profile
            # checks only ask that the variable is set.
            raise ValueError("the table names no credential")
        result: dict[str, tuple[str, str]] = {}
        # An entry is named by its position. Its key is a live credential, and
        # a start-up error goes to the log of whatever supervises the process;
        # a value can hold the credential too when the two were swapped.
        for position, (token, v) in enumerate(table.items(), start=1):
            if not token or not isinstance(token, str):
                raise ValueError(f"entry {position}: the token must be a non-empty string")
            if not isinstance(v, dict):
                raise ValueError(f"entry {position}: must be an object with 'tenant' and 'role'")
            if set(v) - _TOKEN_ENTRY_MEMBERS:
                raise ValueError(f"entry {position}: holds a member other than 'tenant', "
                                 "'role' and 'actor_id'")
            tenant = _token_entry_text(v, "tenant", position)
            role = _token_entry_text(v, "role", position).lower()
            if "actor_id" in v:
                _TOKEN_ACTOR_IDS[token] = _token_entry_text(v, "actor_id", position)
            if role not in _VALID_ROLES_SET:
                raise ValueError(f"entry {position}: 'role' must be one of "
                                 f"{', '.join(sorted(_VALID_ROLES_SET))}")
            result[token] = (tenant, role)
        return result
    except Exception as exc:
        # Malformed REMORA_API_TOKENS means callers cannot be authenticated.
        # Fail hard at startup — do not silently fall through to no-auth mode.
        raise RuntimeError(
            f"REMORA_API_TOKENS is set but could not be parsed: {exc}. "
            "Fix the env var or unset it to use single-token mode."
        ) from exc

# Optional credential -> principal mapping, populated by _load_token_table()
# from "actor_id" entries — MUST exist before the loader runs at import time
# (review finding: NameError aborted startup when actor_id was configured).
_TOKEN_ACTOR_IDS: dict[str, str] = {}

_TOKEN_TABLE = _load_token_table()


def _authenticated_principal(request: Request) -> str:
    """Audit identity for the presented credential (never from the body).

    Returns the provisioned actor_id when the token table declares one,
    otherwise a stable credential fingerprint. Non-repudiation: the value is
    derived from what was authenticated, so an authorised caller cannot
    write someone else's name into the audit trail.
    """
    import hashlib as _hashlib
    auth = request.headers.get("Authorization", "")
    bearer = auth.removeprefix("Bearer ").strip()
    if bearer and bearer in _TOKEN_ACTOR_IDS:
        return _TOKEN_ACTOR_IDS[bearer]
    if bearer:
        return "cred-" + _hashlib.sha256(bearer.encode("utf-8")).hexdigest()[:12]
    return "dev-anonymous"


def _refuse_revoked_caller(tenant_id: str, request: Request) -> None:
    """Refuse a caller whose authority was withdrawn (``/revoke-principal``).

    The check of the execution routes, on the same terms: 409
    ``principal_revoked``, or 503 ``revocation_store_unavailable`` when the
    store cannot answer.
    """
    from servers.execution_api import _revoked_or_refuse
    _revoked_or_refuse(tenant_id, (_authenticated_principal(request),))


def _authenticate(request: Request) -> tuple[str, str]:
    """Return (tenant_id, role) derived exclusively from the bearer credential.

    Priority:
      1. Multi-tenant mode  (REMORA_API_TOKENS set): token → fixed (tenant, role).
         Callers cannot forge tenant or role via headers; an X-Remora-Tenant
         header naming another tenant is refused with 403 (RMR-CR-003).
      2. Single-token mode  (REMORA_API_BEARER_TOKEN set): DEVELOPMENT ONLY.
         Validates the token, then reads tenant/role from headers (defaults:
         'default' / 'operator'). Both are self-asserted, so outside
         development the request is refused: one bearer token names no
         tenant, and the tenant must come from a credential (RMR-CR-003;
         role pinning outside dev was external review 2026-07-28, N4).
      3. No-auth dev mode   (neither set, development, and
         REMORA_ALLOW_UNAUTHENTICATED_DEV=1): ('default', 'viewer') - read
         only, no assess or execute. Without the opt-in, or in production,
         a request with no credentials configured is refused with 500 (SR-03).

    REMORA_ENV is read through remora.profiles.deployment_environment: unset
    is development, and any value that is neither development nor production,
    blank included, is refused.
    """
    # ── Determine which auth mode is active ──────────────────────────────
    has_token_table  = bool(_TOKEN_TABLE)
    single_token     = os.getenv("REMORA_API_BEARER_TOKEN", "").strip()

    # No credentials configured at all
    if not has_token_table and not single_token:
        if _get_env_mode() not in _DEV_ENV_VALUES:
            raise HTTPException(
                status_code=500,
                detail=(
                    "Server misconfiguration: no auth credentials set. "
                    "Set REMORA_API_TOKENS or REMORA_API_BEARER_TOKEN. "
                    "The unauthenticated read-only fallback exists only with "
                    "REMORA_ENV=development and REMORA_ALLOW_UNAUTHENTICATED_DEV=1."
                ),
            )
        # SR-03 / SEC-05: the unauthenticated development fallback is opt-in
        # and read-only. Previously every request was authenticated as
        # ('default', 'operator') — execute included — without reading any
        # header, and the reference compose published that on all interfaces.
        if not _env_flag("REMORA_ALLOW_UNAUTHENTICATED_DEV"):
            raise HTTPException(
                status_code=500,
                detail=(
                    "Server misconfiguration: no auth credentials set. "
                    "Set REMORA_API_TOKENS or REMORA_API_BEARER_TOKEN, or "
                    "opt in to the unauthenticated read-only development "
                    "fallback with REMORA_ALLOW_UNAUTHENTICATED_DEV=1."
                ),
            )
        # Dev fallback — no bearer required, read-only identity.
        return "default", "viewer"

    # ── Validate bearer token ─────────────────────────────────────────────
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    provided = auth[len("Bearer "):].strip()

    # Multi-tenant mode
    if has_token_table:
        for token, (tenant, role) in _TOKEN_TABLE.items():
            if hmac.compare_digest(provided.encode("utf-8"), token.encode("utf-8")):
                # The tenant comes from the credential. A tenant header may be
                # absent or repeat it; one that names another tenant is
                # refused rather than ignored, so a client that believes it
                # chose a tenant learns that it did not (RMR-CR-003).
                asserted = request.headers.get("X-Remora-Tenant", "").strip()
                if asserted and asserted != tenant:
                    raise HTTPException(
                        status_code=403,
                        detail="X-Remora-Tenant does not match the credential's tenant",
                    )
                return tenant, role
        raise HTTPException(status_code=401, detail="invalid bearer token")

    # Single-token mode
    if not hmac.compare_digest(provided.encode("utf-8"), single_token.encode("utf-8")):
        raise HTTPException(status_code=401, detail="invalid bearer token")
    if _get_env_mode() not in _DEV_ENV_VALUES:
        # RMR-CR-003: outside development the tenant must come from the
        # credential, and one bearer token names no tenant. Production startup
        # already requires REMORA_API_TOKENS; this refuses on the request path
        # too, so no configuration can let a header choose the tenant.
        raise HTTPException(
            status_code=403,
            detail=("single-token mode is development only: outside "
                    "development the tenant is derived from REMORA_API_TOKENS, "
                    "never from X-Remora-Tenant"),
        )
    tenant = request.headers.get("X-Remora-Tenant", "default").strip() or "default"
    role   = request.headers.get("X-Remora-Role", "operator").strip().lower() or "operator"
    return tenant, role


def _record_artifacts(
    request_id: str,
    tenant_id: str,
    question_hash: str,
    req: AssessRequest,
    elapsed_ms: float,
    report: dict,
    envelope_payload: dict,
    labels: _AssessLabels | None = None,
) -> None:
    """Store envelope/audit artifacts in tenant-scoped control-plane persistence.

    ``labels`` are the ones the engine actually saw (RMR-AUD-011); the
    record keeps their source so ``/v1/rerun`` knows whether they came from
    the server's registry.
    """

    pd = report["policy_decision"]
    env_audit = envelope_payload.get("audit", {}) if isinstance(envelope_payload, dict) else {}
    if labels is None:
        labels = _AssessLabels(req.risk_tier, req.action_type, req.target_environment,
                               "caller", None)
    audit_record = {
        "request_id": request_id,
        "tenant_id": tenant_id,
        "timestamp_utc": utc_now_iso(),
        "question_hash": question_hash,
        "state_hash": report.get("state_hash"),
        "domain": req.domain,
        "risk_tier": labels.risk_tier,
        "action_type": labels.action_type,
        "target_environment": labels.target_environment,
        "label_source": labels.source,
        "policy_version": pd.get("policy_version"),
        "decision": pd.get("action"),
        "reasons": pd.get("reasons", []),
        "source_of_decision": pd.get("source_of_decision"),
        "human_review_required": pd.get("human_review_required", False),
        "evidence_required": pd.get("evidence_required", False),
        "fallback_used": pd.get("fallback_used", False),
        "envelope_audit_hash": env_audit.get("hash") if isinstance(env_audit, dict) else None,
        "envelope_previous_hash": env_audit.get("previous_hash") if isinstance(env_audit, dict) else None,
        "envelope_signature": env_audit.get("signature") if isinstance(env_audit, dict) else None,
        # SR-01 follow-up: the row records the envelope's schema version so a
        # recompute can refuse a stored envelope relabelled v3 -> v2.
        "envelope_schema_version": (
            env_audit.get("schema_version") if isinstance(env_audit, dict) else None
        ),
        "oracle_calls": report.get("oracle_calls"),
        "elapsed_ms": elapsed_ms,
    }
    _CONTROL_PLANE_STORE.save_decision(
        request_id=request_id,
        tenant_id=tenant_id,
        envelope=envelope_payload,
        audit_record=audit_record,
    )


def _record_metrics(
    decision_action: str,
    elapsed_ms: float,
    *,
    risk_tier: str | None,
    total_cost_usd: float | None,
    oracle_calls: int | None,
) -> None:
    _METRICS["assess_total"] = _metric_int("assess_total") + 1
    _METRICS["total_elapsed_ms"] = _metric_float("total_elapsed_ms") + elapsed_ms
    _METRICS["oracle_cost_total_usd"] = _metric_float("oracle_cost_total_usd") + float(total_cost_usd or 0.0)
    _METRICS["oracle_calls_total"] = _metric_int("oracle_calls_total") + int(oracle_calls or 0)

    for bound in _LATENCY_BUCKETS_MS:
        if elapsed_ms <= bound:
            key = str(int(bound))
            buckets = _dict_metric("latency_bucket_counts")
            buckets[key] = int(buckets.get(key, 0)) + 1
    buckets = _dict_metric("latency_bucket_counts")
    buckets["+Inf"] = int(buckets.get("+Inf", 0)) + 1

    counts = _METRICS["decision_counts"]
    if isinstance(counts, dict) and decision_action in counts:
        counts[decision_action] = int(counts[decision_action]) + 1

    risk = (risk_tier or "unknown").strip().lower() or "unknown"
    by_risk = _dict_metric("decision_counts_by_risk")
    risk_counts = by_risk.setdefault(risk, {
        "accept": 0,
        "verify": 0,
        "abstain": 0,
        "escalate": 0,
    })
    if decision_action in risk_counts:
        risk_counts[decision_action] = int(risk_counts[decision_action]) + 1

    breaches = _dict_metric("slo_breach_counts")
    if elapsed_ms > _SLO_TARGETS["latency_p95_ms"]:
        breaches["latency_p95"] = int(breaches.get("latency_p95", 0)) + 1

    total = _metric_int("assess_total")
    escalates = int(_dict_metric("decision_counts").get("escalate", 0))
    escalation_rate = (escalates / total) if total > 0 else 0.0
    if escalation_rate > _SLO_TARGETS["escalation_rate_max"]:
        breaches["escalation_rate"] = int(breaches.get("escalation_rate", 0)) + 1

    req_cost = float(total_cost_usd or 0.0)
    if req_cost > _SLO_TARGETS["oracle_cost_per_assess_usd_max"]:
        breaches["oracle_cost"] = int(breaches.get("oracle_cost", 0)) + 1


def _prometheus_metrics_text() -> str:
    uptime = round(time.time() - _START_TIME, 1)
    counts = _METRICS["decision_counts"]
    decision_counts = counts if isinstance(counts, dict) else {}
    assess_total = _metric_int("assess_total")
    total_elapsed = _metric_float("total_elapsed_ms")
    mean_elapsed = (total_elapsed / assess_total) if assess_total > 0 else 0.0
    escalates = int(decision_counts.get("escalate", 0))
    escalation_rate = (escalates / assess_total) if assess_total > 0 else 0.0
    cost_total = _metric_float("oracle_cost_total_usd")
    avg_cost = (cost_total / assess_total) if assess_total > 0 else 0.0
    slo_breaches = _dict_metric("slo_breach_counts")
    latency_buckets = _dict_metric("latency_bucket_counts")
    decision_by_risk = _dict_metric("decision_counts_by_risk")

    lines = [
        "# HELP remora_uptime_seconds Process uptime in seconds.",
        "# TYPE remora_uptime_seconds gauge",
        f"remora_uptime_seconds {uptime}",
        "# HELP remora_assess_total Number of assessment requests.",
        "# TYPE remora_assess_total counter",
        f"remora_assess_total {_metric_int('assess_total')}",
        "# HELP remora_assess_errors_total Number of failed assessment requests.",
        "# TYPE remora_assess_errors_total counter",
        f"remora_assess_errors_total {_metric_int('assess_errors')}",
        "# HELP remora_auth_failures_total Number of auth failures.",
        "# TYPE remora_auth_failures_total counter",
        f"remora_auth_failures_total {_metric_int('auth_failures')}",
        "# HELP remora_reviews_total Number of review decisions submitted.",
        "# TYPE remora_reviews_total counter",
        f"remora_reviews_total {_metric_int('review_total')}",
        "# HELP remora_followups_total Number of follow-up requests submitted.",
        "# TYPE remora_followups_total counter",
        f"remora_followups_total {_metric_int('follow_up_total')}",
        "# HELP remora_execution_assess_total Governed tool-call assessments on /v1/execution.",
        "# TYPE remora_execution_assess_total counter",
        f"remora_execution_assess_total {_metric_int('execution_assess_total')}",
        "# HELP remora_execution_approvals_total Human approvals granted on /v1/execution.",
        "# TYPE remora_execution_approvals_total counter",
        f"remora_execution_approvals_total {_metric_int('execution_approvals_total')}",
        "# HELP remora_execution_executes_total Execute calls on /v1/execution (any outcome).",
        "# TYPE remora_execution_executes_total counter",
        f"remora_execution_executes_total {_metric_int('execution_executes_total')}",
        "# HELP remora_execution_tool_calls_executed_total Tool calls with a CONFIRMED side effect.",
        "# TYPE remora_execution_tool_calls_executed_total counter",
        f"remora_execution_tool_calls_executed_total {_metric_int('execution_tool_calls_executed')}",
        *[
            line
            for action, count in sorted(_dict_metric("execution_decision_counts").items())
            for line in (
                f'remora_execution_decisions_total{{action="{action}"}} {int(count)}',
            )
        ],
        *[
            f'remora_execution_refusals_total{{reason="{reason}"}} {int(count)}'
            for reason, count in sorted(_dict_metric("execution_refusals").items())
        ],
        "# HELP remora_assess_latency_mean_ms Mean assessment latency in milliseconds.",
        "# TYPE remora_assess_latency_mean_ms gauge",
        f"remora_assess_latency_mean_ms {round(mean_elapsed, 3)}",
        "# HELP remora_escalation_rate Current escalation rate.",
        "# TYPE remora_escalation_rate gauge",
        f"remora_escalation_rate {round(escalation_rate, 6)}",
        "# HELP remora_oracle_cost_per_assess_usd Mean oracle cost per assessment.",
        "# TYPE remora_oracle_cost_per_assess_usd gauge",
        f"remora_oracle_cost_per_assess_usd {round(avg_cost, 6)}",
        "# HELP remora_slo_target_latency_p95_ms Configured SLO target for p95 latency.",
        "# TYPE remora_slo_target_latency_p95_ms gauge",
        f"remora_slo_target_latency_p95_ms {_SLO_TARGETS['latency_p95_ms']}",
        "# HELP remora_slo_target_escalation_rate_max Configured SLO target for max escalation rate.",
        "# TYPE remora_slo_target_escalation_rate_max gauge",
        f"remora_slo_target_escalation_rate_max {_SLO_TARGETS['escalation_rate_max']}",
        "# HELP remora_slo_target_oracle_cost_per_assess_usd_max Configured SLO target for max per-assess oracle cost.",
        "# TYPE remora_slo_target_oracle_cost_per_assess_usd_max gauge",
        f"remora_slo_target_oracle_cost_per_assess_usd_max {_SLO_TARGETS['oracle_cost_per_assess_usd_max']}",
        "# HELP remora_slo_breach_total Number of SLO breaches by type.",
        "# TYPE remora_slo_breach_total counter",
    ]
    for key in ("accept", "verify", "abstain", "escalate"):
        lines.append(f'remora_decision_total{{action="{key}"}} {int(decision_counts.get(key, 0))}')
    for breach_key in ("latency_p95", "escalation_rate", "oracle_cost"):
        lines.append(
            f'remora_slo_breach_total{{type="{breach_key}"}} {int(slo_breaches.get(breach_key, 0))}'
        )

    lines.extend([
        "# HELP remora_assess_latency_ms_bucket Assessment latency histogram bucket counts.",
        "# TYPE remora_assess_latency_ms_bucket counter",
    ])
    for key in ("100", "250", "500", "1000", "2000", "+Inf"):
        lines.append(f'remora_assess_latency_ms_bucket{{le="{key}"}} {int(latency_buckets.get(key, 0))}')
    lines.extend([
        "# HELP remora_assess_latency_ms_count Total latency observations.",
        "# TYPE remora_assess_latency_ms_count counter",
        f"remora_assess_latency_ms_count {assess_total}",
    ])

    lines.extend([
        "# HELP remora_decision_by_risk_total Decision counts partitioned by risk tier.",
        "# TYPE remora_decision_by_risk_total counter",
    ])
    for risk, risk_counts in decision_by_risk.items():
        if not isinstance(risk_counts, dict):
            continue
        for action in ("accept", "verify", "abstain", "escalate"):
            lines.append(
                f'remora_decision_by_risk_total{{risk_tier="{risk}",action="{action}"}} '
                f'{int(risk_counts.get(action, 0))}'
            )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/", tags=["infrastructure"])
def index() -> dict:
    """Navigation index for the root path.

    Without this, ``/`` returned ``{"detail":"Not Found"}`` — the first
    address anyone types, answering in a way that is indistinguishable from a
    dead server. Deliberately navigation only: no counters, no tenant, no
    policy internals, so it stays safe to serve without a token. Anything a
    caller could learn here is already visible to a port scan.
    """
    return {
        "service": "REMORA API",
        "version": _PACKAGE_VERSION,
        "runtime_mode": "production" if _is_production_mode() else "development",
        # Which products this process serves. A caller that gets a 404 from
        # /v1/assess should be able to see that the surface is off rather
        # than conclude the server is broken — and the same fact is already
        # derivable from /openapi.json, so publishing it discloses nothing.
        "surfaces": sorted(enabled_surfaces()),
        "status": "ok",
        "links": {
            "docs": "/docs",
            "openapi": "/openapi.json",
            "health": "/v1/health",
            "ready": "/v1/ready",
            "metrics": "/v1/metrics",
            "prometheus": "/metrics",
            "policy_version": "/v1/policy/version",
        },
    }


@app.get("/v1/health", response_model=HealthResponse, tags=["infrastructure"])
def health() -> HealthResponse:
    """Liveness probe — returns 200 when the gateway is ready."""
    return HealthResponse(
        status="ok",
        version=_PACKAGE_VERSION,
        uptime_seconds=round(time.time() - _START_TIME, 1),
        oracle_count=_LAST_ORACLE_COUNT,
    )


@dataclasses.dataclass(frozen=True)
class _AssessLabels:
    risk_tier: str | None
    action_type: str | None
    target_environment: str | None
    source: str
    cap: str | None


def _assess_labels(req: AssessRequest) -> _AssessLabels:
    """Resolve the labels the engine sees on ``/v1/assess`` (RMR-AUD-011).

    With a ``tool_call`` the server's registry decides, through the same
    ``resolve_tool_metadata`` that ``/v1/execution`` uses: the caller's
    ``risk_tier`` may only raise the registered tier, an ``action_type``
    that differs from the registry's caps ACCEPT, and the environment is the
    riskier of the declared and requested one. A tool nobody classified is
    critical/unknown and the caller's labels are ignored. Without a
    ``tool_call`` there is no tool identity to look up, so the labels are
    the caller's own and cannot produce ACCEPT.
    """
    from remora.toolcall.deployment_registry import resolve_tool_metadata
    from remora.toolcall.label_caps import RISK_ORDER as _RISK_ORDER
    from remora.toolcall.label_caps import LabelCapReason
    from servers.execution_api import _effective_target_environment

    if req.tool_call is None:
        given = req.risk_tier is not None or req.action_type is not None
        return _AssessLabels(
            req.risk_tier, req.action_type, req.target_environment,
            "caller" if given else "none",
            LabelCapReason.CALLER_LABELS_UNTRUSTED.value,
        )
    entry, declared = resolve_tool_metadata(req.tool_call.tool_name)
    tier = str(entry.get("risk_tier", "critical"))
    kind = str(entry.get("action_type", "unknown"))
    env = _effective_target_environment(
        entry.get("target_environment"), req.target_environment) or None
    if not declared:
        return _AssessLabels(tier, kind, env, "unregistered",
                             LabelCapReason.TOOL_NOT_IN_REGISTRY.value)
    if (req.risk_tier in _RISK_ORDER and tier in _RISK_ORDER
            and _RISK_ORDER[req.risk_tier] > _RISK_ORDER[tier]):
        tier = req.risk_tier
    cap = None
    if req.action_type is not None and req.action_type.strip().lower() != kind:
        cap = LabelCapReason.REGISTRY_LABEL_CONFLICT.value
    return _AssessLabels(tier, kind, env, "registry", cap)


def _cap_assess_accept(pd: dict[str, Any], envelope_payload: dict[str, Any],
                       cap: str, proposed_action: str | None) -> None:
    """Lower an engine ACCEPT to VERIFY in the decision and its envelope."""
    pd["action"] = "verify"
    pd["reasons"] = [*pd.get("reasons", []), cap]
    pd["human_review_required"] = True
    pd["source_of_decision"] = "assess.label_cap"
    pd["explanation"] = (
        f"{cap}: the engine reached ACCEPT, but the risk tier and action type "
        f"did not come from the server's tool registry, so a person decides. "
        f"Engine: {pd.get('explanation', '')}"
    )
    gate = envelope_payload.get("gate")
    if isinstance(gate, dict):
        gate["outcome"] = "verify"
        gate["blocked_action"] = gate.get("blocked_action") or proposed_action
        steps = list(gate.get("allowed_next_steps") or [])
        if "human_review" not in steps:
            steps.append("human_review")
        gate["allowed_next_steps"] = steps
    assessment = envelope_payload.get("assessment")
    if isinstance(assessment, dict):
        assessment["policy_triggers"] = [*(assessment.get("policy_triggers") or []), cap]


@app.post("/v1/assess", response_model=AssessResponse, tags=["research"])
def assess(req: AssessRequest, request: Request) -> AssessResponse | JSONResponse:
    """Assess an agent action proposal through the research pipeline.

    This is the RESEARCH surface (ADR-canonical-decision-engine, gate fired
    2026-08-26 with the #389 paper reframe): the multi-oracle consensus
    engine behind it informs, and never gates, enforcement. The enforcing
    path is /v1/execution/* on the canonical policy core.

    Returns a structured governance decision with consensus observables,
    policy action (ACCEPT/VERIFY/ABSTAIN/ESCALATE), and audit metadata.
    """
    t0 = time.monotonic()

    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "assess")

    _enforce_assess_rate_limit(tenant_id)
    _refuse_revoked_caller(tenant_id, request)

    # Idempotent replay (issue #296): decided once, answered twice. Checked
    # after auth and rate limiting -- a replay still spends budget and still
    # needs the credential -- and before any engine work. The key is reserved
    # for this principal and request before the engine runs, so concurrent
    # retries share one decision.
    _principal = _authenticated_principal(request)
    _claim = None
    if req.idempotency_key:
        _claim = _assess_idempotency_claim(tenant_id, _principal, req)
        if _claim.response is not None:
            return JSONResponse(_claim.response)
    try:
        _answer = _assess_decide(req, request, t0=t0, tenant_id=tenant_id,
                                 _principal=_principal)
    except BaseException:
        if _claim is not None:
            _assess_idempotency_store().release(_claim)
        raise
    if _claim is not None:
        if isinstance(_answer, JSONResponse):  # an error answer is not stored
            _assess_idempotency_store().release(_claim)
        elif not _assess_idempotency_store().complete(
                _claim, _answer.model_dump(mode="json")):
            # Taken over while this request was deciding: the key has one
            # answer, and it is the other request's.
            raise HTTPException(
                status_code=409,
                detail="idempotency_key reservation_lost: another request took "
                       "this key over; retry to receive its answer")
    return _answer


def _assess_decide(req: AssessRequest, request: Request, *, t0: float, tenant_id: str,
                   _principal: str) -> AssessResponse | JSONResponse:
    """The body of :func:`assess` once the idempotency key is reserved."""
    # Audit identity comes from the authenticated credential, never a header
    # (review finding: self-reported X-Remora-Actor breaks non-repudiation on
    # the primary endpoint; same rule as /v1/review and /v1/follow-up).
    _claimed_actor = request.headers.get("X-Remora-Actor", "").strip() or None
    if _claimed_actor and _claimed_actor != _principal:
        _actor_identity = f"{_principal} (on_behalf_of={_claimed_actor}, unverified)"
    else:
        _actor_identity = _principal
    labels = _assess_labels(req)
    profile_name, profile_cfg = _resolve_tenant_policy_profile(tenant_id, labels.risk_tier)
    review_requirements = _extract_review_requirements(profile_cfg)

    engine = _make_engine()
    # Minted BEFORE the decision span opens, not after it closed: the span
    # used to end before the envelope id existed, so the one span that
    # records the decision could never be joined to its evidentiary record
    # (issue #45 gap 6). One uuid4 is still both proposal_id and request_id.
    proposal_id = str(uuid.uuid4())
    try:
        with _TRACER.query_span(req.question, remora_endpoint="/v1/assess", tenant_id=tenant_id) as span:
            span.set_attribute("remora.domain", req.domain)
            span.set_attribute("remora.risk_tier", labels.risk_tier)
            span.set_governance_outcome(decision_envelope_id=proposal_id)
            with _TRACER.stage_span("api_gateway", tenant_id=tenant_id):
                state = engine.run(
                    question=req.question,
                    context=req.context,
                    domain=req.domain,
                    risk_tier=labels.risk_tier,
                    action_type=labels.action_type,
                    target_environment=labels.target_environment,
                )
                report = engine.report(state)
            policy = report.get("policy_decision", {})
            span.set_outcome(
                action=str(policy.get("action", "unknown")),
                confidence=policy.get("confidence"),
                risk_estimate=policy.get("risk_estimate"),
            )
    except Exception as exc:
        _METRICS["assess_errors"] = _metric_int("assess_errors") + 1
        return _safe_error_response(exc, status_code=500)

    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    pd = report["policy_decision"]
    traj = report.get("trajectory", [])
    last = traj[-1] if traj else {}

    q_hash = hashlib.sha256(req.question.encode()).hexdigest()[:16]
    # FT-01 slice 2 (maintainer decision 2026-08-05): the envelope path
    # adopts the canonical proposal identity. One uuid4 minted here is BOTH
    # the proposal_id and the request_id, unifying the ID vocabulary with
    # /v1/execution. The former q_hash prefix was informational only —
    # nothing parses request_id (verified), and the question hash is still
    # returned separately as question_hash. uuid4, never time-derived
    # (external review 2026-07-24, F-08: time-derived suffixes collided).
    # Minted above, before the decision span opened, so the span carries it.
    request_id = proposal_id
    env = report.get("envelope")
    if env is not None and hasattr(env, "to_dict"):
        envelope_payload = env.to_dict()
    elif isinstance(env, dict):
        envelope_payload = env
    else:
        envelope_payload = {}

    req_block = envelope_payload.get("request") if isinstance(envelope_payload, dict) else None
    if isinstance(req_block, dict):
        req_block["request_id"] = request_id

    # RMR-AUD-011: applied before the audit block is finalised, so the
    # recorded envelope carries the capped outcome, not the engine's.
    label_cap: str | None = None
    if labels.cap is not None and pd.get("action") == "accept":
        _cap_assess_accept(
            pd, envelope_payload, labels.cap,
            req.tool_call.tool_name if req.tool_call is not None else None)
        label_cap = labels.cap

    # SR-01 / SEC-01: populate every audit field, let the semantic overlay
    # write its binding, then seal once. The previous order (seal, then
    # overlay) left tenant, actor, policy and argument fields outside the
    # hash and the HMAC.
    _populate_envelope_audit_fields(
        envelope_payload=envelope_payload,
        tenant_id=tenant_id,
        actor_identity=_actor_identity,
        tool_call=req.tool_call,
    )

    semantic_context = (
        _assess_semantic_overlay(
            envelope_payload=envelope_payload,
            tool_call=req.tool_call,
            tenant_id=tenant_id,
            question=req.question,
        )
        if req.tool_call is not None
        else None
    )

    # One step: the head this envelope is sealed onto must still be the head
    # when the record is inserted. The oracles have run by now.
    with _CONTROL_PLANE_STORE.chain_append(tenant_id=tenant_id):
        _seal_envelope_audit(
            envelope_payload=envelope_payload,
            tenant_id=tenant_id,
        )
        _record_artifacts(
            request_id=request_id,
            tenant_id=tenant_id,
            question_hash=q_hash,
            req=req,
            elapsed_ms=elapsed_ms,
            report=report,
            envelope_payload=envelope_payload,
            labels=labels,
        )
    _record_metrics(
        decision_action=pd["action"],
        elapsed_ms=elapsed_ms,
        risk_tier=labels.risk_tier,
        total_cost_usd=report.get("total_cost_usd"),
        oracle_calls=report.get("oracle_calls"),
    )

    try:
        with _TRACER.stage_span("api_observability", tenant_id=tenant_id) as obs_span:
            obs_span.set_attribute("remora.elapsed_ms", elapsed_ms)
            obs_span.set_attribute("remora.oracle_calls", report.get("oracle_calls"))
            obs_span.set_attribute("remora.oracle_cost_usd", report.get("total_cost_usd"))
            obs_span.set_attribute(
                "remora.slo.latency_breach",
                elapsed_ms > _SLO_TARGETS["latency_p95_ms"],
            )
            obs_span.set_attribute(
                "remora.slo.oracle_cost_breach",
                float(report.get("total_cost_usd") or 0.0) > _SLO_TARGETS["oracle_cost_per_assess_usd_max"],
            )
    except Exception:
        # Telemetry must never fail a governed decision, but a silent pass
        # made an observability regression — including one caused by a
        # malformed report — invisible. Record it and continue.
        logger.warning("assess telemetry span failed", exc_info=True)

    _assess_response = AssessResponse(
        request_id=request_id,
        proposal_id=proposal_id,
        question_hash=q_hash,
        elapsed_ms=elapsed_ms,
        policy_decision=PolicyDecision(
            action=pd["action"],
            reasons=pd["reasons"],
            risk_estimate=pd.get("risk_estimate"),
            confidence=pd.get("confidence"),
            human_review_required=pd["human_review_required"],
            evidence_required=pd["evidence_required"],
            explanation=pd["explanation"],
            source_of_decision=pd["source_of_decision"],
            policy_version=pd["policy_version"],
            in_sample_calibration_warning=pd.get("in_sample_calibration_warning"),
            fallback_used=pd.get("fallback_used", False),
        ),
        thermodynamic={
            "V": last.get("V"),
            "H": last.get("H"),
            "D": last.get("D"),
            "final_entropy": report.get("final_entropy"),
            "is_converging": report.get("is_converging"),
        },
        oracle_calls=report["oracle_calls"],
        total_cost_usd=report["total_cost_usd"],
        require_rag=report["require_rag"],
        refuse_parametric_verdict=report["refuse_parametric_verdict"],
        state_hash=report["state_hash"],
        envelope=envelope_payload,
        policy_profile=profile_name,
        review_requirements=review_requirements,
        semantic=semantic_context,
        label_source=labels.source,
        label_cap=label_cap,
    )
    return _assess_response


@app.get("/v1/envelope/{request_id}", response_model=dict, tags=["governance"])
def get_envelope(request_id: str, request: Request) -> dict:
    """Fetch a previously generated DecisionEnvelope by request id."""
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "read")
    env = _CONTROL_PLANE_STORE.get_envelope(request_id=request_id, tenant_id=tenant_id)
    if env is None:
        raise HTTPException(status_code=404, detail="envelope not found")
    return {
        "request_id": request_id,
        "tenant_id": tenant_id,
        "envelope": env,
    }


@app.get("/v1/audit/{request_id}", response_model=dict, tags=["governance"])
def get_audit_record(request_id: str, request: Request) -> dict:
    """Fetch structured audit metadata for a request id."""
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "read")
    record = _CONTROL_PLANE_STORE.get_audit_record(request_id=request_id, tenant_id=tenant_id)
    if record is None:
        raise HTTPException(status_code=404, detail="audit record not found")
    return record


@app.get("/v1/audit/chain/verify", response_model=dict, tags=["governance"])
def verify_audit_chain(request: Request, mode: str = "links") -> dict:
    """Verify hash-chain linkage across this tenant's persisted decisions.

    This is the check that makes the stored trail *provable* rather than
    merely present: it walks every persisted audit record in write order and
    confirms each one links to its predecessor, so a deleted or spliced
    decision is detectable. It reports `durable=false` when the active
    backend cannot survive a restart — on such a backend a "valid" chain
    proves nothing about history.

    ``mode=recompute`` (SEC-01) additionally rebuilds each v3 envelope's
    audit hash from the stored payload and compares the HMAC signature when
    ``REMORA_ENVELOPE_SIGNING_KEY`` is set, so rewritten actor, tenant,
    policy or argument fields are detected, not just broken links. v2
    records predate field binding (SR-01) and are counted as links-only.
    """
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "read")

    if mode not in ("links", "recompute"):
        raise HTTPException(status_code=422, detail="mode must be 'links' or 'recompute'")

    lister = getattr(_CONTROL_PLANE_STORE, "list_audit_records_for_tenant", None)
    if lister is None:
        raise HTTPException(
            status_code=501,
            detail="active control-plane store cannot enumerate the audit trail",
        )
    records = lister(tenant_id=tenant_id)
    chain = verify_audit_record_chain(records)
    response = {
        "tenant_id": tenant_id,
        "records_checked": len(records),
        "chain_valid": chain.valid,
        # SR-10/SEC-02 anchor both ends (genesis, head/count). No record is no chain.
        "empty": not records,
        "genesis_ok": chain.genesis_ok,
        "head_hash": chain.head_hash,
        # RMR-CR-007: in links mode this check follows each record's link to
        # its predecessor. It recomputes no hash and compares no signature,
        # so chain_valid must not be read as "intact and authentic" unless
        # mode=recompute was used.
        "verification_scope": "linkage_only" if mode == "links" else "recompute",
        "signature_status": "NOT_CHECKED",
        "breaks": list(chain.breaks),
        "control_plane_backend": _CONTROL_PLANE_BACKEND,
        "durable": _CONTROL_PLANE_DURABLE,
    }
    if mode == "recompute":
        signing_key = os.getenv("REMORA_ENVELOPE_SIGNING_KEY", "").strip() or None
        recomputed = 0
        links_only_v2 = 0
        hash_failures: list[str] = []
        signature_failures: list[str] = []
        envelopes_missing: list[str] = []
        signature_checked = False
        # SR-01 follow-up: a v2 record (links-only) after any v3 record in
        # write order is a downgrade — relabelling a tampered v3 envelope as
        # v2 would otherwise skip the recompute. REMORA_ENVELOPE_V3_REQUIRED
        # refuses every v2 record, for trails written entirely after v3.
        require_v3 = flag_on(
            os.getenv("REMORA_ENVELOPE_V3_REQUIRED", ""), "REMORA_ENVELOPE_V3_REQUIRED")
        seen_v3 = False
        downgraded: list[str] = []
        for record in records:
            request_id = record.get("request_id") if isinstance(record, dict) else None
            envelope = (
                _CONTROL_PLANE_STORE.get_envelope(request_id=request_id, tenant_id=tenant_id)
                if isinstance(request_id, str) and request_id
                else None
            )
            if not isinstance(envelope, dict):
                envelopes_missing.append(str(request_id))
                continue
            audit = envelope.get("audit")
            if not isinstance(audit, dict) or any(
                audit.get(field) != record.get(record_field)
                for field, record_field in (
                    ("hash", "envelope_audit_hash"),
                    ("previous_hash", "envelope_previous_hash"),
                    ("signature", "envelope_signature"),
                )
            ) or (
                # Rows written after the SR-01 follow-up carry the version;
                # older rows do not, and are checked by write order below.
                record.get("envelope_schema_version") is not None
                and audit.get("schema_version") != record.get("envelope_schema_version")
            ):
                hash_failures.append(str(request_id))
                continue
            env_check = verify_stored_envelope(envelope, signing_key=signing_key)
            if env_check.mode == "links":
                if seen_v3 or require_v3:
                    downgraded.append(str(request_id))
                    hash_failures.append(str(request_id))
                else:
                    links_only_v2 += 1
                continue
            seen_v3 = True
            recomputed += 1
            if env_check.hash_ok is False:
                hash_failures.append(str(request_id))
            if env_check.signature_ok is not None:
                signature_checked = True
            if env_check.signature_ok is False:
                signature_failures.append(str(request_id))
        response["chain_valid"] = (
            chain.valid and not hash_failures and not signature_failures and not envelopes_missing
        )
        response["signature_status"] = "CHECKED" if signature_checked else (
            "NOT_CHECKED_NO_KEY" if signing_key is None else "NO_SIGNATURES_PRESENT"
        )
        response["recompute"] = {
            "recomputed": recomputed,
            "links_only_v2": links_only_v2,
            "hash_failures": hash_failures,
            "signature_failures": signature_failures,
            "envelopes_missing": envelopes_missing,
            "downgraded": downgraded,
            # True only when every record was recomputed: links-only v2
            # records mean chain_valid does not cover their field content.
            "fully_recomputed": links_only_v2 == 0 and recomputed > 0,
        }
        if links_only_v2:
            response["verification_scope"] = "recompute_partial"
    return response


@app.post("/v1/review", response_model=dict, tags=["governance"])
def review(req: ReviewRequest, request: Request) -> dict:
    """Submit a human review decision for a previously assessed request."""
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "review")
    _refuse_revoked_caller(tenant_id, request)
    envelope = _CONTROL_PLANE_STORE.get_envelope(request_id=req.request_id, tenant_id=tenant_id)
    if envelope is None:
        raise HTTPException(status_code=404, detail="request not found")
    env_req = envelope.get("request", {}) if isinstance(envelope, dict) else {}
    risk_tier = env_req.get("risk_tier") if isinstance(env_req, dict) else None
    _, profile_cfg = _resolve_tenant_policy_profile(tenant_id, str(risk_tier) if risk_tier is not None else None)
    review_requirements = _extract_review_requirements(profile_cfg)
    _enforce_review_approval_role(
        role=role,
        tenant_id=tenant_id,
        decision=req.decision,
        review_requirements=review_requirements,
    )

    # Audit identity comes from the authenticated credential, never the body
    # (review finding: self-declared reviewer identity breaks non-repudiation).
    principal = _authenticated_principal(request)
    reason = req.reason
    if req.reviewer_id and req.reviewer_id != principal:
        reason = (
            f"{req.reason} [on_behalf_of={req.reviewer_id} "
            "(client-declared, unverified)]"
        )
    _CONTROL_PLANE_STORE.create_review(
        ReviewRecord(
            request_id=req.request_id,
            tenant_id=tenant_id,
            reviewer_id=principal,
            decision=req.decision,
            reason=reason,
            evidence_refs=req.evidence_refs,
            created_at=utc_now_iso(),
        )
    )
    _METRICS["review_total"] = _metric_int("review_total") + 1
    return {
        "status": "recorded",
        "request_id": req.request_id,
        "tenant_id": tenant_id,
        "decision": req.decision,
    }


@app.post("/v1/follow-up", response_model=dict, tags=["governance"])
def follow_up(req: FollowUpRequest, request: Request) -> dict:
    """Submit follow-up actions tied to an assessed request."""
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "follow_up")
    _refuse_revoked_caller(tenant_id, request)
    if _CONTROL_PLANE_STORE.get_envelope(request_id=req.request_id, tenant_id=tenant_id) is None:
        raise HTTPException(status_code=404, detail="request not found")

    _CONTROL_PLANE_STORE.create_follow_up(
        FollowUpRecord(
            request_id=req.request_id,
            tenant_id=tenant_id,
            follow_up_type=req.follow_up_type,
            requested_by=(
                _authenticated_principal(request)
                + (f" (on_behalf_of={req.requested_by}, unverified)"
                   if req.requested_by else "")
            ),
            payload=req.payload,
            created_at=utc_now_iso(),
        )
    )
    _METRICS["follow_up_total"] = _metric_int("follow_up_total") + 1
    return {
        "status": "recorded",
        "request_id": req.request_id,
        "tenant_id": tenant_id,
        "follow_up_type": req.follow_up_type,
    }


def _require_metrics_access(request: Request) -> tuple[str, str]:
    """Authenticate and authorise access to process-global metrics.

    These counters are process-global, not per tenant. When more than one
    tenant is provisioned, exposing them to any tenant holding `read` leaks
    other tenants' decision/refusal volumes, so the global view needs admin.
    A single-tenant deployment has nobody to leak to and keeps `read`.
    Shared by /v1/metrics and /metrics so the Prometheus surface cannot drift
    weaker than the JSON one (SR-05).
    """
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "read")
    if len({t for t, _ in _TOKEN_TABLE.values()}) > 1 and role != "admin":
        raise HTTPException(
            status_code=403,
            detail="global metrics span all tenants; admin role required",
        )
    return tenant_id, role


@app.get("/v1/metrics", response_model=dict, tags=["infrastructure"])
def metrics(request: Request) -> dict:
    """Basic governance gateway metrics for prototype observability."""
    _require_metrics_access(request)
    total = _metric_int("assess_total")
    total_elapsed = _metric_float("total_elapsed_ms")
    mean_elapsed = round(total_elapsed / total, 3) if total else 0.0
    decision_counts = _dict_metric("decision_counts")
    escalates = int(decision_counts.get("escalate", 0))
    escalation_rate = round((escalates / total), 6) if total else 0.0
    avg_oracle_cost = round((_metric_float("oracle_cost_total_usd") / total), 6) if total else 0.0
    return {
        "uptime_seconds": round(time.time() - _START_TIME, 1),
        "assess_total": total,
        "assess_errors": _metric_int("assess_errors"),
        "auth_failures": _metric_int("auth_failures"),
        "review_total": _metric_int("review_total"),
        "follow_up_total": _metric_int("follow_up_total"),
        "evidence_total": _metric_int("evidence_total"),
        "rerun_total": _metric_int("rerun_total"),
        "control_plane_backend": _CONTROL_PLANE_BACKEND,
        "control_plane_durable": _CONTROL_PLANE_DURABLE,
        "execution_state_backend": _execution_state_backend(),
        "execution_state_durable": _execution_state_backend() in ("postgres", "sqlite"),
        "decision_counts": decision_counts,
        "decision_counts_by_risk": _dict_metric("decision_counts_by_risk"),
        # Enforcement path, reported separately from the advisory path above
        # so an operator can tell which plane produced a decision.
        "execution_assess_total": _metric_int("execution_assess_total"),
        "execution_decision_counts": _dict_metric("execution_decision_counts"),
        "execution_approvals_total": _metric_int("execution_approvals_total"),
        "execution_executes_total": _metric_int("execution_executes_total"),
        "execution_tool_calls_executed": _metric_int("execution_tool_calls_executed"),
        "execution_refusals": _dict_metric("execution_refusals"),
        "latency_buckets_ms": _dict_metric("latency_bucket_counts"),
        "mean_assess_latency_ms": mean_elapsed,
        "escalation_rate": escalation_rate,
        "avg_oracle_cost_per_assess_usd": avg_oracle_cost,
        "slo": {
            "targets": {
                "latency_p95_ms": _SLO_TARGETS["latency_p95_ms"],
                "escalation_rate_max": _SLO_TARGETS["escalation_rate_max"],
                "oracle_cost_per_assess_usd_max": _SLO_TARGETS["oracle_cost_per_assess_usd_max"],
            },
            "current": {
                "mean_latency_ms": mean_elapsed,
                "escalation_rate": escalation_rate,
                "avg_oracle_cost_per_assess_usd": avg_oracle_cost,
            },
            "breaches": _dict_metric("slo_breach_counts"),
        },
    }


@app.get("/metrics", response_class=PlainTextResponse, tags=["infrastructure"])
def metrics_prometheus(request: Request) -> PlainTextResponse:
    """Prometheus exposition endpoint for gateway metrics.

    Same process-global counters as /v1/metrics, so the same access rule
    applies (SR-05): the explicit REMORA_PROMETHEUS_PUBLIC opt-out opens the
    text surface only, and never the JSON one.
    """
    if os.getenv("REMORA_PROMETHEUS_PUBLIC", "").lower() not in {"1", "true", "yes"}:
        _require_metrics_access(request)
    return PlainTextResponse(_prometheus_metrics_text(), media_type="text/plain; version=0.0.4")


@app.get("/v1/policy/version", response_model=dict, tags=["governance"])
def policy_version(request: Request) -> dict:
    """Expose active policy-engine version metadata for audit/replay clients."""
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "read")
    version = DecisionReport.__dataclass_fields__["policy_version"].default
    hashes = _policy_component_hashes()
    return {
        "policy_version": str(version),
        "policy_hash": hashes["policy_hash"],
        "risk_profile_hash": hashes["risk_profile_hash"],
        "schema_hash": hashes["schema_hash"],
        "tool_registry_hash": hashes["tool_registry_hash"],
        "opa_policy_hash": hashes["opa_policy_hash"],
        # The two surfaces run different decision paths, so they have
        # different policy identities. Exposing both means an operator can
        # see that rather than having to infer it from behaviour.
        "policy_hash_by_surface": {
            SURFACE_EXECUTION: _policy_component_hashes(
                surface=SURFACE_EXECUTION)["policy_hash"],
            SURFACE_ASSESS: _policy_component_hashes(
                surface=SURFACE_ASSESS)["policy_hash"],
        },
        "engine_mode_flags": _execution_engine_mode_flags(),
        "source": "python_decision_engine",
        "runtime_mode": "production" if _is_production_mode() else "development",
        "control_plane_backend": _CONTROL_PLANE_BACKEND,
        "control_plane_durable": _CONTROL_PLANE_DURABLE,
        "execution_state_backend": _execution_state_backend(),
        "execution_state_durable": _execution_state_backend() in ("postgres", "sqlite"),
    }


@app.post("/v1/evidence", response_model=dict, tags=["governance"])
def evidence(req: EvidenceRequest, request: Request) -> dict:
    """Attach external evidence payloads to a tenant-scoped request record."""
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "evidence")
    _refuse_revoked_caller(tenant_id, request)
    if _CONTROL_PLANE_STORE.get_envelope(request_id=req.request_id, tenant_id=tenant_id) is None:
        raise HTTPException(status_code=404, detail="request not found")

    _CONTROL_PLANE_STORE.create_evidence(
        EvidenceRecord(
            request_id=req.request_id,
            tenant_id=tenant_id,
            evidence_type=req.evidence_type,
            payload=req.payload,
            submitted_by=(
                _authenticated_principal(request)
                + (f" (on_behalf_of={req.submitted_by}, unverified)"
                   if req.submitted_by else "")
            ),
            created_at=utc_now_iso(),
        )
    )
    _METRICS["evidence_total"] = _metric_int("evidence_total") + 1
    return {
        "status": "recorded",
        "request_id": req.request_id,
        "tenant_id": tenant_id,
        "evidence_type": req.evidence_type,
    }


def _stored_label(request_block: dict[str, Any], name: str) -> str | None:
    """A label as the first run got it. The envelope writes an absent one as
    ``unspecified`` (remora/reporting.py), which is not a label to decide on
    and not a risk tier the request model accepts."""
    value = str(request_block.get(name) or "")
    return None if value in {"", "unspecified"} else value


@app.post("/v1/rerun", response_model=dict, tags=["governance"])
def rerun(req: RerunRequest, request: Request) -> dict | JSONResponse:
    """Re-run governance assessment with the same persisted request context."""
    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "rerun")
    _enforce_assess_rate_limit(tenant_id)
    _refuse_revoked_caller(tenant_id, request)
    prior = _CONTROL_PLANE_STORE.get_envelope(request_id=req.request_id, tenant_id=tenant_id)
    if prior is None:
        raise HTTPException(status_code=404, detail="request not found")

    req_block = prior.get("request", {}) if isinstance(prior, dict) else {}
    if not isinstance(req_block, dict) or not str(req_block.get("proposed_action", "")).strip():
        raise HTTPException(status_code=422, detail="stored envelope lacks replayable request block")

    evidence_rows = _CONTROL_PLANE_STORE.get_evidence(request_id=req.request_id, tenant_id=tenant_id)
    evidence_context = _summarize_evidence_for_context(evidence_rows)
    replay_mode = "same_input_plus_evidence" if evidence_rows else "same_input"

    replay_request = AssessRequest(
        question=str(req_block.get("proposed_action", "")),
        context=evidence_context or None,
        domain=_stored_label(req_block, "domain"),
        risk_tier=_stored_label(req_block, "risk_tier"),
        action_type=_stored_label(req_block, "action_type"),
        target_environment=_stored_label(req_block, "target_environment"),
        # A rerun is a fresh decision by definition; replaying the original
        # call's idempotency key here would return the stored answer instead
        # of re-deciding, which is the opposite of what /v1/rerun exists for.
        idempotency_key=None,
    )

    t0 = time.monotonic()
    engine = _make_engine()
    try:
        state = engine.run(
            question=replay_request.question,
            context=replay_request.context,
            domain=replay_request.domain,
            risk_tier=replay_request.risk_tier,
            action_type=replay_request.action_type,
            target_environment=replay_request.target_environment,
            external_evidence=evidence_rows,
        )
        report = engine.report(state)
    except Exception as exc:
        _METRICS["assess_errors"] = _metric_int("assess_errors") + 1
        return _safe_error_response(exc, status_code=500)

    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    q_hash = hashlib.sha256(replay_request.question.encode()).hexdigest()[:16]
    # Same collision-free construction as the assess path (F-08).
    rerun_request_id = f"{q_hash}-rerun-{uuid.uuid4().hex}"

    env = report.get("envelope")
    if env is not None and hasattr(env, "to_dict"):
        envelope_payload = env.to_dict()
    elif isinstance(env, dict):
        envelope_payload = env
    else:
        envelope_payload = {}

    req_payload = envelope_payload.get("request") if isinstance(envelope_payload, dict) else None
    if isinstance(req_payload, dict):
        req_payload["request_id"] = rerun_request_id

    # RMR-AUD-011: the stored envelope keeps no tool identity, so the
    # registry cannot be consulted again. The labels keep ACCEPT only when
    # the original assessment took them from the registry; a record without
    # a label_source predates this rule and is treated as the caller's.
    from remora.toolcall.label_caps import LabelCapReason

    prior_record = _CONTROL_PLANE_STORE.get_audit_record(
        request_id=req.request_id, tenant_id=tenant_id)
    prior_source = (prior_record or {}).get("label_source") or "caller"
    rerun_labels = _AssessLabels(
        replay_request.risk_tier, replay_request.action_type,
        replay_request.target_environment, prior_source,
        None if prior_source == "registry"
        else LabelCapReason.CALLER_LABELS_UNTRUSTED.value,
    )
    rerun_pd = report["policy_decision"]
    rerun_label_cap: str | None = None
    if rerun_labels.cap is not None and rerun_pd.get("action") == "accept":
        _cap_assess_accept(rerun_pd, envelope_payload, rerun_labels.cap, None)
        rerun_label_cap = rerun_labels.cap

    with _CONTROL_PLANE_STORE.chain_append(tenant_id=tenant_id):  # as in /v1/assess
        _finalize_envelope_audit(
            envelope_payload=envelope_payload,
            tenant_id=tenant_id,
            fallback_hash=report.get("state_hash"),
            actor_identity=_authenticated_principal(request),
        )
        _record_artifacts(
            request_id=rerun_request_id,
            tenant_id=tenant_id,
            question_hash=q_hash,
            req=replay_request,
            elapsed_ms=elapsed_ms,
            report=report,
            envelope_payload=envelope_payload,
            labels=rerun_labels,
        )
    pd = report["policy_decision"]
    _record_metrics(
        decision_action=pd["action"],
        elapsed_ms=elapsed_ms,
        risk_tier=replay_request.risk_tier,
        total_cost_usd=report.get("total_cost_usd"),
        oracle_calls=report.get("oracle_calls"),
    )
    _METRICS["rerun_total"] = _metric_int("rerun_total") + 1

    _, profile_cfg = _resolve_tenant_policy_profile(tenant_id, replay_request.risk_tier)
    prior_gate = prior.get("gate") if isinstance(prior, dict) else None
    prior_assessment = prior.get("assessment") if isinstance(prior, dict) else None
    current_gate = envelope_payload.get("gate") if isinstance(envelope_payload, dict) else None
    current_assessment = envelope_payload.get("assessment") if isinstance(envelope_payload, dict) else None
    prior_action = prior_gate.get("outcome") if isinstance(prior_gate, dict) else None
    current_action = current_gate.get("outcome") if isinstance(current_gate, dict) else None
    prior_signal_source = None
    if isinstance(prior_assessment, dict):
        prior_eq = prior_assessment.get("evidence_quality")
        if isinstance(prior_eq, dict):
            prior_signal_source = prior_eq.get("signal_source")
    current_signal_source = None
    if isinstance(current_assessment, dict):
        current_eq = current_assessment.get("evidence_quality")
        if isinstance(current_eq, dict):
            current_signal_source = current_eq.get("signal_source")
    hashes = _policy_component_hashes()
    return {
        "status": "recorded",
        "original_request_id": req.request_id,
        "rerun_request_id": rerun_request_id,
        "tenant_id": tenant_id,
        "elapsed_ms": elapsed_ms,
        "policy_decision": pd,
        "label_source": rerun_labels.source,
        "label_cap": rerun_label_cap,
        "state_hash": report.get("state_hash"),
        "replay_mode": replay_mode,
        "evidence_records_used": len(evidence_rows),
        "envelope": envelope_payload,
        "policy_hash": hashes["policy_hash"],
        "determinism_checks": {
            "same_action_as_original": (
                bool(prior_action == current_action)
                if isinstance(prior_action, str) and isinstance(current_action, str)
                else None
            ),
            "same_evidence_signal_source": (
                bool(prior_signal_source == current_signal_source)
                if isinstance(prior_signal_source, str) and isinstance(current_signal_source, str)
                else None
            ),
            "stable_policy_hash": bool(hashes["policy_hash"]),
        },
        "review_requirements": _extract_review_requirements(profile_cfg),
    }


# REM-035: end-to-end execution state machine (assess -> review -> re-gate
# -> one-time grant -> PEP consume), wired as a first-class API path.
from servers import execution_api as _execution_api_mod
from servers.execution_api import contexts_router as _contexts_router
from servers.execution_api import router as _execution_router


class _ProposalIdHeaderMiddleware:
    """Phase 13 observability: surface the proposal identity this request was
    about as X-Remora-Proposal-Id, so logs/traces/proxies correlate on the
    same FT-01 join key the body and audit chain carry — without parsing
    bodies. Raw ASGI (not BaseHTTPMiddleware): the endpoint must run in the
    SAME task so its contextvar set is visible when response headers start.
    Reset per request; absent when no proposal was involved."""

    def __init__(self, asgi_app: Any) -> None:
        self.app = asgi_app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        holder: dict = {"id": None}
        # Resolved through the module at call time, never imported by value.
        # A by-value alias binds the ContextVar OBJECT this module saw at its
        # own import; a reload of servers.execution_api re-executes that
        # module and creates a new one, after which the middleware sets a
        # variable no route ever reads and the header silently disappears.
        # The two ends of this correlation must be the same object by
        # construction, not by import-order luck.
        current = _execution_api_mod.CURRENT_PROPOSAL_ID
        token = current.set(holder)

        async def send_with_header(message: Any) -> None:
            if message["type"] == "http.response.start":
                proposal_id = holder.get("id")
                if proposal_id:
                    headers = list(message.get("headers", []))
                    headers.append(
                        (b"x-remora-proposal-id", proposal_id.encode("ascii"))
                    )
                    message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        finally:
            current.reset(token)


app.add_middleware(_ProposalIdHeaderMiddleware)


_DEFAULT_MAX_REQUEST_BYTES = 1_048_576  # 1 MiB


def _max_request_bytes() -> int:
    """Per-request body cap from REMORA_MAX_REQUEST_BYTES (default 1 MiB)."""
    raw = os.getenv("REMORA_MAX_REQUEST_BYTES", "").strip()
    try:
        value = int(raw) if raw else _DEFAULT_MAX_REQUEST_BYTES
    except ValueError:
        return _DEFAULT_MAX_REQUEST_BYTES
    return value if value > 0 else _DEFAULT_MAX_REQUEST_BYTES


class _BodyTooLarge(Exception):
    pass


class _BodySizeLimitMiddleware:
    """Reject request bodies above REMORA_MAX_REQUEST_BYTES with 413.

    Checked on the declared Content-Length and again on the bytes actually
    streamed, so chunked uploads and lying clients are bounded too. Without
    this a tenant could store arbitrarily large rows in the chain and
    control-plane store through the unbounded dict fields.
    """

    def __init__(self, asgi_app: Any) -> None:
        self.app = asgi_app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = _max_request_bytes()
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = 0
                if declared > limit:
                    await self._reject(send, limit)
                    return
                break

        seen = 0
        exceeded = False
        responded = False

        async def limited_receive() -> Any:
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def tracking_send(message: Any) -> None:
            nonlocal responded
            if exceeded:
                # The framework turns the aborted body read into its own 400;
                # the real outcome is 413, so that response is replaced.
                if not responded:
                    responded = True
                    await self._reject(send, limit)
                return
            if message["type"] == "http.response.start":
                responded = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if responded and not exceeded:
                raise
        if exceeded and not responded:
            await self._reject(send, limit)

    @staticmethod
    async def _reject(send: Any, limit: int) -> None:
        body = json.dumps(
            {"detail": f"request body exceeds {limit} bytes "
                       "(REMORA_MAX_REQUEST_BYTES)"}
        ).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": body})


# Strict raw-JSON admission on the surfaces that compute a tool-call hash
# (servers/strict_json_ingress.py): duplicate member names, non-finite
# numbers, unpaired surrogates, invalid UTF-8 and excessive depth are refused
# on the wire, before the framework parser can collapse them. Registered
# before the body-size limit so that limit stays outermost and bounds the
# bytes this guard buffers. An admitted body is replayed unchanged.
from servers.strict_json_ingress import (
    STORED_TEXT_PATH_PREFIXES,
    StrictJsonIngressMiddleware,
    refuse_unstorable_values,
)

app.add_middleware(StrictJsonIngressMiddleware)
app.add_middleware(StrictJsonIngressMiddleware, prefixes=STORED_TEXT_PATH_PREFIXES,
                   admit=refuse_unstorable_values)
app.add_middleware(_BodySizeLimitMiddleware)

app.include_router(_execution_router)
app.include_router(_contexts_router)


def _apply_surface_selection() -> None:
    """Unmount the routes of any surface this deployment does not serve.

    Runs after every route is registered, including the execution router, so
    the set it filters is the complete one.

    Removal, not a guard inside the handler: a 404 from a route that does not
    exist and a 403 from one that does are different facts, and only the first
    is true. It also means the OpenAPI document this process serves describes
    what it actually offers — a consumer generating a client against it cannot
    build calls into a surface that will never answer.
    """
    enabled = enabled_surfaces()
    if SURFACE_ASSESS in enabled:
        return
    app.router.routes = [
        route for route in app.router.routes
        if getattr(route, "path", None) not in _ASSESS_SURFACE_PATHS
    ]
    # The cached schema, if anything has already generated one, would still
    # advertise the removed paths.
    app.openapi_schema = None
    logging.getLogger("remora.api").info(
        "surfaces enabled: %s (unmounted %d assess route(s))",
        ",".join(sorted(enabled)), len(_ASSESS_SURFACE_PATHS),
    )


_apply_surface_selection()


def _build_executor_dispatcher_at_startup() -> None:
    """CR-005: an executor under a strict contract validates its registry at
    startup. The dispatcher is otherwise built on the first dispatch, so a
    registry that breaks the signed effect policy would serve until then."""
    from remora.profiles import STRICT_PROFILES, current_runtime_profile

    if current_runtime_profile() not in STRICT_PROFILES:
        return
    from remora.enforcement.custody import DOMAIN_EXECUTOR, domain_role

    if domain_role(strict=False) != DOMAIN_EXECUTOR:
        return
    from servers import execution_api

    if execution_api._binding_policy() is not None:
        execution_api._tool_dispatcher()


_build_executor_dispatcher_at_startup()


# Opt-in error reporting (SENTRY_DSN), after every route is mounted; off by
# default and never fatal (remora/observability/sentry.py).
from remora.observability.sentry import init_sentry_from_env as _init_sentry

_init_sentry(release=_PACKAGE_VERSION)

# Capability Activation Manifest (ADR-UE-03 slice 2): effective modes computed
# once at startup. Refuses to start only with REMORA_CAM_REQUIRED=1; no
# enforcement path reads the report yet.
from remora.governance.capability_activation import (
    validate_activation_at_startup as _validate_activation,
)

CAPABILITY_ACTIVATION = _validate_activation()


@app.get("/v1/system/capabilities", response_model=dict, tags=["governance"])
def system_capabilities(request: Request) -> dict:
    """The capability catalogue joined with this deployment's activation manifest.

    ADR-UE-03 slice 4. One row per registered capability: its registered
    maturity and primary hook from the packaged catalogue, and the requested
    and effective mode computed at startup from the signed manifest, with the
    reasons and premise results. Without a manifest every mode is
    ``NOT_ESTABLISHED``. Tenant-authenticated, ``read`` capability; no signer
    or credential material is returned. Read-only: nothing here changes a mode.
    """
    from remora.governance.capability_activation import catalogue_view

    tenant_id, role = _authenticate(request)
    _require_tenant_capability(role, tenant_id, "read")
    return catalogue_view(CAPABILITY_ACTIVATION)


# Fault injection on the OT pilot (2026-10-26): with Postgres stopped, assess
# and execute refused and nothing ran, but both answered a bare 500. A client
# cannot tell that from a defect, so it cannot know a retry is the move.
_DURABLE_STATE_DRIVERS = frozenset({"psycopg", "psycopg2"})


def _is_durable_state_outage(exc: BaseException) -> bool:
    """Whether ``exc`` is a PostgreSQL driver's ``OperationalError``.

    psycopg v3 and psycopg2 raise it when the connection fails or is lost;
    SQL errors are other classes and stay internal errors. Matched on the
    class hierarchy by module and name, so neither driver has to be
    installed. SQLite's ``OperationalError`` is not matched: it also covers
    SQL errors.
    """
    for klass in type(exc).__mro__:
        root = klass.__module__.split(".", 1)[0]
        if klass.__name__ == "OperationalError" and root in _DURABLE_STATE_DRIVERS:
            return True
    return False


def _unhandled_response(exc: Exception) -> JSONResponse:
    """503 ``durable_state_unavailable`` for a store outage, else the safe 500.

    Both keep the correlation id and log the exception server-side; neither
    body carries the driver's message, which can name hosts and DSNs.
    """
    response = _safe_error_response(exc, status_code=500)
    if not _is_durable_state_outage(exc):
        return response
    body = json.loads(bytes(response.body))
    return JSONResponse(status_code=503, content={
        "detail": "durable_state_unavailable",
        "correlation_id": body["correlation_id"],
    })


# Fault injection on the OT pilot (2026-10-26): with Postgres stopped,
# /v1/health kept answering ok, so an orchestrator would have kept routing
# writes to a process that could only refuse them. Liveness stays as it is;
# readiness reads the durable store the execution layer writes to.

#: Bound on the readiness connection attempt, so a probe cannot hang.
_READINESS_TIMEOUT_SECONDS = 2
#: An answer is reused this long. The route takes no token, and without the
#: cache every unauthenticated request would open a database connection.
_READINESS_CACHE_SECONDS = 1.0
_READINESS_LOCK = threading.Lock()
_READINESS_CACHE: tuple[float, tuple[str, str, str], dict[str, Any]] | None = None


def _readiness_clock() -> float:
    return time.monotonic()


def _reset_readiness_cache() -> None:
    """Test hook: forget the cached readiness answer."""
    global _READINESS_CACHE
    with _READINESS_LOCK:
        _READINESS_CACHE = None


def _probe_postgres(dsn: str) -> str:
    try:
        import psycopg

        with psycopg.connect(dsn, connect_timeout=_READINESS_TIMEOUT_SECONDS) as conn:
            conn.execute("SELECT 1")
    except Exception as exc:
        # The class only: a driver message can name the host and the user.
        logger.warning("readiness: durable state unavailable (%s)", type(exc).__name__)
        return "unavailable"
    return "ok"


def _probe_sqlite(chain_db: str) -> str:
    """Open an existing file read-only; a file not yet written needs a
    directory the process can write. The probe never creates the store."""
    import sqlite3

    path = Path(_sqlite_path_from_dsn(chain_db) or chain_db)
    if not path.exists():
        if path.parent.is_dir() and os.access(path.parent, os.W_OK):
            return "ok"
        logger.warning("readiness: REMORA_CHAIN_DB directory is missing or read-only")
        return "unavailable"
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True,
                               timeout=_READINESS_TIMEOUT_SECONDS)
        try:
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        logger.warning("readiness: durable state unavailable (%s)", type(exc).__name__)
        return "unavailable"
    return "ok"


def _readiness() -> dict[str, Any]:
    """The readiness answer: the backend and whether its store answers.

    ``not_configured`` without a durable store, which production mode
    already refuses at startup; ``not_checked`` for the Worker state
    endpoint alone, which this probe does not reach.
    """
    global _READINESS_CACHE
    dsn = os.getenv("REMORA_PG_DSN", "").strip()
    chain_db = os.getenv("REMORA_CHAIN_DB", "").strip()
    key = (dsn, chain_db, os.getenv("REMORA_STATE_ENDPOINT", "").strip())
    with _READINESS_LOCK:
        now = _readiness_clock()
        cached = _READINESS_CACHE
        if cached is not None and cached[1] == key and now - cached[0] < _READINESS_CACHE_SECONDS:
            return cached[2]
        backend = _execution_state_backend()
        if dsn:
            state = _probe_postgres(dsn)
        elif chain_db:
            state = _probe_sqlite(chain_db)
        elif backend == "state_endpoint_partial":
            state = "not_checked"
        else:
            state = "not_configured"
        answer = {
            "status": "not_ready" if state == "unavailable" else "ready",
            "backend": backend,
            "checks": {"durable_state": state},
        }
        _READINESS_CACHE = (now, key, answer)
        return answer


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    backend: str
    checks: dict[str, str]


@app.get(
    "/v1/ready", response_model=ReadinessResponse, tags=["infrastructure"],
    responses={503: {"model": ReadinessResponse,
                     "description": "The durable store does not answer."}},
)
def ready() -> JSONResponse:
    """Readiness probe: 503 ``not_ready`` while the durable store is down.

    ``/v1/health`` is liveness and answers ``ok`` while the process runs.
    This route connects to ``REMORA_PG_DSN`` (or opens ``REMORA_CHAIN_DB``
    read-only) with a two-second bound and reports only ``ok`` or
    ``unavailable``, never the driver's message. No token: an orchestrator
    must be able to ask. An answer is reused for one second.
    """
    answer = _readiness()
    return JSONResponse(status_code=503 if answer["status"] == "not_ready" else 200,
                        content=answer)
