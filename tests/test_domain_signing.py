# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Domain-separated Ed25519 signing (remora/crypto/domain_signing.py).

RMR-CR-011: the type of artifact must be part of what is signed, so a
signature over one artifact can never verify as another, even under the same
key and over identical payload bytes.
"""
from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("cryptography")

from remora.crypto import (  # noqa: E402
    Signature,
    SignatureDomain,
    SigningKey,
    VerificationKey,
    derive_kid,
    preimage,
    sign,
    verify,
)

DOMAINS = tuple(SignatureDomain.__members__.values())
ALL = frozenset(DOMAINS)
PAYLOAD = b'{"a":1}'


def _key(domains=ALL) -> SigningKey:
    return SigningKey.generate(domains)


def test_a_signature_verifies_in_its_own_domain() -> None:
    key = _key()
    sig = sign(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, key)
    result = verify(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, sig, [key.verification_key()])
    assert result.ok and result.reason == "ok" and result.kid == key.kid


@pytest.mark.parametrize("signed_in", DOMAINS)
def test_a_signature_never_verifies_in_another_domain(signed_in: SignatureDomain) -> None:
    # Same key, bound to every domain, same payload bytes: only the domain differs.
    key = _key()
    sig = sign(signed_in, PAYLOAD, key)
    for other in DOMAINS:
        if other is signed_in:
            continue
        relabelled = dataclasses.replace(sig, domain=other.value)
        for candidate in (sig, relabelled):
            result = verify(other, PAYLOAD, candidate, [key.verification_key()])
            assert not result.ok, (signed_in, other, candidate.domain)
            assert result.reason in {"domain_mismatch", "signature_invalid"}


def test_the_domain_tag_is_part_of_the_preimage() -> None:
    a = preimage(SignatureDomain.POLICY_GRANT, PAYLOAD)
    b = preimage(SignatureDomain.EXECUTION_LEASE, PAYLOAD)
    assert a != b
    assert a == b"REMORA/POLICY-GRANT/v2\x00" + PAYLOAD


def test_a_key_cannot_sign_outside_its_domains() -> None:
    key = _key({SignatureDomain.TOOLSPEC_BUNDLE})
    with pytest.raises(ValueError, match="not bound"):
        sign(SignatureDomain.EXECUTION_LEASE, PAYLOAD, key)


def test_a_verification_key_cannot_verify_outside_its_domains() -> None:
    signer = _key()
    sig = sign(SignatureDomain.EXECUTION_LEASE, PAYLOAD, signer)
    narrow = VerificationKey(signer.verification_key().public_bytes,
                             frozenset({SignatureDomain.TOOLSPEC_BUNDLE}))
    result = verify(SignatureDomain.EXECUTION_LEASE, PAYLOAD, sig, [narrow])
    assert (result.ok, result.reason) == (False, "key_purpose_mismatch")


def test_the_kid_is_derived_from_the_key_and_cannot_be_claimed() -> None:
    honest, other = _key(), _key()
    assert honest.kid == derive_kid(honest.verification_key().public_bytes)
    # The other key holder signs and labels the signature with honest's kid.
    forged = dataclasses.replace(
        sign(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, other), kid=honest.kid)
    result = verify(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, forged,
                    [honest.verification_key()])
    assert (result.ok, result.reason) == (False, "signature_invalid")
    # And a kid that matches no trusted key is unknown, not invalid.
    unknown = sign(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, other)
    result = verify(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, unknown,
                    [honest.verification_key()])
    assert (result.ok, result.reason) == (False, "unknown_kid")


def test_a_mapping_keyed_under_the_wrong_kid_does_not_help() -> None:
    honest, other = _key(), _key()
    sig = sign(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, other)
    mislabelled = {sig.kid: honest.verification_key()}
    result = verify(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, sig, mislabelled)
    assert (result.ok, result.reason) == (False, "unknown_kid")


def test_revoked_keys_are_refused_before_the_signature_is_checked() -> None:
    key = _key()
    sig = sign(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, key)
    result = verify(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, sig,
                    [key.verification_key()], revoked=[key.kid])
    assert (result.ok, result.reason) == (False, "key_revoked")


def test_other_algorithms_and_malformed_values_are_refused() -> None:
    key = _key()
    sig = sign(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, key)
    vk = [key.verification_key()]
    hmac_claim = dataclasses.replace(sig, algorithm="HMAC-SHA256")
    assert verify(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, hmac_claim, vk).reason == "algorithm_unsupported"
    garbage = dataclasses.replace(sig, value="not base64!")
    assert verify(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD, garbage, vk).reason == "signature_malformed"
    assert verify(SignatureDomain.TOOLSPEC_BUNDLE, PAYLOAD + b" ", sig, vk).reason == "signature_invalid"


def test_verification_needs_no_signing_material_and_seeds_are_not_printed() -> None:
    key = _key()
    vk = key.verification_key()
    assert not any(isinstance(getattr(vk, f.name), bytes) and getattr(vk, f.name) == key.seed
                   for f in dataclasses.fields(vk))
    assert key.seed.hex() not in repr(key)
    sig = sign(SignatureDomain.EVIDENCE, PAYLOAD, key)
    restored = Signature.from_dict(sig.to_dict())
    assert verify(SignatureDomain.EVIDENCE, PAYLOAD, restored,
                  [VerificationKey.from_text(vk.public_bytes.hex(), ALL)]).ok


def test_keys_must_be_bound_to_a_domain_and_be_32_bytes() -> None:
    with pytest.raises(ValueError):
        SigningKey.generate(frozenset())
    from remora.crypto import SigningUnavailable

    with pytest.raises(SigningUnavailable):
        VerificationKey.from_text("abcd", ALL)


# --- Key validity window: [not_before, not_after), like a lease's
# [issued_at, expires_at). Absent bounds keep the earlier behaviour.

from datetime import datetime, timedelta, timezone  # noqa: E402

T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
T1 = datetime(2027, 1, 1, tzinfo=timezone.utc)
D = SignatureDomain.LIMIT_POLICY


def _windowed(not_before=T0, not_after=T1):
    key = SigningKey.generate({D})
    vk = dataclasses.replace(key.verification_key(), not_before=not_before, not_after=not_after)
    return key, vk, sign(D, PAYLOAD, key)


@pytest.mark.parametrize(("at", "reason"), [
    (T0 - timedelta(microseconds=1), "key_not_yet_valid"),
    (T0, "ok"),  # not_before is inclusive
    (T0 + timedelta(days=10), "ok"),
    (T1 - timedelta(microseconds=1), "ok"),
    (T1, "key_expired"),  # not_after is exclusive
    (T1 + timedelta(days=1), "key_expired"),
])
def test_the_window_is_checked_at_the_given_instant(at: datetime, reason: str) -> None:
    _, vk, sig = _windowed()
    result = verify(D, PAYLOAD, sig, [vk], at=at)
    assert (result.ok, result.reason) == (reason == "ok", reason)


def test_an_instant_in_another_zone_is_compared_as_the_same_instant() -> None:
    _, vk, sig = _windowed()
    oslo = timezone(timedelta(hours=1))
    assert verify(D, PAYLOAD, sig, [vk], at=T1.astimezone(oslo)).reason == "key_expired"
    just_inside = (T1 - timedelta(seconds=1)).astimezone(oslo)
    assert verify(D, PAYLOAD, sig, [vk], at=just_inside).ok


def test_the_default_instant_is_the_time_of_verification() -> None:
    now = datetime.now(timezone.utc)
    _, past, sig_past = _windowed(now - timedelta(days=2), now - timedelta(days=1))
    assert verify(D, PAYLOAD, sig_past, [past]).reason == "key_expired"
    _, future, sig_future = _windowed(now + timedelta(days=1), None)
    assert verify(D, PAYLOAD, sig_future, [future]).reason == "key_not_yet_valid"
    _, current, sig_current = _windowed(now - timedelta(days=1), now + timedelta(days=1))
    assert verify(D, PAYLOAD, sig_current, [current]).ok


def test_historical_verification_at_issued_at_accepts_a_since_expired_key() -> None:
    now = datetime.now(timezone.utc)
    _, vk, sig = _windowed(now - timedelta(days=30), now - timedelta(days=1))
    issued_at = now - timedelta(days=10)
    assert verify(D, PAYLOAD, sig, [vk]).reason == "key_expired"
    assert verify(D, PAYLOAD, sig, [vk], at=issued_at).ok


def test_one_sided_windows() -> None:
    _, open_end, sig = _windowed(T0, None)
    assert verify(D, PAYLOAD, sig, [open_end], at=T1 + timedelta(days=3650)).ok
    assert verify(D, PAYLOAD, sig, [open_end], at=T0 - timedelta(seconds=1)).reason == "key_not_yet_valid"
    _, open_start, sig2 = _windowed(None, T1)
    assert verify(D, PAYLOAD, sig2, [open_start], at=datetime(2000, 1, 1, tzinfo=timezone.utc)).ok
    assert verify(D, PAYLOAD, sig2, [open_start], at=T1).reason == "key_expired"


def test_absent_window_is_unchanged_whatever_the_instant() -> None:
    key = SigningKey.generate({D})
    vk = key.verification_key()
    assert (vk.not_before, vk.not_after) == (None, None)
    sig = sign(D, PAYLOAD, key)
    for at in (None, datetime(1970, 1, 1, tzinfo=timezone.utc), datetime(2999, 1, 1, tzinfo=timezone.utc)):
        assert verify(D, PAYLOAD, sig, [vk], at=at).reason == "ok"
    assert verify(D, PAYLOAD + b" ", sig, [vk]).reason == "signature_invalid"


def test_revocation_wins_over_a_valid_window() -> None:
    key, vk, sig = _windowed()
    result = verify(D, PAYLOAD, sig, [vk], revoked=[key.kid], at=T0)
    assert (result.ok, result.reason) == (False, "key_revoked")
    # and over an expired one: revocation is reported, not expiry
    assert verify(D, PAYLOAD, sig, [vk], revoked=[key.kid], at=T1).reason == "key_revoked"


def test_window_is_checked_after_purpose_and_before_the_signature() -> None:
    _, vk, sig = _windowed()
    tampered = verify(D, PAYLOAD + b" ", sig, [vk], at=T1)
    assert tampered.reason == "key_expired"
    wrong_domain = dataclasses.replace(vk, domains=frozenset({SignatureDomain.EVIDENCE}))
    assert verify(D, PAYLOAD, sig, [wrong_domain], at=T1).reason == "key_purpose_mismatch"


def test_window_bounds_must_be_aware_and_ordered() -> None:
    raw = SigningKey.generate({D}).verification_key().public_bytes
    with pytest.raises(ValueError):
        VerificationKey(raw, frozenset({D}), not_before=datetime(2026, 1, 1))
    with pytest.raises(ValueError):
        VerificationKey(raw, frozenset({D}), not_after=datetime(2026, 1, 1))
    with pytest.raises(ValueError):
        VerificationKey(raw, frozenset({D}), not_before=T1, not_after=T0)
    with pytest.raises(ValueError):
        VerificationKey(raw, frozenset({D}), not_before=T0, not_after=T0)
    with pytest.raises(TypeError):
        VerificationKey(raw, frozenset({D}), not_before="2026-01-01")  # type: ignore[arg-type]
    vk = VerificationKey.from_text(raw.hex(), {D}, not_before=T0, not_after=T1)
    assert (vk.not_before, vk.not_after, vk.kid) == (T0, T1, derive_kid(raw))


def test_a_naive_verification_instant_is_a_caller_error() -> None:
    _, vk, sig = _windowed()
    with pytest.raises(ValueError):
        verify(D, PAYLOAD, sig, [vk], at=datetime(2026, 12, 15))
