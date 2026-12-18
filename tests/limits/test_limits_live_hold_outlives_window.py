"""A reservation whose lease is still live counts against the limit even when
it is older than the sliding window (G-001).

The guard counts reservations by the instant they were made. A lease can start
after that instant has left the window, so a live hold must keep counting until
it is released or settled; otherwise a second call is allowed to take the same
amount and both can run.

What counts at ``now``: reservations made inside the window, and every older
one whose call can still run (its operation has started, or it is reserved
under an expiry that has not passed). A reservation made without an expiry is
counted by its instant only (``test_limits_unit.py::test_a_window_slides``);
the execution path always reserves with the lease's expiry."""
import os
import tempfile

from remora.enforcement import cumulative_limits as cl

T0 = 1_800_000_000.0


def _guard(cap: int, window: int) -> cl.LimitGuard:
    limit = {"limit_id": "b", "tenant": "t", "quantity": "spend", "unit": "U",
             "max": cap, "principal": "p", "window_seconds": window}
    policy = cl.LimitPolicy.from_dict({
        "schema": cl.SCHEMA,
        "meters": {"pay": [{"quantity": "spend", "kind": "sum", "argument": "amount", "unit": "U"}]},
        "limits": [limit], "baselines": []})
    return cl.LimitGuard(policy, cl.LimitLedger(os.path.join(tempfile.mkdtemp(), "l.db")))


def _reserve(g, op, amount, now, exp=None):
    return g.reserve(tenant="t", principal="p", tool_name="pay", arguments={"amount": amount},
                     operation_id=op, request_hash="h" + op, now=now,
                     expires_at=now + 60 if exp is None else exp)


def test_live_hold_older_than_window_still_counts():
    g = _guard(10, 100)
    assert _reserve(g, "h", 10, T0, exp=T0 + 500) is None
    assert _reserve(g, "q", 10, T0 + 200) is not None  # hold is live: the limit is spent


def test_expired_hold_older_than_window_is_free_again():
    g = _guard(10, 100)
    assert _reserve(g, "h", 10, T0, exp=T0 + 50) is None
    assert _reserve(g, "q", 10, T0 + 200) is None


def test_settled_spend_older_than_window_is_free_again():
    g = _guard(10, 100)
    assert _reserve(g, "a", 10, T0) is None
    g.settle("a", ok=True, now=T0)
    assert _reserve(g, "q", 10, T0 + 200) is None


def test_released_hold_older_than_window_is_free_again():
    g = _guard(10, 100)
    assert _reserve(g, "h", 10, T0, exp=T0 + 500) is None
    g.release("h")
    assert _reserve(g, "q", 10, T0 + 200) is None


def test_started_call_older_than_window_still_counts_until_settled():
    g = _guard(10, 100)
    assert _reserve(g, "h", 10, T0, exp=T0 + 50) is None
    assert g.begin("h") is None
    assert _reserve(g, "q", 10, T0 + 200) is not None
    g.settle("h", ok=True)
    assert _reserve(g, "r", 10, T0 + 200) is None
