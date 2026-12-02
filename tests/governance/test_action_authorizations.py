"""REMORA's check of signed authorizations of exact actions, held to the published vectors.

Every query of Agentic-Datacenter's vectors for the rule (ADR 0049) must come out
as the vectors say: the ``id`` of the authorization that holds, or none and why.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from remora.governance import action_authorizations as aa
from remora.sdk import ActionAuthorizationFinding, evaluate_action_authorization

VECTORS = json.loads(
    (Path(__file__).parent / "vectors" / "action-authorization-vectors.json").read_text(
        encoding="utf-8"
    )
)
STEP = ("agent-1", "pod.set_supply_air_setpoint.v1", {"pod": "15", "setpoint_c": 21.0})


def _presented(query: dict[str, Any]) -> list[dict[str, Any]]:
    every = VECTORS["authorizations"]
    if "presented" not in query:
        return list(every)
    return [a for a in every if a["id"] in query["presented"]]


def test_every_query_of_the_published_vectors() -> None:
    asked = 0
    for query in VECTORS["queries"]:
        found = evaluate_action_authorization(
            _presented(query), VECTORS["signers"], query["principal"], query["contract_id"],
            query["arguments"], query["now_ms"], query["used"],
        )  # fmt: skip
        got = {"holds": found.authorization_id or None, "why": found.why_not}
        assert got == query["expected"], query["title"]
        assert found.authorized is (query["expected"]["holds"] is not None)
        asked += 1
    assert asked == 14


def _good() -> dict[str, Any]:
    first = VECTORS["queries"][0]["expected"]["holds"]
    return copy.deepcopy(next(a for a in VECTORS["authorizations"] if a["id"] == first))


def _ask(authorization: dict[str, Any], now: int = 2000, used: tuple[str, ...] = (),
         signers: Any = None, arguments: Any = None) -> ActionAuthorizationFinding:  # fmt: skip
    return evaluate_action_authorization(
        [authorization], VECTORS["signers"] if signers is None else signers, STEP[0], STEP[1],
        STEP[2] if arguments is None else arguments, now, used,
    )  # fmt: skip


def test_the_good_one_holds_and_each_change_takes_it_away() -> None:
    good = _good()
    assert _ask(good) == ActionAuthorizationFinding(True, good["id"], "")
    forged = {
        **good,
        "signature": {**good["signature"], "value": good["signature"]["value"][::-1]},
    }
    assert _ask(forged).why_not == "not_signed"
    readdressed = {**good, "reason": "changed"}
    readdressed["id"] = aa.authorization_id(readdressed)
    assert _ask(readdressed).why_not == "not_signed", (
        "a new address does not make a signature"
    )
    assert (
        _ask(good, arguments={"pod": "15", "setpoint_c": 22.0}).why_not
        == "other_action"
    )
    assert _ask(good, now=10**9).why_not == "expired"
    assert _ask(good, used=(good["id"],)).why_not == "used"
    assert _ask(good, signers=[]).why_not == "no_standing"
    assert _ask({**good, "schema": "something/1"}).why_not == "not_signed"


def test_integers_and_whole_floats_are_the_same_value() -> None:
    assert aa.canonical({"a": 21.0}) == aa.canonical({"a": 21}) == b'{"a":21}'
    with pytest.raises(ValueError):
        aa.canonical({"a": float("nan")})


def test_nothing_presented_is_not_authorized() -> None:
    assert evaluate_action_authorization([], VECTORS["signers"], *STEP, 2000) == (
        ActionAuthorizationFinding(False, "", "none_presented")
    )


def test_a_check_that_cannot_be_made_is_refused_never_passed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import builtins

    real = builtins.__import__

    def without_cryptography(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("cryptography"):
            raise ImportError(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_cryptography)
    with pytest.raises(aa.ActionAuthorizationCheckError):
        _ask(_good())
