# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The exact bytes a PolicyDecisionToken signature covers, built without keys.

The canonical payload used to live only in ``remora.enforcement.token``,
which also reads the PDP signing and verification keys from the environment.
Anything that needed the payload, such as offline evidence verification in
``remora.sdk.evidence``, had to import that module, which put every PDP key
reader in the agent zone (RMR-CR-002, ``scripts/check_credential_topology.py``).

This module holds the serialization alone. It reads no environment variable
and holds no key, so the SDK can rebuild a grant's signed bytes while the
modules that hold signing material stay out of the agent zone. ``token.py``
uses the same function, so the two cannot drift; the v3 conformance vector
test checks both against ``vectors/v3/policy_grant.json``.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

#: The token formats. "" is v1, frozen: no format field, untagged preimage.
FORMAT_V1 = ""
FORMAT_V2 = "v2"
#: Ed25519 in REMORA/POLICY-GRANT/v3, with a derived kid (RMR-CR-002).
FORMAT_V3 = "v3"

#: Every field a serialized PolicyDecisionToken may carry.
GRANT_FIELDS = frozenset({
    "action", "observation_hash", "request_id", "issued_at",
    "expires_at", "jti", "audience", "kid", "issuer",
    "context_hash", "signature", "is_signed", "format",
})
_REQUIRED = ("action", "observation_hash", "request_id", "issued_at")
_OPTIONAL_TEXT = ("jti", "audience", "kid", "issuer", "context_hash", "format")


def canonical_grant_payload(
    action: str,
    observation_hash: str,
    request_id: str,
    issued_at: str,
    expires_at: str | None = None,
    jti: str = "",
    audience: str = "",
    kid: str = "",
    issuer: str = "",
    context_hash: str = "",
    format: str = "",
) -> bytes:
    """Stable canonical serialization for signing (sorted keys, no whitespace).

    ``expires_at`` is included in the signed payload only when set, so tokens
    issued before expiry support remain verifiable, while an expiring token
    cannot have its ``expires_at`` stripped without invalidating the signature.
    ``kid`` and ``issuer`` follow the same included-only-when-set discipline:
    pre-lifecycle tokens verify unchanged, and a token carrying a key id
    cannot have it stripped or swapped without invalidating the signature.
    """
    payload = {
        "action": action,
        "issued_at": issued_at,
        "observation_hash": observation_hash,
        "request_id": request_id,
    }
    if expires_at is not None:
        payload["expires_at"] = expires_at
    if jti:
        payload["jti"] = jti
    if audience:
        payload["audience"] = audience
    if kid:
        payload["kid"] = kid
    if issuer:
        payload["issuer"] = issuer
    if context_hash:
        payload["context_hash"] = context_hash
    if format:
        payload["format"] = format
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def grant_payload_from_mapping(grant: Mapping[str, Any]) -> bytes:
    """The signed bytes of a serialized grant (``PolicyDecisionToken.to_dict``).

    Fails closed with ``ValueError``: unknown fields, a missing required field
    or a field of the wrong type is refused rather than serialized, so a
    malformed grant can never be reported as carrying a valid signature.
    """
    unknown = set(grant) - GRANT_FIELDS
    if unknown:
        raise ValueError(f"unknown token fields: {sorted(unknown)}")
    for name in _REQUIRED:
        if not isinstance(grant.get(name), str):
            raise ValueError(f"token field {name!r} must be a string")
    for name in _OPTIONAL_TEXT:
        if not isinstance(grant.get(name, ""), str):
            raise ValueError(f"token field {name!r} must be a string")
    expires_at = grant.get("expires_at")
    if expires_at is not None and not isinstance(expires_at, str):
        raise ValueError("token field 'expires_at' must be a string or null")
    return canonical_grant_payload(
        grant["action"], grant["observation_hash"], grant["request_id"],
        grant["issued_at"], expires_at, grant.get("jti", ""),
        grant.get("audience", ""), grant.get("kid", ""), grant.get("issuer", ""),
        grant.get("context_hash", ""), grant.get("format", ""),
    )
