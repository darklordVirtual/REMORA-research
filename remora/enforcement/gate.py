# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""EnforcementGate — Policy Enforcement Point (PEP) for REMORA.

Implements intern_forbedring.txt §5.A-B (REM-013): the PEP layer verifies
a signed PolicyDecisionToken from the PDP before allowing action execution.

Without a valid token, the gate fails closed (refuses to execute).

ARCHITECTURAL BOUNDARY (REM-013): The PEP must never call the PDP directly.
It receives a signed token from outside (via the API or orchestrator) and
verifies it before enforcement. This separation ensures the enforcement layer
cannot be bypassed by re-using a stale token or forging a decision.

Enforcement levels:
    strict=True  — reject unsigned tokens (production mode)
    strict=False — allow unsigned tokens with a warning (development mode).
        Only the signature requirement is waived: the observation hash,
        the authorization context and the expiry window are still enforced,
        and the result reports token_verified=False because no signature
        was checked.
"""
from __future__ import annotations

import logging
import warnings
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC
from typing import Any

from remora.enforcement.token import (
    AuthorizationContext,
    PolicyDecisionToken,
    TokenVerificationResult,
)
from remora.observability.events import governance_event
from remora.timebase import utc_now


@dataclass(frozen=True)
class EnforcementResult:
    """Result of an enforcement gate check."""
    allowed: bool
    action: str
    token_verified: bool
    reason: str
    strict_mode: bool



# The consumed-grant ledger's schema, one for all three backends: SQLite and D1
# (SQLite underneath) read Postgres's TIMESTAMP WITH TIME ZONE and BIGINT with
# the same column affinity as TIMESTAMP and INTEGER.
_LEDGER_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS pep_consumed (jti TEXT PRIMARY KEY, "
    "consumed_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP)",
    "CREATE TABLE IF NOT EXISTS pep_ledger_watermark (id INTEGER PRIMARY KEY, "
    "issued_count BIGINT NOT NULL DEFAULT 0, "
    "last_reset_at TIMESTAMP WITH TIME ZONE, last_reset_reason TEXT)",
    # The mark exists from the moment the ledger does, so a deleted mark row
    # is evident instead of reading as a ledger that never consumed a grant.
    "INSERT INTO pep_ledger_watermark (id, issued_count) VALUES (1, 0) "
    "ON CONFLICT (id) DO NOTHING",
)


class EnforcementGate:
    """Policy Enforcement Point — verifies signed PDP tokens before execution.

    In strict mode (production), unsigned tokens are rejected.
    In non-strict mode (development), unsigned tokens are allowed with a
    warning, but every non-signature binding still has to hold.

    Usage::

        gate = EnforcementGate(strict=True)
        result = gate.check(token)
        if result.allowed:
            execute_tool(...)
        else:
            raise RuntimeError(f"Enforcement gate blocked: {result.reason}")
    """

    ACCEPT_ACTIONS = frozenset({"accept"})
    # Reject tokens whose issued_at is unreasonably old even if the signed
    # expiry is still in the future (defence in depth against long-TTL issuance).
    MAX_TOKEN_AGE_SECONDS = 3600

    def __init__(self, strict: bool = True, audience: str = "", dsn: str = "",
                 db_path: str = "", state_endpoint: str = "") -> None:
        self.strict = strict
        self.audience = audience
        self._dsn = dsn
        self._db_path = db_path
        # Durable ledger over the Worker's D1 binding, for a container with no
        # writable disk and no database credential. Found via decision-os-min's
        # HB-1 write-up: this gate knew REMORA_PG_DSN and REMORA_CHAIN_DB but
        # not the state endpoint, so the Cloudflare deployment silently fell to
        # the in-memory set — the exact replay-after-restart class the durable
        # ledger exists to close, reintroduced by a backend the guard accepted
        # but the gate never learned to use.
        self._state_endpoint = state_endpoint
        # One-time consumption: jti values this PEP has already executed on.
        import threading
        self._consumed: set[str] = set()
        self._consume_lock = threading.Lock()
        from remora.persistence.sqlite_path import refuse_memory_db
        refuse_memory_db(self._db_path, what="PEP consumed-jti ledger")
        self._ensure_table()

    @contextmanager
    def _ledger(self) -> Iterator[tuple[Any, str]]:
        """A connection to the durable ledger and its placeholder.

        One place that knows the three backends. ``verify_ledger`` and
        ``reset_ledger_watermark`` each used to carry their own copy of every
        branch, and that is how the D1 reset branch went missing until
        2026-10-13. Callers check :meth:`_durable` first.
        """
        if self._dsn:
            from remora.persistence import pg_schema

            with pg_schema.connect(self._dsn) as conn:
                yield conn, "%s"
        elif self._db_path:
            import sqlite3

            with sqlite3.connect(self._db_path) as conn:
                yield conn, "?"
        else:
            from remora.persistence.d1_connection import connect

            with connect(self._state_endpoint) as conn:
                yield conn, "?"

    def _durable(self) -> bool:
        return bool(self._dsn or self._db_path or self._state_endpoint)

    def _ensure_table(self) -> None:
        if not self._durable():
            return
        with self._ledger() as (conn, _):
            if self._dsn:
                from remora.persistence import pg_schema

                pg_schema.create(conn, "pep_consumed", *_LEDGER_SCHEMA)
            else:
                for ddl in _LEDGER_SCHEMA:
                    conn.execute(ddl)
            conn.commit()

    # -- ledger integrity (architect review 2026-08-05) --------------------
    #
    # The consumed-grant ledger is what makes a one-time grant one-time. A
    # deleted row does not fail anything — it silently re-authorizes an
    # execution that was already spent, which is the quietest failure in
    # the enforcement path. The audit chain is tamper-evident; moving the
    # tamper target to the ledger without giving it the same property just
    # relocates the problem.
    #
    # This does not prevent deletion (a database owner always can). It
    # makes deletion EVIDENT: a durable high-water mark counts grants ever
    # consumed, and a ledger holding fewer rows than that has lost some.
    # Legitimate pruning stays possible through an explicit reset, so the
    # discipline is "operator-authorized", not "impossible".

    def _bump_watermark(self, conn: Any) -> None:
        """Count one more consumed grant, in the caller's transaction.

        Same statement on both backends: no parameters, so no placeholder
        dialect difference to carry.
        """
        conn.execute(
            "INSERT INTO pep_ledger_watermark (id, issued_count) "
            "VALUES (1, 1) ON CONFLICT (id) DO UPDATE SET "
            "issued_count = pep_ledger_watermark.issued_count + 1"
        )

    def verify_ledger(self, *, expected_high_water_mark: int | None = None) -> dict[str, Any]:
        """Report whether the consumed-grant ledger still holds every grant.

        Rows and mark live in the same store, so whoever can delete both can
        make a wiped ledger agree with itself. A missing mark row is reported
        (``watermark_missing``); a mark rewritten in place is not detectable
        from the store. ``expected_high_water_mark``, a count of consumed
        grants held outside the store, closes that: a ledger below it has
        lost grants. ``empty`` says when nothing was ever consumed, which
        verifies nothing about grants.

        ``intact`` is ``True`` when the row count matches the high-water
        mark, ``False`` when rows are missing, and ``None`` when there is
        no durable ledger to verify — ``None`` means *unknown*, never
        *fine*, because an in-process ledger loses everything on restart
        and reporting it as intact would be a false comfort.
        """
        if not self._durable():
            return {
                "durable": False,
                "intact": None,
                "consumed_rows": len(self._consumed),
                "high_water_mark": None,
                "last_reset_reason": None,
                "problems": [
                    "in-process ledger: consumed grants are lost on restart, "
                    "so integrity cannot be verified. Set REMORA_PG_DSN or "
                    "REMORA_CHAIN_DB."
                ],
            }
        with self._ledger() as (conn, _):
            # COUNT(*) always returns exactly one row.
            rows = conn.execute("SELECT COUNT(*) FROM pep_consumed").fetchone()[0]
            mark = conn.execute(
                "SELECT issued_count, last_reset_reason FROM "
                "pep_ledger_watermark WHERE id = 1"
            ).fetchone()

        issued = int(mark[0]) if mark else 0
        reason = mark[1] if mark else None
        problems: list[str] = []
        if mark is None:
            problems.append(
                "watermark_missing: the high-water mark row is gone, so the "
                "ledger cannot show whether grants were deleted with it"
            )
        if expected_high_water_mark is not None and issued < expected_high_water_mark:
            problems.append(
                f"high-water mark {issued} is below the externally held "
                f"{expected_high_water_mark}: the ledger was rolled back or wiped"
            )
        if rows < issued:
            problems.append(
                f"ledger holds {rows} consumed grants but {issued} were "
                f"consumed: {issued - rows} missing. A deleted grant is "
                "replayable — investigate before trusting one-time "
                "authorization, and reset the watermark only if the removal "
                "was a deliberate, authorized prune."
            )
        if rows > issued:
            problems.append(
                f"ledger holds {rows} consumed grants but its high-water mark "
                f"records only {issued}: {rows - issued} unaccounted rows. "
                "Investigate out-of-band inserts, lost counter state or an "
                "incomplete restore before trusting one-time grant evidence."
            )
        return {
            "durable": True,
            "intact": not problems,
            "empty": int(rows) == 0 and issued == 0,
            "consumed_rows": int(rows),
            "high_water_mark": issued,
            "last_reset_reason": reason,
            "problems": problems,
        }

    def reset_ledger_watermark(self, *, reason: str) -> None:
        """Re-baseline the mark after an authorized prune. Reason required.

        Deliberately explicit: an unexplained reset is indistinguishable
        from covering up a deletion, so the reason is stored alongside the
        new mark and surfaced by :meth:`verify_ledger`.
        """
        if not reason or not reason.strip():
            raise ValueError("resetting the ledger watermark requires a reason")
        if not self._durable():
            raise RuntimeError(
                "no durable ledger to re-baseline; the in-process ledger has "
                "no watermark"
            )
        with self._ledger() as (conn, ph):
            count = conn.execute("SELECT COUNT(*) FROM pep_consumed").fetchone()[0]
            # ph is the backend's parameter marker ("%s" or "?"), never data;
            # count and reason travel as parameters.
            conn.execute(
                "INSERT INTO pep_ledger_watermark "  # noqa: S608
                "(id, issued_count, last_reset_at, last_reset_reason) "
                f"VALUES (1, {ph}, CURRENT_TIMESTAMP, {ph}) "
                "ON CONFLICT (id) DO UPDATE SET issued_count = excluded.issued_count, "
                "last_reset_at = excluded.last_reset_at, "
                "last_reset_reason = excluded.last_reset_reason",
                (count, reason),
            )
            conn.commit()

    def _ledger_unavailable(
        self, token: PolicyDecisionToken, vr: Any, backend: str, exc: BaseException
    ) -> EnforcementResult:
        """One refusal for every backend whose consumed-grant ledger failed.

        RMR-CR-015. The D1 path already turned an outage into the named
        refusal ``consumed_ledger_unavailable``; Postgres and SQLite caught
        only the uniqueness violation, so any other database error escaped
        as an exception. That still failed closed, but skipped the
        ``grant.checked`` event and the refusal record in the chain. Now every
        backend gives the same outcome and reason; the backend and error
        class go to the operational event, never the error text.

        Not consuming authority is what the refusal guarantees when the write
        never committed. If a commit succeeded and the connection failed
        before it was acknowledged, the grant is spent and the call refused:
        fail closed, never a second execution.
        """
        governance_event(
            "grant.ledger_unavailable",
            level=logging.WARNING,
            backend=backend,
            error_class=type(exc).__name__,
            token_jti=token.jti,
        )
        return EnforcementResult(
            allowed=False,
            action=token.action,
            token_verified=vr.verified,
            reason="consumed_ledger_unavailable",
            strict_mode=self.strict,
        )

    def check(
        self,
        token: PolicyDecisionToken,
        expected_observation_hash: str | None = None,
        consume: bool = False,
        now: str | None = None,
        context: "AuthorizationContext | None" = None,
        connection: Any = None,
    ) -> EnforcementResult:
        """Check whether the token authorizes execution, and log the outcome.

        ``connection`` is an open admission transaction on this gate's own
        Postgres or SQLite ledger (WS1-M4, ADR-ws1-m4-admission-topology).
        The spend then joins that transaction and commits or rolls back with
        it; the gate never commits it. Without one, nothing changes.

        Every exit path funnels through the ``grant.checked`` governance
        event. It used to be emitted only on the fall-through path, so the
        refusals an operator most needs to see — bad signature, replay,
        stale token — left no operational record (issue #280 event-contract
        round). ``consumed`` is derived, not asserted by branches: a spend
        happened iff consumption was requested and the check allowed.
        """
        result = self._check_unlogged(
            token, expected_observation_hash, consume, now, context, connection)
        governance_event(
            "grant.checked",
            level=logging.INFO if result.allowed else logging.WARNING,
            allowed=result.allowed,
            action=result.action,
            reason=result.reason,
            token_jti=token.jti,
            consumed=bool(consume and result.allowed),
            # An enlisted spend is final only when the caller commits. Only
            # then is the field present, so every other event keeps its shape.
            **({"enlisted": True} if connection is not None else {}),
            strict_mode=self.strict,
            token_verified=result.token_verified,
        )
        return result

    def _check_unlogged(
        self,
        token: PolicyDecisionToken,
        expected_observation_hash: str | None,
        consume: bool,
        now: str | None,
        context: "AuthorizationContext | None",
        connection: Any,
    ) -> EnforcementResult:
        """The decision logic behind :meth:`check`, with no logging.

        No defaults: :meth:`check` is the only caller and passes every
        argument, and a default here could only ever disagree with check()'s.

        Args:
            token: PolicyDecisionToken from the PDP layer.
            expected_observation_hash: If provided, verify the token's observation
                hash matches (prevents token reuse for a different observation).

        Returns:
            EnforcementResult with allowed=True only if the token is valid and
            the decision is ACCEPT.
        """
        # Verify signature
        vr: TokenVerificationResult = token.verify(
            expected_observation_hash, now=now, context=context)

        if not vr.verified:
            if not token.is_signed and not self.strict:
                # Development mode: the SIGNATURE requirement is waived, and
                # nothing else. verify() returns as soon as it finds no
                # signature, so this path used to skip the observation-hash,
                # context and expiry comparisons entirely: a token minted for
                # observation A authorised a call on observation B, under a
                # foreign context, past its expiry. Re-run those bindings
                # here. The expiry is not REQUIRED on this path -- a
                # hand-built legacy token carries none, and the maximum-age
                # bound below stands in for it -- but an expiry that IS
                # present is enforced.
                warnings.warn(
                    f"EnforcementGate: unsigned token accepted in non-strict mode "
                    f"(reason: {vr.reason}). Set REMORA_PDP_SIGNING_KEY for production.",
                    # check() -> _check_unlogged() -> here: 3 names check()'s caller.
                    stacklevel=3,
                )
                br = token.check_bindings(
                    expected_observation_hash, now=now, context=context,
                    require_expiry=False,
                )
                if not br.verified:
                    return EnforcementResult(
                        allowed=False,
                        action=token.action,
                        token_verified=False,
                        reason=f"token_verification_failed:{br.reason}",
                        strict_mode=self.strict,
                    )
            else:
                return EnforcementResult(
                    allowed=False,
                    action=token.action,
                    token_verified=False,
                    reason=f"token_verification_failed:{vr.reason}",
                    strict_mode=self.strict,
                )

        # Audience binding: a gate configured with an audience only honours
        # tokens addressed to it.
        if self.audience and token.audience != self.audience:
            return EnforcementResult(
                allowed=False,
                action=token.action,
                token_verified=vr.verified,
                reason="audience_mismatch",
                strict_mode=self.strict,
            )

        # Maximum token age from issued_at (independent of the signed expiry).
        # Malformed or ambiguous timestamps fail CLOSED with a machine-readable
        # reason — check() must never raise an uncaught naive/aware TypeError
        # (a naive issued_at parsed fine but exploded on subtraction against
        # the aware clock; coerce both sides to UTC like token.verify does).
        from datetime import datetime
        try:
            issued = datetime.fromisoformat(token.issued_at)
            current = (
                datetime.fromisoformat(now)
                if now is not None else utc_now()
            )
            if issued.tzinfo is None:
                issued = issued.replace(tzinfo=UTC)
            if current.tzinfo is None:
                current = current.replace(tzinfo=UTC)
            age_seconds = (current - issued).total_seconds()
        except (ValueError, TypeError):
            return EnforcementResult(
                allowed=False,
                action=token.action,
                token_verified=vr.verified,
                reason="issued_at_unparseable",
                strict_mode=self.strict,
            )
        if age_seconds < 0:
            # Future issued_at: clock-skewed or malicious issuer input. Same
            # fail-closed posture as token.verify's current < issued check,
            # enforced here too because non-strict unsigned flows can reach
            # this point without a verified expiry window.
            return EnforcementResult(
                allowed=False,
                action=token.action,
                token_verified=vr.verified,
                reason="token_issued_in_future",
                strict_mode=self.strict,
            )
        if age_seconds > self.MAX_TOKEN_AGE_SECONDS:
            return EnforcementResult(
                allowed=False,
                action=token.action,
                token_verified=vr.verified,
                reason="token_too_old",
                strict_mode=self.strict,
            )

        allowed = token.action in self.ACCEPT_ACTIONS
        reason = "accept" if allowed else f"decision_{token.action}_not_accept"

        # One-time consumption (atomic check-and-consume under the lock):
        # a jti this gate has executed on can never authorise again.
        if consume and allowed and self.strict and not token.jti:
            # A jti-less token cannot be tracked, so it could be replayed
            # without limit. Strict mode refuses it (fail closed); the
            # non-strict development path keeps accepting hand-built tokens.
            return EnforcementResult(
                allowed=False,
                action=token.action,
                token_verified=vr.verified,
                reason="token_missing_jti",
                strict_mode=self.strict,
            )
        if token.jti and connection is not None:
            return self._spend_enlisted(
                connection, token, vr, consume=consume and allowed, allowed=allowed,
                reason=reason)
        if token.jti:
            if self._dsn:
                import psycopg  # type: ignore

                from remora.persistence import pg_schema
                try:
                    # Every grant counts up one shared row, so two spends meet there.
                    with pg_schema.connect(self._dsn) as conn:
                        if allowed and consume:
                            with conn.transaction():
                                conn.execute("INSERT INTO pep_consumed (jti) VALUES (%s)", (token.jti,))
                                self._bump_watermark(conn)
                        else:
                            row = conn.execute("SELECT 1 FROM pep_consumed WHERE jti = %s", (token.jti,)).fetchone()
                            if row:
                                raise psycopg.IntegrityError()
                except psycopg.IntegrityError:
                    return EnforcementResult(
                        allowed=False,
                        action=token.action,
                        token_verified=vr.verified,
                        reason="token_already_consumed",
                        strict_mode=self.strict,
                    )
                except psycopg.Error as exc:
                    return self._ledger_unavailable(token, vr, "postgres", exc)
            elif self._db_path:
                import sqlite3
                try:
                    with sqlite3.connect(self._db_path) as conn:
                        if allowed and consume:
                            conn.execute("INSERT INTO pep_consumed (jti) VALUES (?)", (token.jti,))
                            self._bump_watermark(conn)
                            conn.commit()
                        else:
                            row = conn.execute("SELECT 1 FROM pep_consumed WHERE jti = ?", (token.jti,)).fetchone()
                            if row:
                                raise sqlite3.IntegrityError()
                except sqlite3.IntegrityError:
                    return EnforcementResult(
                        allowed=False,
                        action=token.action,
                        token_verified=vr.verified,
                        reason="token_already_consumed",
                        strict_mode=self.strict,
                    )
                except sqlite3.Error as exc:
                    return self._ledger_unavailable(token, vr, "sqlite", exc)
            elif self._state_endpoint:
                from remora.persistence.d1_connection import (
                    D1Unavailable,
                    connect,
                )
                try:
                    with connect(self._state_endpoint) as conn:
                        if allowed and consume:
                            # INSERT + watermark commit as ONE atomic batch:
                            # the PRIMARY KEY is the compare-and-set, so of
                            # two racers exactly one commit succeeds and the
                            # other surfaces the UNIQUE violation below.
                            conn.execute(
                                "INSERT INTO pep_consumed (jti) VALUES (?)",
                                (token.jti,))
                            self._bump_watermark(conn)
                        else:
                            row = conn.execute(
                                "SELECT 1 FROM pep_consumed WHERE jti = ?",
                                (token.jti,)).fetchone()
                            if row:
                                return EnforcementResult(
                                    allowed=False,
                                    action=token.action,
                                    token_verified=vr.verified,
                                    reason="token_already_consumed",
                                    strict_mode=self.strict,
                                )
                except D1Unavailable as exc:
                    if "UNIQUE" in str(exc):
                        return EnforcementResult(
                            allowed=False,
                            action=token.action,
                            token_verified=vr.verified,
                            reason="token_already_consumed",
                            strict_mode=self.strict,
                        )
                    # The store the one-time property lives in cannot be
                    # reached. Assuming unspent is exactly the double-spend
                    # the ledger exists to prevent, so this fails closed.
                    return self._ledger_unavailable(token, vr, "d1", exc)
            else:
                with self._consume_lock:
                    if token.jti in self._consumed:
                        return EnforcementResult(
                            allowed=False,
                            action=token.action,
                            token_verified=vr.verified,
                            reason="token_already_consumed",
                            strict_mode=self.strict,
                        )
                    if allowed and consume:
                        self._consumed.add(token.jti)

        result = EnforcementResult(
            allowed=allowed,
            action=token.action,
            token_verified=vr.verified,
            reason=reason,
            strict_mode=self.strict,
        )
        return result

    def _spend_enlisted(self, conn: Any, token: PolicyDecisionToken, vr: Any, *,
                        consume: bool, allowed: bool, reason: str) -> EnforcementResult:
        """Spend or look up ``token.jti`` on the caller's open transaction.

        Postgres runs the spend in a savepoint, so a duplicate key aborts the
        savepoint and leaves the caller's transaction usable. SQLite keeps a
        transaction open past a failed INSERT. Only a durable Postgres or
        SQLite gate can join a transaction: the in-process set and D1 have
        none, and are refused rather than spent outside it.
        """
        if not (self._dsn or self._db_path):
            return self._ledger_unavailable(
                token, vr, "not_enlistable",
                RuntimeError("this gate's ledger cannot join a transaction"))
        ph = "%s" if self._dsn else "?"
        try:
            if consume:
                if self._dsn:
                    with conn.transaction():
                        conn.execute(f"INSERT INTO pep_consumed (jti) VALUES ({ph})",  # noqa: S608
                                     (token.jti,))
                        self._bump_watermark(conn)
                else:
                    conn.execute(f"INSERT INTO pep_consumed (jti) VALUES ({ph})",  # noqa: S608
                                 (token.jti,))
                    self._bump_watermark(conn)
            elif conn.execute(f"SELECT 1 FROM pep_consumed WHERE jti = {ph}",  # noqa: S608
                              (token.jti,)).fetchone():
                return EnforcementResult(
                    allowed=False, action=token.action, token_verified=vr.verified,
                    reason="token_already_consumed", strict_mode=self.strict)
        except Exception as exc:
            if _is_unique_violation(exc):
                return EnforcementResult(
                    allowed=False, action=token.action, token_verified=vr.verified,
                    reason="token_already_consumed", strict_mode=self.strict)
            return self._ledger_unavailable(
                token, vr, "postgres" if self._dsn else "sqlite", exc)
        return EnforcementResult(
            allowed=allowed, action=token.action, token_verified=vr.verified,
            reason=reason, strict_mode=self.strict)

    def enforce(
        self,
        token: PolicyDecisionToken,
        action_fn: Callable[[], Any],
        expected_observation_hash: str | None = None,
    ) -> Any:
        """Execute action_fn only if the token authorizes it.

        Deprecated (CR-006). It checks the token with no authorization
        context, so none of the context, task, capability or effect bindings
        the production path compares are compared here, and no production
        path calls it. Use the execution API or ``check(..., context=...)``
        followed by ``GovernedToolDispatcher.dispatch``. Kept for existing
        library callers; removal waits for a compatibility release, and
        tests/test_binding_policy_matrix.py refuses new production callers.

        Raises:
            PermissionError: if the token is invalid or the decision is not ACCEPT.
        """
        warnings.warn(
            "EnforcementGate.enforce() checks a token without its authorization "
            "context and is deprecated; use check(..., context=...) and "
            "GovernedToolDispatcher.dispatch",
            DeprecationWarning, stacklevel=2)
        # The execution path always consumes: one grant, one execution.
        result = self.check(token, expected_observation_hash, consume=True)
        if not result.allowed:
            raise PermissionError(
                f"EnforcementGate: execution blocked. "
                f"action={token.action!r}, reason={result.reason!r}, "
                f"strict={self.strict}"
            )
        return action_fn()


def _is_unique_violation(exc: BaseException) -> bool:
    """A duplicate jti, as each driver reports it: psycopg's UniqueViolation
    (an IntegrityError) or sqlite3's IntegrityError on the primary key."""
    import sqlite3

    if isinstance(exc, sqlite3.IntegrityError):
        return True
    try:
        import psycopg  # type: ignore
    except ImportError:
        return False
    return isinstance(exc, psycopg.IntegrityError)
