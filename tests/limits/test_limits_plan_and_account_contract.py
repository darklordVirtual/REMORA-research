# SPDX-License-Identifier: BUSL-1.1
"""Budget and approval rules of the cumulative limits that no test held.

A mutation sweep left these alive in `LimitGuard._plan` and `LimitGuard._account`.
Each case states a rule a caller can observe: what a call is charged, whether it
is refused, whether it needs a second approver, and what is charged after the fact.

* a move towards a safe value is free from below as well as from above;
* a move that ends exactly on the safe value is recorded as charged nothing;
* a charge-free part of a call does not let the rest of the call past its limit;
* a call that adds nothing needs no second approver, also past the tier;
* a free record does not end the after-the-fact accounting of the records after it;
* the exemption is asked of the tenant the call was made for;
* an actual move that ends exactly on the safe value went towards it.
"""
from __future__ import annotations

import pytest

from remora.enforcement import cumulative_limits as cl
from tests.limits.test_limits_unit import LIMITS, METERS, SEEN_LIMIT, T0, policy, reserve

#: "seen" at scale 10, 2.0 per hour per unit. VALVE is safe at 5.0 and free towards
#: it; FAN is safe at 0 and is not free towards it; AHU is exempt while FAN is safe.
SEEN = {"quantity": "seen", "kind": "change", "argument": "value", "scale": 10,
        "unit": "degC", "resource_argument": "unit", "observed": True,
        "previous_field": "previous", "safe_values": {"VALVE": 5.0, "FAN": 0},
        "free_toward_safe": ["VALVE"], "exempt_while_safe": {"AHU": "FAN"}}
#: A second observed quantity, so that one call can move two resources.
ALSO = {"quantity": "also", "kind": "change", "argument": "value2", "scale": 10,
        "unit": "degC", "resource_argument": "unit2", "observed": True,
        "previous_field": "previous2", "safe_values": {"VALVE": 5.0, "FAN": 0},
        "free_toward_safe": ["VALVE"], "exempt_while_safe": {"AHU": "FAN"}}
ALSO_LIMIT = {**SEEN_LIMIT, "limit_id": "also", "quantity": "also"}
SPEND = {"quantity": "spend", "kind": "sum", "argument": "amount", "unit_argument": "cur"}


def _guard(tmp_path, plant, *, limits=None, asked=None):
    def observe(tenant, quantity, resource):
        if asked is not None:
            asked.append(tenant)
        return plant[resource] if tenant == "t" else None
    meters = {**METERS, "move_seen": [SEEN], "move_two": [SEEN, ALSO], "two_first": [ALSO, SEEN],
              "move_and_pay": [SEEN, SPEND]}
    return cl.LimitGuard(policy(meters=meters, limits=limits or [*LIMITS, SEEN_LIMIT, ALSO_LIMIT]),
                         cl.LimitLedger(tmp_path / "ledger.db"), observer=observe)


def _reserved(guard, op):
    return sorted(amount for _, amount in guard.ledger.charges(op))


def _run(guard, plant, op, tool="move_seen", *, ends=None, result=None, **arguments):
    """Reserve, fence, begin, let the plant move, settle. The refusal, or the settle records."""
    refusal = reserve(guard, tool, op, **arguments) or guard.fence(op) or guard.begin(op)
    if refusal is not None:
        return refusal
    before = dict(plant)
    for unit, value in (("unit", "value"), ("unit2", "value2")):
        if unit in arguments:
            plant[arguments[unit]] = arguments[value]
    plant.update(ends or {})
    said = {"previous": before.get(arguments.get("unit")), "previous2": before.get(arguments.get("unit2"))}
    said.update(result or {})
    return guard.settle(op, True, result=said, now=T0)


# ── _plan: what a call is charged, refused for, and needs approval for ──────


@pytest.mark.parametrize("start, target", [(2.0, 3.0), (2.0, 5.0), (0.0, 4.9), (8.0, 6.0), (8.0, 5.0)])
def test_a_move_towards_the_safe_value_is_free_from_either_side(tmp_path, start, target):
    plant = {"VALVE": start}
    guard = _guard(tmp_path, plant)
    assert not isinstance(_run(guard, plant, "1", unit="VALVE", value=target), str)
    assert _reserved(guard, "1") == [0]


@pytest.mark.parametrize("start, target, charged", [(2.0, 1.0, 10), (8.0, 9.5, 15), (4.0, 5.5, 15)])
def test_a_move_away_from_or_past_the_safe_value_is_charged_from_either_side(tmp_path, start, target, charged):
    plant = {"VALVE": start}
    guard = _guard(tmp_path, plant)
    assert not isinstance(_run(guard, plant, "1", unit="VALVE", value=target), str)
    assert _reserved(guard, "1") == [charged]


@pytest.mark.parametrize("start", [2.0, 8.0])
def test_a_full_counter_does_not_refuse_the_move_towards_safe_from_either_side(tmp_path, start):
    away = start - 2.0 if start < 5.0 else start + 2.0
    plant = {"VALVE": start}
    guard = _guard(tmp_path, plant)
    assert not isinstance(_run(guard, plant, "1", unit="VALVE", value=away), str)   # the whole band
    assert _run(guard, plant, "2", unit="VALVE", value=away + (0.1 if away > 5 else -0.1)) == cl.EXCEEDED
    assert not isinstance(_run(guard, plant, "3", unit="VALVE", value=start), str)  # back towards 5.0
    assert _reserved(guard, "3") == [0]


@pytest.mark.parametrize("start", [2.0, 8.0])
def test_a_move_that_ends_exactly_on_the_safe_value_is_recorded_as_charged_nothing(tmp_path, start):
    """The reservation's own record of what it charged, which the after-the-fact check reads."""
    plant = {"VALVE": start}
    guard = _guard(tmp_path, plant)
    assert reserve(guard, "move_seen", "1", unit="VALVE", value=5.0) is None
    assert [charged for _, _, charged in guard.ledger.observations("1")] == [0]


def test_a_free_part_of_a_call_does_not_let_the_rest_of_it_past_its_limit(tmp_path):
    """A full counter must not stop the move to the safe state. It must still stop the rest."""
    plant = {"FAN": 3.0}
    guard = _guard(tmp_path, plant)
    going_safe = {"unit": "FAN", "value": 0.0, "cur": "JPY"}
    assert reserve(guard, "move_and_pay", "1", amount=20001, **going_safe) == cl.EXCEEDED
    assert _reserved(guard, "1") == []
    assert reserve(guard, "move_and_pay", "2", amount=20000, **going_safe) is None
    assert _reserved(guard, "2") == [0, 20000]


def test_a_call_that_adds_nothing_needs_no_second_approver_past_the_tier(tmp_path):
    plant = {"AHU": 0.0, "FAN": 7.0}
    guard = _guard(tmp_path, plant, limits=[*LIMITS, {**SEEN_LIMIT, "dual_control_above": 10}, ALSO_LIMIT])
    ask = dict(tenant="t", principal="p", tool_name="move_seen", now=T0)
    up = {"unit": "AHU", "value": 1.5}
    assert guard.dual_control(arguments=up, **ask) == ("seen",)
    assert reserve(guard, "move_seen", "0", **up) == cl.DUAL_CONTROL_UNMET
    assert guard.reserve(tenant="t", principal="p", tool_name="move_seen", arguments=up, operation_id="1",
                         request_hash="h-1", now=T0, approvers=2, expires_at=T0 + 3600) is None
    assert guard.begin("1") is None
    plant["AHU"] = 1.5
    guard.settle("1", True, result={"previous": 0.0}, now=T0)
    # 15 of 20 used, past the tier of 10. A call that adds something needs the second approver.
    assert guard.dual_control(arguments={"unit": "AHU", "value": 1.6}, **ask) == ("seen",)
    # Staying where it is adds nothing, and needs none.
    stay = {"unit": "AHU", "value": 1.5}
    assert guard.dual_control(arguments=stay, **ask) == ()
    assert reserve(guard, "move_seen", "2", **stay) is None and _reserved(guard, "2") == [0]


# ── _account: what is charged after the fact ────────────────────────────────


def _after(guard, op):
    return sorted(amount for _, amount in guard.ledger.charges(f"{op}#after"))


def _over_moved(records, unit):
    (record,) = [r for r in records if r["resource"] == unit]
    return record.get("charged_after")


#: The first resource of the call is free for one of three reasons; the second was moved
#: by the plant between the read and the write, 1.0 more than reserved.
FREE_FIRST = {
    "it went to its safe value": ({"FAN": 3.0, "PUMP": 1.0}, {"unit": "FAN", "value": 0.0}),
    "it is exempt while another is safe": ({"AHU": 3.0, "FAN": 0.0, "PUMP": 1.0}, {"unit": "AHU", "value": 4.0}),
    "its actual move went towards safe": ({"VALVE": 2.0, "PUMP": 1.0}, {"unit": "VALVE", "value": 3.0}),
}


@pytest.mark.parametrize("why", FREE_FIRST)
@pytest.mark.parametrize("tool", ["move_two", "two_first"])
def test_a_free_record_does_not_end_the_accounting_of_the_records_after_it(tmp_path, why, tool):
    """Whichever of the two the ledger hands back first: `tool` puts each of them first once."""
    plant, free = FREE_FIRST[why]
    plant = dict(plant)
    guard = _guard(tmp_path, plant)
    first, second = ("", "2") if tool == "move_two" else ("2", "")
    arguments = {f"unit{first}": free["unit"], f"value{first}": free["value"],
                 f"unit{second}": "PUMP", f"value{second}": 2.0}
    # The controller says PUMP stood at 0.0, not at the 1.0 that was read: 2.0 moved, 1.0 reserved.
    records = _run(guard, plant, "1", tool, result={f"previous{second}": 0.0}, **arguments)
    assert not isinstance(records, str), records
    assert _over_moved(records, "PUMP") == 10, why
    assert _over_moved(records, free["unit"]) is None
    assert _after(guard, "1") == [10]


def test_the_exemption_is_asked_of_the_tenant_the_call_was_made_for(tmp_path):
    """AHU is exempt while FAN is at its safe value: in this tenant's plant, read as this tenant."""
    plant = {"AHU": 3.0, "FAN": 0.0}
    asked: list[str] = []
    guard = _guard(tmp_path, plant, asked=asked)
    # The plant moved 2.0 where 1.0 was let through. Exempt: nothing is charged after the fact.
    records = _run(guard, plant, "1", unit="AHU", value=4.0, result={"previous": 2.0})
    assert not isinstance(records, str), records
    assert _over_moved(records, "AHU") is None and _after(guard, "1") == []
    assert asked and set(asked) == {"t"}


@pytest.mark.parametrize("start, target", [(8.0, 6.0), (2.0, 4.0)])
def test_an_actual_move_that_ends_exactly_on_the_safe_value_went_towards_it(tmp_path, start, target):
    """Let through part of the way; the plant went all the way to the safe value. Still free."""
    plant = {"VALVE": start}
    guard = _guard(tmp_path, plant)
    records = _run(guard, plant, "1", unit="VALVE", value=target, ends={"VALVE": 5.0})
    assert not isinstance(records, str), records
    assert _over_moved(records, "VALVE") is None and _after(guard, "1") == []


@pytest.mark.parametrize("start, target, ended, after", [(8.0, 6.0, 4.9, 31), (2.0, 4.0, 5.1, 31)])
def test_an_actual_move_that_went_past_the_safe_value_is_charged_after_the_fact(tmp_path, start, target, ended, after):
    plant = {"VALVE": start}
    guard = _guard(tmp_path, plant)
    records = _run(guard, plant, "1", unit="VALVE", value=target, ends={"VALVE": ended})
    assert not isinstance(records, str), records
    assert _over_moved(records, "VALVE") == after and _after(guard, "1") == [after]


# ── fence: every resource of the call is read again ─────────────────────────


@pytest.mark.parametrize("tool", ["move_two", "two_first"])
def test_a_resource_going_to_its_safe_value_does_not_end_the_fence_for_the_others(tmp_path, tool):
    """Going to the safe state is right whatever the plant did meanwhile. That is said of the
    resource that goes there, not of the other resource the same call moves."""
    plant = {"FAN": 3.0, "PUMP": 1.0}
    guard = _guard(tmp_path, plant)
    first, second = ("", "2") if tool == "move_two" else ("2", "")
    arguments = {f"unit{first}": "FAN", f"value{first}": 0.0, f"unit{second}": "PUMP", f"value{second}": 2.0}
    assert reserve(guard, tool, "1", **arguments) is None
    plant["FAN"] = 4.0   # moved meanwhile: it is going to its safe value all the same
    assert guard.fence("1") is None
    plant["PUMP"] = 1.2  # moved meanwhile: the reservation was charged from 1.0
    assert guard.fence("1") == cl.STATE_CHANGED
