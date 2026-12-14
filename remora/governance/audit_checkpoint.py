# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Ed25519-signed audit-chain checkpoints (work plan S09).

The tenant chain's entries (``audit_signing``) and its external head anchor
(``chain_anchor``) are HMAC-signed. Anyone who can verify them holds the key
that writes them, so they cannot be handed to a third party as evidence. A
checkpoint is the asymmetric complement: the signer states, under the
``REMORA/AUDIT-CHECKPOINT/v1`` domain, that log ``log_id`` had head
``head_hash`` at entry ``sequence``, and links the statement to the previous
checkpoint by its digest. A verifier needs only the signer's public key.

Nothing here changes the HMAC history or what the runtime writes. No runtime
path calls this module; a deployment that wants checkpoints issues them from
its own job with :func:`issue_checkpoint`.

What a checkpoint shows, and what it does not:

- It shows that the holder of the key for ``kid`` attested this head for this
  log, at an ``issued_at`` the signer chose, after the checkpoint it names.
- It does not show that every event was recorded in the chain, that the
  signer saw the chain it attested, or any time from an external source.
  ``issued_at`` is the signer's own clock. This module does not implement
  RFC 3161 timestamping or a transparency log.

Signed bytes are the RFC 8785 canonical form of
the seven checkpoint fields, behind the domain tag (:mod:`remora.crypto`).
The checkpoint digest is SHA-256 of those canonical bytes, hex.

Verification order and reasons (stable strings callers may branch on):

1. ``checkpoint_malformed``: a field is missing or has the wrong shape.
2. Signature, from :func:`remora.crypto.verify`: ``algorithm_unsupported``,
   ``domain_mismatch``, ``key_revoked``, ``unknown_kid``,
   ``key_purpose_mismatch``, ``signature_malformed``, ``signature_invalid``.
3. ``kid_mismatch``: the signed ``kid`` field is not the signing key's id.
4. Against the previous checkpoint (``None`` means "this is the first"):
   ``previous_digest_mismatch``, ``log_id_mismatch``, ``sequence_regressed``,
   ``head_fork`` (same sequence, other head), ``issued_at_regressed``.
5. Against a supplied chain: ``head_beyond_chain``, ``head_mismatch``.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from remora.crypto.domain_signing import (
    Signature,
    SignatureDomain,
    SigningKey,
    VerificationKey,
    sign,
    verify,
)
from remora.timebase import utc_now

__all__ = [
    "CHECKPOINT_FORMAT",
    "Checkpoint",
    "CheckpointVerification",
    "SignedCheckpoint",
    "issue_checkpoint",
    "verify_checkpoint",
    "verify_checkpoint_chain",
]

CHECKPOINT_FORMAT = "remora-audit-checkpoint-v1"
DOMAIN = SignatureDomain.AUDIT_CHECKPOINT
_HEX = frozenset("0123456789abcdef")
_FIELDS = ("format", "log_id", "sequence", "head_hash", "previous_checkpoint_digest",
           "issued_at", "kid")


def _is_hex64(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _HEX


def _parse_time(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


@dataclass(frozen=True)
class Checkpoint:
    """The signed statement. ``sequence`` is the index of the attested entry."""

    log_id: str
    sequence: int
    head_hash: str
    previous_checkpoint_digest: str | None
    issued_at: str
    kid: str
    format: str = CHECKPOINT_FORMAT

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in _FIELDS}

    def problem(self) -> str | None:
        """``None`` when every field has its required shape."""
        ok = (
            self.format == CHECKPOINT_FORMAT
            and isinstance(self.log_id, str) and bool(self.log_id)
            and type(self.sequence) is int and 0 <= self.sequence < 2**53
            and _is_hex64(self.head_hash)
            and (self.previous_checkpoint_digest is None
                 or _is_hex64(self.previous_checkpoint_digest))
            and isinstance(self.issued_at, str) and _parse_time(self.issued_at) is not None
            and isinstance(self.kid, str) and bool(self.kid)
        )
        return None if ok else "checkpoint_malformed"

    def payload(self) -> bytes:
        """RFC 8785 canonical bytes of the seven fields; what is signed."""
        # The schema has fixed ASCII keys, strings, null and a safe integer.
        # No floating-point numbers or user-supplied keys need JCS conversion.
        return json.dumps(
            self.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")

    def digest(self) -> str:
        """SHA-256 of :meth:`payload`, hex: what the next checkpoint links to."""
        return hashlib.sha256(self.payload()).hexdigest()


@dataclass(frozen=True)
class SignedCheckpoint:
    checkpoint: Checkpoint
    signature: Signature

    def digest(self) -> str:
        return self.checkpoint.digest()

    def to_dict(self) -> dict[str, Any]:
        return {"checkpoint": self.checkpoint.to_dict(), "signature": self.signature.to_dict()}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "SignedCheckpoint":
        """Parse without validating; :func:`verify_checkpoint` validates.

        Raises ``ValueError`` only when the document is not two objects or
        lacks or adds a checkpoint field, so the shape is never guessed.
        """
        body, signature = raw.get("checkpoint"), raw.get("signature")
        if not isinstance(body, Mapping) or not isinstance(signature, Mapping):
            raise ValueError("a signed checkpoint needs 'checkpoint' and 'signature' objects")
        if set(body) != set(_FIELDS):
            raise ValueError(f"checkpoint fields must be exactly {sorted(_FIELDS)}")
        return cls(Checkpoint(**{name: body[name] for name in _FIELDS}),
                   Signature.from_dict(signature))


@dataclass(frozen=True)
class CheckpointVerification:
    ok: bool
    reason: str
    kid: str = ""
    index: int | None = None


def issue_checkpoint(
    log_id: str,
    sequence: int,
    head_hash: str,
    key: SigningKey,
    *,
    previous: SignedCheckpoint | None = None,
    issued_at: str | None = None,
) -> SignedCheckpoint:
    """Sign a checkpoint for ``log_id`` at ``(sequence, head_hash)``.

    Refuses (``ValueError``) a malformed field, and a checkpoint that its own
    verifier would refuse against ``previous``: the signer cannot issue a
    rollback or fork either.
    """
    checkpoint = Checkpoint(
        log_id=log_id, sequence=sequence, head_hash=head_hash,
        previous_checkpoint_digest=None if previous is None else previous.digest(),
        issued_at=issued_at or utc_now().isoformat(), kid=key.kid)
    if checkpoint.problem():
        raise ValueError("checkpoint needs a log_id, a non-negative sequence, a hex "
                         "head_hash and a timezone-aware ISO 8601 issued_at")
    if previous is not None:
        reason = _link_problem(checkpoint, previous.checkpoint)
        if reason:
            raise ValueError(f"refusing to issue checkpoint: {reason}")
    return SignedCheckpoint(checkpoint, sign(DOMAIN, checkpoint.payload(), key))


def _link_problem(current: Checkpoint, previous: Checkpoint) -> str | None:
    if current.previous_checkpoint_digest != previous.digest():
        return "previous_digest_mismatch"
    if current.log_id != previous.log_id:
        return "log_id_mismatch"
    if current.sequence < previous.sequence:
        return "sequence_regressed"
    if current.sequence == previous.sequence and current.head_hash != previous.head_hash:
        return "head_fork"
    now, then = _parse_time(current.issued_at), _parse_time(previous.issued_at)
    if now is None or then is None:
        return "checkpoint_malformed"
    if now < then:
        return "issued_at_regressed"
    return None


def _entry_hash(entry: Any) -> object:
    if isinstance(entry, Mapping):
        return entry.get("entry_hash")
    return getattr(entry, "entry_hash", None)


def verify_checkpoint(
    signed: SignedCheckpoint,
    keys: Mapping[str, VerificationKey] | Iterable[VerificationKey],
    *,
    revoked: Iterable[str] = (),
    previous: SignedCheckpoint | None = None,
    entries: Sequence[Any] | None = None,
) -> CheckpointVerification:
    """Check one checkpoint with public keys only.

    ``previous`` is the checkpoint this one must follow; ``None`` asserts it
    is the first, so a non-null ``previous_checkpoint_digest`` is refused.
    ``previous`` is trusted as given: verify it first (or use
    :func:`verify_checkpoint_chain`). ``entries`` is the chain, positional
    (``entries[i]`` is entry ``i``, with an ``entry_hash`` attribute or key);
    when supplied, the attested head must be the hash at ``sequence``.
    """
    checkpoint = signed.checkpoint
    if checkpoint.problem():
        return CheckpointVerification(False, "checkpoint_malformed", signed.signature.kid)
    result = verify(DOMAIN, checkpoint.payload(), signed.signature, keys, revoked=revoked)
    if not result.ok:
        return CheckpointVerification(False, result.reason, result.kid)
    if checkpoint.kid != result.kid:
        return CheckpointVerification(False, "kid_mismatch", result.kid)
    if previous is None:
        if checkpoint.previous_checkpoint_digest is not None:
            return CheckpointVerification(False, "previous_digest_mismatch", result.kid)
    else:
        reason = _link_problem(checkpoint, previous.checkpoint)
        if reason:
            return CheckpointVerification(False, reason, result.kid)
    if entries is not None:
        if checkpoint.sequence >= len(entries):
            return CheckpointVerification(False, "head_beyond_chain", result.kid)
        if _entry_hash(entries[checkpoint.sequence]) != checkpoint.head_hash:
            return CheckpointVerification(False, "head_mismatch", result.kid)
    return CheckpointVerification(True, "ok", result.kid)


def verify_checkpoint_chain(
    checkpoints: Sequence[SignedCheckpoint],
    keys: Mapping[str, VerificationKey] | Iterable[VerificationKey],
    *,
    revoked: Iterable[str] = (),
    entries: Sequence[Any] | None = None,
) -> CheckpointVerification:
    """Verify checkpoints in order from the first; stop at the first refusal.

    An empty list is refused (``no_checkpoints``): nothing was verified.
    ``index`` names the refused checkpoint.
    """
    if not checkpoints:
        return CheckpointVerification(False, "no_checkpoints")
    key_list = dict(keys) if isinstance(keys, Mapping) else list(keys)
    revoked_ids = tuple(revoked)
    previous: SignedCheckpoint | None = None
    last = CheckpointVerification(False, "no_checkpoints")
    for index, signed in enumerate(checkpoints):
        result = verify_checkpoint(signed, key_list, revoked=revoked_ids,
                                   previous=previous, entries=entries)
        if not result.ok:
            return CheckpointVerification(False, result.reason, result.kid, index)
        previous, last = signed, result
    return CheckpointVerification(True, "ok", last.kid, len(checkpoints) - 1)
