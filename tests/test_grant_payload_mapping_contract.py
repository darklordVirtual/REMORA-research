"""`grant_payload_from_mapping`: what it refuses, in which words, and what an absent field means.

The first completed mutation sweep since 2026-10-16 left 24 mutants of this
function alive. The function was exercised only through tokens that carry
every field, so nothing looked at its refusals' wording or at the default an
absent optional field takes. A refusal's text is what an operator reads when
a grant is rejected offline, and an absent field that silently became a
value would change the signed bytes.
"""
from __future__ import annotations

import pytest

from remora.crypto.grant_payload import (
    GRANT_FIELDS,
    canonical_grant_payload,
    grant_payload_from_mapping,
)

REQUIRED = {"action": "accept", "observation_hash": "o" * 64, "request_id": "r-1",
            "issued_at": "2026-12-01T00:00:00+00:00"}
OPTIONAL = ("jti", "audience", "kid", "issuer", "context_hash", "format")


def test_only_the_required_fields_gives_the_payload_with_nothing_else_in_it():
    """An absent optional field is absent from the signed bytes, not a placeholder."""
    expected = canonical_grant_payload(
        REQUIRED["action"], REQUIRED["observation_hash"], REQUIRED["request_id"], REQUIRED["issued_at"])
    assert grant_payload_from_mapping(REQUIRED) == expected
    assert b"XX" not in grant_payload_from_mapping(REQUIRED)
    for name in OPTIONAL:
        assert f'"{name}"'.encode() not in expected


@pytest.mark.parametrize("name", OPTIONAL)
def test_each_optional_field_is_carried_when_set_and_only_then(name):
    with_it = grant_payload_from_mapping({**REQUIRED, name: "value-" + name})
    assert f'"{name}":"value-{name}"'.encode() in with_it
    assert with_it != grant_payload_from_mapping(REQUIRED)
    others = [other for other in OPTIONAL if other != name]
    assert all(f'"{other}"'.encode() not in with_it for other in others)


def test_an_unknown_field_is_refused_and_named():
    with pytest.raises(ValueError) as refused:
        grant_payload_from_mapping({**REQUIRED, "zeta": 1, "alpha": 2})
    assert str(refused.value) == "unknown token fields: ['alpha', 'zeta']"


@pytest.mark.parametrize("name", sorted(REQUIRED))
def test_a_required_field_that_is_missing_or_not_text_is_refused_by_name(name):
    for bad in ({k: v for k, v in REQUIRED.items() if k != name}, {**REQUIRED, name: 7}):
        with pytest.raises(ValueError) as refused:
            grant_payload_from_mapping(bad)
        assert str(refused.value) == f"token field {name!r} must be a string"


@pytest.mark.parametrize("name", OPTIONAL)
def test_an_optional_field_that_is_not_text_is_refused_by_name(name):
    with pytest.raises(ValueError) as refused:
        grant_payload_from_mapping({**REQUIRED, name: 7})
    assert str(refused.value) == f"token field {name!r} must be a string"


def test_an_expiry_that_is_not_text_is_refused_in_these_words():
    with pytest.raises(ValueError) as refused:
        grant_payload_from_mapping({**REQUIRED, "expires_at": 1_800_000_000})
    assert str(refused.value) == "token field 'expires_at' must be a string or null"


def test_an_expiry_is_signed_when_set_and_absent_when_null():
    assert b'"expires_at"' not in grant_payload_from_mapping({**REQUIRED, "expires_at": None})
    assert b'"expires_at":"2026-12-01T00:05:00+00:00"' in grant_payload_from_mapping(
        {**REQUIRED, "expires_at": "2026-12-01T00:05:00+00:00"})


def test_the_fields_that_are_not_signed_are_accepted_and_change_nothing():
    assert {"signature", "is_signed"} <= GRANT_FIELDS
    assert grant_payload_from_mapping({**REQUIRED, "signature": "s", "is_signed": True}) \
        == grant_payload_from_mapping(REQUIRED)
