# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Ed25519 audit-chain checkpoints (S09): public-key verification of a head.

Each refusal below is a way a checkpoint could be accepted for a head the
signer did not attest, or for a history that was rolled back or forked.
"""
from __future__ import annotations

import base64
import dataclasses
import json
from pathlib import Path

import pytest

from remora.crypto import SignatureDomain, SigningKey, preimage, sign
from remora.governance.audit_checkpoint import (
    Checkpoint,
    SignedCheckpoint,
    issue_checkpoint,
    verify_checkpoint,
    verify_checkpoint_chain,
)
from remora.governance.tenant_chain import TenantAuditChain

ROOT = Path(__file__).resolve().parents[2]
KEY = SigningKey.from_text("d4" * 32, [SignatureDomain.AUDIT_CHECKPOINT])
OTHER = SigningKey.from_text("e5" * 32, [SignatureDomain.AUDIT_CHECKPOINT])
PUBLIC = [KEY.verification_key()]


@pytest.fixture()
def entries(monkeypatch):
    monkeypatch.setenv("REMORA_AUDIT_SIGNING_KEY", "checkpoint-test-hmac-key")
    for name in ("REMORA_RUNTIME_PROFILE", "REMORA_SIGNATURE_FORMAT"):
        monkeypatch.delenv(name, raising=False)
    chain = TenantAuditChain()
    for n in range(5):
        chain.append("tenant-a", {"event": "step", "n": n})
    return chain.entries("tenant-a")


def _three(entries):
    first = issue_checkpoint("tenant-a", 1, entries[1].entry_hash, KEY,
                             issued_at="2026-12-14T10:00:00+00:00")
    second = issue_checkpoint("tenant-a", 3, entries[3].entry_hash, KEY, previous=first,
                              issued_at="2026-12-14T11:00:00+00:00")
    third = issue_checkpoint("tenant-a", 4, entries[4].entry_hash, KEY, previous=second,
                             issued_at="2026-12-14T12:00:00+00:00")
    return [first, second, third]


def _resign(checkpoint: Checkpoint, key: SigningKey = KEY) -> SignedCheckpoint:
    return SignedCheckpoint(checkpoint, sign(SignatureDomain.AUDIT_CHECKPOINT,
                                             checkpoint.payload(), key))


def test_a_chain_of_three_checkpoints_verifies_with_the_public_key_only(entries) -> None:
    checkpoints = _three(entries)
    result = verify_checkpoint_chain(checkpoints, PUBLIC, entries=entries)
    assert (result.ok, result.reason, result.index, result.kid) == (True, "ok", 2, KEY.kid)
    assert checkpoints[0].checkpoint.previous_checkpoint_digest is None
    assert checkpoints[1].checkpoint.previous_checkpoint_digest == checkpoints[0].digest()
    assert checkpoints[2].checkpoint.previous_checkpoint_digest == checkpoints[1].digest()
    # The verifier was given VerificationKey objects only: no seed, no HMAC key.
    assert all(not hasattr(k, "seed") for k in PUBLIC)


def test_a_checkpoint_round_trips_through_json(entries) -> None:
    first = _three(entries)[0]
    parsed = SignedCheckpoint.from_dict(json.loads(json.dumps(first.to_dict())))
    assert parsed == first
    assert verify_checkpoint(parsed, PUBLIC, entries=entries).ok


def test_a_signature_from_another_domain_is_refused(entries) -> None:
    both = SigningKey.from_text("d4" * 32, [SignatureDomain.AUDIT_CHECKPOINT,
                                            SignatureDomain.AUDIT])
    cp = Checkpoint("tenant-a", 1, entries[1].entry_hash, None,
                    "2026-12-14T10:00:00+00:00", both.kid)
    foreign = sign(SignatureDomain.AUDIT, cp.payload(), both)
    result = verify_checkpoint(SignedCheckpoint(cp, foreign), [both.verification_key()])
    assert result.reason == "domain_mismatch"
    relabelled = dataclasses.replace(foreign, domain=SignatureDomain.AUDIT_CHECKPOINT.value)
    result = verify_checkpoint(SignedCheckpoint(cp, relabelled), [both.verification_key()])
    assert result.reason == "signature_invalid"


def test_an_unknown_kid_is_refused(entries) -> None:
    signed = issue_checkpoint("tenant-a", 1, entries[1].entry_hash, OTHER)
    assert verify_checkpoint(signed, PUBLIC).reason == "unknown_kid"


def test_a_revoked_kid_is_refused(entries) -> None:
    signed = _three(entries)[0]
    assert verify_checkpoint(signed, PUBLIC, revoked=[KEY.kid]).reason == "key_revoked"
    chain = verify_checkpoint_chain(_three(entries), PUBLIC, revoked=[KEY.kid])
    assert (chain.ok, chain.reason, chain.index) == (False, "key_revoked", 0)


@pytest.mark.parametrize("field, value", [
    ("log_id", "tenant-b"),
    ("sequence", 2),
    ("head_hash", "f" * 64),
    ("previous_checkpoint_digest", "a" * 64),
    ("issued_at", "2026-12-14T10:00:01+00:00"),
])
def test_a_modified_field_is_refused(entries, field, value) -> None:
    signed = _three(entries)[0]
    tampered = dataclasses.replace(signed, checkpoint=dataclasses.replace(
        signed.checkpoint, **{field: value}))
    assert verify_checkpoint(tampered, PUBLIC).reason == "signature_invalid"


def test_a_signed_kid_that_names_another_key_is_refused(entries) -> None:
    cp = Checkpoint("tenant-a", 1, entries[1].entry_hash, None,
                    "2026-12-14T10:00:00+00:00", OTHER.kid)
    assert verify_checkpoint(_resign(cp), PUBLIC).reason == "kid_mismatch"


@pytest.mark.parametrize("field, value", [
    ("log_id", ""), ("sequence", -1), ("sequence", True), ("head_hash", "XYZ"),
    ("previous_checkpoint_digest", "short"), ("issued_at", "yesterday"),
    ("issued_at", "2026-12-14T10:00:00"), ("format", "remora-audit-checkpoint-v0"),
])
def test_a_malformed_field_is_refused_before_the_signature(entries, field, value) -> None:
    cp = dataclasses.replace(Checkpoint("tenant-a", 1, entries[1].entry_hash, None,
                                        "2026-12-14T10:00:00+00:00", KEY.kid),
                             **{field: value})
    assert verify_checkpoint(_resign(cp), PUBLIC).reason == "checkpoint_malformed"


def test_a_sequence_going_backwards_is_refused(entries) -> None:
    first, second, _ = _three(entries)
    back = Checkpoint("tenant-a", 2, entries[2].entry_hash, second.digest(),
                      "2026-12-14T12:00:00+00:00", KEY.kid)
    assert verify_checkpoint(_resign(back), PUBLIC, previous=second).reason == \
        "sequence_regressed"
    chain = verify_checkpoint_chain([first, second, _resign(back)], PUBLIC)
    assert (chain.ok, chain.reason, chain.index) == (False, "sequence_regressed", 2)
    with pytest.raises(ValueError, match="sequence_regressed"):
        issue_checkpoint("tenant-a", 2, entries[2].entry_hash, KEY, previous=second)


def test_a_fork_at_the_same_sequence_is_refused(entries) -> None:
    second = _three(entries)[1]
    fork = Checkpoint("tenant-a", 3, "f" * 64, second.digest(),
                      "2026-12-14T12:00:00+00:00", KEY.kid)
    assert verify_checkpoint(_resign(fork), PUBLIC, previous=second).reason == "head_fork"
    same = issue_checkpoint("tenant-a", 3, entries[3].entry_hash, KEY, previous=second,
                            issued_at="2026-12-14T12:00:00+00:00")
    assert verify_checkpoint(same, PUBLIC, previous=second, entries=entries).ok


def test_a_previous_digest_mismatch_is_refused(entries) -> None:
    first, second, third = _three(entries)
    # Skipping a checkpoint: the third names the second, not the first.
    assert verify_checkpoint(third, PUBLIC, previous=first).reason == \
        "previous_digest_mismatch"
    chain = verify_checkpoint_chain([first, third], PUBLIC)
    assert (chain.reason, chain.index) == ("previous_digest_mismatch", 1)
    # A checkpoint claimed as first must not name a predecessor.
    assert verify_checkpoint(second, PUBLIC).reason == "previous_digest_mismatch"
    # A rolled-back predecessor: same position, different statement.
    replaced = issue_checkpoint("tenant-a", 1, entries[1].entry_hash, KEY,
                                issued_at="2026-12-14T10:30:00+00:00")
    assert verify_checkpoint(second, PUBLIC, previous=replaced).reason == \
        "previous_digest_mismatch"


def test_a_checkpoint_for_another_log_is_refused(entries) -> None:
    first = _three(entries)[0]
    other = Checkpoint("tenant-b", 2, entries[2].entry_hash, first.digest(),
                       "2026-12-14T11:00:00+00:00", KEY.kid)
    assert verify_checkpoint(_resign(other), PUBLIC, previous=first).reason == \
        "log_id_mismatch"


def test_issued_at_going_backwards_is_refused(entries) -> None:
    first = _three(entries)[0]
    early = Checkpoint("tenant-a", 2, entries[2].entry_hash, first.digest(),
                       "2026-12-14T09:00:00+00:00", KEY.kid)
    assert verify_checkpoint(_resign(early), PUBLIC, previous=first).reason == \
        "issued_at_regressed"


def test_a_head_that_is_not_the_chain_at_that_sequence_is_refused(entries) -> None:
    first = _three(entries)[0]
    rewritten = list(entries)
    rewritten[1] = dataclasses.replace(entries[1], entry_hash="0" * 64)
    assert verify_checkpoint(first, PUBLIC, entries=rewritten).reason == "head_mismatch"
    assert verify_checkpoint(first, PUBLIC, entries=entries[:1]).reason == \
        "head_beyond_chain"
    # Plain dict rows (an export) are accepted the same way.
    rows = [e.to_dict() for e in entries]
    assert verify_checkpoint(first, PUBLIC, entries=rows).ok
    rows[1]["entry_hash"] = "0" * 64
    assert verify_checkpoint(first, PUBLIC, entries=rows).reason == "head_mismatch"


def test_an_empty_checkpoint_list_verifies_nothing() -> None:
    result = verify_checkpoint_chain([], PUBLIC)
    assert (result.ok, result.reason) == (False, "no_checkpoints")


def test_issue_refuses_malformed_fields() -> None:
    with pytest.raises(ValueError):
        issue_checkpoint("tenant-a", 0, "not-hex", KEY)
    with pytest.raises(ValueError):
        issue_checkpoint("tenant-a", 0, "a" * 64, KEY, issued_at="2026-12-14T10:00:00")


def test_from_dict_refuses_a_changed_field_set(entries) -> None:
    raw = _three(entries)[0].to_dict()
    raw["checkpoint"]["extra"] = 1
    with pytest.raises(ValueError):
        SignedCheckpoint.from_dict(raw)
    with pytest.raises(ValueError):
        SignedCheckpoint.from_dict({"checkpoint": "x", "signature": {}})


def test_the_published_vectors_verify_with_the_published_public_key() -> None:
    from remora.crypto import VerificationKey

    doc = json.loads((ROOT / "vectors/v2/audit_checkpoint.json").read_text(encoding="utf-8"))
    key = VerificationKey(bytes.fromhex(doc["keys"]["ed25519_public_hex"]),
                          frozenset({SignatureDomain.AUDIT_CHECKPOINT}))
    heads = [c["entry_hash"] for c in json.loads(
        (ROOT / "vectors/v2/audit_chain.json").read_text(encoding="utf-8"))["cases"]]
    signed = []
    for case in doc["cases"]:
        cp = Checkpoint(**case["signed_fields"])
        assert cp.payload().decode() == case["payload"]
        assert cp.digest() == case["checkpoint_digest"]
        assert base64.b64decode(case["preimage_b64"]) == preimage(
            SignatureDomain.AUDIT_CHECKPOINT, cp.payload())
        signed.append(SignedCheckpoint.from_dict({"checkpoint": case["signed_fields"],
                                                  "signature": {
                                                      "algorithm": "Ed25519",
                                                      "domain": doc["domain"],
                                                      "kid": key.kid,
                                                      "signature": case["signature"]}}))
    rows = [{"entry_hash": h} for h in heads]
    result = verify_checkpoint_chain(signed, [key], entries=rows)
    assert result.ok, result


def test_checkpoint_canonical_bytes_match_jcs_at_safe_integer_limit() -> None:
    from remora.interop.jcs import canonicalise

    cp = issue_checkpoint("Å / 租户", 2**53 - 1, "a" * 64, KEY).checkpoint
    assert cp.payload() == canonicalise(cp.to_dict())
    with pytest.raises(ValueError):
        issue_checkpoint("tenant", 2**53, "a" * 64, KEY)
