# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Cumulative resource limits, case by case: the twelve cases of a shared budget.

Prompted by a finding reported to VATE (Poke-nushi/Verifiable-Agent-Trust-Envelope
issue 2, with AlgoVoi Agent Guard's ``examples/vate_cumulative_cap.py``): ten
distinct payments of USD 24.50, each under a USD 25.00 per-request limit, spend
USD 245.00 when nothing keeps a running total. This file states what REMORA's
cumulative limits (``remora/enforcement/cumulative_limits.py``) do in each case
of a shared budget, as a test per case with its acceptance criterion in the
docstring. It pins what is there, and one change: an evidence answer that says itself it
is not final no longer releases a reservation (case 6).

Amounts are integer minor units (cents of USD). The budget is one shared limit
of 2500 for every principal of tenant ``t`` (``principal: "*"``). One payment
is identified by its ``order_id`` (``idempotency.key_arguments``), so the same
order under another operation is the same payment.

Where REMORA reserves: at dispatch, inside ``GovernedToolDispatcher.dispatch``
before the lease's nonce is spent (``lease.py``, "Cumulative limits: the last
check before anything is recorded or spent"). Issuing a lease reserves nothing;
admission only previews. So a lease is a decision, not a budget commitment:
the conditional-admission contract, with the reservation made atomically
before the write.
"""
from __future__ import annotations

import threading
from typing import Any

import pytest

from remora.enforcement import cumulative_limits as cl
from remora.enforcement.lease import (
    ExecutionLease,
    GovernedToolDispatcher,
    ToolExecutionStateUnknown,
)

T0 = 1_800_000_000.0
BUDGET = 2500  # USD 25.00
PRICE = 2450  # USD 24.50

METERS = {"pay": [{"quantity": "spend", "kind": "sum", "argument": "amount_minor",
                   "unit": "USD"}]}


def _policy(limits: list[dict[str, Any]] | None = None, **changes: Any) -> cl.LimitPolicy:
    data: dict[str, Any] = {
        "schema": cl.SCHEMA, "meters": METERS,
        "limits": limits or [{"limit_id": "budget", "tenant": "t", "quantity": "spend",
                              "unit": "USD", "max": BUDGET, "principal": "*"}],
        "idempotency": {"pay": {"key_arguments": ["order_id"]}},
        "non_execution": {"pay": {"trusted_sources": ["rail"]}},
    }
    data.update(changes)
    return cl.LimitPolicy.from_dict(data)


#: What the rail answers when a reviewer resolves an operation: operation id -> answer.
RAIL: dict[str, Any] = {}


def _rail(tenant: str, operation: Any, evidence_ref: str) -> Any:
    return RAIL.get(operation["operation_id"], {"executed": None})


@pytest.fixture()
def ledger_path(tmp_path):
    RAIL.clear()
    return tmp_path / "ledger.db"


def _guard(path, policy: cl.LimitPolicy | None = None, **kwargs: Any) -> cl.LimitGuard:
    kwargs.setdefault("evidence", _rail)
    return cl.LimitGuard(policy or _policy(), cl.LimitLedger(path), **kwargs)


def _pay(guard: cl.LimitGuard, op: str, order: str, *, amount: int = PRICE,
         tenant: str = "t", principal: str = "agent-1", now: float = T0,
         expires_at: float | None = None) -> str | None:
    return guard.reserve(tenant=tenant, principal=principal, tool_name="pay",
                         arguments={"order_id": order, "amount_minor": amount},
                         operation_id=op, request_hash=f"h-{op}", now=now,
                         expires_at=now + 3600 if expires_at is None else expires_at)


def _held(guard: cl.LimitGuard, *ops: str) -> int:
    return sum(amount for op in ops for _, amount in guard.ledger.charges(op))


# 1 ──────────────────────────────────────────────────────────────────────────


def test_01_two_individually_valid_payments_exceeding_the_shared_budget(ledger_path):
    """PASS when the second of two payments of 2450 refuses with ``limit_exceeded``.

    Each is under the budget alone; together they would spend 4900 of 2500.
    """
    guard = _guard(ledger_path)
    assert _pay(guard, "A", "order-A") is None
    assert _pay(guard, "B", "order-B") == cl.EXCEEDED
    assert _held(guard, "A", "B") == PRICE


# 2 ──────────────────────────────────────────────────────────────────────────


def test_02_concurrent_admissions_for_the_same_remaining_capacity(ledger_path):
    """PASS when exactly one of eight concurrent reservations succeeds.

    Eight executors, each with its own connection to one ledger file, reserve
    a payment of 2450 against the 2500 left at the same instant.
    """
    _guard(ledger_path)  # creates the ledger
    barrier = threading.Barrier(8)
    answers: list[str | None] = []
    lock = threading.Lock()

    def one(i: int) -> None:
        guard = _guard(ledger_path)
        barrier.wait()
        answer = _pay(guard, f"op-{i}", f"order-{i}")
        with lock:
            answers.append(answer)

    threads = [threading.Thread(target=one, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers.count(None) == 1
    assert sorted(a for a in answers if a is not None) == [cl.EXCEEDED] * 7
    assert _held(_guard(ledger_path), *(f"op-{i}" for i in range(8))) == PRICE


# 3 ──────────────────────────────────────────────────────────────────────────


def test_03_restart_between_reservation_and_dispatch(ledger_path):
    """PASS when a reservation survives a restart and is not charged twice by its retry.

    The process that reserved stops before the tool runs. A new process on
    the same ledger still counts the reservation (another payment refuses),
    and the retry of the same lease finds its own reservation.
    """
    first = _guard(ledger_path)
    assert _pay(first, "lease:n1", "order-A") is None
    del first
    after = _guard(ledger_path)
    assert _pay(after, "lease:n2", "order-B") == cl.EXCEEDED
    assert _pay(after, "lease:n1", "order-A") is None  # the retry of the same lease
    assert after.begin("lease:n1") is None
    assert _held(after, "lease:n1", "lease:n2") == PRICE


# 4 ──────────────────────────────────────────────────────────────────────────


def test_04_duplicate_dispatch_of_one_payment(ledger_path):
    """PASS when the same order under another operation refuses and is not charged.

    In flight it refuses ``limit_duplicate_in_flight``; after it ran,
    ``limit_duplicate_operation``. The same lease dispatched twice is
    refused by its spent nonce (case 4b below).
    """
    guard = _guard(ledger_path, _policy(limits=[{
        "limit_id": "budget", "tenant": "t", "quantity": "spend", "unit": "USD",
        "max": 10 * BUDGET, "principal": "*"}]))
    assert _pay(guard, "A", "order-A") is None
    assert _pay(guard, "B", "order-A") == cl.DUPLICATE_IN_FLIGHT
    assert guard.begin("A") is None
    guard.settle("A", ok=True)
    assert _pay(guard, "C", "order-A") == cl.DUPLICATE
    assert _held(guard, "A", "B", "C") == PRICE


NOW_ISO = "2026-01-15T12:00:00+00:00"


@pytest.fixture()
def lease_keys(monkeypatch):
    monkeypatch.setenv("REMORA_LEASE_SIGNING_KEY", "cumulative-matrix-key")
    for name in ("REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE",
                 "REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC", "REMORA_RUNTIME_PROFILE",
                 "REMORA_SIGNATURE_FORMAT"):
        monkeypatch.delenv(name, raising=False)


def _dispatcher(guard: cl.LimitGuard, fn: Any) -> GovernedToolDispatcher:
    d = GovernedToolDispatcher("bundle-matrix")
    d.register("pay", fn)
    d.bind_limit_guard(guard)
    return d


def _lease(order: str, amount: int = PRICE) -> tuple[ExecutionLease, dict[str, Any]]:
    arguments = {"order_id": order, "amount_minor": amount}
    lease = ExecutionLease.issue(
        decision="accept", tenant_id="t", actor_identity="agent-1", tool_name="pay",
        arguments=arguments, target_environment="staging",
        policy_bundle_hash="bundle-matrix", issued_at=NOW_ISO,
        proposal_id="6f1c1f0e-5d2a-4c3b-9a8e-1b2c3d4e5f60", grant_jti=f"jti-{order}")
    return lease, arguments


def _dispatch(d: GovernedToolDispatcher, lease: ExecutionLease, arguments: dict[str, Any]):
    return d.dispatch(lease, "pay", arguments, tenant_id="t", target_environment="staging",
                      actor_identity="agent-1", now=NOW_ISO)


def test_04b_the_same_lease_dispatched_twice_runs_once(ledger_path, lease_keys):
    """PASS when the tool is called once and the second dispatch refuses on its spent nonce."""
    calls: list[dict[str, Any]] = []
    d = _dispatcher(_guard(ledger_path), lambda args: calls.append(args) or {"ok": True})
    lease, arguments = _lease("order-A")
    assert _dispatch(d, lease, arguments).executed is True
    again = _dispatch(d, lease, arguments)
    assert again.executed is False and again.refusal_reason == "nonce_already_consumed"
    assert len(calls) == 1


# 5 ──────────────────────────────────────────────────────────────────────────


def test_05_lost_response_after_the_payment_was_made(ledger_path, lease_keys):
    """PASS when a tool that raises after paying keeps its charge and blocks a repeat.

    The rail took the payment and the answer was lost (the adapter raised).
    REMORA reports the state as unknown, keeps the reservation, refuses the
    same order as ``limit_outcome_unknown`` and another payment past the
    budget as ``limit_exceeded``.
    """
    paid: list[str] = []

    def rail_then_lost(args: dict[str, Any]) -> Any:
        paid.append(args["order_id"])
        raise ConnectionError("the answer was lost")

    guard = _guard(ledger_path)
    d = _dispatcher(guard, rail_then_lost)
    lease, arguments = _lease("order-A")
    with pytest.raises(ToolExecutionStateUnknown):
        _dispatch(d, lease, arguments)
    assert paid == ["order-A"]
    assert [row["operation_id"] for row in guard.unresolved("t")] == [f"lease:{lease.nonce}"]
    assert _pay(guard, "B", "order-A") == cl.OUTCOME_UNKNOWN
    assert _pay(guard, "C", "order-C") == cl.EXCEEDED


# 6 ──────────────────────────────────────────────────────────────────────────


def _unknown(guard: cl.LimitGuard, op: str, order: str) -> None:
    assert _pay(guard, op, order) is None and guard.begin(op) is None
    guard.settle(op, ok=False)


def test_06_a_negative_lookup_that_is_not_final_does_not_release(ledger_path):
    """PASS when a reviewer's resolution is refused while the rail cannot yet tell.

    REMORA's evidence contract: the checker returns ``executed`` True or False
    only when the authoritative source can tell; a lookup that is not final
    ("not found yet") is answered as unknown. Then nothing is released, and
    the late effect finds its charge still held. An answer that carries
    ``final`` and says it is not final is refused as well, even when its
    ``executed`` is False: before this was pinned, REMORA released on it.
    """
    guard = _guard(ledger_path)
    _unknown(guard, "A", "order-A")
    for not_final in ({"executed": None, "final": False},  # "not found yet"
                      {"executed": False, "final": False},  # "not found", says it may change
                      {"executed": False, "final": None}):
        RAIL["A"] = not_final
        assert guard.resolve(tenant="t", operation_id="A", executed=False,
                             resolved_by="reviewer-1", evidence_ref="rail:lookup-1") == \
            cl.EVIDENCE_UNAVAILABLE, not_final
    # Nor can a reviewer settle on an answer that says it is not final.
    RAIL["A"] = {"executed": True, "final": False}
    assert guard.resolve(tenant="t", operation_id="A", executed=True,
                         resolved_by="reviewer-1", evidence_ref="rail:lookup-1") == \
        cl.EVIDENCE_UNAVAILABLE
    # The payment lands late: the charge is still held, the budget is not overspent.
    assert _held(guard, "A") == PRICE
    assert _pay(guard, "B", "order-B") == cl.EXCEEDED


# 7 ──────────────────────────────────────────────────────────────────────────


def test_07_an_expired_lease_with_an_unresolved_outcome_keeps_its_charge(ledger_path):
    """PASS when expiry releases only a reservation that never started.

    A reservation whose lease expired before ``begin`` is returned (and that
    lease can no longer start); one that started and whose outcome is
    unknown is never returned by time.
    """
    guard = _guard(ledger_path)
    assert _pay(guard, "A", "order-A", expires_at=T0 + 60) is None
    assert guard.begin("A") is None
    guard.settle("A", ok=False)  # started, outcome unknown
    assert _pay(guard, "B", "order-B", now=T0 + 3600) == cl.EXCEEDED

    other = _guard(ledger_path.with_name("other.db"))
    assert _pay(other, "A", "order-A", expires_at=T0 + 60) is None  # never started
    assert _pay(other, "B", "order-B", now=T0 + 3600) is None
    assert other.begin("A") == cl.RESERVATION_RELEASED


# 8 ──────────────────────────────────────────────────────────────────────────


def test_08_authoritatively_confirmed_nonexecution_releases(ledger_path):
    """PASS when only an authoritative statement frees the budget.

    A trusted source's ``ToolDidNotExecute`` returns the reservation; an
    untrusted one holds it as unknown. A reviewer's "not executed" frees it
    only when the rail agrees, never on the reviewer's word, and never by
    the principal it was charged to.
    """
    guard = _guard(ledger_path)
    assert _pay(guard, "A", "order-A") is None and guard.begin("A") is None
    assert guard.did_not_execute("A", "pay", "rail") is True
    assert _pay(guard, "B", "order-B") is None  # the budget came back

    guard2 = _guard(ledger_path.with_name("second.db"))
    assert _pay(guard2, "A", "order-A") is None and guard2.begin("A") is None
    assert guard2.did_not_execute("A", "pay", "the-adapter-itself") is False
    assert _pay(guard2, "B", "order-B") == cl.EXCEEDED
    assert guard2.resolve(tenant="t", operation_id="A", executed=False,
                          resolved_by="agent-1") == cl.RESOLVER_IS_PRINCIPAL
    RAIL["A"] = {"executed": True}
    assert guard2.resolve(tenant="t", operation_id="A", executed=False,
                          resolved_by="reviewer-1", evidence_ref="rail:1") == \
        cl.EVIDENCE_DISPUTED
    RAIL["A"] = {"executed": False}
    assert guard2.resolve(tenant="t", operation_id="A", executed=False,
                          resolved_by="reviewer-1", evidence_ref="rail:2") is None
    assert _pay(guard2, "B", "order-B") is None


def test_08b_without_an_evidence_checker_nothing_is_released(ledger_path):
    """PASS when a guard without an evidence checker refuses every resolution."""
    guard = _guard(ledger_path, evidence=None)
    _unknown(guard, "A", "order-A")
    assert guard.resolve(tenant="t", operation_id="A", executed=False,
                         resolved_by="reviewer-1") == cl.EVIDENCE_UNCHECKED
    assert _held(guard, "A") == PRICE


# 9 ──────────────────────────────────────────────────────────────────────────


def test_09_a_budget_changed_after_a_reservation_refuses_until_verified_again(ledger_path):
    """PASS when a changed limit policy refuses every new call and the retry.

    ``in_force`` answers whether the policy the guard verified is still the
    one deployed. Once it is not, every reservation refuses
    ``limit_policy_changed``, the retry of an earlier reservation included;
    what was reserved stays reserved and is settled as usual. A revoked
    mandate is the lease's matter, not the ledger's: the dispatcher reads
    revocation epochs at dispatch (``tests/capabilities/test_capability_revocation.py``).
    """
    deployed = {"current": True}
    guard = _guard(ledger_path, in_force=lambda: deployed["current"])
    assert _pay(guard, "A", "order-A") is None
    deployed["current"] = False
    assert _pay(guard, "A", "order-A") == cl.POLICY_CHANGED
    assert _pay(guard, "B", "order-B") == cl.POLICY_CHANGED
    assert _held(guard, "A") == PRICE


# 10 ─────────────────────────────────────────────────────────────────────────


def test_10_independent_tenants_and_principals_do_not_share_a_budget(ledger_path):
    """PASS when each tenant has its own budget, and a per-principal limit is its own.

    Tenant ``u`` has its own limit; principal-scoped limits of two agents are
    separate, while the shared ``"*"`` limit of tenant ``t`` is one.
    """
    limits = [
        {"limit_id": "budget", "tenant": "t", "quantity": "spend", "unit": "USD",
         "max": BUDGET, "principal": "*"},
        {"limit_id": "budget-u", "tenant": "u", "quantity": "spend", "unit": "USD",
         "max": BUDGET, "principal": "*"},
        {"limit_id": "each-1", "tenant": "v", "quantity": "spend", "unit": "USD",
         "max": BUDGET, "principal": "agent-1"},
        {"limit_id": "each-2", "tenant": "v", "quantity": "spend", "unit": "USD",
         "max": BUDGET, "principal": "agent-2"},
    ]
    guard = _guard(ledger_path, _policy(limits=limits))
    assert _pay(guard, "A", "order-A", tenant="t") is None
    assert _pay(guard, "B", "order-B", tenant="u") is None
    assert _pay(guard, "C", "order-C", tenant="t", principal="agent-2") == cl.EXCEEDED
    assert _pay(guard, "D", "order-D", tenant="v", principal="agent-1") is None
    assert _pay(guard, "E", "order-E", tenant="v", principal="agent-2") is None


def test_10b_a_tenant_without_a_declared_limit_is_refused(ledger_path):
    """PASS when a metered payment of a tenant with no limit refuses (nothing is guessed)."""
    guard = _guard(ledger_path)
    assert _pay(guard, "A", "order-A", tenant="w") == cl.UNDECLARED


# 11 ─────────────────────────────────────────────────────────────────────────


def test_11_a_payment_of_exactly_the_remaining_budget_runs(ledger_path):
    """PASS when 2450 then 50 fit 2500 exactly, and one cent more refuses."""
    guard = _guard(ledger_path)
    assert _pay(guard, "A", "order-A") is None
    assert _pay(guard, "B", "order-B", amount=BUDGET - PRICE) is None
    assert _pay(guard, "C", "order-C", amount=1) == cl.EXCEEDED
    assert _held(guard, "A", "B", "C") == BUDGET


# 12 ─────────────────────────────────────────────────────────────────────────


def test_12_a_tampered_budget_policy_does_not_verify():
    """PASS when a signed limit policy changed after signing is refused.

    The ledger itself is trusted storage inside REMORA's boundary: its rows
    carry no signature, so a change made directly in the ledger file is not
    detected by REMORA (UNSUPPORTED; see the remediation plan). What a
    resolution freed is projected to the audit chain, and a resolution the
    chain does not carry yet stays listed (``unrecorded_resolutions``).
    """
    from remora.crypto import SignatureDomain, SigningKey

    key = SigningKey.generate({SignatureDomain.LIMIT_POLICY})
    body = {"schema": cl.SCHEMA, "meters": METERS, "limits": [
        {"limit_id": "budget", "tenant": "t", "quantity": "spend", "unit": "USD",
         "max": BUDGET, "principal": "*"}]}
    document = cl.sign_policy(body, key, "2026-01-15T12:00:00Z")
    assert cl.verify_signed_policy(document, [key.verification_key()])[0] == body
    larger = dict(body, limits=[dict(body["limits"][0], max=100 * BUDGET)])
    with pytest.raises(cl.LimitPolicyError, match="signature refused"):
        cl.verify_signed_policy(dict(document, policy=larger), [key.verification_key()])


def test_12b_a_resolution_not_yet_on_the_audit_chain_stays_listed(ledger_path):
    """PASS when a resolution is listed as unrecorded until the chain carries it."""
    guard = _guard(ledger_path)
    _unknown(guard, "A", "order-A")
    RAIL["A"] = {"executed": False}
    assert guard.resolve(tenant="t", operation_id="A", executed=False,
                         resolved_by="reviewer-1", evidence_ref="rail:1") is None
    assert [r["operation_id"] for r in guard.unrecorded_resolutions("t")] == ["A"]
    guard.mark_recorded("A")
    assert guard.unrecorded_resolutions("t") == []


def test_12c_an_unreadable_ledger_refuses_every_payment(ledger_path):
    """PASS when a ledger that cannot be read refuses (``limit_ledger_unavailable``)."""
    guard = _guard(ledger_path)
    ledger_path.write_bytes(b"this is not a ledger")
    assert _pay(guard, "A", "order-A") == cl.LEDGER_UNAVAILABLE


def test_ten_payments_of_2450_spend_at_most_the_budget(ledger_path):
    """The reported case: ten distinct payments of 2450, one shared budget of 2500."""
    guard = _guard(ledger_path)
    answers = [_pay(guard, f"op-{i}", f"order-{i}") for i in range(10)]
    assert answers.count(None) == 1 and answers.count(cl.EXCEEDED) == 9
    assert _held(guard, *(f"op-{i}" for i in range(10))) == PRICE

