# SPDX-License-Identifier: BUSL-1.1
"""Site transfer policy on signed synthetic mandate chains."""

import base64
import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from remora.governance import mandate_statements as ms


@pytest.mark.parametrize("model", ms.MODELS)
def test_local_restriction_preserves_holder_but_stops_descendants(model):
    statements = []
    issuers = []
    keys = {}
    for i, (issuer, holder) in enumerate(
        zip(("root", "a", "b", "c"), "abcd", strict=True)
    ):
        key = Ed25519PrivateKey.generate()
        keys[issuer] = key
        public = key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        issuers.append(
            {
                "name": issuer,
                "key_id": issuer,
                "alg": "Ed25519",
                "root": i == 0,
                "public_key": base64.b64encode(public).decode(),
                "valid_from_ms": 0,
                "valid_until_ms": None,
            }
        )
        grant = {
            "schema": ms.SCHEMA,
            "principal": holder,
            "issuer": issuer,
            "contracts": ["read"],
            "issued_at_ms": i + 1,
            "expires_at_ms": None,
            "supersedes": None,
            "delegation": i > 0,
            "reason": "test",
        }
        body = ms.signed_bytes(grant)
        grant["id"] = "sha256:" + hashlib.sha256(body).hexdigest()
        grant["signature"] = {
            "alg": "Ed25519",
            "key_id": issuer,
            "value": base64.b64encode(key.sign(body)).decode(),
        }
        statements.append(grant)

    def check(holder, *ids, contract="read"):
        return ms.evaluate_mandate(
            statements,
            issuers,
            holder,
            contract,
            10,
            model=model,
            non_transferable_ids=frozenset(ids),
        )

    baseline = ms.evaluate_mandate(statements, issuers, "d", "read", 10, model=model)
    assert baseline.holds
    blocked = statements[1]["id"]
    assert check("d") == baseline
    assert check("d", statements[-1]["id"]) == baseline
    policy = {s["id"]: s["id"] != blocked for s in statements}
    restricted = ms.transfer_restrictions_v1(statements, site_policy=policy)
    policy[blocked] = True
    assert restricted == frozenset({blocked})
    assert ms.transfer_restrictions_v1(statements, site_policy=policy) == frozenset()
    assert check("b", *restricted).holds
    assert check("d", *restricted).kind == "non_transferable"
    assert check("b", blocked).holds
    for holder in ("c", "d"):
        assert check(holder, blocked) == ms.MandateFinding(
            True, False, "non_transferable"
        )
    assert not check("d", blocked, contract="write").holds
    assert check("d") == baseline

    # A replacement has its own content address. Holdings follows the
    # replacement, while grant_bound keeps the old delegation unbound.
    def replace_grant(previous, issued_at):
        grant = dict(previous, issued_at_ms=issued_at, supersedes=previous["id"])
        body = ms.signed_bytes(grant)
        grant["id"] = "sha256:" + hashlib.sha256(body).hexdigest()
        issuer = previous["issuer"]
        grant["signature"] = {
            "alg": "Ed25519",
            "key_id": issuer,
            "value": base64.b64encode(keys[issuer].sign(body)).decode(),
        }
        statements.append(grant)
        return grant

    renewal = replace_grant(statements[1], 6)
    assert check("b", renewal["id"]).holds
    if model == ms.HOLDINGS:
        assert check("d", blocked).holds
        assert check("d", renewal["id"]).kind == "non_transferable"
    else:
        assert check("d", blocked) == ms.MandateFinding(True, False, "unbound")
        assert check("d", renewal["id"]) == check("d", blocked)

    # A new delegation made under the replacement follows its own grant.
    replace_grant(statements[2], 7)
    assert check("c", blocked).holds
    assert check("c", renewal["id"]) == ms.MandateFinding(
        True, False, "non_transferable"
    )


@pytest.mark.parametrize(
    ("batch", "policy"),
    [
        ([{"id": "new"}], {"old": False}),
        ([{"id": "a"}], {}),
        ([{"id": "a"}], {"a": True, "b": False}),
        ([{"id": "a"}], {"a": 1}),
        ([{"id": "a"}], {"a": "false"}),
        ([{"id": "a"}, {"id": "a"}], {"a": True}),
        ([{}], {}),
        ([{"id": ""}], {"": True}),
    ],
)
def test_transfer_profile_rejects_ambiguous_batches(batch, policy):
    with pytest.raises(ValueError):
        ms.transfer_restrictions_v1(batch, site_policy=policy)
