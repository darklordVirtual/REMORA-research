# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""``/v1/execution/execute`` says why an item is not executable.

One answer, ``review_conflict``, covered an item nobody had approved, one being
executed and one already executed. A caller that retries needs to tell "wait
for a person" from "do not send this again". The new details keep the old one
as their prefix, and only a caller the item was approved for sees them.
"""
from __future__ import annotations

from concurrent.futures import CancelledError
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("fastapi")

from remora.governance.review_queue import (  # noqa: E402
    ItemNotExecutable,
    ItemStatus,
    ReviewQueue,
)
from tests.test_review_path_public_api_e2e import STORE, Api, api  # noqa: E402, F401

EXECUTE = "/v1/execution/execute"


def _queued(api: Api) -> str:  # noqa: F811
    assessed = api.post("tok-alice", "/v1/execution/assess", STORE)
    assert assessed.json()["decision"] == "verify", assessed.text
    return str(assessed.json()["review_item_id"])


def _approve(api: Api, item: str) -> None:  # noqa: F811
    approved = api.post("tok-admin", "/v1/execution/approve", {"item_id": item})
    assert approved.status_code == 200, approved.text


def _execute(api: Api, item: str, token: str = "tok-alice") -> tuple[int, Any]:  # noqa: F811
    answer = api.post(token, EXECUTE, {"item_id": item, "tool_call": STORE})
    return answer.status_code, answer.json().get("detail")


def test_an_item_nobody_approved_is_not_approved(api: Api) -> None:  # noqa: F811
    item = _queued(api)
    assert _execute(api, item) == (409, "review_conflict:not_approved")
    # Nothing was spent: the approval still leads to one execution.
    _approve(api, item)
    assert _execute(api, item)[0] == 200
    assert api.written()


def test_an_executed_item_is_already_redeemed(api: Api) -> None:  # noqa: F811
    item = _queued(api)
    _approve(api, item)
    assert _execute(api, item)[0] == 200
    assert _execute(api, item) == (409, "review_conflict:already_redeemed")


def test_an_item_whose_dispatch_runs_is_in_flight(api: Api, monkeypatch) -> None:  # noqa: F811
    import servers.execution_api as exec_mod

    item = _queued(api)
    _approve(api, item)
    during: list[tuple[int, Any]] = []
    dispatch = exec_mod._dispatch_under_lease

    def dispatched(*args: Any, **kwargs: Any) -> Any:
        during.append(_execute(api, item))
        return dispatch(*args, **kwargs)

    monkeypatch.setattr(exec_mod, "_dispatch_under_lease", dispatched)
    assert _execute(api, item)[0] == 200
    assert during == [(409, "review_conflict:in_flight")]


@pytest.mark.parametrize("outbox_answers", [True, False])
def test_an_item_whose_worker_died_is_not_in_flight_for_ever(
        api: Api, monkeypatch, outbox_answers) -> None:  # noqa: F811
    """The reconciler settles the dispatch as UNKNOWN and leaves the item
    AUTHORIZED. ``in_flight`` told the caller to wait for a report that no
    one was left to send."""
    import servers.execution_api as exec_mod

    item = _queued(api)
    _approve(api, item)

    def died(*args: Any, **kwargs: Any) -> Any:
        raise KeyboardInterrupt("the worker was killed while the tool ran")

    with monkeypatch.context() as worker:
        worker.setattr(exec_mod, "_dispatch_under_lease", died)
        with pytest.raises((KeyboardInterrupt, CancelledError)):  # through the test client
            _execute(api, item)
    assert _execute(api, item) == (409, "review_conflict:in_flight")
    exec_mod.reconcile_stale_dispatches("acme", now=datetime.now(UTC) + timedelta(hours=1))
    if not outbox_answers:
        def down(*args: Any) -> Any:
            raise RuntimeError("outbox down")

        monkeypatch.setattr(exec_mod._outbox(), "rows_for_proposal", down)
    assert _execute(api, item) == (
        409, "review_conflict:" + ("already_redeemed" if outbox_answers else "in_flight"))


def test_a_rejected_item_keeps_the_plain_answer(api: Api) -> None:  # noqa: F811
    item = _queued(api)
    rejected = api.post("tok-admin", "/v1/execution/reject",
                        {"item_id": item, "reason": "not this week"})
    assert rejected.status_code == 200, rejected.text
    assert _execute(api, item) == (409, "review_conflict")


@pytest.mark.parametrize("state", ["pending", "executed", "rejected"])
def test_another_caller_does_not_learn_the_state(api: Api, monkeypatch, state) -> None:  # noqa: F811
    """Another tenant gets the answer an unknown item gets; another principal
    of the tenant gets the refusal it got before."""
    import servers.api as api_mod

    monkeypatch.setitem(api_mod._TOKEN_TABLE, "tok-globex", ("globex", "operator"))
    item = _queued(api)
    if state == "executed":
        _approve(api, item)
        assert _execute(api, item)[0] == 200
    elif state == "rejected":
        api.post("tok-admin", "/v1/execution/reject", {"item_id": item, "reason": "no, wait"})
    foreign = api.post("tok-globex", EXECUTE, {"item_id": item, "tool_call": STORE})
    unknown = api.post("tok-globex", EXECUTE, {"item_id": "no-such-item", "tool_call": STORE})
    assert foreign.status_code == unknown.status_code == 404
    assert foreign.json() == unknown.json()
    assert _execute(api, item, "tok-mallory") == (409, "context_mismatch")


@pytest.mark.parametrize("status,reason", [
    (ItemStatus.PENDING, "review_conflict:not_approved"),
    (ItemStatus.AUTHORIZED, "review_conflict:in_flight"),
    # The authorization is spent, whatever became of the dispatch.
    (ItemStatus.EXECUTED, "review_conflict:already_redeemed"),
    (ItemStatus.DISPATCH_REFUSED, "review_conflict:already_redeemed"),
    (ItemStatus.DISPATCH_FAILED, "review_conflict:already_redeemed"),
    (ItemStatus.DISPATCH_UNKNOWN, "review_conflict:already_redeemed"),
    (ItemStatus.REJECTED, "review_conflict"),
    (ItemStatus.EXPIRED_TO_ABSTAIN, "review_conflict"),
])
def test_every_state_that_cannot_execute_has_its_reason(status, reason) -> None:
    from remora.execution.review_service import not_executable_reason
    from remora.policy.observation import PolicyObservation
    from remora.policy.report import DecisionAction

    queue = ReviewQueue()
    observation = PolicyObservation(question="q")
    item = queue.enqueue(observation, DecisionAction.VERIFY)
    item.status = status
    with pytest.raises(ItemNotExecutable) as refused:
        queue.execute(item.item_id, observation)
    assert not_executable_reason(refused.value.status) == reason
