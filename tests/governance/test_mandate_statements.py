"""REMORA's check of signed mandate statements, held to the published vectors.

Every query of Agentic-Datacenter's vectors for the rule (``holdings``) and for
a site that binds a delegation to its grant (``grant_bound``) must come out as
the vectors say: established, holds and the kind of no.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from remora.governance import mandate_statements as ms
from remora.sdk import MandateFinding, evaluate_mandate

VECTORS = Path(__file__).parent / "vectors"


def _cases(name: str) -> list[dict[str, Any]]:
    return list(json.loads((VECTORS / name).read_text(encoding="utf-8"))["cases"])


def _ask(case: dict[str, Any], query: dict[str, Any]) -> dict[str, Any]:
    found = evaluate_mandate(
        case["statements"], case["issuers"], case["principal"], query["contract"],
        query["time_ms"], case.get("first_seen_ms"), case.get("model", "holdings"),
    )  # fmt: skip
    return {"established": found.established, "holds": found.holds, "kind": found.kind}


@pytest.mark.parametrize(
    "name", ["mandate-vectors.json", "mandate-vectors-grant-bound.json"]
)
def test_every_query_of_the_published_vectors(name: str) -> None:
    asked = 0
    for case in _cases(name):
        for query in case["queries"]:
            assert _ask(case, query) == query["expect"], (case["name"], query)
            asked += 1
    assert asked >= 30


def test_the_two_models_part_where_the_proposal_says() -> None:
    by_name = {
        (c["name"].rsplit(" (", 1)[0], c["model"]): c
        for c in _cases("mandate-vectors-grant-bound.json")
    }
    restored = "authority restored at the source"
    held = [
        _ask(by_name[(restored, "holdings")], q)["holds"]
        for q in by_name[(restored, "holdings")]["queries"]
    ]
    bound = [
        _ask(by_name[(restored, "grant_bound")], q)["holds"]
        for q in by_name[(restored, "grant_bound")]["queries"]
    ]
    assert held == [True, False, True] and bound == [True, False, False]


def test_a_changed_or_unsigned_statement_never_counts() -> None:
    case = _cases("mandate-vectors.json")[0]
    statement = copy.deepcopy(case["statements"][0])
    now = int(statement["issued_at_ms"]) + 1
    assert ms.counts(statement, case["issuers"], now)
    changed = {**statement, "contracts": ["something.else.v1"]}
    assert not ms.counts(changed, case["issuers"], now)
    unsigned = {k: v for k, v in statement.items() if k != "signature"}
    assert not ms.counts(unsigned, case["issuers"], now)
    bad_key = {
        **statement,
        "signature": {**statement["signature"], "value": "not base64!"},
    }
    assert not ms.counts(bad_key, case["issuers"], now)
    assert not ms.counts({**statement, "issued_at_ms": "0"}, case["issuers"], now)
    assert not ms.counts(statement, [], now), "an issuer the site does not know"


def test_nothing_established_is_no_authority_and_an_unknown_model_is_refused() -> None:
    assert evaluate_mandate([], [], "agent-1", "x", 0) == MandateFinding(
        False, False, ""
    )
    with pytest.raises(ValueError, match="authorization model"):
        evaluate_mandate([], [], "agent-1", "x", 0, model="whatever")
