# SPDX-License-Identifier: BUSL-1.1
"""A lease's validity window and its key's revocation are two answers, read apart.

An ``ExecutionLease`` carries a validity window ``[issued_at, expires_at)`` and
nothing about revocation. Revocation of its signing key is read from
``REMORA_LEASE_REVOKED_KIDS`` at verification. Work plan item M13 asks that the
two be reported separately at start, end and redemption, and that no claim be
made that a lease alone expresses revocation.

What these tests pin:

* at the start, inside the window, at the expiry instant and after it, the
  validity answer is the same whether or not the key is revoked (read with the
  key not revoked), and the revocation answer is the same at every instant;
* the live verdict combines them in a fixed order: a revoked key refuses as
  ``lease_key_revoked`` at every instant, before the window is consulted, so an
  expired lease by a revoked key reports the revocation, not the expiry;
* ``verify_historical`` reads neither: it is evidence, not authority, and a
  revoked key's expired lease still verifies there.

Revocation by key id exists only for format v2 leases (``ed25519-domain-v2``,
issued under ``REMORA_SIGNATURE_FORMAT=v2`` or a strict v2 contract). A format
v1 Ed25519 lease carries no derived kid, and the deny-list is not consulted for
it; that gap is pinned as a strict xfail below rather than hidden.

Capability-epoch revocation at dispatch (``capability_revoked``) is a third,
separate check outside the lease and is not exercised here.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _security_extra import require_security_extra  # noqa: E402

require_security_extra()

from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: E402

from remora.enforcement import lease_signing as signing  # noqa: E402
from remora.enforcement.lease import ExecutionLease  # noqa: E402

ISSUED = datetime(2026, 12, 14, 12, 0, 0, tzinfo=UTC)
CALL: dict[str, Any] = {"tool_name": "wo_close", "arguments": {"id": "WO-1"},
                        "tenant_id": "acme", "target_environment": "staging"}


@pytest.fixture(autouse=True)
def _ed25519(monkeypatch):
    monkeypatch.setenv("REMORA_SIGNATURE_FORMAT", "v2")
    for name in (signing.ENV_HMAC, signing.ENV_HMAC_FALLBACK, signing.ENV_ACCEPT_HMAC,
                 signing.ENV_KID, signing.ENV_REVOKED_KIDS):
        monkeypatch.delenv(name, raising=False)
    key = ed25519.Ed25519PrivateKey.generate()
    monkeypatch.setenv(signing.ENV_ED25519_PRIVATE, key.private_bytes_raw().hex())
    monkeypatch.setenv(signing.ENV_ED25519_PUBLIC, key.public_key().public_bytes_raw().hex())


def _lease() -> ExecutionLease:
    lease = ExecutionLease.issue(decision="accept", actor_identity="agent-1",
                                 policy_bundle_hash="b1", issued_at=ISSUED.isoformat(), **CALL)
    assert lease.sig_alg == signing.ALG_ED25519_V2 and lease.kid.startswith("ed25519-")
    return lease


def _instants(lease: ExecutionLease) -> dict[str, datetime]:
    expiry = datetime.fromisoformat(lease.expires_at)
    assert expiry > ISSUED
    return {"start": ISSUED, "inside": ISSUED + (expiry - ISSUED) / 2,
            "end": expiry, "after": expiry + timedelta(seconds=1)}


VALIDITY = {"start": "ok", "inside": "ok", "end": "lease_expired",
            "after": "lease_expired"}


def _live(lease: ExecutionLease, at: datetime) -> str:
    return lease.verify(now=at.isoformat(), actor_identity="agent-1", **CALL).reason


def _revoke(monkeypatch, lease: ExecutionLease) -> None:
    monkeypatch.setenv(signing.ENV_REVOKED_KIDS, f"unrelated-kid, {lease.kid}")


@pytest.mark.parametrize("instant", list(VALIDITY))
def test_validity_alone_follows_the_window(instant):
    lease = _lease()
    assert _live(lease, _instants(lease)[instant]) == VALIDITY[instant]


@pytest.mark.parametrize("instant", list(VALIDITY))
def test_a_revoked_key_refuses_at_every_instant_before_the_window_is_read(monkeypatch, instant):
    lease = _lease()
    _revoke(monkeypatch, lease)
    assert _live(lease, _instants(lease)[instant]) == "lease_key_revoked"


def test_an_expired_lease_by_a_revoked_key_reports_the_revocation():
    """Read apart, both answers are available; the live verdict names one, in a fixed order."""
    lease = _lease()
    after = _instants(lease)["after"]
    validity = _live(lease, after)
    mp = pytest.MonkeyPatch()
    try:
        _revoke(mp, lease)
        revocation = _live(lease, after)
    finally:
        mp.undo()
    assert (validity, revocation) == ("lease_expired", "lease_key_revoked")


def test_an_unrelated_revoked_kid_changes_nothing(monkeypatch):
    lease = _lease()
    monkeypatch.setenv(signing.ENV_REVOKED_KIDS, "ed25519-" + "0" * 64)
    for instant, reason in VALIDITY.items():
        assert _live(lease, _instants(lease)[instant]) == reason


def test_historical_verification_reads_neither_window_nor_revocation(monkeypatch):
    lease = _lease()
    _revoke(monkeypatch, lease)
    result = lease.verify_historical()
    assert result.verified and result.reason == "ok"


def test_the_lease_itself_carries_no_revocation_field():
    """No claim that a lease alone expresses revocation: nothing in it says revoked."""
    fields = set(_lease()._signed_fields())
    assert not {f for f in fields if "revok" in f}


@pytest.mark.xfail(strict=True, reason=(
    "gap: a format v1 Ed25519 lease has no derived kid and REMORA_LEASE_REVOKED_KIDS "
    "is consulted only for ed25519-domain-v2 (lease_signing.verify_payload)"))
def test_a_format_v1_ed25519_lease_by_a_revoked_key_is_refused(monkeypatch):
    monkeypatch.setenv("REMORA_SIGNATURE_FORMAT", "v1")
    lease = ExecutionLease.issue(decision="accept", actor_identity="agent-1",
                                 policy_bundle_hash="b1", issued_at=ISSUED.isoformat(), **CALL)
    assert lease.sig_alg == signing.ALG_ED25519
    from remora.crypto import derive_kid
    public = bytes.fromhex(__import__("os").environ[signing.ENV_ED25519_PUBLIC])
    monkeypatch.setenv(signing.ENV_REVOKED_KIDS, derive_kid(public))
    assert _live(lease, ISSUED) == "lease_key_revoked"
