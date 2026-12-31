"""A release never gives back the charge of a call that ran (G-005).

``release`` is for a call that provably did not run: the dispatcher calls it
after a fence refusal and ``did_not_execute`` calls it for a trusted
``ToolDidNotExecute``. The ledger used to delete an operation's reservation
rows whatever its state, so releasing an operation that was already settled
returned its charge to the budget and the next call could spend it again.
Found by the MGAV mgav-nosai/1 family ``reservation_lifecycle`` (REMORA-vault,
MGAV-FINDINGS.json G-005); the minimal case is the first test.

A settled or released operation is now left as it is and ``release`` returns
False. Reserved, started and unknown operations are released as before, and
so are expired reservations and a reviewer's ``not_executed`` resolution."""
import os
import tempfile

from remora.enforcement import cumulative_limits as cl

T0 = 1_800_000_000.0


def _guard(cap: int, trusted: bool = False) -> cl.LimitGuard:
    data = {
        "schema": cl.SCHEMA,
        "meters": {"pay": [{"quantity": "spend", "kind": "sum", "argument": "amount", "unit": "U"}]},
        "limits": [{"limit_id": "b", "tenant": "t", "quantity": "spend", "unit": "U", "max": cap,
                    "principal": "p"}],
        "baselines": []}
    if trusted:
        data["non_execution"] = {"pay": {"trusted_sources": ["rail"]}}
    return cl.LimitGuard(cl.LimitPolicy.from_dict(data),
                         cl.LimitLedger(os.path.join(tempfile.mkdtemp(), "l.db")))


def _reserve(g, op, amount, now, ttl=60):
    return g.reserve(tenant="t", principal="p", tool_name="pay", arguments={"amount": amount},
                     operation_id=op, request_hash="h" + op, now=now, expires_at=now + ttl)


def _state(g, op):
    with g.ledger.transaction() as conn:
        row = g.ledger.operation(conn, op)
    return None if row is None else row["state"]


def test_release_after_settle_keeps_the_charge():
    g = _guard(10)
    assert _reserve(g, "a", 8, T0) is None
    g.settle("a", ok=True, now=T0 + 1)
    assert g.release("a") is False
    assert _state(g, "a") == "settled"
    # Before the fix this was accepted: 16 committed against a limit of 10.
    assert _reserve(g, "b", 8, T0 + 2) is not None


def test_release_before_the_call_ran_still_returns_the_reservation():
    g = _guard(10)
    assert _reserve(g, "a", 8, T0) is None
    assert g.release("a") is True
    assert _state(g, "a") == "released"
    assert _reserve(g, "b", 8, T0 + 1) is None


def test_release_after_begin_returns_the_reservation():
    g = _guard(10)
    assert _reserve(g, "a", 8, T0) is None
    assert g.begin("a") is None
    assert _state(g, "a") == "started"
    assert g.release("a") is True
    assert _reserve(g, "b", 8, T0 + 1) is None


def test_a_second_release_changes_nothing():
    g = _guard(10)
    assert _reserve(g, "a", 8, T0) is None
    assert g.release("a") is True
    assert g.release("a") is False
    assert _state(g, "a") == "released"


def test_trusted_did_not_execute_after_settle_does_not_free_budget():
    g = _guard(10, trusted=True)
    assert _reserve(g, "a", 8, T0) is None
    g.settle("a", ok=True, now=T0 + 1)
    assert g.did_not_execute("a", "pay", "rail") is False
    assert _state(g, "a") == "settled"
    assert _reserve(g, "b", 8, T0 + 2) is not None


def test_trusted_did_not_execute_before_settle_still_frees_budget():
    g = _guard(10, trusted=True)
    assert _reserve(g, "a", 8, T0) is None
    assert g.did_not_execute("a", "pay", "rail") is True
    assert _reserve(g, "b", 8, T0 + 1) is None


def test_an_expired_reservation_is_still_released_by_time():
    g = _guard(10)
    assert _reserve(g, "a", 8, T0, ttl=5) is None
    assert _reserve(g, "b", 8, T0 + 10) is None
    assert _state(g, "a") == "released"


def test_release_runs_in_a_serialized_transaction(monkeypatch):
    """The state check and the delete must not be split by a settle on another executor."""
    g = _guard(10)
    assert _reserve(g, "a", 8, T0) is None
    entered = []
    real = g.ledger.transaction

    def spy():
        entered.append(True)
        return real()
    monkeypatch.setattr(g.ledger, "transaction", spy)
    assert g.release("a") is True
    assert entered
