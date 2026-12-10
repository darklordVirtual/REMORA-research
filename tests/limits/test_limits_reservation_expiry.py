"""A reservation carries an expiry, and one left without it holds its amount.

A reservation holds an amount for a call that has not run yet. If nothing says
when that hold ends, nothing but the call itself ends it; counted only by the
instant it was made, it would drop out of a sliding window while the call
could still begin. So a new reservation must name its expiry, and a row
written before that was required counts until it is released or settled."""
import os
import tempfile

import pytest

from remora.enforcement import cumulative_limits as cl

T0 = 1_800_000_000.0


def _guard(cap: int = 10, window: int = 100) -> cl.LimitGuard:
    limit = {"limit_id": "b", "tenant": "t", "quantity": "spend", "unit": "U",
             "max": cap, "principal": "p", "window_seconds": window}
    policy = cl.LimitPolicy.from_dict({
        "schema": cl.SCHEMA,
        "meters": {"pay": [{"quantity": "spend", "kind": "sum", "argument": "amount", "unit": "U"}]},
        "limits": [limit], "baselines": []})
    return cl.LimitGuard(policy, cl.LimitLedger(os.path.join(tempfile.mkdtemp(), "l.db")))


def _reserve(g, op, amount, now, **kw):
    return g.reserve(tenant="t", principal="p", tool_name="pay", arguments={"amount": amount},
                     operation_id=op, request_hash="h" + op, now=now, **kw)


def test_a_reservation_without_an_expiry_is_refused_and_charges_nothing():
    g = _guard()
    assert _reserve(g, "a", 10, T0) == cl.EXPIRY_MISSING
    assert g.ledger.charges("a") == []
    assert _reserve(g, "b", 10, T0, expires_at=T0 + 60) is None  # the amount was never held


def test_an_expiry_already_past_is_refused_and_charges_nothing():
    g = _guard()
    assert _reserve(g, "a", 10, T0, expires_at=T0 - 1) == cl.EXPIRY_PASSED
    assert g.ledger.charges("a") == []


def test_an_expiry_at_the_instant_of_reservation_is_accepted():
    """Expiry is inclusive everywhere in the ledger: a hold is live at its expiry instant."""
    g = _guard()
    assert _reserve(g, "a", 10, T0, expires_at=T0) is None


@pytest.mark.parametrize("stamp", ["2027-01-15T08:01:00+00:00", T0 + 60])
def test_the_expiry_is_read_like_the_clock(stamp):
    g = _guard()
    assert _reserve(g, "a", 10, T0, expires_at=stamp) is None


def test_a_preview_needs_no_expiry():
    g = _guard()
    assert g.preview(tenant="t", principal="p", tool_name="pay", arguments={"amount": 10}, now=T0) is None


def _legacy_reservation(g: cl.LimitGuard, op: str, amount: int, at: float) -> None:
    """A row as the ledger wrote it before an expiry was required: reserved, no expiry."""
    assert _reserve(g, op, amount, at, expires_at=at + 60) is None
    with g.ledger.transaction() as conn:
        conn.execute("UPDATE limit_operation SET expires_at=NULL WHERE operation_id=?", (op,))


def test_a_legacy_reservation_without_expiry_counts_until_it_is_released():
    g = _guard(cap=10, window=100)
    _legacy_reservation(g, "old", 10, T0)
    # Long after the window: it can still begin, so it still holds the amount.
    assert _reserve(g, "q", 10, T0 + 5000, expires_at=T0 + 5060) == cl.EXCEEDED
    assert g.begin("old") is None
    g.release("old")
    assert _reserve(g, "r", 10, T0 + 5000, expires_at=T0 + 5060) is None


def test_a_legacy_reservation_without_expiry_counts_until_it_is_settled():
    g = _guard(cap=10, window=100)
    _legacy_reservation(g, "old", 10, T0)
    assert g.begin("old") is None
    g.settle("old", ok=True)
    # Settled, it is a spend at T0 and leaves with the window.
    assert _reserve(g, "q", 10, T0 + 5000, expires_at=T0 + 5060) is None
