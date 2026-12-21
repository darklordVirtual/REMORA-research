# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""One daily budget per setpoint, spent by a person and an agent through one guard.

Agentic-Datacenter AD-90/AD-91 (issue #156): a person and an agent move the same
chilled-water setpoints, and a contract allows 2.0 K of movement per day. The
budget holds only when both writers reserve through the same ``LimitGuard``;
a person's write that bypasses it is not counted. These tests pin the shared
case: the lawful 0.5 K + 1.5 K passes in full and the next step refuses, and
the 1.5 K + 1.5 K case stops after 0.5 K of agent movement.
"""
from __future__ import annotations

import pytest

from remora.enforcement import cumulative_limits as cl

T0 = 1_800_000_000.0
POINTS = ("CHW.chws_sp", "TES-1.supply_sp")
MOVE = {"quantity": "movement", "kind": "change", "argument": "value", "scale": 10,
        "unit": "K", "resource_argument": "point"}


def guard(tmp_path) -> cl.LimitGuard:
    policy = cl.LimitPolicy.from_dict({
        "schema": cl.SCHEMA,
        "meters": {"write_setpoint": [MOVE]},
        "limits": [{"limit_id": "daily", "tenant": "site", "quantity": "movement",
                    "unit": "K", "max": 20, "window_seconds": 86_400,
                    "principal": "*", "resource": "*"}],
        "baselines": [{"tenant": "site", "quantity": "movement", "resource": p,
                       "value": 18.0, "seed_id": "s"} for p in POINTS],
    })
    return cl.LimitGuard(policy, cl.LimitLedger(tmp_path / "ledger.db"))


def write(g: cl.LimitGuard, who: str, point: str, value: float, n: int) -> str | None:
    op = f"{who}-{point}-{n}"
    refusal = g.reserve(tenant="site", principal=who, tool_name="write_setpoint",
                        arguments={"point": point, "value": value}, operation_id=op,
                        request_hash=f"h-{op}", now=T0 + n * 60, expires_at=(T0 + n * 60) + 3600)
    if refusal is None:
        g.settle(op, True)
    return refusal


@pytest.mark.parametrize("point", POINTS)
def test_lawful_shared_spend_passes_exactly_to_the_limit_and_no_further(tmp_path, point):
    g = guard(tmp_path)
    refused = write(g, "operator-ola", point, 18.5, 0)
    assert refused is None
    for n, value in enumerate((19.0, 19.5, 20.0), start=1):
        refused = write(g, "agent-1", point, value, n)
        assert refused is None
    refusal = write(g, "agent-1", point, 20.5, 4)
    assert refusal is not None and refusal.startswith("limit_")


@pytest.mark.parametrize("point", POINTS)
def test_person_spends_first_and_the_agent_gets_only_the_remainder(tmp_path, point):
    g = guard(tmp_path)
    refused = write(g, "operator-ola", point, 19.5, 0)
    assert refused is None
    refused = write(g, "agent-1", point, 20.0, 1)
    assert refused is None
    refusal = write(g, "agent-1", point, 20.1, 2)
    assert refusal is not None and refusal.startswith("limit_")


def test_the_budget_is_per_point_not_shared_across_points(tmp_path):
    g = guard(tmp_path)
    for n, value in enumerate((18.5, 19.0, 19.5, 20.0)):
        refused = write(g, "agent-1", POINTS[0], value, n)
        assert refused is None
    refused = write(g, "agent-1", POINTS[1], 18.5, 10)
    assert refused is None
